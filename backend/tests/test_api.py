import io
import math
import struct
import shutil
import time
import wave
from threading import Event

from fastapi.testclient import TestClient

from backend.riffly.main import create_app
from backend.riffly.music import Detection
from backend.riffly.providers import RemoteProviders, Transcription


class FixtureTranscriber:
    name = "Fixture de prueba"

    def transcribe(self, audio, track, duration):
        assert audio.is_file()
        return Transcription([Detection(start=0.1, end=0.4, pitch=40, confidence=1)], 98)


class FixtureSeparator:
    name = "Fixture de separación"
    stems = ("bass",)

    def separate(self, audio, stem, destination):
        assert stem == "bass"
        shutil.copyfile(audio, destination)


def fixture_audio():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"".join(struct.pack("<h", int(1200 * math.sin(2 * math.pi * 82 * i / 8000)))
                                   for i in range(8000)))
    return buffer.getvalue()


def finish(client, job_id):
    for _ in range(160):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"ready", "failed", "cancelled"}:
            return job
        time.sleep(0.05)
    raise AssertionError("El trabajo no terminó dentro del tiempo de la prueba")


def test_submit_process_edit_range_and_restart(tmp_path):
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))
    with TestClient(app) as client:
        response = client.post("/api/jobs", files={"audio": ("bass.wav", fixture_audio(), "audio/wav")},
                               data={"track": "bass", "separate": "true"})
        assert response.status_code == 202
        job_id = response.json()["id"]
        job = finish(client, job_id)
        assert job["status"] == "ready", job.get("error")
        assert job["progress"] == 100
        assert job["score"]["bpm"] == 98
        response = client.get(f"/api/jobs/{job_id}/audio/isolated", headers={"Range": "bytes=0-31"})
        assert response.status_code == 206
        assert response.content.startswith(b"RIFF")
        edit = {"revision": 0, "bpm": 110, "notes": [job["score"]["notes"][0] | {"fret": 3}]}
        assert client.patch(f"/api/jobs/{job_id}/score", json=edit).status_code == 200
        assert client.patch(f"/api/jobs/{job_id}/score", json=edit).status_code == 409
        rejected = {"revision": 1, "bpm": 110, "notes": edit["notes"] * 2}
        assert client.patch(f"/api/jobs/{job_id}/score", json=rejected).status_code == 422
    with TestClient(app) as restarted:
        persisted = restarted.get(f"/api/jobs/{job_id}").json()
        assert persisted["revision"] == 1
        assert persisted["score"]["notes"][0]["fret"] == 3


def test_rejects_unsupported_track_and_bad_wav(tmp_path):
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))
    with TestClient(app) as client:
        assert client.post("/api/jobs", files={"audio": ("a.zip", b"data")}).status_code == 415
        request = {"audio": ("a.wav", b"not a wav")}
        assert client.post("/api/jobs", files=request, data={"track": "guitar", "separate": "true"}).status_code == 422
        queued = client.post("/api/jobs", files=request).json()
        job = finish(client, queued["id"])
        assert job["status"] == "failed"
        assert client.get(f"/api/jobs/{queued['id']}/audio/original").status_code == 404


def test_empty_isolated_track_falls_back_to_original_with_visible_warning(tmp_path):
    class GuitarSeparator(FixtureSeparator):
        stems = ("guitar",)

        def separate(self, audio, stem, destination):
            shutil.copyfile(audio, destination)

    class RetryTranscriber(FixtureTranscriber):
        def transcribe(self, audio, track, duration):
            if audio.name == "guitar.wav":
                return Transcription([], None)
            return super().transcribe(audio, track, duration)

    app = create_app(tmp_path, RemoteProviders(RetryTranscriber(), GuitarSeparator()))
    with TestClient(app) as client:
        initial = client.post("/api/jobs", files={"audio": ("guitar.wav", fixture_audio(), "audio/wav")},
                              data={"separate": "true"}).json()
        job = finish(client, initial["id"])
        assert job["status"] == "ready"
        assert job["score"]["notes"]
        assert "audio original" in job["warning"]
        assert client.get(f"/api/jobs/{job['id']}/audio/isolated").status_code == 200


def test_regeneration_reuses_original_detections_or_edited_draft_without_a_provider_call(tmp_path):
    invocations = []

    class CountedTranscriber(FixtureTranscriber):
        def transcribe(self, audio, track, duration):
            invocations.append(audio)
            return Transcription([
                Detection(start=0.1, end=0.3, pitch=38),
                Detection(start=0.4, end=0.7, pitch=45, techniques=("palm_mute",)),
            ], 124)

    app = create_app(tmp_path, RemoteProviders(CountedTranscriber(), None))
    with TestClient(app) as client:
        response = client.post("/api/jobs", files={"audio": ("guitar.wav", fixture_audio(), "audio/wav")})
        job = finish(client, response.json()["id"])
        url = f"/api/jobs/{job['id']}"
        assert job["has_detections"] is True
        assert job["score"]["unplaced_notes"] == 1
        settings = {"mode": "rhythm", "instrument": "acoustic", "tuning": [64, 59, 55, 50, 45, 38]}
        regen = {"settings": settings, "source": "original", "revision": 0}
        result = client.post(url + "/fingering", json=regen)
        assert result.status_code == 200, result.text
        score = result.json()
        assert score["bpm"] == 124
        assert score["unplaced_notes"] == 0
        assert [(n["string"], n["fret"], n["start"], n["end"]) for n in score["notes"]] == [
            (6, 0, .1, .3), (5, 0, .4, .7)]
        assert score["notes"][1]["techniques"] == ["palm_mute"]
        draft = score | {"notes": [score["notes"][1] | {"fret": 3}]}
        moved = client.post(url + "/fingering", json=regen | {"source": "draft", "draft": draft}).json()
        assert len(moved["notes"]) == 1
        note = moved["notes"][0]
        assert settings["tuning"][note["string"] - 1] + note["fret"] == 48
        assert note["techniques"] == ["palm_mute"]
        assert len(invocations) == 1
        assert client.get(url).json()["revision"] == 0
        client.patch(url + "/score", json=score | {"revision": 0}).raise_for_status()
        assert client.post(url + "/fingering", json=regen).status_code == 409


def test_cancel_active_and_queued_then_retry_from_same_upload(tmp_path):
    started, release = Event(), Event()

    class BlockingTranscriber(FixtureTranscriber):
        def transcribe(self, audio, track, duration):
            started.set()
            assert release.wait(5)
            return super().transcribe(audio, track, duration)

    with TestClient(create_app(tmp_path, RemoteProviders(BlockingTranscriber(), None))) as client:
        upload = {"audio": ("guitar.wav", fixture_audio(), "audio/wav")}
        active_id = client.post("/api/jobs", files=upload).json()["id"]
        try:
            assert started.wait(3)
            queued_id = client.post("/api/jobs", files=upload).json()["id"]
            assert client.post(f"/api/jobs/{queued_id}/cancel").json()["status"] == "cancelled"
            assert client.delete(f"/api/jobs/{queued_id}").status_code == 200
            assert client.post(f"/api/jobs/{active_id}/cancel").json()["status"] == "cancelling"
            assert client.delete(f"/api/jobs/{active_id}").status_code == 409
            assert client.post(f"/api/jobs/{active_id}/retry").status_code == 409
        finally:
            release.set()
        cancelled = finish(client, active_id)
        assert cancelled["status"] == "cancelled"
        assert cancelled["elapsed"] > 0
        assert (tmp_path / active_id / "source.wav").is_file()
        response = client.post(f"/api/jobs/{active_id}/retry")
        assert response.status_code == 202
        assert response.json()["id"] == active_id
        assert finish(client, active_id)["status"] == "ready"
        assert client.get(f"/api/jobs/{active_id}").json()["retries"] == 1
        assert client.delete(f"/api/jobs/{active_id}").json() == {"deleted": True}
        assert client.get(f"/api/jobs/{active_id}").status_code == 404
        assert not (tmp_path / active_id).exists()


def test_history_pagination_and_default_list(tmp_path):
    with TestClient(create_app(tmp_path, RemoteProviders(FixtureTranscriber(), None))) as client:
        ids = [client.post("/api/jobs", files={"audio": (f"{i}.wav", fixture_audio())}).json()["id"]
               for i in range(3)]
        assert [x["id"] for x in client.get("/api/jobs").json()] == ids[::-1]
        first = client.get("/api/jobs?limit=2&offset=0").json()
        assert [x["id"] for x in first["items"]] == ids[:0:-1]
        assert first["next_offset"] == 2 and first["total"] == 3
        last = client.get("/api/jobs?limit=2&offset=2").json()
        assert [x["id"] for x in last["items"]] == ids[:1]
        assert last["next_offset"] is None
        assert client.get("/api/jobs?limit=0").status_code == 422


def test_rejects_unknown_provider_before_queueing(tmp_path):
    with TestClient(create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))) as client:
        files = {"audio": ("bass.wav", fixture_audio(), "audio/wav")}
        data = {"track": "bass", "separate": "true", "provider": "not-configured"}
        assert client.post("/api/jobs", files=files, data=data).status_code == 422
        assert client.get("/api/jobs").json() == []
