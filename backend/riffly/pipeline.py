import logging
import shutil
import subprocess
import time
from pathlib import Path

from .fingering import finger_notes
from .music import Detection, FingeringSettings, Score, Track, default_fingering
from .providers import ProviderError, RemoteProviders

MAX_SECONDS = 600
LOGGER = logging.getLogger(__name__)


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
    try:
        response = subprocess.run(
            [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1",
             "-protocol_whitelist", "file,pipe", *input_options, "-i", str(source),
             "-map", "0:a:0", "-vn", "-t", str(MAX_SECONDS + 1), "-ar", "44100", "-ac", "2",
             "-c:a", "pcm_s16le", "-y", str(destination)],
            capture_output=True, timeout=90,
        )
        if response.returncode:
            raise AudioError("No se pudo leer el audio. Comprueba que sea un MP3 o WAV válido.")
        duration = sf.info(destination).duration
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        raise AudioError("No se pudo preparar el archivo de audio.") from error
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


def prepare_playback(folder: Path, source: Path, job: dict) -> tuple[Path, float]:
    import soundfile as sf

    original = folder / "audio.wav"
    if original.is_file():
        return original, sf.info(original).duration
    pending = folder / ".decoded.wav"
    try:
        duration = decode(source, pending)
        if origin := job.get("origin"):
            tolerance = 1 if origin.get("at_end") else 0.1
            if abs(duration - (origin["end"] - origin["start"])) > tolerance:
                raise AudioError("La duración del audio descargado no coincide con el fragmento solicitado.")
        pending.replace(original)
        return original, duration
    finally:
        pending.unlink(missing_ok=True)


def compact_audio(source: Path, destination: Path) -> Path:
    if source.suffix != ".wav" or source.stat().st_size <= 16 * 1024 * 1024:
        return source
    try:
        result = subprocess.run(
            [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1", "-f", "wav", "-i", str(source),
             "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", "192k", "-y", str(destination)],
            capture_output=True, timeout=45,
        )
        return destination if result.returncode == 0 else source
    except (OSError, subprocess.TimeoutExpired):
        return source


def isolate(audio: Path, folder: Path, stem: str, duration: float, progress,
            providers: RemoteProviders) -> tuple[Path | None, str | None]:
    candidates = providers.separators(stem)
    deadline = time.monotonic() + providers.separation_budget
    target = folder / f"{stem}.wav"
    target.unlink(missing_ok=True)
    remote = folder / "remote-stem"
    pending = folder / ".isolated.wav"
    for round_index in range(providers.separation_attempts):
        retryable = []
        for index, provider in enumerate(candidates):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            budget = min(providers.separation_timeout, remaining / (len(candidates) - index))
            progress("separating", detail=f"{provider.name} · intento {round_index + 1}/{providers.separation_attempts}")
            try:
                provider.separate(audio, stem, remote, timeout=budget)
                if abs(decode(remote, pending, trusted_format=True) - duration) > 0.25:
                    raise AudioError("La pista aislada y el audio original tienen duraciones incompatibles.")
                pending.replace(target)
                return target, provider.name
            except (ProviderError, AudioError) as error:
                LOGGER.warning("Separation failed with %s: %s", provider.name, error)
                if isinstance(error, ProviderError) and error.retryable:
                    retryable.append(provider)
            finally:
                remote.unlink(missing_ok=True)
                pending.unlink(missing_ok=True)
        candidates = tuple(retryable)
        remaining = deadline - time.monotonic()
        if not candidates or round_index + 1 == providers.separation_attempts or remaining <= providers.separation_retry_delay:
            break
        progress("separating", detail="Esperando antes de reintentar la separación…")
        time.sleep(providers.separation_retry_delay)
    return None, None


def transcribe(folder: Path, source: Path, job: dict, progress,
               providers: RemoteProviders | None = None):
    providers = providers or RemoteProviders.from_env()
    original, duration = prepare_playback(folder, source, job)
    compact = folder / "provider-input.mp3"
    warning = isolated_by = None
    try:
        input_audio = compact_audio(source if source.is_file() else original, compact)
        target = None
        if job["separate"]:
            stem = "bass" if job["track"] == "bass" else "guitar"
            target, isolated_by = isolate(input_audio, folder, stem, duration, progress, providers)
            if target is None:
                warning = "No se pudo aislar el instrumento con los proveedores disponibles. La tablatura usa el audio original."
        transcriber = (providers.original_transcription or providers.transcription) if warning else providers.transcription
        progress("detecting", detail=transcriber.name, warning=warning)
        result = transcriber.transcribe(target or input_audio, job["track"], duration)
        if target is not None and not result.notes:
            warning = "El modelo no detectó notas en la pista aislada. El borrador usa el audio original."
            transcriber = providers.original_transcription or providers.transcription
            progress("detecting", detail=transcriber.name, warning=warning)
            result = transcriber.transcribe(input_audio, job["track"], duration)
    except ProviderError as error:
        raise AudioError(str(error)) from error
    finally:
        compact.unlink(missing_ok=True)
    progress("arranging", warning=warning)
    score = arrange_score(filter_role(result.notes, job["track"]), job["bpm"] or result.bpm or 120,
                          default_fingering(job["track"]))
    return duration, score, warning, result.notes, isolated_by
