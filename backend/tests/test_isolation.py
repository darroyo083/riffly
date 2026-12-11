import shutil
import time

from fastapi.testclient import TestClient

from backend.riffly.isolation import Isolation
from backend.riffly.main import create_app
from backend.riffly.providers import RemoteProviders
from backend.tests.test_api import FixtureTranscriber, finish, fixture_audio


def test_isolation_cached_played_and_sent_to_transcriber_without_uploading_again(tmp_path, monkeypatch):
    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / "becruily_guitar_8s.fp16.onnx").write_bytes(b"placeholder for the controlled adapter")
    monkeypatch.setenv("RIFFLY_ISOLATION_MODELS", str(weights))
    monkeypatch.setenv("RIFFLY_ISOLATION_DEVICE", "cuda")
    monkeypatch.setenv("RIFFLY_ISOLATION_EXPERIMENTAL", "1")
    runs = []

    def isolate(self, job):
        runs.append(job["id"])
        folder = self.root / job["id"]
        shutil.move(folder / "input.wav", folder / "guitar.wav")

    monkeypatch.setattr(Isolation, "run", isolate)
    with TestClient(create_app(tmp_path / "jobs", RemoteProviders(FixtureTranscriber(), None))) as client:
        assert [model["id"] for model in client.get("/api/isolation/models").json()] == ["mel-guitar"]
        first = client.post("/api/isolation/jobs", data={"model": "mel-guitar"},
                            files={"audio": ("mix.wav", fixture_audio(), "audio/wav")})
        assert first.status_code == 202
        job_id = first.json()["id"]
        path = f"/api/isolation/jobs/{job_id}"
        for _ in range(60):
            job = client.get(path).json()
            if job["status"] == "ready":
                break
            time.sleep(.05)
        assert job["stems"] == ["guitar"]
        again = client.post("/api/isolation/jobs", data={"model": "mel-guitar"},
                            files={"audio": ("mix.wav", fixture_audio(), "audio/wav")}).json()
        assert again["reused"] and again["id"] == job_id and runs == [job_id]
        playback = client.get(f"{path}/audio/guitar?download=true", headers={"Range": "bytes=0-31"})
        assert playback.status_code == 206
        assert playback.content.startswith(b"RIFF")
        generated = client.post(f"{path}/transcribe", json={"stem": "guitar"}).json()
        assert finish(client, generated["id"])["score"]["notes"]
