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

from .local_transcription import LocalDettato

from . import local_muscriptor

from .music import Detection, FingeringSettings, Score, Track, default_fingering

from .pipeline import AudioError, arrange_score, notes_for_job, transcribe

from .providers import RemoteProviders

from .youtube import ImportError as YouTubeError, YouTube, segment, video_id



LOGGER = logging.getLogger(__name__)

UPLOAD_LIMIT = 100 * 1024 * 1024





class Edit(Score):

    regenerated: Score | None = None

    revision: int = Field(ge=0)





class Regenerate(BaseModel):

    revision: int = Field(ge=0)

    settings: FingeringSettings

    source: Literal["original", "draft"] = "draft"

    draft: Score | None = None





class AttackComparison(BaseModel):
    revision: int = Field(ge=0)
    draft: Score | None = None


class YouTubeLink(BaseModel):

    url: str = Field(max_length=2048)





Profile = Literal["stable", "metal", "metal-robust", "metal-verified", "precision", "multi", "both", "precision-balanced", "both-balanced",

                  "precision-strict", "both-strict",

                  "precision-medium", "both-medium", "precision-large", "both-large"]





class YouTubeRequest(YouTubeLink):

    profile: Profile = "stable"

    start: float | None = None

    end: float | None = None

    track: Track = "guitar"

    separate: bool = False

    isolation_model: str | None = Field(default=None, max_length=48)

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

    local_transcriber = (LocalDettato(isolation.inference_lock, isolation.models_dir)

                         if os.getenv("RIFFLY_LOCAL_TRANSCRIBER") == "dettato" else None)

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

            model = job["isolation_model"]

            detector = local_transcriber if model else None

            estimate_duration = (origin["end"] - origin["start"]) if origin else 120

            detecting_started = None



            def progress(stage, *, fraction=None, stage_eta=None, audio_duration=None, **details):

                nonlocal estimate_duration, detecting_started

                if audio_duration is not None:

                    estimate_duration = audio_duration

                transcribe_seconds = (12 + 0.18 * estimate_duration if detector else 12 + 0.35 * estimate_duration)

                mode, _, review = job["profile"].partition("-")

                if mode == "metal":

                    transcribe_seconds += 18 + .12 * estimate_duration

                if mode in ("precision", "both"):

                    transcribe_seconds += 35 + .12 * estimate_duration

                    if review == "medium":

                        transcribe_seconds += 16 + .25 * estimate_duration

                    elif review == "large":

                        transcribe_seconds += 125 + .7 * estimate_duration

                if mode in ("multi", "both"):

                    transcribe_seconds *= 3

                arrange_seconds = 2 + 0.025 * estimate_duration

                work_progress = None

                if stage == "detecting":

                    detecting_started = detecting_started or time.monotonic()

                    if fraction is not None:

                        work_progress = 65 + 25 * fraction

                        if fraction >= (0.5 if detector else 0.1):

                            transcribe_seconds = (time.monotonic() - detecting_started) * (1 / fraction - 1)

                elif stage == "separating" and fraction is not None:

                    work_progress = 25 + 40 * fraction

                isolation_seconds = {

                    "bs-roformer-6s": 14 + 0.18 * estimate_duration,

                    "mel-guitar-torch": 5 + 0.09 * estimate_duration,

                    "demucs-6s-cpu": 3 + 0.48 * estimate_duration,

                }.get(model, (0.48 if model and isolation.device_for(model) == "cpu" else 0.15) * estimate_duration + 4)

                estimates = {"importing": 20 + isolation_seconds + transcribe_seconds + arrange_seconds,

                             "decoding": 4 + isolation_seconds + transcribe_seconds + arrange_seconds,

                             "separating": (stage_eta if stage_eta is not None else isolation_seconds)

                             + transcribe_seconds + arrange_seconds,

                             "detecting": transcribe_seconds + arrange_seconds, "arranging": arrange_seconds}

                jobs.set_stage(job_id, stage, **details, eta=estimates[stage] if model else None,

                               work_progress=work_progress)



            def local_stem(audio, stem, report):

                return isolation.wait_for_stem(audio, job["name"], model, stem, report, stop)



            try:

                check_profile(job["profile"], job["track"], model)

                if origin and not (source.is_file() or (folder / "audio.wav").is_file()):

                    folder.mkdir(exist_ok=True)

                    if model:

                        with delete_lock:

                            for previous in jobs.matching_imports(origin, job_id):

                                decoded = jobs.root / previous / "audio.wav"

                                if decoded.is_file():

                                    shutil.copyfile(decoded, importing)

                                    importing.replace(folder / "audio.wav")

                                    break

                    if not (folder / "audio.wav").is_file():

                        progress("importing")

                        youtube.prepare(origin, importing)

                        importing.replace(source)

                duration, score, warning, detections, isolated_by, transcribed_by = transcribe(

                    folder, source, job, progress, providers, local_stem if model else None, detector,

                )

                terminal = {"duration": duration, "score": score.model_dump_json(), "warning": warning,

                            "detections": DETECTIONS.dump_json(detections).decode(), "isolated_by": isolated_by,

                            "transcribed_by": transcribed_by}

            except HTTPException as error:

                terminal = {"error": error.detail}

            except (AudioError, YouTubeError) as error:

                terminal = {"error": str(error)}

            except InterruptedError:

                if stop.is_set():

                    return

                terminal = {"error": "El aislamiento local se interrumpió. Vuelve a intentarlo."}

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



    def check_separation(track: Track, separate: bool, model: str | None = None):

        stem = "bass" if track == "bass" else "guitar"

        if model:

            available = isolation.available().get(model)

            if not available or stem not in available.stems or separate:

                raise HTTPException(422, "El modelo local no está disponible para este instrumento.")

            return

        if separate and not providers.separators(stem):

            raise HTTPException(422, "El separador configurado no ofrece esta pista aislada.")



    def precision_ready():

        return bool(local_transcriber and local_transcriber.tabcnn and

                    Path("/opt/mt3/mt3-infer/mt3_infer").is_dir() and

                    any(Path("/opt/mt3/checkpoints/yourmt3").glob("*/last.ckpt")) and

                    Path("/opt/mt3/mt3-deps/transformers").is_dir())



    def check_profile(profile, track, model):

        if profile == "stable":

            return

        if not model or not local_transcriber or track == "bass":

            raise HTTPException(422, "Los perfiles experimentales requieren guitarra y aislamiento local CUDA.")

        mode, _, review = profile.partition("-")

        if profile in ("metal", "metal-robust", "metal-verified"):

            ready = getattr(local_transcriber, "metal_verified_ready", False) if profile == "metal-verified" else getattr(local_transcriber, "metal_robust_ready", False) if profile == "metal-robust" else local_transcriber.metal_ready
            if not ready:

                raise HTTPException(422, "El adaptador metal local no está instalado o no es válido.")

            return

        if review in local_muscriptor.SIZES and not local_muscriptor.available(isolation.models_dir, review):

            raise HTTPException(422, "Faltan los pesos locales de MuScriptor para este perfil.")

        if mode in ("precision", "both") and not precision_ready():

            raise HTTPException(422, "Faltan los pesos locales de YourMT3+ o TabCNN.")



    def youtube_cache_key(origin: dict, track: Track, separate: bool, bpm: int | None, model=None, profile="stable") -> str:

        stem = "bass" if track == "bass" else "guitar"

        services = [local_transcriber if model and local_transcriber else providers.transcription,

                    *(providers.separators(stem) if separate else ())]

        provider_key = [(provider.name, getattr(provider, "base", "")) for provider in services]

        identity = ["youtube", origin["video_id"], origin["start"], origin["end"], track, separate, bpm or None, provider_key]

        if model:

            identity.append(model)

            if local_transcriber and track != "bass":

                identity.append("tabcnn-grid-v2")

        if profile != "stable":

            identity.append(profile)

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

            "local_models": isolation.options(),

            "precision_ready": precision_ready(),

            "metal_ready": bool(local_transcriber and local_transcriber.metal_ready),
            "metal_version": getattr(local_transcriber, "metal_version", None),
            "metal_robust_ready": bool(local_transcriber and getattr(local_transcriber, "metal_robust_ready", False)),
            "metal_verified_ready": bool(local_transcriber and getattr(local_transcriber, "metal_verified_ready", False)),

            "muscriptor_sizes": [size for size in local_muscriptor.SIZES

                                 if precision_ready() and local_muscriptor.available(isolation.models_dir, size)],

            "local_transcriber": local_transcriber.name if local_transcriber else None,

        }



    @app.get("/api/jobs")

    def recent_jobs():

        return jobs.list()



    @app.post("/api/jobs", status_code=202)

    def submit(

        audio: Annotated[UploadFile, File()],

        profile: Annotated[Profile, Form()] = "stable",

        track: Annotated[Track, Form()] = "guitar",

        separate: Annotated[bool, Form()] = False,

        isolation_model: Annotated[str | None, Form(max_length=48)] = None,

        bpm: Annotated[int | None, Form(ge=40, le=240)] = None,

    ):

        name = (audio.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:230]

        extension = Path(name).suffix.lower()

        if extension not in {".mp3", ".wav"}:

            raise HTTPException(415, "Selecciona un archivo MP3 o WAV.")

        if audio.size is not None and not 0 < audio.size <= UPLOAD_LIMIT:

            raise HTTPException(413, "El archivo debe tener entre 1 byte y 100 MB.")

        check_separation(track, separate, isolation_model)

        check_profile(profile, track, isolation_model)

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

                "separate": separate, "bpm": bpm or 0, "created": time.time(), "isolation_model": isolation_model, "profile": profile,

            })

        except Exception:

            shutil.rmtree(folder)

            raise

        wake.set()

        return result



    @app.get("/api/jobs/{job_id}")

    def status(job_id: UUID):

        job = get_job(job_id)

        parts = jobs.root / str(job_id) / "parts.json"

        if job["status"] == "ready" and parts.is_file():

            job["parts"] = json.loads(parts.read_text())

        return job



    @app.post("/api/jobs/{job_id}/retry", status_code=202)

    def retry_job(job_id: UUID):

        existing = get_job(job_id)

        check_profile(existing["profile"], existing["track"], existing["isolation_model"])

        origin = existing["origin"]

        cache_key = (youtube_cache_key(origin, existing["track"], existing["separate"], existing["bpm"],

                                       existing["isolation_model"], existing["profile"]) if origin else None)

        outcome, job = jobs.retry(str(job_id), cache_key)

        if outcome == "missing":

            raise HTTPException(404, "La transcripción no existe.")

        if outcome == "busy":

            raise HTTPException(409, "Solo se pueden reintentar las transcripciones fallidas.")

        if outcome == "queued":

            wake.set()

        elif job["status"] == "ready":

            return status(UUID(job["id"]))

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
        if link.profile in ("metal", "metal-robust", "metal-verified"):
            raise HTTPException(422, "El perfil metal solo se admite con un archivo local aportado por el usuario.")

        check_profile(link.profile, link.track, link.isolation_model)

        check_separation(link.track, link.separate, link.isolation_model)

        try:

            identifier = video_id(link.url)

            metadata = youtube.resolve(identifier)

            start, end = segment(metadata["duration"], link.start, link.end)

        except YouTubeError as error:

            raise HTTPException(error.status, str(error)) from error

        origin = {"video_id": identifier, "start": start, "end": end,

                  "at_end": end == round(metadata["duration"], 3)}

        cache_key = youtube_cache_key(origin, link.track, link.separate, link.bpm, link.isolation_model, link.profile)

        job = jobs.create_import({

            "id": str(uuid4()), "name": f"{metadata['title']}.wav", "extension": ".wav",

            "track": link.track, "separate": link.separate, "bpm": link.bpm or 0, "created": time.time(),

            "origin": json.dumps(origin), "cache_key": cache_key, "isolation_model": link.isolation_model, "profile": link.profile,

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

        if edit.regenerated is not None:

            validated_settings(job, edit.regenerated)

        score = Score.model_validate(edit.model_dump(exclude={"revision", "regenerated"}) | {"fingering": settings})

        if updated := jobs.save(str(job_id), edit.revision, score, edit.regenerated):

            return updated

        raise HTTPException(409, "La tablatura cambió. Vuelve a abrirla antes de guardar.")



    @app.post("/api/jobs/{job_id}/practice", response_model=Score)

    def practice(job_id: UUID, draft: Score, timbre: bool = True):

        from .playability import review_positions



        job = get_job(job_id)

        if job["status"] != "ready":

            raise HTTPException(409, "La transcripción todavía no está lista.")

        settings = validated_settings(job, draft)

        notes = review_positions(sorted(draft.notes, key=lambda n: n.start), settings)

        stem = jobs.root / str(job_id) / "guitar.wav"

        if timbre and job["has_isolated"] and stem.is_file():

            from .timbre import refine

            raw = jobs.detections(str(job_id))

            notes = refine(notes, settings, stem, DETECTIONS.validate_json(raw) if raw else [])

        reviewed = draft.model_copy(update={"notes": notes, "fingering": settings})

        validated_settings(job, reviewed)

        return reviewed



    @app.get("/api/jobs/{job_id}/tuning-suggestions")
    def tuning_suggestions(job_id: UUID):
        """Recover the low-register diagnostic for already saved local jobs."""
        from .tuning import suspected_low_pitch
        job = get_job(job_id)
        if job["status"] != "ready" or job["track"] == "bass" or not job["has_isolated"]:
            return {"low_register_pitch": None}
        score = Score.model_validate(job["score"])
        settings = validated_settings(job, score)
        if score.low_register_pitch is not None and score.low_register_pitch < min(settings.tuning):
            return {"low_register_pitch": score.low_register_pitch}
        if not score.out_of_range_notes:
            return {"low_register_pitch": None}
        stem = jobs.root / str(job_id) / "guitar.wav"
        raw = jobs.detections(str(job_id))
        if raw is None or not stem.is_file():
            return {"low_register_pitch": None}
        pitch = suspected_low_pitch(DETECTIONS.validate_json(raw), stem, settings)
        return {"low_register_pitch": pitch}


    @app.post("/api/jobs/{job_id}/attack-review")
    def review_attacks(job_id: UUID, change: AttackComparison):
        from .attack_diff import attack_changes
        job = get_job(job_id)
        if job["status"] != "ready" or change.revision != job["revision"]:
            raise HTTPException(409, "La tablatura cambió o todavía se está procesando.")
        raw = jobs.detections(str(job_id))
        if raw is None:
            raise HTTPException(409, "La detección original no está disponible.")
        draft = change.draft or Score.model_validate(job["score"])
        settings = validated_settings(job, draft)
        original = [dict(pitch=n.pitch,start=n.start,end=n.end)
                    for n in notes_for_job(DETECTIONS.validate_json(raw),job)]
        current = [dict(pitch=settings.tuning[n.string-1]+n.fret,start=n.start,end=n.end)
                   for n in draft.notes]
        return attack_changes(original,current)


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

            events = notes_for_job(DETECTIONS.validate_json(raw), job)

        else:

            previous = validated_settings(job, draft)

            events = [

                Detection(start=note.start, end=note.end, bend=note.bend, confidence=note.confidence,

                          techniques=note.techniques, pitch=previous.tuning[note.string - 1] + note.fret)

                for note in draft.notes

            ]

            if change.settings.tuning != previous.tuning and (raw := jobs.detections(str(job_id))):

                by_attack = {(n.start, n.pitch): n for n in DETECTIONS.validate_json(raw)}

                for event in events:

                    prior = by_attack.get((event.start, event.pitch))

                    if prior:

                        event.position_hint = prior.position_hint

                        event.eb_hint = prior.eb_hint

                        event.d_hint = prior.d_hint

        return arrange_score(events, draft.bpm, change.settings)



    @app.get("/api/jobs/{job_id}/audio/{source}")

    def audio(job_id: UUID, source: str):

        job = get_job(job_id)

        stems = {"original": "audio.wav", "isolated": "bass.wav" if job["track"] == "bass" else "guitar.wav"}

        if job["profile"].partition("-")[0] in ("multi", "both") and (jobs.root / str(job_id) / "parts.json").is_file():

            stems.update({f"part{i}": f"part{i}.wav" for i in range(2)})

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
