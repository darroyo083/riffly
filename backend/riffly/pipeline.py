import shutil
import subprocess
from pathlib import Path

from .fingering import finger_notes
from .music import Detection, FingeringSettings, Score, Track, default_fingering
from .providers import ProviderError, RemoteProviders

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
        capture_output=True, timeout=90,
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


def transcribe(folder: Path, source: Path, job: dict, progress,
               providers: RemoteProviders | None = None) -> tuple[float, Score, str | None, list[Detection]]:
    providers = providers or RemoteProviders.from_env()
    duration = decode(source, folder / "audio.wav")
    if origin := job.get("origin"):
        tolerance = 1 if origin.get("at_end") else 0.1
        if abs(duration - (origin["end"] - origin["start"])) > tolerance:
            raise AudioError("La duración del audio descargado no coincide con el fragmento solicitado.")
    target = source
    remote_stem = folder / "remote-stem"
    try:
        if job["separate"]:
            progress("separating")
            stem = "bass" if job["track"] == "bass" else "guitar"
            providers.separate(source, stem, remote_stem)
            target = folder / f"{stem}.wav"
            if abs(decode(remote_stem, target, trusted_format=True) - duration) > 0.25:
                raise AudioError("La pista aislada y el audio original tienen duraciones incompatibles.")
        progress("detecting")
        result = providers.transcription.transcribe(target, job["track"], duration)
        warning = None
        if job["separate"] and not result.notes:
            result = providers.transcription.transcribe(source, job["track"], duration)
            warning = "El modelo no detectó notas en la pista aislada. El borrador usa el audio original."
    except ProviderError as error:
        raise AudioError(str(error)) from error
    finally:
        remote_stem.unlink(missing_ok=True)
    progress("arranging")
    score = arrange_score(filter_role(result.notes, job["track"]), job["bpm"] or result.bpm or 120,
                          default_fingering(job["track"]))
    return duration, score, warning, result.notes
