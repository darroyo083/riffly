import io
import math
import subprocess
import wave

import pytest
from fastapi.testclient import TestClient

from backend.riffly.main import create_app
from backend.riffly.music import Detection
from backend.riffly.pipeline import ffmpeg
from backend.riffly.providers import ProviderError, RemoteProviders, Transcription
from backend.riffly.youtube import ImportError, YouTube, checked_media_url, downloader_error, segment, video_id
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


@pytest.fixture
def media(tmp_path):
    wavefile = tmp_path / "sample.wav"
    makes_wave(wavefile)
    audiofile = tmp_path / "sample.m4a"
    subprocess.run([ffmpeg(), "-v", "error", "-i", str(wavefile), "-c:a", "aac", str(audiofile)], check=True)
    return audiofile.read_bytes()


def make_youtube(media, downloads):
    class FixtureYouTube(YouTube):
        def extract(self, identifier):
            return {"id": identifier, "title": "Grabación", "duration": 1,
                    "url": "https://audio.googlevideo.com/videoplayback", "ext": "m4a"}

        def download(self, identifier, directory):
            downloads.append((identifier, directory))
            source = directory / "source.m4a"
            source.write_bytes(media)
            return source

    return FixtureYouTube()


def test_direct_import_uses_audio_stream_and_caches_worker_result(tmp_path, media):
    downloads, transcriptions = [], []

    class Transcriber:
        name = "Spy de inferencia"

        def transcribe(self, audio, track, duration):
            transcriptions.append((track, duration))
            return Transcription([Detection(start=.05, end=.2, pitch=45)], 120)

    data = tmp_path / "jobs"
    with TestClient(create_app(data, RemoteProviders(Transcriber(), None), make_youtube(media, downloads))) as client:
        url = f"https://youtu.be/{ID}"
        preview = client.post("/api/youtube/resolve", json={"url": url})
        assert preview.headers["Cache-Control"] == "no-store"
        assert preview.json()["duration"] == 1
        assert "url" not in preview.json()
        request = {"url": url, "start": .15, "end": .75}
        submitted = client.post("/api/youtube/jobs", json=request)
        assert submitted.status_code == 202
        job_id = submitted.json()["id"]
        second = client.post("/api/youtube/jobs", json=request | {"url": f"https://www.youtube.com/shorts/{ID}"})
        assert second.json()["id"] == job_id
        assert second.json()["reused"] is True
        job = finish(client, job_id)
        assert job["status"] == "ready", job.get("error")
        assert job["origin"]["start"] == .15
        assert len(transcriptions) == 1
        assert [identifier for identifier, _ in downloads] == [ID]
        assert not downloads[0][1].exists()
        response = client.get(f"/api/jobs/{job_id}/audio/original")
        with wave.open(io.BytesIO(response.content)) as audio:
            assert abs(audio.getnframes() / audio.getframerate() - .6) < .02
        assert not (data / job_id / "source.wav").exists()


def test_only_canonical_youtube_id_is_sent_to_the_extractor():
    command = YouTube.command(ID, "--skip-download")
    assert command[-2:] == ["--", f"https://www.youtube.com/watch?v={ID}"]
    assert command[command.index("--use-extractors") + 1] == "Youtube"
    with pytest.raises(ImportError):
        YouTube.command("https://example.com/")
    assert checked_media_url("https://audio.googlevideo.com/videoplayback")
    for url in ("http://audio.googlevideo.com/", "https://audio.googlevideo.com.evil.example/",
                "https://audio.googlevideo.com@127.0.0.1/", "https://audio.googlevideo.com:8080/"):
        with pytest.raises(ImportError):
            checked_media_url(url)


@pytest.mark.parametrize("detail,status", [("Sign in to confirm you're not a bot", 403),
                                            ("This video is unavailable", 404), ("timeout", 503)])
def test_error_mapping(detail, status):
    error = downloader_error(detail)
    assert error.status == status
    assert "manualmente" in str(error)


def test_failed_import_can_be_retried(tmp_path, media):
    calls = []

    class Transcriber:
        name = "Spy de inferencia"

        def transcribe(self, audio, track, duration):
            calls.append(audio)
            if len(calls) == 1:
                raise ProviderError("Proveedor no disponible.")
            return Transcription([Detection(start=.05, end=.2, pitch=45)], 120)

    download_calls = []
    youtube = make_youtube(media, download_calls)
    with TestClient(create_app(tmp_path / "jobs", RemoteProviders(Transcriber(), None), youtube)) as client:
        request = {"url": f"https://youtu.be/{ID}"}
        failed = client.post("/api/youtube/jobs", json=request).json()
        assert finish(client, failed["id"])["error"] == "Proveedor no disponible."
        assert (calls[0].parent / "imported-source.wav").is_file()
        # The retry action schedules the same job, with no redownload.
        downloads_before_retry = len(download_calls)
        retry = client.post(f"/api/jobs/{failed['id']}/retry")
        assert retry.status_code == 202
        assert retry.json()["id"] == failed["id"]
        assert finish(client, failed["id"])["status"] == "ready"
        assert len(download_calls) == downloads_before_retry
        assert client.delete(f"/api/jobs/{failed['id']}").status_code == 200
        assert not calls[0].parent.exists()



def test_prepared_audio_is_reused_when_score_settings_change(tmp_path, media):
    downloads = []
    calls = []

    class Transcriber:
        name = "Spy de inferencia"

        def transcribe(self, audio, track, duration):
            calls.append(audio)
            return Transcription([Detection(start=.05, end=.2, pitch=45)], 120)

    youtube = make_youtube(media, downloads)
    with TestClient(create_app(tmp_path / "jobs", RemoteProviders(Transcriber(), None), youtube)) as client:
        url = f"https://youtu.be/{ID}"
        first = client.post("/api/youtube/jobs", json={"url": url}).json()
        assert finish(client, first["id"])["status"] == "ready"
        second = client.post("/api/youtube/jobs", json={"url": url, "bpm": 92}).json()
        assert second["id"] != first["id"]
        assert finish(client, second["id"])["status"] == "ready"
        assert len(downloads) == 1
        assert client.delete(f"/api/jobs/{first['id']}").status_code == 200
        assert client.get(f"/api/jobs/{second['id']}/audio/original").status_code == 200
