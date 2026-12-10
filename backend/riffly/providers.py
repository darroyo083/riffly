"""Network adapters. The server never loads model weights."""
import io
import json
import os
import re
import time
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx
import pretty_midi

from .music import Detection, Track
from .provider_rotation import Entry, Policy, ProviderError, Rotation, checkpoint, request_timeout

DEFAULT_MUSCRIPTOR = "https://muscriptor.kyutai.org"
DEFAULT_DEMUCS = "https://eziamachukwu-spleeter-ht-demucs-stem-separation-2025.hf.space"
DEFAULT_DEMUCS_6 = "https://shuaibiren-demucs-visualizer.hf.space"
MIDI_LIMIT = 4 * 1024 * 1024
STEM_LIMIT = 125 * 1024 * 1024
GUITARS = ("acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar")
BASSES = ("acoustic_bass", "electric_bass")


def pitch_range(track: Track) -> range:
    # Keep notes that become playable in an alternate tuning. The digitizer validates its fretboard.
    return range(16 if track == "bass" else 24, 101)


@dataclass
class Transcription:
    notes: list[Detection]
    bpm: int | None


class Transcriber(Protocol):
    name: str

    def transcribe(self, audio: Path, track: Track, duration: float) -> Transcription: ...


class Separator(Protocol):
    name: str
    stems: tuple[str, ...]

    def separate(self, audio: Path, stem: str, destination: Path) -> None: ...


def decode_midi(content: bytes, track: Track, duration: float, *, labelled: bool) -> Transcription:
    if not content.startswith(b"MThd"):
        raise ProviderError("El transcriptor devolvió un archivo MIDI inválido.")
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Tempo, Key or Time signature change events")
            midi = pretty_midi.PrettyMIDI(io.BytesIO(content))
    except (ValueError, EOFError, IndexError, OSError, KeyError) as error:
        raise ProviderError("No se pudo leer el MIDI del transcriptor.") from error
    programs = range(32, 40) if track == "bass" else range(24, 32)
    pitches = pitch_range(track)
    events = []
    for instrument in midi.instruments:
        if instrument.is_drum or (labelled and instrument.program not in programs):
            continue
        bends = sorted(instrument.pitch_bends, key=lambda bend: bend.time)
        cursor = 0
        ordered = sorted(instrument.notes, key=lambda note: note.start)
        previous_end = 0.0
        for i, note in enumerate(ordered):
            overlap = previous_end > note.start + 0.001 or (
                i + 1 < len(ordered) and ordered[i + 1].start < note.end - 0.001
            )
            previous_end = max(previous_end, note.end)
            if note.pitch not in pitches:
                continue
            if note.start < 0 or note.start >= duration:
                continue
            end = min(duration, note.end)
            if end - note.start < 0.025:
                continue
            while cursor < len(bends) and bends[cursor].time < note.start:
                cursor += 1
            peak = 0
            index = cursor
            while not overlap and index < len(bends) and bends[index].time < end:
                peak = max(peak, bends[index].pitch)
                index += 1
            events.append(Detection(start=note.start, end=end, pitch=note.pitch, confidence=1,
                                    bend=min(4, round(peak / 4096))))
            if len(events) > 18000:
                raise ProviderError("El transcriptor devolvió demasiadas notas para una sola tablatura.")
    _times, tempi = midi.get_tempo_changes()
    bpm = round(float(tempi[0])) if len(tempi) and 40 <= tempi[0] <= 240 else None
    return Transcription(events, bpm)


def bounded_bytes(response: httpx.Response, limit: int) -> bytes:
    result = bytearray()
    for chunk in response.iter_bytes(chunk_size=65536):
        checkpoint()
        if len(result) + len(chunk) > limit:
            raise ProviderError("El archivo devuelto por el proveedor supera el límite de Riffly.")
        result.extend(chunk)
    return bytes(result)


def media_name(audio: Path) -> tuple[str, str]:
    return ("audio.wav", "audio/wav") if audio.suffix == ".wav" else ("audio.mp3", "audio/mpeg")


def format_error(error: Exception, service: str) -> ProviderError:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in (401, 403):
            return ProviderError(f"{service} rechazó el acceso. Revisa las credenciales del servidor.", retryable=False)
        if status == 429:
            retry_after = error.response.headers.get("Retry-After", "")
            try:
                delay = min(86400, max(1, int(retry_after)))
            except (TypeError, ValueError):
                delay = 60
            return ProviderError(f"{service} alcanzó su cuota o límite de peticiones.", retry_after=delay)
        if status in (408, 500, 502, 503, 504):
            return ProviderError(f"{service} está ocupado o no disponible. Inténtalo más tarde.")
        if status == 413:
            return ProviderError(f"El archivo supera el límite de {service}. Prueba un fragmento más corto.", retryable=False)
        return ProviderError(f"{service} no pudo procesar el archivo (HTTP {status}).", retryable=False)
    if isinstance(error, httpx.TimeoutException):
        return ProviderError(f"{service} tardó demasiado en responder. Prueba un fragmento más corto.")
    return ProviderError(f"No se pudo completar la conexión con {service}.")


def decode_muscriptor(lines, instruments, track: Track, duration: float) -> Transcription:
    active = {}
    notes = []
    pitches = pitch_range(track)
    for line in lines:
        checkpoint()
        if not line.startswith("data:"):
            continue
        if len(line) > MIDI_LIMIT:
            raise ProviderError("MuScriptor devolvió un resultado demasiado grande.")
        data = json.loads(line[5:])
        if data["type"] == "start" and data["instrument"] in instruments:
            if len(active) + len(notes) >= 18000:
                raise ProviderError("MuScriptor devolvió demasiadas notas.")
            active[data["index"]] = (int(data["pitch"]), float(data["start_time"]))
        elif data["type"] == "end":
            note = active.pop(data["start_event_index"], None)
            if note:
                pitch, start = note
                end = min(duration, float(data["end_time"]))
                if pitch in pitches and 0 <= start < duration and end - start >= 0.025:
                    notes.append(Detection(start=start, end=end, pitch=pitch, confidence=1))
        elif data["type"] == "transcription_complete":
            bpm = (data.get("beat_grid") or {}).get("bpm")
            return Transcription(notes, round(bpm) if bpm and 40 <= bpm <= 240 else None)
    raise ProviderError("MuScriptor cerró la conexión sin completar la transcripción.")


class MuScriptor:
    name = "MuScriptor (Kyutai)"

    def __init__(self, base: str, token: str = ""):
        self.base = base.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def transcribe(self, audio: Path, track: Track, duration: float) -> Transcription:
        filename, mime = media_name(audio)
        instruments = BASSES if track == "bass" else GUITARS
        fields = {"instruments": instruments, "detect_tempo": "best-effort"}
        try:
            with httpx.Client(timeout=request_timeout(210)) as client:
                with audio.open("rb") as file, client.stream(
                    "POST", self.base + "/transcribe", headers=self.headers,
                    files={"file": (filename, file, mime)}, data=fields,
                ) as response:
                    response.raise_for_status()
                    return decode_muscriptor(response.iter_lines(), instruments, track, duration)
        except httpx.HTTPError as error:
            raise format_error(error, self.name) from error
        except (ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un flujo de notas inesperado.") from error


class GradioEndpoint:
    def __init__(self, base: str, name: str, token: str = ""):
        self.base = base.rstrip("/")
        self.name = name
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def run(self, client: httpx.Client, endpoint: str, audio: Path, arguments: list):
        filename, mime = media_name(audio)
        with audio.open("rb") as file:
            response = client.post(self.base + "/gradio_api/upload", headers=self.headers,
                                   files={"files": (filename, file, mime)}, timeout=request_timeout(210))
        response.raise_for_status()
        checkpoint()
        path, *_ = response.json()
        audio_input = {"path": path, "orig_name": filename, "meta": {"_type": "gradio.FileData"}}
        url = f"{self.base}/gradio_api/call/{endpoint}"
        response = client.post(url, headers=self.headers, json={"data": [audio_input, *arguments]}, timeout=request_timeout(210))
        response.raise_for_status()
        checkpoint()
        event_id = response.json()["event_id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", event_id):
            raise ProviderError(f"{self.name} devolvió un identificador de trabajo inválido.")
        with client.stream("GET", f"{url}/{event_id}", headers=self.headers, timeout=request_timeout(210)) as stream:
            stream.raise_for_status()
            deadline = time.monotonic() + 210
            event = ""
            for line in stream.iter_lines():
                checkpoint()
                if time.monotonic() > deadline:
                    raise ProviderError(f"{self.name} tardó demasiado en responder.")
                if line.startswith("event:"):
                    event = line[6:].strip()
                if line.startswith("data:") and event == "complete":
                    return json.loads(line[5:])
                if line.startswith("data:") and event == "error":
                    if "quota" in line.lower():
                        raise ProviderError(f"{self.name} agotó la cuota gratuita disponible.", retry_after=900)
                    raise ProviderError(f"{self.name} no pudo completar el trabajo remoto.")
        raise ProviderError(f"{self.name} cerró la conexión sin entregar el resultado.")

    def output_url(self, file: dict) -> str:
        url = urljoin(self.base + "/", file["url"])
        if urlsplit(url).netloc != urlsplit(self.base).netloc or urlsplit(url).scheme != "https":
            raise ProviderError(f"{self.name} devolvió un enlace de descarga inesperado.", retryable=False)
        return url

    def separate(self, audio: Path, stem: str, destination: Path) -> None:
        index, endpoint, arguments = self.separation_request(stem)
        try:
            with httpx.Client(timeout=request_timeout(210)) as client:
                result = self.run(client, endpoint, audio, arguments)
                if not result[index]:
                    raise ProviderError(f"{self.name} no entregó la pista solicitada.")
                with client.stream("GET", self.output_url(result[index]), headers=self.headers,
                                   timeout=request_timeout(210)) as response:
                    response.raise_for_status()
                    write_stem(response, destination)
        except httpx.HTTPError as error:
            raise format_error(error, self.name) from error
        except (IndexError, ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


class DemucsSpace(GradioEndpoint):
    name = "Demucs en Hugging Face"
    stems = ("bass",)

    def separation_request(self, stem):
        return 1, "separate_selected_models", [True, False]


def write_stem(response: httpx.Response, destination: Path) -> None:
    response.raise_for_status()
    with destination.open("wb") as file:
        count = 0
        for chunk in response.iter_bytes(chunk_size=65536):
            checkpoint()
            count += len(chunk)
            if count > STEM_LIMIT:
                raise ProviderError("La pista separada supera el límite de Riffly.")
            file.write(chunk)


class DemucsSix:
    name = "Demucs Visualizer (Hugging Face)"
    stems = ("guitar", "bass")

    def __init__(self, base: str, token: str = ""):
        self.base = base.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def separate(self, audio: Path, stem: str, destination: Path) -> None:
        song_id = uuid4().hex
        filename, mime = media_name(audio)
        suffix = Path(filename).suffix
        try:
            with httpx.Client(timeout=request_timeout(230), headers=self.headers) as client:
                with audio.open("rb") as file:
                    result = client.post(self.base + "/api/separate",
                                         files={"file": (song_id + suffix, file, mime)})
                result.raise_for_status()
                checkpoint()
                body = result.json()
                if body.get("song") != song_id or stem not in body.get("tracks", ()):
                    raise ProviderError(f"{self.name} no entregó la pista solicitada.")
                with client.stream("GET", f"{self.base}/api/track/{song_id}/{stem}",
                                   timeout=request_timeout(230)) as response:
                    write_stem(response, destination)
        except httpx.HTTPError as error:
            raise format_error(error, self.name) from error
        except (ValueError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


class RemoteStem(GradioEndpoint):
    """Contract for an external Gradio service controlled by the operator."""
    stems = ("guitar", "bass")

    def separation_request(self, stem):
        return 0, "separate", [stem]


class Dettato(GradioEndpoint):
    def transcribe(self, audio: Path, track: Track, duration: float) -> Transcription:
        try:
            with httpx.Client(timeout=request_timeout(150)) as client:
                result = self.run(client, "transcribe", audio, [])
                if not result[0]:
                    raise ProviderError(f"{self.name} no devolvió notas para el audio.")
                with client.stream("GET", self.output_url(result[0]), headers=self.headers,
                                   timeout=request_timeout(150)) as response:
                    response.raise_for_status()
                    return decode_midi(bounded_bytes(response, MIDI_LIMIT), track, duration, labelled=False)
        except httpx.HTTPError as error:
            raise format_error(error, self.name) from error
        except (IndexError, ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


def env_number(name, default, minimum, maximum, convert):
    raw = os.getenv(name)
    if raw is None:
        return default
    value = convert(raw)
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} debe estar entre {minimum} y {maximum}")
    return value


def policy_from_env(provider_id: str, prefix: str) -> Policy:
    def get(suffix, default, low, high, parser):
        setting = f"RIFFLY_{prefix}_{suffix}"
        per_provider = f"RIFFLY_{provider_id.upper().replace('-', '_')}_{suffix}"
        return env_number(per_provider, env_number(setting, default, low, high, parser), low, high, parser)

    return Policy(timeout=get("TIMEOUT_SECONDS", 65, 1, 600, float),
                  attempts=get("ATTEMPTS", 2, 1, 4, int),
                  backoff=get("BACKOFF_SECONDS", 0.75, 0, 60, float),
                  circuit_threshold=get("CIRCUIT_THRESHOLD", 2, 1, 10, int),
                  cooldown=get("COOLDOWN_SECONDS", 300, 1, 86400, float),
                  min_interval=get("MIN_INTERVAL_SECONDS", 0, 0, 600, float),
                  daily_limit=get("DAILY_LIMIT", 0, 0, 1000000, int),
                  max_seconds=get("MAX_AUDIO_SECONDS", 600, 0.25, 600, float))


def configured(primary, fallback_env):
    return tuple(dict.fromkeys([primary, *(x.strip() for x in os.getenv(fallback_env, "").split(",") if x.strip())]))


class RemoteProviders:
    def __init__(self, transcription: Transcriber, separation: Separator | None,
                 *, transcribers=None, separators=None, rotation=None):
        self.transcription = transcription
        self.separation = separation
        self.transcribers = tuple(transcribers) if transcribers is not None else (
            Entry("default", transcription, Policy(attempts=1)),)
        self.separators = tuple(separators) if separators is not None else (
            (Entry("default", separation, Policy(attempts=1)),) if separation else ())
        self.rotation = rotation or Rotation()

    @classmethod
    def from_env(cls):
        def transcriber(selected):
            if selected == "muscriptor":
                return MuScriptor(os.getenv("RIFFLY_MUSCRIPTOR_URL") or DEFAULT_MUSCRIPTOR,
                                  os.getenv("RIFFLY_MUSCRIPTOR_TOKEN", ""))
            if selected == "dettato":
                return Dettato(os.getenv("RIFFLY_DETTATO_URL") or
                               "https://kobimusic-dettato-audio-to-midi.hf.space", "Dettato en Hugging Face",
                               os.getenv("RIFFLY_HF_TOKEN", ""))
            if selected == "basic-pitch-local":
                from .local_basic_pitch import LocalBasicPitch
                return LocalBasicPitch(os.getenv("RIFFLY_BASIC_PITCH_EXECUTABLE", ""))
            if selected in ("mvsep", "mvsep-basic-pitch"):
                from .hosted_mvsep import MVSepTranscriber
                return MVSepTranscriber(mvsep_free_token(),
                                        algorithm="basic-pitch" if selected == "mvsep-basic-pitch" else "dettato")
            raise ValueError(f"Transcriptor desconocido: {selected}")

        def separator(selected):
            if selected == "demucs-six":
                return DemucsSix(os.getenv("RIFFLY_DEMUCS6_URL") or DEFAULT_DEMUCS_6,
                                 os.getenv("RIFFLY_HF_TOKEN", ""))
            if selected == "demucs-space":
                return DemucsSpace(os.getenv("RIFFLY_DEMUCS_URL") or DEFAULT_DEMUCS, DemucsSpace.name,
                                   os.getenv("RIFFLY_HF_TOKEN", ""))
            if selected == "remote-stem":
                return RemoteStem(os.environ["RIFFLY_STEM_URL"], "Separador externo",
                                  os.getenv("RIFFLY_STEM_TOKEN", ""))
            if selected == "mvsep":
                from .hosted_mvsep import MVSepSeparator
                return MVSepSeparator(mvsep_free_token())
            raise ValueError(f"Separador desconocido: {selected}")

        st = configured(os.getenv("RIFFLY_TRANSCRIBER", "muscriptor"), "RIFFLY_TRANSCRIBER_FALLBACKS")
        ss = configured(os.getenv("RIFFLY_SEPARATOR", "demucs-six"), "RIFFLY_SEPARATOR_FALLBACKS")
        # No newly introduced remote uploads are enabled implicitly by upgrades.
        ts = tuple(Entry(key, transcriber(key), policy_from_env(key, "TRANSCRIBER")) for key in st)
        rs = tuple(Entry(key, separator(key), policy_from_env(key, "SEPARATOR")) for key in ss if key != "none")
        rotation = Rotation(env_number("RIFFLY_PROVIDER_STAGE_SECONDS", 160, 1, 900, float))
        return cls(ts[0].adapter, rs[0].adapter if rs else None, transcribers=ts, separators=rs, rotation=rotation)

    @property
    def separator_options(self):
        return self.options()

    def options(self):
        return [{"id": e.id, "name": e.adapter.name, "stems": e.adapter.stems}
                for e in self.separators if e.cost_micros == 0]

    def supports(self, stem, provider="auto"):
        return any(stem in e.adapter.stems and (provider in ("auto", None) or provider == e.id)
                   for e in self.separators if e.cost_micros == 0)

    def separate(self, audio: Path, stem: str, destination: Path, *, duration=0, validate=None,
                 preference=None, notify=None, cancel=None):
        def attempt(adapter):
            destination.unlink(missing_ok=True)
            adapter.separate(audio, stem, destination)
            if validate:
                validate(destination)

        compatible = [e for e in self.separators if stem in e.adapter.stems]
        _, entry = self.rotation.execute(compatible, "separating", attempt, duration=duration,
                                         preference=preference, notify=notify, cancel=cancel)
        return entry

    def detect(self, audio: Path, track: Track, duration: float, *, notify=None, cancel=None):
        return self.rotation.execute(self.transcribers, "detecting",
                                     lambda adapter: adapter.transcribe(audio, track, duration),
                                     duration=duration, notify=notify, cancel=cancel)


def mvsep_free_token() -> str:
    token = os.getenv("RIFFLY_MVSEP_API_TOKEN")
    if os.getenv("RIFFLY_MVSEP_FREE_CONFIRMED") != "1" or not token:
        raise ValueError("MVSep requiere RIFFLY_MVSEP_API_TOKEN y RIFFLY_MVSEP_FREE_CONFIRMED=1 en una cuenta gratuita")
    return token
