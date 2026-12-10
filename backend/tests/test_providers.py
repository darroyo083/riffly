import asyncio
import json

import httpx
import pytest

from backend.riffly.providers import DemucsSix, GradioEndpoint, GUITARS, ProviderError, RetroStems, decode_muscriptor


def test_muscriptor_preserves_audio_time_and_uses_beat_grid_for_tempo():
    chunks = [
        {"type": "start", "index": 1, "pitch": 52, "start_time": 0.77, "instrument": "acoustic_guitar"},
        {"type": "start", "index": 2, "pitch": 45, "start_time": 0.80, "instrument": "electric_bass"},
        {"type": "end", "start_event_index": 1, "end_time": 2.0},
        {"type": "end", "start_event_index": 2, "end_time": 1.1},
        {"type": "transcription_complete", "beat_grid": {"bpm": 96.25, "first_downbeat": 0.6}},
    ]
    result = decode_muscriptor(["data: " + json.dumps(chunk) for chunk in chunks], GUITARS, "guitar", 1.5)
    assert result.bpm == 96
    assert len(result.notes) == 1
    assert (result.notes[0].start, result.notes[0].end) == (0.77, 1.5)


def test_incomplete_stream_reports_error():
    with pytest.raises(ProviderError, match="sin completar"):
        decode_muscriptor([], GUITARS, "guitar", 3)


def test_gradio_output_cannot_redirect_download_or_token_to_another_host():
    endpoint = GradioEndpoint("https://example.test", "Test")
    assert endpoint.output_url({"url": "/gradio_api/file=sample.wav"}) == (
        "https://example.test/gradio_api/file=sample.wav"
    )
    with pytest.raises(ProviderError):
        endpoint.output_url({"url": "https://other.example/file.wav"})


def test_separator_times_out_even_with_an_open_request(tmp_path, monkeypatch):
    source = tmp_path / "source.mp3"
    source.write_bytes(b"mp3")
    client = httpx.AsyncClient

    async def stalled(_request):
        await asyncio.sleep(10)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(stalled), **kwargs))
    with pytest.raises(ProviderError, match="tardó demasiado") as exception:
        DemucsSix("https://example.test").separate(source, "guitar", tmp_path / "stem", timeout=0.1)
    assert exception.value.retryable


def test_retro_advances_to_stem_and_requests_remote_cleanup(tmp_path, monkeypatch):
    source, stem = tmp_path / "source.mp3", tmp_path / "stem"
    source.write_bytes(b"mp3")
    client = httpx.AsyncClient
    requested = []
    responses = {
        ("POST", "/api/jobs"): httpx.Response(200, json={"job_id": "job-1"}),
        ("GET", "/api/jobs/job-1"): httpx.Response(200, json={"status": "completed"}),
        ("GET", "/api/jobs/job-1/stems/guitar"): httpx.Response(200, content=b"stem"),
        ("DELETE", "/api/jobs/job-1"): httpx.Response(200),
    }

    async def remote(request):
        key = request.method, request.url.path
        requested.append(key)
        return responses[key]

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(remote), **kwargs))
    RetroStems("https://example.test").separate(source, "guitar", stem)
    assert stem.read_bytes() == b"stem"
    assert requested == list(responses)
