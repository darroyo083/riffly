import shutil
import subprocess
from pathlib import Path

from .fingering import finger_notes
from .music import Detection, FingeringSettings, Score, Track, default_fingering
from .providers import ProviderError, RemoteProviders, Transcription
from .provider_rotation import checkpoint, remaining_seconds
from . import stage_cache as cache

MAX_SECONDS = 600


class AudioError(Exception):
    pass


def ffmpeg() -> str:
    if path := shutil.which("ffmpeg"):
        return path
    from imageio_ffmpeg import get_ffmpeg_exe
    return get_ffmpeg_exe()


def decode(source: Path, destination: Path, *, trusted_format: bool = False) -> float:
    import soundfile as sf

    input_options = [] if trusted_format else ["-f", source.suffix[1:]]
    response = subprocess.run(
        [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1",
         "-protocol_whitelist", "file,pipe", *input_options, "-i", str(source),
         "-map", "0:a:0", "-vn", "-t", str(MAX_SECONDS + 1), "-ar", "44100", "-ac", "2",
         "-c:a", "pcm_s16le", "-y", str(destination)],
        capture_output=True, timeout=remaining_seconds(90),
    )
    if response.returncode:
        raise AudioError("No se pudo leer el audio. Comprueba que sea un MP3 o WAV válido.")
    duration = sf.info(destination).duration
    if not 0.25 <= duration <= MAX_SECONDS:
        raise AudioError("Usa una grabación de entre 0,25 segundos y 10 minutos.")
    return duration


def filter_role(events: list[Detection], track: Track) -> list[Detection]:
    if track in ("guitar", "bass"):
        return events
    ordered = sorted(events, key=lambda event: event.start)
    groups: list[list[Detection]] = []
    for event in ordered:
        if not groups or event.start - groups[-1][0].start > 0.065:
            groups.append([])
        groups[-1].append(event)
    if track == "lead":
        return [max(group, key=lambda event: event.pitch) for group in groups]
    return [event for group in groups for event in group
            if len(group) > 1 or event.pitch <= 59]


def arrange_score(events: list[Detection], bpm: int, settings: FingeringSettings) -> Score:
    arrangement = finger_notes(events, settings)
    return Score(bpm=bpm, notes=arrangement.notes, fingering=settings,
                 unplaced_notes=arrangement.unplaced_notes, unplaced_techniques=arrangement.unplaced_techniques)


def _timing(path: Path, expected: float | None = None, *, reject_silence=False) -> float:
    import numpy as np
    import soundfile as sf

    try:
        info = sf.info(path)
        duration = info.duration
        if not 0.25 <= duration <= MAX_SECONDS or info.samplerate != 44100 or info.channels != 2:
            raise AudioError("Audio normalizado inválido.")
        if expected is not None and abs(duration - expected) > 0.25:
            raise AudioError("La pista aislada y el audio original tienen duraciones incompatibles.")
        if reject_silence:
            peak = 0.0
            for block in sf.blocks(path, blocksize=65536, dtype="float32"):
                checkpoint()
                if not np.isfinite(block).all():
                    raise AudioError("La pista aislada contiene muestras inválidas.")
                peak = max(peak, float(np.max(np.abs(block))))
            if peak < 0.0001:
                raise AudioError("La pista aislada está en silencio.")
    except (OSError, RuntimeError) as error:
        raise AudioError("No se pudo validar el audio devuelto.") from error
    return duration


def _provider_config(entries):
    return [(e.id, e.adapter.name, getattr(e.adapter, "base", None),
             getattr(e.adapter, "algorithm", None)) for e in entries]


def _event(callback, stage, provider, provider_id, outcome):
    if callback:
        callback({"stage": stage, "provider": provider, "provider_id": provider_id,
                  "event": outcome, "outcome": outcome, "attempt": 0, "elapsed_ms": 0,
                  "estimated_cost_usd": 0})


def transcribe(folder: Path, source: Path, job: dict, progress,
               providers: RemoteProviders | None = None) -> tuple[float, Score, str | None, list[Detection]]:
    providers = providers or RemoteProviders.from_env()
    notify = job.get("_provider_event")
    cancel = job.get("_check_cancel", lambda: None)
    cancel()
    raw_hash = cache.digest(source)
    master = folder / "audio.wav"
    decoded = folder / ".decoded.json"
    decode_key = cache.key("pcm-s16le-44100-stereo", raw_hash)
    decoded_status = cache.load(decoded)
    try:
        if decoded_status != {"key": decode_key}:
            raise AudioError("Normalización no cacheada.")
        duration = _timing(master)
    except AudioError:
        tmp = cache.temp_path(master)
        try:
            duration = decode(source, tmp)
            cancel()
            tmp.replace(master)
            cache.save(decoded, {"key": decode_key})
        finally:
            tmp.unlink(missing_ok=True)
    if origin := job.get("origin"):
        tolerance = 1 if origin.get("at_end") else 0.1
        if abs(duration - (origin["end"] - origin["start"])) > tolerance:
            raise AudioError("La duración del audio descargado no coincide con el fragmento solicitado.")

    target = source
    warning = None
    remote_stem = folder / "remote-stem"
    if job["separate"]:
        progress("separating")
        cancel()
        stem = "bass" if job["track"] == "bass" else "guitar"
        preference = job.get("provider") or "auto"
        stem_path = folder / f"{stem}.wav"
        metadata = folder / f".{stem}.json"
        stem_key = cache.key("stem", decode_key, stem, preference, _provider_config(providers.separators))
        saved = cache.load(metadata)
        try:
            if not isinstance(saved, dict) or saved.get("key") != stem_key:
                raise AudioError("Separación no cacheada.")
            _timing(stem_path, duration, reject_silence=True)
            _event(notify, "separating", saved.get("name"), saved.get("id"), "cache")
            target = stem_path
        except AudioError:
            # Never serve stale/corrupt isolated audio if the replacement falls back.
            stem_path.unlink(missing_ok=True)
            metadata.unlink(missing_ok=True)
            tmp = cache.temp_path(stem_path)

            def validate(path):
                try:
                    decode(path, tmp, trusted_format=True)
                    _timing(tmp, duration, reject_silence=True)
                except (AudioError, subprocess.TimeoutExpired) as error:
                    raise ProviderError(str(error), retryable=False) from error

            try:
                entry = providers.separate(source, stem, remote_stem, duration=duration,
                                           validate=validate, preference=preference, notify=notify, cancel=cancel)
                cancel()
                tmp.replace(stem_path)
                cache.save(metadata, {"key": stem_key, "id": entry.id, "name": entry.adapter.name})
                target = stem_path
            except ProviderError:
                warning = "No se pudo aislar el instrumento. El borrador usa el audio original."
                _event(notify, "separating", "Audio original", "original", "fallback")
            finally:
                remote_stem.unlink(missing_ok=True)
                tmp.unlink(missing_ok=True)

    def detect(audio):
        note_key = cache.key("note-detection", audio != source, cache.digest(audio), job["track"],
                             _provider_config(providers.transcribers))
        notes_path = cache.checkpoint_path(folder, "notes", note_key, ".json")
        note_payload = cache.load(notes_path)
        if isinstance(note_payload, dict):
            try:
                payload_notes = note_payload["notes"]
                if not isinstance(payload_notes, list) or len(payload_notes) > 18000:
                    raise ValueError("Cache inválida")
                result = Transcription([Detection.model_validate(n) for n in payload_notes],
                                       note_payload["bpm"])
            except (TypeError, ValueError, KeyError):
                pass
            else:
                _event(notify, "detecting", note_payload.get("name"), note_payload.get("id"), "cache")
                return result, note_key
        result, entry = providers.detect(audio, job["track"], duration, notify=notify, cancel=cancel)
        cancel()
        cache.save(notes_path, {"notes": [n.model_dump(mode="json") for n in result.notes], "bpm": result.bpm,
                                "name": entry.adapter.name, "id": entry.id})
        return result, note_key

    cancel()
    progress("detecting")
    try:
        result, note_key = detect(target)
        if target != source and not result.notes:
            _event(notify, "detecting", "Audio original", "original", "fallback")
            result, note_key = detect(source)
            warning = "El modelo no detectó notas en la pista aislada. El borrador usa el audio original."
    except ProviderError as error:
        raise AudioError(str(error)) from error

    cancel()
    progress("arranging")
    bpm = job["bpm"] or result.bpm or 120
    settings = default_fingering(job["track"])
    score_key = cache.key("fingering", note_key, job["track"], bpm, settings.model_dump(mode="json"))
    score_path = cache.checkpoint_path(folder, "fingering", score_key, ".json")
    saved_score = cache.load(score_path)
    try:
        score = Score.model_validate(saved_score)
    except (TypeError, ValueError):
        score = arrange_score(filter_role(result.notes, job["track"]), bpm, settings)
        cancel()
        cache.save(score_path, score.model_dump(mode="json"))
    cancel()
    return duration, score, warning, result.notes
