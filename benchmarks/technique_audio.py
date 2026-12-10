"""Probe audio technique classification on licensed Guitar-TECHS recordings."""
import argparse
import base64
import io
import json
import re
import time
import zipfile
from pathlib import Path

import httpx
import numpy as np
import soundfile as sf

from benchmarks.mistral_fingering import api_key

LABELS = {"Bendings": "bend", "Vibrato": "vibrato", "PalmMute": "palm_mute"}


def clips(archive):
    with zipfile.ZipFile(archive) as source:
        for name, label in LABELS.items():
            path = f"P1_techniques/audio/directinput/directinput_{name}.wav"
            with sf.SoundFile(io.BytesIO(source.read(path))) as recording:
                for fraction in (0.12, 0.41, 0.7):
                    offset = int(len(recording) * fraction)
                    audio = np.zeros(0)
                    for _ in range(6):
                        recording.seek(offset)
                        audio = recording.read(4 * recording.samplerate, dtype="float32")
                        if np.sqrt(np.mean(audio ** 2)) >= 0.005:
                            break
                        offset += 3 * recording.samplerate
                    buffer = io.BytesIO()
                    sf.write(buffer, audio, recording.samplerate, format="WAV", subtype="PCM_16")
                    yield label, offset / recording.samplerate, buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    with httpx.Client(timeout=30, headers={"Authorization": f"Bearer {api_key()}"}) as client:
        for index, (expected, offset, audio) in enumerate(clips(args.archive)):
            labels = list(LABELS.values())
            rotation = (index + index // 3) % 3
            labels = labels[rotation:] + labels[:rotation]
            prompt = ("Which guitar technique is dominant in this electric guitar recording? "
                      + ", ".join(f"{letter}={label}" for letter, label in zip("ABC", labels))
                      + ". Answer one letter A, B or C, or D if unsure.")
            started = time.monotonic()
            response = client.post("https://api.mistral.ai/v1/chat/completions", json={
                "model": "voxtral-small-2507", "temperature": 0, "max_tokens": 20,
                "messages": [{"role": "user", "content": [
                    {"type": "input_audio", "input_audio": base64.b64encode(audio).decode("ascii")},
                    {"type": "text", "text": prompt},
                ]}],
            })
            result = {"expected": expected, "offset": round(offset, 3), "http": response.status_code,
                      "seconds": round(time.monotonic() - started, 3)}
            if response.is_success:
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                match = re.fullmatch(r"[\s.]*([ABCD])[\s.]*", content) if isinstance(content, str) else None
                result.update(usage=body["usage"], actual=dict(zip("ABC", labels)).get(match[1]) if match else None)
            print(json.dumps(result), flush=True)
            if response.status_code in (401, 402, 429):
                return


if __name__ == "__main__":
    main()
