"""Isolated optional Spotify Basic Pitch CLI, running entirely in the Riffly host."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from .provider_rotation import checkpoint, remaining_seconds
from .providers import MIDI_LIMIT, ProviderError, decode_midi


class LocalBasicPitch:
    name = "Basic Pitch local"

    def __init__(self, executable: str):
        self.executable = Path(executable)
        if not self.executable.is_absolute() or not self.executable.is_file():
            raise ValueError("RIFFLY_BASIC_PITCH_EXECUTABLE debe apuntar al binario local de Basic Pitch.")

    def transcribe(self, audio, track, duration):
        with TemporaryDirectory(prefix="riffly-basic-pitch-") as folder:
            limit = remaining_seconds(180)
            deadline = monotonic() + limit
            try:
                with subprocess.Popen([str(self.executable), folder, str(audio.resolve())],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL) as process:
                    try:
                        while process.poll() is None:
                            checkpoint()
                            left = deadline - monotonic()
                            if left <= 0:
                                raise ProviderError("Basic Pitch local superó el tiempo máximo.", retryable=False)
                            try:
                                process.wait(timeout=min(0.25, left))
                            except subprocess.TimeoutExpired:
                                pass
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait()
                    if process.returncode:
                        raise ProviderError("Basic Pitch local no pudo procesar el audio.", retryable=False)
                files = list(Path(folder).glob("*.mid"))
                if len(files) != 1 or files[0].stat().st_size > MIDI_LIMIT:
                    raise ProviderError("Basic Pitch local no devolvió un MIDI válido.", retryable=False)
                return decode_midi(files[0].read_bytes(), track, duration, labelled=False)
            except OSError:
                raise ProviderError("No se pudo ejecutar Basic Pitch local.", retryable=False) from None
