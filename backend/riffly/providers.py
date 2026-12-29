"""Network adapters. The server never loads model weights."""
import asyncio
import io
import json
import math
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

DEFAULT_MUSCRIPTOR = "https://muscriptor.kyutai.org"
DEFAULT_DEMUCS = "https://eziamachukwu-spleeter-ht-demucs-stem-separation-2025.hf.space"
DEFAULT_RETRO = "https://arteltaleb-retro-6stems.hf.space"
DEFAULT_DEMUCS_6 = "https://shuaibiren-demucs-visualizer.hf.space"
MIDI_LIMIT = 4 * 1024 * 1024
STEM_LIMIT = 125 * 1024 * 1024
GUITARS = ("acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar")
BASSES = ("acoustic_bass", "electric_bass")


def pitch_range(track: Track) -> range:
    # Keep notes that become playable in an alternate tuning. The digitizer validates its fretboard.
    return range(16 if track == "bass" else 24, 101)


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class Transcription:
    notes: list[Detection]
    bpm: int | None
    original_notes: list[Detection] | None = None
    grid_vote: int = 0
    model_report: str = ""
    coverage_warning: str = ""


class Transcriber(Protocol):
    name: str

    def transcribe(self, audio: Path, track: Track, duration: float) -> Transcription: ...


class Separator(Protocol):
    name: str
    stems: tuple[str, ...]

    def separate(self, audio: Path, stem: str, destination: Path, *, timeout: float = 90) -> None: ...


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


def media_name(audio: Path) -> tuple[str, str]:
    return ("audio.wav", "audio/wav") if audio.suffix == ".wav" else ("audio.mp3", "audio/mpeg")


def format_error(error: Exception, service: str) -> ProviderError:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in (401, 403):
            return ProviderError(f"{service} rechazó el acceso. Revisa las credenciales del servidor.")
        if status in (429, 502, 503, 504):
            return ProviderError(f"{service} está ocupado o no disponible. Inténtalo más tarde.", retryable=status != 429)
        if status == 413:
            return ProviderError(f"El archivo supera el límite de {service}. Prueba un fragmento más corto.")
        return ProviderError(f"{service} no pudo procesar el archivo (HTTP {status}).")
    if isinstance(error, (httpx.TimeoutException, TimeoutError)):
        return ProviderError(f"{service} tardó demasiado en responder. Prueba un fragmento más corto.", retryable=True)
    return ProviderError(f"No se pudo completar la conexión con {service}.", retryable=True)


def decode_muscriptor(lines, instruments, track: Track, duration: float, progress=None) -> Transcription:
    active = {}
    notes = []
    pitches = pitch_range(track)
    for line in lines:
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
        elif data["type"] == "progress" and progress is not None and data.get("total", 0) > 0:
            progress(min(1, max(0, data["completed"] / data["total"])))
        elif data["type"] == "transcription_complete":
            bpm = (data.get("beat_grid") or {}).get("bpm")
            return Transcription(notes, round(bpm) if bpm and 40 <= bpm <= 240 else None)
    raise ProviderError("MuScriptor cerró la conexión sin completar la transcripción.")


class MuScriptor:
    name = "MuScriptor (Kyutai)"

    def __init__(self, base: str, token: str = ""):
        self.base = base.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def transcribe(self, audio: Path, track: Track, duration: float, *, progress=None) -> Transcription:
        filename, mime = media_name(audio)
        instruments = BASSES if track == "bass" else GUITARS
        fields = {"instruments": instruments, "detect_tempo": "best-effort"}
        try:
            with httpx.Client(timeout=httpx.Timeout(210, connect=12)) as client:
                for attempt in range(2):
                    with audio.open("rb") as file, client.stream(
                        "POST", self.base + "/transcribe", headers=self.headers,
                        files={"file": (filename, file, mime)}, data=fields,
                    ) as response:
                        if attempt == 0 and response.status_code in (502, 503):
                            time.sleep(2)
                            continue
                        response.raise_for_status()
                        return decode_muscriptor(response.iter_lines(), instruments, track, duration, progress)
        except httpx.HTTPError as error:
            raise format_error(error, self.name) from error
        except (ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un flujo de notas inesperado.") from error
        raise ProviderError(f"{self.name} no devolvió una transcripción.")


class GradioEndpoint:
    def __init__(self, base: str, name: str, token: str = ""):
        self.base = base.rstrip("/")
        self.name = name
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def run(self, client: httpx.AsyncClient, endpoint: str, audio: Path, arguments: list):
        filename, mime = media_name(audio)
        with audio.open("rb") as file:
            response = await client.post(self.base + "/gradio_api/upload", headers=self.headers,
                                   files={"files": (filename, file, mime)})
        response.raise_for_status()
        path, *_ = response.json()
        audio_input = {"path": path, "orig_name": filename, "meta": {"_type": "gradio.FileData"}}
        url = f"{self.base}/gradio_api/call/{endpoint}"
        response = await client.post(url, headers=self.headers, json={"data": [audio_input, *arguments]})
        response.raise_for_status()
        event_id = response.json()["event_id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", event_id):
            raise ProviderError(f"{self.name} devolvió un identificador de trabajo inválido.")
        async with client.stream("GET", f"{url}/{event_id}", headers=self.headers) as stream:
            stream.raise_for_status()
            event = ""
            async for line in stream.aiter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                if line.startswith("data:") and event == "complete":
                    return json.loads(line[5:])
                if line.startswith("data:") and event == "error":
                    if "quota" in line.lower():
                        raise ProviderError(f"{self.name} agotó la cuota gratuita disponible.")
                    raise ProviderError(f"{self.name} no pudo completar el trabajo remoto.")
        raise ProviderError(f"{self.name} cerró la conexión sin entregar el resultado.")

    def output_url(self, file: dict) -> str:
        url = urljoin(self.base + "/", file["url"])
        if urlsplit(url).netloc != urlsplit(self.base).netloc or urlsplit(url).scheme != "https":
            raise ProviderError(f"{self.name} devolvió un enlace de descarga inesperado.")
        return url

    def separate(self, audio: Path, stem: str, destination: Path, *, timeout: float = 90) -> None:
        asyncio.run(self._separate(audio, stem, destination, timeout))

    async def _separate(self, audio, stem, destination, timeout):
        index, endpoint, arguments = self.separation_request(stem)
        try:
            async with asyncio.timeout(timeout), httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(12, timeout))) as client:
                result = await self.run(client, endpoint, audio, arguments)
                if not result[index]:
                    raise ProviderError(f"{self.name} no entregó la pista solicitada.")
                async with client.stream("GET", self.output_url(result[index]), headers=self.headers) as response:
                    await write_stem(response, destination)
        except (httpx.HTTPError, TimeoutError) as error:
            raise format_error(error, self.name) from error
        except (IndexError, ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


class DemucsSpace(GradioEndpoint):
    name = "Demucs en Hugging Face"
    stems = ("bass",)

    def separation_request(self, stem):
        return 1, "separate_selected_models", [True, False]


async def write_stem(response: httpx.Response, destination: Path) -> None:
    response.raise_for_status()
    with destination.open("wb") as file:
        count = 0
        async for chunk in response.aiter_bytes(chunk_size=65536):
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

    def separate(self, audio: Path, stem: str, destination: Path, *, timeout: float = 90) -> None:
        asyncio.run(self._separate(audio, stem, destination, timeout))

    async def _separate(self, audio, stem, destination, timeout):
        song_id = uuid4().hex
        filename, mime = media_name(audio)
        suffix = Path(filename).suffix
        try:
            async with asyncio.timeout(timeout), httpx.AsyncClient(
                timeout=httpx.Timeout(timeout, connect=min(12, timeout)), headers=self.headers,
            ) as client:
                with audio.open("rb") as file:
                    result = await client.post(self.base + "/api/separate",
                                               files={"file": (song_id + suffix, file, mime)})
                result.raise_for_status()
                body = result.json()
                if body.get("song") != song_id or stem not in body.get("tracks", ()):
                    raise ProviderError(f"{self.name} no entregó la pista solicitada.")
                async with client.stream("GET", f"{self.base}/api/track/{song_id}/{stem}") as response:
                    await write_stem(response, destination)
        except (httpx.HTTPError, TimeoutError) as error:
            raise format_error(error, self.name) from error
        except (ValueError, TypeError, AttributeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


class RetroStems:
    name = "Retro 6stems (Hugging Face)"
    stems = ("guitar", "bass")

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def separate(self, audio: Path, stem: str, destination: Path, *, timeout: float = 90) -> None:
        asyncio.run(self._separate(audio, stem, destination, timeout))

    async def _separate(self, audio, stem, destination, timeout):
        filename, mime = media_name(audio)
        try:
            async with asyncio.timeout(timeout), httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(12, timeout))) as client:
                with audio.open("rb") as file:
                    response = await client.post(self.base + "/api/jobs", files={"file": (filename, file, mime)})
                response.raise_for_status()
                job_id = response.json()["job_id"]
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", job_id):
                    raise ValueError("Invalid remote job ID")
                job_url = self.base + "/api/jobs/" + job_id
                while True:
                    response = await client.get(job_url)
                    response.raise_for_status()
                    state = response.json()["status"]
                    if state == "completed":
                        try:
                            async with client.stream("GET", f"{job_url}/stems/{stem}") as response:
                                await write_stem(response, destination)
                        finally:
                            try:
                                async with asyncio.timeout(min(2, timeout)):
                                    await client.delete(job_url)
                            except (TimeoutError, httpx.HTTPError):
                                pass
                        return
                    if state == "failed":
                        raise ProviderError(f"{self.name} no pudo completar la separación.")
                    if state not in {"pending", "queued", "processing"}:
                        raise ValueError("Unknown remote status")
                    await asyncio.sleep(2)
        except (httpx.HTTPError, TimeoutError) as error:
            raise format_error(error, self.name) from error
        except (ValueError, TypeError, KeyError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


class RemoteStem(GradioEndpoint):
    """Contract for an external Gradio service controlled by the operator."""
    stems = ("guitar", "bass")

    def separation_request(self, stem):
        return 0, "separate", [stem]


class Dettato(GradioEndpoint):
    def transcribe(self, audio: Path, track: Track, duration: float) -> Transcription:
        return asyncio.run(self._transcribe(audio, track, duration))

    async def _transcribe(self, audio, track, duration):
        try:
            async with asyncio.timeout(210), httpx.AsyncClient(timeout=httpx.Timeout(150, connect=12)) as client:
                result = await self.run(client, "transcribe", audio, [])
                if not result[0]:
                    raise ProviderError(f"{self.name} no devolvió notas para el audio.")
                async with client.stream("GET", self.output_url(result[0]), headers=self.headers) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        data.extend(chunk)
                        if len(data) > MIDI_LIMIT:
                            raise ProviderError("El MIDI devuelto supera el límite de Riffly.")
                    return decode_midi(bytes(data), track, duration, labelled=False)
        except (httpx.HTTPError, TimeoutError) as error:
            raise format_error(error, self.name) from error
        except (IndexError, ValueError, KeyError, TypeError) as error:
            raise ProviderError(f"{self.name} devolvió un resultado inesperado.") from error


def bounded_setting(name: str, default: str, maximum: float, minimum: float = 0.0) -> float:
    value = float(os.getenv(name) or default)
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{name} debe estar entre {minimum:g} y {maximum:g}.")
    return value


@dataclass
class RemoteProviders:
    transcription: Transcriber
    separation: Separator | None
    fallbacks: tuple[Separator, ...] = ()
    original_transcription: Transcriber | None = None
    separation_timeout: float = 95
    separation_budget: float = 210
    separation_attempts: int = 2
    separation_retry_delay: float = 2

    @classmethod
    def from_env(cls):
        muscriptor = MuScriptor(os.getenv("RIFFLY_MUSCRIPTOR_URL") or DEFAULT_MUSCRIPTOR,
                               os.getenv("RIFFLY_MUSCRIPTOR_TOKEN", ""))
        selected = os.getenv("RIFFLY_TRANSCRIBER", "muscriptor")
        if selected == "muscriptor":
            transcription = muscriptor
        elif selected == "dettato":
            transcription = Dettato(os.getenv("RIFFLY_DETTATO_URL") or
                                    "https://kobimusic-dettato-audio-to-midi.hf.space", "Dettato en Hugging Face",
                                    os.getenv("RIFFLY_HF_TOKEN", ""))
        else:
            raise ValueError(f"Transcriptor desconocido: {selected}")
        hf_token = os.getenv("RIFFLY_HF_TOKEN", "")

        def separator(name: str):
            if name == "demucs-six":
                return DemucsSix(os.getenv("RIFFLY_DEMUCS6_URL") or DEFAULT_DEMUCS_6, hf_token)
            if name == "demucs-space":
                return DemucsSpace(os.getenv("RIFFLY_DEMUCS_URL") or DEFAULT_DEMUCS, DemucsSpace.name, hf_token)
            if name == "retro-six":
                return RetroStems(os.getenv("RIFFLY_RETRO_URL") or DEFAULT_RETRO)
            if name == "remote-stem":
                return RemoteStem(os.environ["RIFFLY_STEM_URL"], "Separador externo", os.getenv("RIFFLY_STEM_TOKEN", ""))
            raise ValueError(f"Separador desconocido: {name}")

        primary = os.getenv("RIFFLY_SEPARATOR", "demucs-six")
        configured = os.getenv("RIFFLY_SEPARATOR_FALLBACKS", "retro-six,demucs-space")
        names = tuple(dict.fromkeys([primary, *(name.strip() for name in configured.split(",") if name.strip())]))
        chain = tuple(separator(name) for name in names if name != "none") if primary != "none" else ()
        return cls(transcription, chain[0] if chain else None, chain[1:], muscriptor,
                   bounded_setting("RIFFLY_SEPARATOR_TIMEOUT", "95", 600, 1),
                   bounded_setting("RIFFLY_SEPARATOR_BUDGET", "210", 1200, 1),
                   int(bounded_setting("RIFFLY_SEPARATOR_ATTEMPTS", "2", 4, 1)),
                   bounded_setting("RIFFLY_SEPARATOR_RETRY_DELAY", "2", 30))

    def separators(self, stem: str | None = None) -> tuple[Separator, ...]:
        providers = ((self.separation,) if self.separation else ()) + self.fallbacks
        return tuple(provider for provider in providers if stem is None or stem in provider.stems)
