import hashlib
import json
import logging
import os
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .jobs import Jobs
from .isolation import Isolation
from .fingering import LINKS, matching_link
from .music import Detection, FingeringSettings, Score, Track, default_fingering
from .pipeline import AudioError, arrange_score, filter_role, transcribe
from .providers import RemoteProviders
from .youtube import ImportError as YouTubeError, YouTube, segment, video_id

LOGGER = logging.getLogger(__name__)
UPLOAD_LIMIT = 100 * 1024 * 1024


class Edit(Score):
    revision: int = Field(ge=0)


class Regenerate(BaseModel):
    revision: int = Field(ge=0)
    settings: FingeringSettings
    source: Literal["original", "draft"] = "draft"
    draft: Score | None = None


class YouTubeLink(BaseModel):
    url: str = Field(max_length=2048)


class YouTubeRequest(YouTubeLink):
    start: float | None = None
    end: float | None = None
    track: Track = "guitar"
    separate: bool = False
    bpm: int | None = Field(default=None, ge=40, le=240)


DETECTIONS = TypeAdapter(list[Detection])


def check_instrument(settings: FingeringSettings, track: Track):
    if (settings.instrument == "bass") != (track == "bass"):
        raise HTTPException(422, "La digitación debe usar la misma familia de instrumento que la transcripción.")


def validated_settings(job, score: Score) -> FingeringSettings:
    saved = job["score"].get("fingering")
    settings = score.fingering or (FingeringSettings.model_validate(saved) if saved else default_fingering(job["track"]))
    check_instrument(settings, job["track"])
    next_on_string = {}
    for note in sorted(score.notes, key=lambda note: note.start, reverse=True):
        if note.string > len(settings.tuning) or note.end > job["duration"] + 0.001:
            raise HTTPException(422, "Hay notas fuera de la afinación o de la duración del audio.")
        successor = next_on_string.get(note.string)
        if successor and note.end > successor.start + 0.00001:
            raise HTTPException(422, "Hay notas solapadas en una misma cuerda.")
        for tech in LINKS.intersection(note.techniques):
            target = (successor.string, successor.fret) if successor and successor.start - note.end <= 0.6 else None
            if not matching_link(tech, (note.string, note.fret), target):
                raise HTTPException(422, "Un ligado o slide debe conectar con la siguiente nota de la misma cuerda.")
        next_on_string[note.string] = note
    return settings


def create_app(root: Path | None = None, providers: RemoteProviders | None = None,
               youtube: YouTube | None = None) -> FastAPI:
    jobs = Jobs((root or Path(os.getenv("RIFFLY_DATA", ".data"))).resolve())
    isolation = Isolation(jobs)
    providers = providers or RemoteProviders.from_env()
    youtube = youtube or YouTube()
    stop, wake = Event(), Event()
    delete_lock = Lock()

    def remove_files(job_id):
        try:
            shutil.rmtree(jobs.root / str(UUID(job_id)))
        except FileNotFoundError:
            pass
        jobs.finish_delete(job_id)

    def consume():
        while not stop.is_set():
            wake.clear()
            job = jobs.claim()
            if job is None:
                wake.wait(1)
                continue
            job_id = job["id"]
            folder = jobs.root / job_id
            source = folder / f"source{job['extension']}"
            origin = job["origin"]
            importing = folder / f".import{job['extension']}"
            terminal = {}
            try:
                if origin and not (source.is_file() or (folder / "audio.wav").is_file()):
                    folder.mkdir(exist_ok=True)
                    jobs.set_stage(job_id, "importing")
                    youtube.prepare(origin, importing)
                    importing.replace(source)
                    jobs.set_stage(job_id, "decoding")
                duration, score, warning, detections, isolated_by = transcribe(
                    folder, source, job,
                    lambda stage, **details: jobs.set_stage(job_id, stage, **details), providers,
                )
                terminal = {"duration": duration, "score": score.model_dump_json(), "warning": warning,
                            "detections": DETECTIONS.dump_json(detections).decode(), "isolated_by": isolated_by}
            except (AudioError, YouTubeError) as error:
                terminal = {"error": str(error)}
            except Exception:
                LOGGER.exception("Transcription failed for job %s", job_id)
                terminal = {"error": "La transcripción falló. Revisa los registros del servidor."}
            finally:
                if origin:
                    files = [importing]
                    if (folder / "audio.wav").is_file():
                        files.append(source)
                    for path in files:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            LOGGER.warning("Could not remove temporary file %s", path, exc_info=True)
            jobs.set_stage(job_id, "failed" if "error" in terminal else "ready", **terminal)

    @asynccontextmanager
    async def lifespan(_app):
        jobs.initialize()
        for job_id in jobs.deletions():
            try:
                remove_files(job_id)
            except OSError:
                LOGGER.warning("Could not finish deleting job %s", job_id, exc_info=True)
        stop.clear()
        worker = Thread(target=consume, name="riffly-worker", daemon=True)
        worker.start()
        isolation_worker = isolation.start()
        yield
        stop.set()
        wake.set()
        worker.join(timeout=3)
        isolation.stop.set()
        isolation.wake.set()
        isolation_worker.join(timeout=3)

    app = FastAPI(title="Riffly", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv(
        "RIFFLY_HOSTS", "localhost,127.0.0.1,testserver,backend"
    ).split(","))

    def get_job(job_id: UUID):
        job = jobs.get(str(job_id))
        if job is None:
            raise HTTPException(404, "La transcripción no existe.")
        return job

    def enqueue_isolated_audio(path: Path, name: str, track: Track):
        job_id = str(uuid4())
        folder = jobs.root / job_id
        folder.mkdir()
        try:
            shutil.copyfile(path, folder / "source.wav")
            job = jobs.create({"id": job_id, "name": name, "extension": ".wav", "track": track,
                               "separate": False, "bpm": 0, "created": time.time()})
        except Exception:
            shutil.rmtree(folder)
            raise
        wake.set()
        return job

    app.include_router(isolation.routes(get_job, enqueue_isolated_audio))

    def check_separation(track: Track, separate: bool):
        stem = "bass" if track == "bass" else "guitar"
        if separate and not providers.separators(stem):
            raise HTTPException(422, "El separador configurado no ofrece esta pista aislada.")

    def youtube_cache_key(origin: dict, track: Track, separate: bool, bpm: int | None) -> str:
        stem = "bass" if track == "bass" else "guitar"
        services = [providers.transcription, *(providers.separators(stem) if separate else ())]
        provider_key = [(provider.name, getattr(provider, "base", "")) for provider in services]
        identity = ["youtube", origin["video_id"], origin["start"], origin["end"], track, separate, bpm or None, provider_key]
        return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/capabilities")
    def capabilities():
        separators = providers.separators()
        return {
            "transcriber": providers.transcription.name,
            "original_transcriber": providers.original_transcription.name if providers.original_transcription else None,
            "separator": ", ".join(provider.name for provider in separators) or None,
            "isolated_stems": sorted({stem for provider in separators for stem in provider.stems}),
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
        check_separation(track, separate)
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

    @app.post("/api/jobs/{job_id}/retry", status_code=202)
    def retry_job(job_id: UUID):
        existing = get_job(job_id)
        origin = existing["origin"]
        cache_key = youtube_cache_key(origin, existing["track"], existing["separate"], existing["bpm"]) if origin else None
        outcome, job = jobs.retry(str(job_id), cache_key)
        if outcome == "missing":
            raise HTTPException(404, "La transcripción no existe.")
        if outcome == "busy":
            raise HTTPException(409, "Solo se pueden reintentar las transcripciones fallidas.")
        if outcome == "queued":
            wake.set()
        return job

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: UUID):
        with delete_lock:
            outcome = jobs.mark_deleting(str(job_id))
            if outcome == "missing":
                raise HTTPException(404, "La transcripción no existe.")
            if outcome == "busy":
                raise HTTPException(409, "Espera a que termine el trabajo para eliminarlo.")
            try:
                remove_files(str(job_id))
            except OSError as error:
                raise HTTPException(503, "No se pudieron eliminar todos los archivos. Vuelve a intentarlo.") from error
        return Response(status_code=204)

    @app.post("/api/youtube/resolve")
    def resolve_youtube(link: YouTubeLink):
        try:
            return JSONResponse(youtube.resolve(video_id(link.url)), headers={"Cache-Control": "no-store"})
        except YouTubeError as error:
            raise HTTPException(error.status, str(error)) from error

    @app.post("/api/youtube/jobs", status_code=202)
    def submit_youtube(link: YouTubeRequest):
        check_separation(link.track, link.separate)
        try:
            identifier = video_id(link.url)
            metadata = youtube.resolve(identifier)
            start, end = segment(metadata["duration"], link.start, link.end)
        except YouTubeError as error:
            raise HTTPException(error.status, str(error)) from error
        origin = {"video_id": identifier, "start": start, "end": end,
                  "at_end": end == round(metadata["duration"], 3)}
        cache_key = youtube_cache_key(origin, link.track, link.separate, link.bpm)
        job = jobs.create_import({
            "id": str(uuid4()), "name": f"{metadata['title']}.wav", "extension": ".wav",
            "track": link.track, "separate": link.separate, "bpm": link.bpm or 0, "created": time.time(),
            "origin": json.dumps(origin), "cache_key": cache_key,
        })
        if not job["reused"]:
            wake.set()
        return job

    @app.patch("/api/jobs/{job_id}/score")
    def save_score(job_id: UUID, edit: Edit):
        job = get_job(job_id)
        if job["status"] != "ready":
            raise HTTPException(409, "La transcripción todavía no está lista.")
        settings = validated_settings(job, edit)
        score = Score.model_validate(edit.model_dump(exclude={"revision"}) | {"fingering": settings})
        if updated := jobs.save(str(job_id), edit.revision, score):
            return updated
        raise HTTPException(409, "La tablatura cambió. Vuelve a abrirla antes de guardar.")

    @app.post("/api/jobs/{job_id}/fingering", response_model=Score)
    def regenerate(job_id: UUID, change: Regenerate):
        job = get_job(job_id)
        if job["status"] != "ready" or change.revision != job["revision"]:
            raise HTTPException(409, "La tablatura cambió o todavía se está procesando.")
        check_instrument(change.settings, job["track"])
        draft = change.draft or Score.model_validate(job["score"])
        if change.source == "original":
            raw = jobs.detections(str(job_id))
            if raw is None:
                raise HTTPException(409, "Esta tablatura antigua solo conserva el borrador.")
            events = filter_role(DETECTIONS.validate_json(raw), job["track"])
        else:
            previous = validated_settings(job, draft)
            events = [
                Detection(start=note.start, end=note.end, bend=note.bend, confidence=note.confidence,
                          techniques=note.techniques, pitch=previous.tuning[note.string - 1] + note.fret)
                for note in draft.notes
            ]
        return arrange_score(events, draft.bpm, change.settings)

    @app.get("/api/jobs/{job_id}/audio/{source}")
    def audio(job_id: UUID, source: str):
        job = get_job(job_id)
        stems = {"original": "audio.wav", "isolated": "bass.wav" if job["track"] == "bass" else "guitar.wav"}
        if job["status"] != "ready" or source not in stems or (source == "isolated" and not job["has_isolated"]):
            raise HTTPException(404, "La pista de audio no está disponible.")
        path = jobs.root / str(job_id) / stems[source]
        if not path.is_file():
            raise HTTPException(404, "La pista de audio no está disponible.")
        return FileResponse(path, media_type="audio/wav")

    frontend = Path(os.getenv("RIFFLY_FRONTEND", "frontend/dist"))
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
