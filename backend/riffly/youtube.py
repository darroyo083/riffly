"""Extract a single YouTube audio stream and prepare it for the shared pipeline."""
import json
import math
import re
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.parse import parse_qs, urlsplit

from .pipeline import MAX_SECONDS, ffmpeg

MAX_IMPORT_BYTES = 100 * 1024 * 1024
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
AUDIO_FORMAT = "bestaudio[protocol=https][ext~='^(webm|m4a)$']"
MANUAL = "Puedes subir el audio manualmente."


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


def downloader_error(detail: str) -> ImportError:
    detail = detail.lower()
    if any(fragment in detail for fragment in ("sign in", "not a bot", "login", "age-restricted", "members-only",
                                                "your country", "private video", "geo restriction", "http error 403", "http error 429", "drm")):
        return ImportError(f"YouTube restringe el acceso al vídeo desde este servidor. {MANUAL}", 403)
    if any(fragment in detail for fragment in ("video unavailable", "video is unavailable", "has been removed", "does not exist")):
        return ImportError(f"El vídeo de YouTube no está disponible. {MANUAL}", 404)
    if any(fragment in detail for fragment in ("requested format", "no video formats", "no formats")):
        return ImportError(f"YouTube no ofrece una pista de audio accesible para este vídeo. {MANUAL}")
    return ImportError(f"No se pudo consultar YouTube en este momento. {MANUAL}", 503)


def checked_media_url(url: str) -> str:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme == "https" and host.endswith(".googlevideo.com") and parsed.port in (None, 443)
                and parsed.username is None and parsed.password is None and not parsed.fragment and "\\" not in url):
            return url
    except (ValueError, TypeError):
        pass
    raise ImportError(f"YouTube no proporcionó un servidor de audio compatible. {MANUAL}")


class YouTube:
    @lru_cache(maxsize=24)
    def _extract(self, identifier: str, _time_bucket: int) -> dict:
        command = self.command(identifier, "--dump-single-json", "--skip-download")
        try:
            result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=40)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise downloader_error("") from error
        if result.returncode:
            raise downloader_error(result.stderr)
        try:
            info = json.loads(result.stdout)
            if info.get("id") != identifier or info.get("_type", "video") != "video":
                raise ValueError("unexpected video")
            if info.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
                raise ImportError(f"La importación requiere un vídeo con duración definida. {MANUAL}")
            if info.get("availability") in {"private", "premium_only", "subscriber_only", "needs_auth"}:
                raise downloader_error("sign in")
            duration = float(info["duration"])
            if not math.isfinite(duration) or duration < 0.25 or info["ext"] not in {"m4a", "webm"}:
                raise ValueError("unexpected audio format or duration")
            checked_media_url(info["url"])
            return {"title": info.get("title"), "duration": duration}
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            raise downloader_error("no formats") from error

    def extract(self, identifier: str) -> dict:
        return self._extract(identifier, int(time.monotonic() // 90))

    def resolve(self, identifier: str) -> dict:
        info = self.extract(identifier)
        return {"video_id": identifier, "title": str(info.get("title") or "Vídeo de YouTube")[:220],
                "thumbnail": f"https://i.ytimg.com/vi/{identifier}/hqdefault.jpg", "duration": float(info["duration"])}

    @staticmethod
    def command(identifier: str, *options: str) -> list[str]:
        if not VIDEO_ID.fullmatch(identifier):
            raise ImportError("Identificador de vídeo inválido.")
        return [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs", "--no-cache-dir",
                "--js-runtimes", "node", "--use-extractors", "Youtube", "--no-playlist", "--no-progress",
                "--socket-timeout", "10", "--extractor-retries", "1", "-f", AUDIO_FORMAT,
                *options, "--", watch_url(identifier)]

    def prepare(self, origin: dict, destination: Path) -> None:
        info = self.extract(origin["video_id"])
        first, last = segment(float(info["duration"]), origin["start"], origin["end"])
        try:
            with TemporaryDirectory(prefix="riffly-youtube-") as temporary:
                source = self.download(origin["video_id"], Path(temporary))
                codec = ["-c:a", "pcm_s16le"] if destination.suffix == ".wav" else ["-c:a", "libmp3lame", "-q:a", "2"]
                process = subprocess.run(
                    [ffmpeg(), "-nostdin", "-v", "error", "-threads", "1", "-protocol_whitelist", "file,pipe",
                     "-ss", str(first), "-f", "mov" if source.suffix == ".m4a" else "matroska", "-i", str(source),
                     "-t", str(last - first), "-map", "0:a:0", "-vn", "-ar", "44100", "-ac", "2", *codec,
                     "-y", str(destination)], capture_output=True, timeout=90,
                )
                if process.returncode:
                    raise ImportError(f"FFmpeg no pudo preparar el audio del vídeo. {MANUAL}")
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ImportError(f"No se pudo preparar el audio del vídeo. {MANUAL}", 503) from error

    def download(self, identifier: str, directory: Path) -> Path:
        # Use the native downloader with its own HTTP handling. Only the canonical watch URL is passed in.
        command = self.command(identifier, "--no-simulate", "--no-continue", "--no-part", "--retries", "1",
                               "--max-filesize", "100M", "-o", str(directory / "source.%(ext)s"))
        deadline = time.monotonic() + 120
        with TemporaryFile() as log, subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT) as process:
            try:
                while process.poll() is None:
                    if any(path.stat().st_size > MAX_IMPORT_BYTES for path in directory.iterdir()):
                        raise ImportError(f"El audio supera 100 MiB. {MANUAL}", 413)
                    if time.monotonic() > deadline:
                        raise ImportError(f"La descarga de YouTube tardó demasiado. {MANUAL}", 503)
                    time.sleep(0.2)
            finally:
                if process.poll() is None:
                    process.kill()
            if process.returncode:
                log.seek(0)
                detail = log.read(65536).decode(errors="replace")
                if "max-filesize" in detail or "file is larger" in detail.lower():
                    raise ImportError(f"El audio supera 100 MiB. {MANUAL}", 413)
                raise downloader_error(detail)
        for extension in (".m4a", ".webm"):
            source = directory / f"source{extension}"
            if source.is_file():
                size = source.stat().st_size
                if size > MAX_IMPORT_BYTES:
                    raise ImportError(f"El audio supera 100 MiB. {MANUAL}", 413)
                if size:
                    return source
        raise ImportError(f"YouTube no entregó un archivo de audio. {MANUAL}", 503)
