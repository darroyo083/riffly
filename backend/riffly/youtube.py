"""Use YouTube for metadata and an independently licensed copy for audio."""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from .pipeline import MAX_SECONDS, ffmpeg

MAX_IMPORT_BYTES = 100 * 1024 * 1024
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


class ImportError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def video_id(url: str) -> str:
    if len(url) > 2048 or any(character.isspace() or ord(character) < 32 for character in url):
        raise ImportError("Introduce un enlace válido de YouTube.")
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme != "https" or host not in YOUTUBE_HOSTS or parsed.port is not None
                or parsed.username is not None or parsed.password is not None
                or "\\" in url or parsed.fragment):
            raise ImportError("Solo se admiten enlaces HTTPS oficiales de YouTube.")
        if host == "youtu.be":
            identifier = parsed.path.removeprefix("/")
        elif parsed.path == "/watch":
            values = parse_qs(parsed.query, max_num_fields=40).get("v", [])
            identifier = values[0] if len(values) == 1 else ""
        elif parsed.path.startswith("/shorts/"):
            identifier = parsed.path.removeprefix("/shorts/")
        else:
            identifier = ""
    except ValueError as error:
        raise ImportError("Introduce un enlace válido de YouTube.") from error
    if not VIDEO_ID.fullmatch(identifier):
        raise ImportError("Usa un enlace a un vídeo concreto de YouTube.")
    return identifier


def watch_url(identifier: str) -> str:
    return f"https://www.youtube.com/watch?v={identifier}"


def parse_iso_duration(value: str) -> float | None:
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?", value)
    if match is None:
        return None
    days, hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds or None


@lru_cache(maxsize=32)
def file_hash(path: Path, size: int, modified: int) -> str:
    if not 0 < size <= MAX_IMPORT_BYTES:
        raise ImportError("La copia autorizada supera el límite de 100 MB.", 413)
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass(frozen=True)
class AuthorizedAudio:
    duration: float
    credit: str
    license_url: str
    file: Path | None = None
    author_url: str | None = None
    sha256: str | None = None

    @property
    def name(self) -> str:
        filename = self.file or Path(unquote(urlsplit(self.author_url or "").path))
        return f"{filename.stem[:220] or 'Audio autorizado'}.wav"

    def input_extension(self, first: float, last: float) -> str:
        if first == 0 and last == round(self.duration, 3) and self.audio_format == "mp3":
            return ".mp3"
        return ".wav"

    @property
    def audio_format(self) -> str:
        return self.file.suffix[1:].lower() if self.file else "mp3"

    @property
    def identity(self) -> str:
        if self.file is not None:
            try:
                status = self.file.stat()
                return file_hash(self.file, status.st_size, status.st_mtime_ns)
            except OSError as error:
                raise ImportError("La copia autorizada no está disponible.", 404) from error
        if self.sha256 is None:
            raise ImportError("La fuente autorizada carece de una huella verificada.")
        return self.sha256


def segment(duration: float, start: float | None, end: float | None) -> tuple[float, float]:
    first = 0.0 if start is None else start
    last = duration if end is None else end
    if not math.isfinite(first) or not math.isfinite(last) or first < 0 or last > duration + 0.001:
        raise ImportError("El fragmento debe estar dentro de la duración disponible.")
    first, last = round(first, 3), round(min(last, duration), 3)
    if last - first < 0.25 - 1e-8:
        raise ImportError("El fragmento debe durar al menos 0,25 segundos.")
    if last - first > MAX_SECONDS:
        raise ImportError("Elige un fragmento de hasta 10 minutos.")
    return first, last


class YouTube:
    def __init__(self, catalog=None, api_key="", transport=None):
        self.catalog: dict[str, AuthorizedAudio] = catalog or {}
        self.api_key = api_key
        self.transport = transport

    @classmethod
    def from_env(cls):
        from .youtube_catalog import BUILTIN_AUDIO
        catalog = dict(BUILTIN_AUDIO)
        if configured := os.getenv("RIFFLY_YOUTUBE_CATALOG"):
            path = Path(configured).resolve()
            entries = json.loads(path.read_text(encoding="utf-8"))
            for identifier, entry in entries.items():
                file = (path.parent / entry["file"]).resolve()
                duration = float(entry["duration"])
                credit = str(entry["credit"]).strip()
                license_url = str(entry["license_url"])
                if (not VIDEO_ID.fullmatch(identifier) or not file.is_relative_to(path.parent)
                        or file.suffix.lower() not in {".mp3", ".wav"} or not math.isfinite(duration) or duration < 0.25
                        or not credit or urlsplit(license_url).scheme != "https"):
                    raise ValueError(f"Entrada no válida en el catálogo autorizado: {identifier}")
                catalog[identifier] = AuthorizedAudio(duration, credit, license_url, file=file)
        return cls(catalog, os.getenv("RIFFLY_YOUTUBE_API_KEY", ""))

    def resolve(self, identifier: str) -> dict:
        source = self.catalog.get(identifier)
        duration = None
        try:
            with httpx.Client(timeout=12, follow_redirects=False, transport=self.transport) as client:
                if self.api_key:
                    response = client.get("https://www.googleapis.com/youtube/v3/videos",
                                          params={"id": identifier, "part": "snippet,contentDetails,status",
                                                  "key": self.api_key})
                    if response.is_success:
                        videos = response.json().get("items", [])
                        if not videos or videos[0]["status"]["privacyStatus"] == "private":
                            raise ImportError("El vídeo es privado o no está disponible.", 404)
                        item = videos[0]
                        if item["contentDetails"].get("contentRating", {}).get("ytRating") == "ytAgeRestricted":
                            raise ImportError("El vídeo tiene restricciones de acceso.", 404)
                        if item["snippet"].get("liveBroadcastContent") in ("live", "upcoming"):
                            raise ImportError("La importación requiere un vídeo ya publicado.")
                        duration = parse_iso_duration(item["contentDetails"].get("duration", ""))
                        title = item["snippet"]["title"]
                    else:
                        title = self.oembed(client, identifier)
                else:
                    title = self.oembed(client, identifier)
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            raise ImportError("No se pudieron consultar los metadatos de YouTube. Puedes subir el audio.", 503) from error
        return {
            "video_id": identifier, "title": title[:220], "thumbnail": f"https://i.ytimg.com/vi/{identifier}/hqdefault.jpg",
            "duration": duration or (source.duration if source else None),
            "duration_source": "video" if duration else ("audio" if source else None),
            "audio_duration": source.duration if source else None, "importable": source is not None,
            "credit": source.credit if source else None, "license_url": source.license_url if source else None,
        }

    @staticmethod
    def oembed(client: httpx.Client, identifier: str) -> str:
        response = client.get("https://www.youtube.com/oembed", params={"url": watch_url(identifier), "format": "json"})
        if response.status_code in {400, 401, 403, 404, 410, 451}:
            raise ImportError("El vídeo no está disponible o tiene restricciones de acceso.", 404)
        response.raise_for_status()
        return response.json()["title"]

    def source_for(self, identifier: str) -> AuthorizedAudio:
        if source := self.catalog.get(identifier):
            return source
        raise ImportError("Este vídeo no tiene una copia autorizada en Riffly. Puedes subir el audio.", 404)

    def prepare(self, origin: dict, destination: Path) -> None:
        source = self.source_for(origin["video_id"])
        if source.identity != origin["asset"]:
            raise ImportError("La copia autorizada cambió desde que se creó el trabajo. Vuelve a solicitarlo.")
        first, last = segment(source.duration, origin["start"], origin["end"])
        temporary = destination.with_name(".authorized-original")
        try:
            file = source.file
            if file is None:
                self.download(source, temporary)
                file = temporary
            if destination.suffix == ".mp3":
                shutil.copyfile(file, destination)
                return
            result = subprocess.run(
                [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1", "-protocol_whitelist", "file,pipe",
                 "-ss", str(first), "-f", source.audio_format, "-i", str(file), "-t", str(last - first), "-map", "0:a:0", "-vn",
                 "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", "-y", str(destination)],
                capture_output=True, timeout=90,
            )
            if result.returncode:
                raise ImportError("FFmpeg no pudo preparar el fragmento de la copia autorizada.")
        except (httpx.HTTPError, OSError, subprocess.TimeoutExpired) as error:
            raise ImportError("No se pudo obtener o recortar la copia autorizada.") from error
        finally:
            temporary.unlink(missing_ok=True)

    def download(self, source: AuthorizedAudio, destination: Path) -> None:
        # Remote URLs come exclusively from the built-in catalog. No redirect is followed.
        with httpx.Client(timeout=35, follow_redirects=False, transport=self.transport) as client:
            with client.stream("GET", source.author_url) as response:
                response.raise_for_status()
                digest = hashlib.sha256()
                total = 0
                with destination.open("wb") as file:
                    for chunk in response.iter_bytes(chunk_size=65536):
                        total += len(chunk)
                        if total > MAX_IMPORT_BYTES:
                            raise ImportError("La copia autorizada supera el límite de 100 MB.", 413)
                        digest.update(chunk)
                        file.write(chunk)
                if digest.hexdigest() != source.sha256:
                    raise ImportError("La copia del autor cambió y requiere volver a verificar su edición.")
