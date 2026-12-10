import hashlib
import json
import logging
import os
import shutil
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .jobs import Jobs
from .fingering import LINKS, matching_link
from .music import Detection, FingeringSettings, Score, Track, default_fingering
from .pipeline import AudioError, arrange_score, filter_role, transcribe
from .providers import RemoteProviders
from .youtube import ImportError as YouTubeError, YouTube, segment, video_id

LOGGER = logging.getLogger(__name__)
UPLOAD_LIMIT = 100 * 1024 * 1024
ProviderChoice = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")]


class JobCancelled(Exception):
    pass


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
    provider: ProviderChoice = "auto"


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
    providers = providers or RemoteProviders.from_env()
    youtube = youtube or YouTube()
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
            origin = job["origin"]
            source = folder / f"{'imported-source' if origin else 'source'}{job['extension']}"

            def check_cancel():
                if jobs.cancellation_requested(job_id):
                    raise JobCancelled()

            def progress(stage):
                check_cancel()
                if not jobs.set_stage(job_id, stage):
                    raise JobCancelled()

            def provider_event(event):
                check_cancel()
                jobs.record_provider(job_id, event)

            job["_check_cancel"] = check_cancel
            job["_provider_event"] = provider_event
            try:
                if origin and not source.is_file():
                    folder.mkdir(exist_ok=True)
                    progress("importing")
                    temporary = folder / f"importing{job['extension']}"
                    try:
                        for previous_id in jobs.previous_imports(origin, job_id):
                            check_cancel()
                            candidate = jobs.root / previous_id / source.name
                            try:
                                shutil.copyfile(candidate, temporary)
                                break
                            except FileNotFoundError:
                                continue
                        else:
                            youtube.prepare(origin, temporary)
                        temporary.replace(source)
                    finally:
                        temporary.unlink(missing_ok=True)
                    progress("decoding")
                duration, score, warning, detections = transcribe(folder, source, job, progress, providers)
                check_cancel()
                stem = "bass" if job["track"] == "bass" else "guitar"
                if not jobs.set_stage(
                    job_id, "ready", duration=duration, score=score.model_dump_json(),
                    warning=warning, detections=DETECTIONS.dump_json(detections).decode(),
                    has_isolated=(folder / f"{stem}.wav").is_file(),
                ):
                    raise JobCancelled()
            except JobCancelled:
                pass
            except (AudioError, YouTubeError) as error:
                jobs.set_stage(job_id, "failed", error=str(error))
            except Exception:
                LOGGER.exception("Transcription failed for job %s", job_id)
                jobs.set_stage(job_id, "failed", error="La transcripción falló. Revisa los registros del servidor.")
            finally:
                jobs.finalize_cancel(job_id)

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

    def separator_options():
        return getattr(providers, "separator_options", ())

    def check_separation(track: Track, separate: bool, provider="auto"):
        if not separate:
            if provider != "auto":
                raise HTTPException(422, "Solo puedes elegir un separador si activas el aislamiento.")
            return
        stem = "bass" if track == "bass" else "guitar"
        supports = getattr(providers, "supports", None)
        supported = supports(stem, provider) if supports else (
            provider == "auto" and providers.separation is not None and stem in providers.separation.stems
        )
        if not supported:
            raise HTTPException(422, "El separador configurado no ofrece esta pista aislada.")

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/capabilities")
    def capabilities():
        transcribers = [entry.adapter.name for entry in getattr(providers, "transcribers", ()) if entry.cost_micros == 0]
        return {
            "transcriber": providers.transcription.name,
            "transcribers": list(dict.fromkeys(transcribers)) or [providers.transcription.name],
            "separator": providers.separation.name if providers.separation else None,
            "isolated_stems": sorted({stem for item in separator_options() for stem in item["stems"]})
            or (providers.separation.stems if providers.separation else ()),
            "separators": separator_options(),
        }

    @app.get("/api/jobs")
    def recent_jobs(limit: Annotated[int | None, Query(ge=1, le=50)] = None,
                    offset: Annotated[int | None, Query(ge=0)] = None):
        if limit is None and offset is None:
            return jobs.list()
        limit = limit or 20
        offset = offset or 0
        page = jobs.list(limit + 1, offset)
        return {"items": page[:limit], "next_offset": offset + limit if len(page) > limit else None,
                "total": jobs.count()}

    @app.post("/api/jobs", status_code=202)
    def submit(
        audio: Annotated[UploadFile, File()],
        track: Annotated[Track, Form()] = "guitar",
        separate: Annotated[bool, Form()] = False,
        bpm: Annotated[int | None, Form(ge=40, le=240)] = None,
        provider: Annotated[str, Form(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")] = "auto",
    ):
        name = (audio.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:230]
        extension = Path(name).suffix.lower()
        if extension not in {".mp3", ".wav"}:
            raise HTTPException(415, "Selecciona un archivo MP3 o WAV.")
        if audio.size is not None and not 0 < audio.size <= UPLOAD_LIMIT:
            raise HTTPException(413, "El archivo debe tener entre 1 byte y 100 MB.")
        check_separation(track, separate, provider)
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
                "separate": separate, "bpm": bpm or 0, "created": time.time(), "provider": provider,
            })
        except Exception:
            shutil.rmtree(folder)
            raise
        wake.set()
        return result

    @app.get("/api/jobs/{job_id}")
    def status(job_id: UUID):
        return get_job(job_id)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: UUID):
        job = get_job(job_id)
        if job["status"] == "cancelled":
            return job
        if updated := jobs.cancel(str(job_id)):
            return updated
        raise HTTPException(409, "La transcripción ya ha terminado.")

    @app.post("/api/jobs/{job_id}/retry", status_code=202)
    def retry_job(job_id: UUID):
        get_job(job_id)
        try:
            updated = jobs.retry(str(job_id))
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Ya existe otro trabajo para este mismo fragmento.") from error
        if not updated:
            raise HTTPException(409, "Solo puedes reintentar un trabajo fallido o cancelado.")
        wake.set()
        return updated

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: UUID):
        get_job(job_id)
        if not jobs.delete(str(job_id)):
            raise HTTPException(409, "Cancela el trabajo antes de eliminarlo.")
        folder = jobs.root / str(job_id)
        try:
            if folder.exists():
                shutil.rmtree(folder)
        except OSError:
            LOGGER.exception("Could not remove job files for %s", job_id)
            raise HTTPException(500, "El trabajo se ha quitado del historial, pero el servidor no pudo borrar sus archivos.")
        return {"deleted": True}

    @app.post("/api/youtube/resolve")
    def resolve_youtube(link: YouTubeLink):
        try:
            return JSONResponse(youtube.resolve(video_id(link.url)), headers={"Cache-Control": "no-store"})
        except YouTubeError as error:
            raise HTTPException(error.status, str(error)) from error

    @app.post("/api/youtube/jobs", status_code=202)
    def submit_youtube(link: YouTubeRequest):
        check_separation(link.track, link.separate, link.provider)
        try:
            identifier = video_id(link.url)
            metadata = youtube.resolve(identifier)
            start, end = segment(metadata["duration"], link.start, link.end)
        except YouTubeError as error:
            raise HTTPException(error.status, str(error)) from error
        origin = {"video_id": identifier, "start": start, "end": end,
                  "at_end": end == round(metadata["duration"], 3)}
        services = [providers.transcription, providers.separation if link.separate else None]
        provider_key = [(provider.name, getattr(provider, "base", "")) if provider else None
                        for provider in services]
        identity = ["youtube", identifier, start, end, link.track, link.separate, link.bpm, link.provider, provider_key]
        cache_key = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
        job = jobs.create_import({
            "id": str(uuid4()), "name": f"{metadata['title']}.wav", "extension": ".wav",
            "track": link.track, "separate": link.separate, "bpm": link.bpm or 0, "created": time.time(),
            "origin": json.dumps(origin), "cache_key": cache_key, "provider": link.provider,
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
        if job["status"] != "ready" or source not in stems or (source == "isolated" and not job["separate"]):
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
