"""Persistent local isolation jobs, independent of transcription."""

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .isolation_engine import MODELS
from .jobs import Jobs
from .music import Track
from .pipeline import AudioError, decode


LOG = logging.getLogger(__name__)
UPLOAD_LIMIT = 100 * 1024 * 1024


class FromJob(BaseModel):
    job_id: UUID
    model: str


class TranscribeStem(BaseModel):
    stem: str
    track: Track = "guitar"


class Isolation:
    def __init__(self, jobs: Jobs, inference_lock=None):
        configured = os.getenv("RIFFLY_ISOLATION_MODELS")
        self.models_dir = Path(configured).resolve() if configured else None
        self.device = os.getenv("RIFFLY_ISOLATION_DEVICE", "cpu")
        self.experimental = os.getenv("RIFFLY_ISOLATION_EXPERIMENTAL", "0") == "1"
        self.threads = int(os.getenv("RIFFLY_ISOLATION_THREADS", "4"))
        if self.device not in {"cpu", "cuda"} or not 1 <= self.threads <= 16:
            raise ValueError("Configuración del dispositivo o hilos de aislamiento inválida.")
        self.jobs = jobs
        self.inference_lock = inference_lock or Lock()
        self.root = jobs.root / "isolation"
        self.stop = Event()
        self.wake = Event()

    def available(self):
        if self.models_dir is None:
            return {}
        return {key: model for key, model in MODELS.items()
                if (not model.experimental or (self.device == "cuda" and self.experimental))
                and (key != "demucs-6s-cpu" or self.device == "cuda")
                and (not model.cuda_only or self.device == "cuda")
                and all((self.models_dir / name).is_file() for name in model.files)}

    def device_for(self, model):
        return "cpu" if model == "demucs-6s-cpu" else self.device

    def options(self):
        return [{"id": key, "label": model.label, "stems": model.stems, "device": self.device_for(key)}
                for key, model in self.available().items()]

    def find(self, job_id):
        with self.jobs.connection() as db:
            row = db.execute("SELECT * FROM isolation_jobs WHERE id=?", (str(job_id),)).fetchone()
        return self.serialize(row)

    def wait_for_stem(self, audio, name, model, stem, progress, stop):
        if model not in self.available():
            raise AudioError("El modelo de aislamiento ya no está disponible. Selecciona otro modelo.")
        job = self.submit(audio, name, model)
        while True:
            if job["status"] == "ready":
                path = self.root / job["id"] / f"{stem}.wav"
                if path.is_file():
                    return path, MODELS[model].label
                raise AudioError("La pista aislada guardada no está disponible.")
            if job["status"] == "failed":
                raise AudioError(job["error"] or "Falló el aislamiento local.")
            detail = MODELS[model].label
            if job["status"] == "queued":
                detail += " · esperando al motor local"
            progress("separating", detail=detail, fraction=job["progress"], stage_eta=job["eta"])
            if stop.wait(0.5):
                raise InterruptedError("Transcription stopped")
            job = self.find(job["id"])

    def prepare(self):
        self.root.mkdir(exist_ok=True)
        with self.jobs.connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS isolation_jobs (
                  id TEXT PRIMARY KEY, cache_key TEXT NOT NULL, name TEXT NOT NULL, model TEXT NOT NULL,
                  created REAL NOT NULL, started REAL, finished REAL, status TEXT NOT NULL DEFAULT 'queued',
                  progress REAL NOT NULL DEFAULT 0, eta REAL, error TEXT
                )
            """)
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS cached_isolations ON isolation_jobs(cache_key) "
                       "WHERE status <> 'failed'")
            db.execute("UPDATE isolation_jobs SET status='queued', started=NULL, progress=0, eta=NULL WHERE status='running'")

    def start(self):
        self.prepare()
        worker = Thread(target=self.consume, name="riffly-isolation", daemon=True)
        worker.start()
        return worker

    def serialize(self, row):
        if row is None:
            return None
        job = dict(row)
        job.pop("cache_key", None)
        job["stems"] = MODELS[job["model"]].stems if job["status"] == "ready" else ()
        job["elapsed"] = (job["finished"] or time.time()) - job["started"] if job["started"] else None
        return job

    def submit(self, source: Path, name: str, model: str):
        if model not in self.available():
            raise HTTPException(422, "Este modelo local no está instalado.")
        with source.open("rb") as audio:
            digest = hashlib.file_digest(audio, "sha256").hexdigest()
        versions = []
        for file in MODELS[model].files:
            info = (self.models_dir / file).stat()
            versions.append((file, info.st_size, info.st_mtime_ns))
        key = hashlib.sha256(json.dumps([digest, model, versions]).encode()).hexdigest()
        job_id = str(uuid4())
        with self.jobs.connection() as db:
            row = db.execute("""
                INSERT INTO isolation_jobs(id, cache_key, name, model, created) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT DO NOTHING RETURNING *
            """, (job_id, key, name, model, time.time())).fetchone()
            if row is None:
                cached = db.execute("SELECT * FROM isolation_jobs WHERE cache_key=? AND status <> 'failed'",
                                    (key,)).fetchone()
                return self.serialize(cached) | {"reused": True}
            folder = self.root / job_id
            folder.mkdir()
            try:
                shutil.copyfile(source, folder / "input.wav")
            except OSError:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        self.wake.set()
        return self.serialize(row) | {"reused": False}

    def consume(self):
        while not self.stop.is_set():
            self.wake.clear()
            with self.jobs.connection() as db:
                job = db.execute("""
                    UPDATE isolation_jobs SET status='running', started=?
                    WHERE id=(SELECT id FROM isolation_jobs WHERE status='queued' ORDER BY created LIMIT 1)
                    RETURNING *
                """, (time.time(),)).fetchone()
            if job is None:
                self.wake.wait(1)
                continue
            try:
                with self.inference_lock:
                    if self.stop.is_set():
                        return
                    self.run(job)
            except Exception:
                if self.stop.is_set():
                    # Preserve the input for the next worker when the app shuts down.
                    return
                LOG.exception("Local isolation failed for %s", job["id"])
                folder = self.root / job["id"]
                for path in folder.glob("*.wav"):
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        LOG.warning("Could not remove incomplete isolation file %s", path)
                with self.jobs.connection() as db:
                    db.execute("UPDATE isolation_jobs SET status='failed',finished=?,eta=NULL,error=? WHERE id=?",
                               (time.time(), "Falló el aislamiento local. Revisa el modelo y los registros.", job["id"]))
            else:
                with self.jobs.connection() as db:
                    db.execute("UPDATE isolation_jobs SET status='ready',finished=?,progress=1,eta=0 WHERE id=?",
                               (time.time(), job["id"]))

    def run(self, job):
        folder = self.root / job["id"]
        model = MODELS[job["model"]]
        if job["model"] not in self.available():
            raise RuntimeError("Model weights missing")
        command = [sys.executable, "-m", f"{__package__}.isolation_engine", job["model"],
                   str(folder / "input.wav"), str(folder), "--models", str(self.models_dir),
                   "--device", self.device_for(job["model"]), "--threads", str(self.threads), "--stems", *model.stems]
        # A separate process releases all model RAM and VRAM after each job.
        with (
            (folder / "progress.jsonl").open("w+", encoding="utf-8") as log,
            (folder / "errors.log").open("wb") as errors,
            subprocess.Popen(command, stdout=log, stderr=errors) as process,
            (folder / "progress.jsonl").open(encoding="utf-8") as reader,
        ):
            began = time.monotonic()
            inference = began
            try:
                while True:
                    position = reader.tell()
                    line = reader.readline()
                    if line and line.endswith("\n"):
                        event = json.loads(line)
                        if "load" in event:
                            inference = time.monotonic()
                        elif "done" in event and event["total"]:
                            progress = event["done"] / event["total"]
                            eta = (time.monotonic() - inference) * (1 / progress - 1)
                            with self.jobs.connection() as db:
                                db.execute("UPDATE isolation_jobs SET progress=?,eta=? WHERE id=?",
                                           (progress, max(0, eta), job["id"]))
                        continue
                    if line:
                        reader.seek(position)
                    if process.poll() is not None:
                        break
                    if self.stop.wait(0.25) or time.monotonic() - began > 3600:
                        raise RuntimeError("Stopped or isolation deadline expired")
            finally:
                if process.poll() is None:
                    process.kill()
            if process.returncode:
                raise RuntimeError("Isolation worker did not finish")
        if any(not (folder / f"{stem}.wav").is_file() for stem in model.stems):
            raise RuntimeError("Isolation worker did not write the requested tracks")
        (folder / "input.wav").unlink()

    def routes(self, get_job, enqueue_transcription):
        router = APIRouter(prefix="/api/isolation")

        def find(isolation_id):
            job = self.find(isolation_id)
            if job is None:
                raise HTTPException(404, "El aislamiento no existe.")
            return job

        def stem_file(isolation_id, stem):
            job = find(isolation_id)
            if stem not in job["stems"]:
                raise HTTPException(404, "La pista aislada todavía no está disponible.")
            return job, self.root / str(isolation_id) / f"{stem}.wav"

        @router.get("/models")
        def models():
            return self.options()

        @router.get("/jobs")
        def history():
            with self.jobs.connection() as db:
                return [self.serialize(row) for row in db.execute("SELECT * FROM isolation_jobs ORDER BY created DESC")]

        @router.post("/jobs", status_code=202)
        def upload(audio: UploadFile = File(), model: str = Form()):
            if model not in self.available():
                raise HTTPException(422, "Este modelo local no está instalado.")
            extension = Path(audio.filename or "").suffix.lower()
            if extension not in {".mp3", ".wav"}:
                raise HTTPException(415, "Selecciona un archivo MP3 o WAV.")
            if audio.size is not None and not 0 < audio.size <= UPLOAD_LIMIT:
                raise HTTPException(413, "El límite por archivo es 100 MiB.")
            with TemporaryDirectory(dir=self.root) as temporary:
                source = Path(temporary) / f"source{extension}"
                with source.open("wb") as output:
                    shutil.copyfileobj(audio.file, output)
                if not 0 < source.stat().st_size <= UPLOAD_LIMIT:
                    raise HTTPException(413, "El límite por archivo es 100 MiB.")
                original = Path(temporary) / "audio.wav"
                try:
                    decode(source, original)
                except AudioError as error:
                    raise HTTPException(422, str(error)) from error
                return self.submit(original, Path(audio.filename).name[:230], model)

        @router.post("/from-job", status_code=202)
        def from_job(payload: FromJob):
            job = get_job(payload.job_id)
            audio = self.jobs.root / str(payload.job_id) / "audio.wav"
            if job["status"] != "ready" or not audio.is_file():
                raise HTTPException(409, "El audio original todavía no está disponible.")
            return self.submit(audio, job["name"], payload.model)

        @router.get("/jobs/{isolation_id}")
        def status(isolation_id: UUID):
            return find(isolation_id)

        @router.get("/jobs/{isolation_id}/audio/{stem}")
        def audio(isolation_id: UUID, stem: str, download: bool = False):
            job, path = stem_file(isolation_id, stem)
            filename = f"{Path(job['name']).stem}-{job['model']}-{stem}.wav" if download else None
            return FileResponse(path, filename=filename, media_type="audio/wav")

        @router.post("/jobs/{isolation_id}/transcribe", status_code=202)
        def transcribe(isolation_id: UUID, payload: TranscribeStem):
            job, path = stem_file(isolation_id, payload.stem)
            if payload.stem not in {"guitar", "bass"} or (payload.track == "bass") != (payload.stem == "bass"):
                raise HTTPException(422, "Selecciona una pista y un instrumento compatibles.")
            return enqueue_transcription(path, f"{Path(job['name']).stem} · {job['model']}.wav", payload.track)

        return router
