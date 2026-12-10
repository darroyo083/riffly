import io
import math
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.riffly.main import create_app
from backend.riffly.music import Detection
from backend.riffly.providers import ProviderError, RemoteProviders, Transcription
from backend.riffly.youtube import AuthorizedAudio, ImportError, YouTube, segment, video_id
from backend.tests.test_api import finish

ID = "TestVideo01"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={ID}&t=150",
    f"https://m.youtube.com/watch?v={ID}",
    f"https://youtu.be/{ID}?si=tracking",
    f"https://www.youtube.com/shorts/{ID}",
])
def test_accepts_canonical_youtube_video_links(url):
    assert video_id(url) == ID


@pytest.mark.parametrize("url", [
    "https://127.0.0.1/video",
    "https://[::1]/video",
    f"https://youtube.com.example.org/watch?v={ID}",
    f"https://youtube.com@169.254.169.254/watch?v={ID}",
    f"https://user@youtube.com/watch?v={ID}",
    f"https://youtube.com:8080/watch?v={ID}",
    f"https://youtube.com/watch?v={ID}&v=aaaaaaaaaaa",
    f"https://youtu.be/{ID}/more",
    f"http://youtu.be/{ID}",
])
def test_rejects_malformed_and_non_youtube_targets(url):
    with pytest.raises(ImportError):
        video_id(url)


def test_segment_validation():
    assert segment(205.2, 150, 195) == (150, 195)
    assert segment(205.2, None, None) == (0, 205.2)
    for start, end in [(0, 206), (41, 30), (0, .1), (math.nan, 2)]:
        with pytest.raises(ImportError):
            segment(205.2, start, end)
    with pytest.raises(ImportError):
        segment(1900, None, None)


def makes_wave(path):
    with path.open("wb") as file, wave.open(file, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 8000)


def test_youtube_authorized_import_caches_worker_result_and_cleans_temporary_audio(tmp_path):
    original = tmp_path / "authorized.wav"
    makes_wave(original)
    calls = []

    def metadata(request):
        assert request.url.host == "www.youtube.com"
        assert request.url.path == "/oembed"
        assert request.url.params["url"].startswith("https://www.youtube.com/watch?v=")
        return httpx.Response(200, json={"title": "Una grabación autorizada"})

    class Transcriber:
        name = "Spy de inferencia"

        def transcribe(self, audio, track, duration):
            calls.append((track, duration))
            return Transcription([Detection(start=.05, end=.2, pitch=45)], 120)

    youtube = YouTube({ID: AuthorizedAudio(1, "Autora · CC BY", "https://creativecommons.org/licenses/by/4.0/",
                                           file=original)}, transport=httpx.MockTransport(metadata))
    data = tmp_path / "jobs"
    with TestClient(create_app(data, RemoteProviders(Transcriber(), None), youtube)) as client:
        url = f"https://youtu.be/{ID}"
        preview = client.post("/api/youtube/resolve", json={"url": url})
        resolved = preview.json()
        assert preview.headers["Cache-Control"] == "no-store"
        assert resolved["title"] == "Una grabación autorizada"
        assert resolved["duration"] == 1
        assert resolved["importable"] is True
        unknown = client.post("/api/youtube/resolve", json={"url": "https://youtu.be/aaaaaaaaaaa"})
        assert unknown.json()["importable"] is False
        assert client.post("/api/youtube/jobs", json={"url": "https://youtu.be/aaaaaaaaaaa"}).status_code == 404
        request = {"url": url, "start": .15, "end": .75}
        submitted = client.post("/api/youtube/jobs", json=request)
        assert submitted.status_code == 202
        job_id = submitted.json()["id"]
        second = client.post("/api/youtube/jobs", json=request | {
            "url": f"https://www.youtube.com/shorts/{ID}"})
        assert second.json()["id"] == job_id
        assert second.json()["reused"] is True
        job = finish(client, job_id)
        assert job["status"] == "ready", job.get("error")
        assert job["name"] == "authorized.wav"
        assert job["origin"]["start"] == .15
        assert abs(job["duration"] - .6) < .02
        assert len(calls) == 1
        response = client.get(f"/api/jobs/{job_id}/audio/original")
        assert response.status_code == 200
        with wave.open(io.BytesIO(response.content)) as audio:
            assert abs(audio.getnframes() / audio.getframerate() - .6) < .02
        assert not (data / job_id / "source.wav").exists()
        assert not (data / job_id / ".authorized-original").exists()


def test_restricted_video_returns_manual_fallback():
    service = YouTube(transport=httpx.MockTransport(lambda request: httpx.Response(403)))
    with pytest.raises(ImportError) as failure:
        service.resolve(ID)
    assert failure.value.status == 404


def test_official_api_returns_exact_video_duration():
    def metadata(request):
        assert request.url.host == "www.googleapis.com"
        assert request.url.params["id"] == ID
        return httpx.Response(200, json={"items": [{
            "status": {"privacyStatus": "public"},
            "snippet": {"title": "Grabación", "liveBroadcastContent": "none"},
            "contentDetails": {"duration": "PT3M14S"},
        }]})

    video = YouTube(api_key="test-key", transport=httpx.MockTransport(metadata)).resolve(ID)
    assert video["duration"] == 194
    assert video["duration_source"] == "video"
    assert video["thumbnail"].startswith("https://i.ytimg.com/")
    assert video["importable"] is False


def test_metadata_redirect_is_not_followed():
    requests = []

    def redirect(request):
        requests.append(request.url.host)
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})

    service = YouTube(transport=httpx.MockTransport(redirect))
    with pytest.raises(ImportError) as failure:
        service.resolve(ID)
    assert failure.value.status == 503
    assert requests == ["www.youtube.com"]


def test_failed_import_can_be_retried(tmp_path):
    original = tmp_path / "authorized.wav"
    makes_wave(original)
    calls = []

    class Transcriber:
        name = "Spy de inferencia"

        def transcribe(self, audio, track, duration):
            calls.append(audio)
            if len(calls) == 1:
                raise ProviderError("Proveedor no disponible.")
            return Transcription([Detection(start=.05, end=.2, pitch=45)], 120)

    source = AuthorizedAudio(1, "Autora · CC BY", "https://creativecommons.org/licenses/by/4.0/", file=original)
    youtube = YouTube({ID: source}, transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"title": "Grabación"})
    ))
    with TestClient(create_app(tmp_path / "jobs", RemoteProviders(Transcriber(), None), youtube)) as client:
        request = {"url": f"https://youtu.be/{ID}"}
        failed = client.post("/api/youtube/jobs", json=request).json()
        assert finish(client, failed["id"])["error"] == "Proveedor no disponible."
        retried = client.post("/api/youtube/jobs", json=request).json()
        assert not retried["reused"]
        assert retried["id"] != failed["id"]
        assert finish(client, retried["id"])["status"] == "ready"
        assert not list(calls[0].parent.iterdir())
