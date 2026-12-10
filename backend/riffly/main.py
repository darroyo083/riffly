import logging
import os
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .jobs import Jobs
from .music import Score, Track, tuning_for
from .pipeline import AudioError, transcribe
from .providers import RemoteProviders

LOGGER = logging.getLogger(__name__)
UPLOAD_LIMIT = 100 * 1024 * 1024


class Edit(Score):
    revision: int = Field(ge=0)


def create_app(root: Path | None = None, providers: RemoteProviders | None = None) -> FastAPI:
    jobs = Jobs((root or Path(os.getenv("RIFFLY_DATA", ".data"))).resolve())
    providers = providers or RemoteProviders.from_env()
    stop, wake = Event(), Event()

    def consume():
        while not stop.is_set():
            wake.clear()
            job = jobs.claim()
            if job is None:
                wake.wait(1)
                continue
            job_id = job["id"]
            folder = jobs.root / job_id
            try:
                duration, score, warning = transcribe(
                    folder, folder / f"source{job['extension']}", job,
                    lambda stage: jobs.set_stage(job_id, stage), providers,
                )
                jobs.set_stage(job_id, "ready", duration=duration, score=score.model_dump_json(), warning=warning)
            except AudioError as error:
                jobs.set_stage(job_id, "failed", error=str(error))
            except Exception:
                LOGGER.exception("Transcription failed for job %s", job_id)
                jobs.set_stage(job_id, "failed", error="La transcripción falló. Revisa los registros del servidor.")

    @asynccontextmanager
    async def lifespan(_app):
        jobs.initialize()
        stop.clear()
        worker = Thread(target=consume, name="riffly-worker", daemon=True)
        worker.start()
        yield
        stop.set()
        wake.set()
        worker.join(timeout=3)

    app = FastAPI(title="Riffly", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv(
        "RIFFLY_HOSTS", "localhost,127.0.0.1,testserver,backend"
    ).split(","))

    def get_job(job_id: UUID):
        job = jobs.get(str(job_id))
        if job is None:
            raise HTTPException(404, "La transcripción no existe.")
        return job

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/capabilities")
    def capabilities():
        return {
            "transcriber": providers.transcription.name,
            "separator": providers.separation.name if providers.separation else None,
            "isolated_stems": providers.separation.stems if providers.separation else (),
        }

    @app.get("/api/jobs")
    def recent_jobs():
        return jobs.list()

    @app.post("/api/jobs", status_code=202)
    def submit(
        audio: Annotated[UploadFile, File()],
        track: Annotated[Track, Form()] = "guitar",
        separate: Annotated[bool, Form()] = False,
        bpm: Annotated[int | None, Form(ge=40, le=240)] = None,
    ):
        name = (audio.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:230]
        extension = Path(name).suffix.lower()
        if extension not in {".mp3", ".wav"}:
            raise HTTPException(415, "Selecciona un archivo MP3 o WAV.")
        if audio.size is not None and not 0 < audio.size <= UPLOAD_LIMIT:
            raise HTTPException(413, "El archivo debe tener entre 1 byte y 100 MB.")
        stem = "bass" if track == "bass" else "guitar"
        if separate and (providers.separation is None or stem not in providers.separation.stems):
            raise HTTPException(422, "El separador configurado no ofrece esta pista aislada.")
        job_id = str(uuid4())
        folder = jobs.root / job_id
        folder.mkdir()
        try:
            with (folder / f"source{extension}").open("xb") as file:
                size = 0
                while chunk := audio.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > UPLOAD_LIMIT:
                        raise HTTPException(413, "El límite por archivo es 100 MB.")
                    file.write(chunk)
                if size == 0:
                    raise HTTPException(400, "El archivo está vacío.")
            result = jobs.create({
                "id": job_id, "name": name, "extension": extension, "track": track,
                "separate": separate, "bpm": bpm or 0, "created": time.time(),
            })
        except Exception:
            shutil.rmtree(folder)
            raise
        wake.set()
        return result

    @app.get("/api/jobs/{job_id}")
    def status(job_id: UUID):
        return get_job(job_id)

    @app.patch("/api/jobs/{job_id}/score")
    def save_score(job_id: UUID, edit: Edit):
        job = get_job(job_id)
        if job["status"] != "ready":
            raise HTTPException(409, "La transcripción todavía no está lista.")
        strings = len(tuning_for(job["track"]))
        ends = {}
        for note in sorted(edit.notes, key=lambda note: note.start):
            if note.string > strings or note.end > job["duration"] + 0.001:
                raise HTTPException(422, "Hay notas fuera de la afinación o de la duración del audio.")
            if note.start < ends.get(note.string, 0) - 0.00001:
                raise HTTPException(422, "Hay notas solapadas en una misma cuerda.")
            ends[note.string] = note.end
        score = Score(bpm=edit.bpm, notes=edit.notes)
        if updated := jobs.save(str(job_id), edit.revision, score):
            return updated
        raise HTTPException(409, "La tablatura cambió. Vuelve a abrirla antes de guardar.")

    @app.get("/api/jobs/{job_id}/audio/{source}")
    def audio(job_id: UUID, source: str):
        job = get_job(job_id)
        stems = {"original": "audio.wav", "isolated": "bass.wav" if job["track"] == "bass" else "guitar.wav"}
        if job["status"] != "ready" or source not in stems or (source == "isolated" and not job["separate"]):
            raise HTTPException(404, "La pista de audio no está disponible.")
        return FileResponse(jobs.root / str(job_id) / stems[source], media_type="audio/wav")

    frontend = Path(os.getenv("RIFFLY_FRONTEND", "frontend/dist"))
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
