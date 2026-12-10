import json

import pytest

from backend.riffly.providers import GradioEndpoint, GUITARS, ProviderError, decode_muscriptor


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
