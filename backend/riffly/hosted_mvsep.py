"""Opt-in MVSep REST adapters. A dedicated credit-disabled account is required."""
import re
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx

from .provider_rotation import checkpoint, request_timeout
from .providers import (
    MIDI_LIMIT, ProviderError, bounded_bytes, decode_midi, format_error, media_name, write_stem,
)

BASE = "https://mvsep.com/api"
HOSTS = {"mvsep.com", "www.mvsep.com", "de.mvsep.com", "de2.mvsep.com", "sg.mvsep.com", "hk.mvsep.com"}
STEMS = {"guitar": (31, {"add_opt1": "7"}), "bass": (41, {})}
IN_PROGRESS = {"waiting", "processing", "distributing", "merging"}


class MVSepClient:
    def __init__(self, token: str, timeout: float = 65, *, transport=None):
        self.token, self.timeout, self.transport = token, timeout, transport

    def _client(self):
        return httpx.Client(timeout=request_timeout(self.timeout), follow_redirects=False,
                            transport=self.transport)

    def _json(self, response):
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("unexpected envelope")
        return result

    def run(self, audio: Path, model: int, options: dict, consume):
        if not self.token or audio.stat().st_size > 100_000_000:
            raise ProviderError("MVSep requiere una cuenta gratuita y máximo 100 MB.", retryable=False)
        deadline = monotonic() + self.timeout

        def remaining():
            checkpoint()
            left = deadline - monotonic()
            if left <= 0:
                raise ProviderError("MVSep no completó la operación dentro del plazo.", retryable=False)
            return request_timeout(min(left, 15))

        submitted = False
        try:
            with self._client() as client:
                # Read only; never toggle the vendor's account or spend credits ourselves.
                profile = self._json(client.get(BASE + "/app/user", params={"api_token": self.token},
                                                timeout=remaining()))
                data = profile.get("data") or {}
                if (profile.get("success") is not True or str(data.get("premium_enabled")) not in {"0", "False"}
                        or str(data.get("premium_minutes")) not in {"0", "0.0", "0.00"}):
                    raise ProviderError("MVSep no confirma una cuenta sin créditos y con Premium desactivado.",
                                        retryable=False)
                filename, mime = media_name(audio)
                with audio.open("rb") as file:
                    submitted = True  # Never re-submit automatically if POST outcome is ambiguous.
                    created = self._json(client.post(
                        BASE + "/separation/create",
                        data={"api_token": self.token, "is_demo": "0", "sep_type": str(model),
                              "output_format": "1", **options},
                        files={"audiofile": (filename, file, mime)}, timeout=remaining(),
                    ))
                job = (created.get("data") or {}).get("hash")
                if created.get("success") is not True or not isinstance(job, str) or not re.fullmatch(
                    r"[a-zA-Z0-9._-]{8,300}", job
                ):
                    raise ProviderError("MVSep no aceptó el trabajo o la cuota gratuita.", retryable=False)
                interval = 1.0
                while True:
                    try:
                        status = self._json(client.get(BASE + "/separation/get", params={"hash": job},
                                                       timeout=remaining()))
                    except (httpx.NetworkError, httpx.TimeoutException):
                        status = {"status": "waiting"}
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code not in {429, 502, 503, 504}:
                            raise
                        status = {"status": "waiting"}
                    state = status.get("status")
                    if state == "done" and status.get("success") is True:
                        files = (status.get("data") or {}).get("files")
                        if not isinstance(files, list):
                            raise ValueError("missing output files")
                        return consume(client, files, remaining)
                    if state not in IN_PROGRESS:
                        raise ProviderError("MVSep no completó el trabajo solicitado.", retryable=False)
                    end = min(deadline, monotonic() + interval)
                    while monotonic() < end:
                        checkpoint()
                        sleep(max(0, min(0.25, end - monotonic())))
                    interval = min(5, interval * 1.5)
        except httpx.HTTPError as error:
            converted = format_error(error, "MVSep")
            # Avoid exception chains containing provider credentials or signed links.
            raise ProviderError(str(converted), retryable=not submitted and converted.retryable,
                                retry_after=converted.retry_after) from None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError("MVSep devolvió un resultado inesperado.", retryable=False) from None

    @staticmethod
    def output(files, kind):
        for file in files:
            if not isinstance(file, dict) or str(file.get("type")).lower() != kind:
                continue
            url = file.get("url")
            if not isinstance(url, str):
                continue
            p = urlsplit(url)
            if (p.scheme == "https" and p.netloc in HOSTS and p.path.startswith("/storage/processed/")
                    and not any(part in (".", "..") for part in p.path.split("/"))):
                return url
        raise ProviderError("MVSep no devolvió un archivo compatible para la pista.", retryable=False)


class MVSepSeparator(MVSepClient):
    name = "MVSep"
    stems = tuple(STEMS)

    def separate(self, audio, stem, destination):
        if stem not in STEMS:
            raise ProviderError("MVSep no ofrece esa pista en este modo.", retryable=False)
        model, options = STEMS[stem]

        def consume(client, files, remaining):
            with client.stream("GET", self.output(files, stem), timeout=remaining()) as response:
                write_stem(response, destination)

        return self.run(audio, model, options, consume)


class MVSepTranscriber(MVSepClient):
    def __init__(self, token, timeout=65, *, algorithm="dettato", transport=None):
        if algorithm not in {"dettato", "basic-pitch"}:
            raise ValueError("Transcriptor MVSep desconocido.")
        super().__init__(token, timeout, transport=transport)
        self.algorithm = algorithm
        self.name = f"MVSep ({'Dettato' if algorithm == 'dettato' else 'Basic Pitch'})"

    def transcribe(self, audio, track, duration):
        labelled = self.algorithm == "dettato"

        def consume(client, files, remaining):
            with client.stream("GET", self.output(files, "mixture" if labelled else "pitch"),
                               timeout=remaining()) as response:
                response.raise_for_status()
                return decode_midi(bounded_bytes(response, MIDI_LIMIT), track, duration, labelled=labelled)

        return self.run(audio, 147 if labelled else 114, {}, consume)
