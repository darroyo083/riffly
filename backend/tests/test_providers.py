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


def test_rotation_skips_nonzero_cost_and_switches_after_backoff():
    from backend.riffly.provider_rotation import Entry, Policy, Rotation

    class Adapter:
        def __init__(self, name):
            self.name = name

    calls = []
    events = []
    manager = Rotation()
    policy = Policy(backoff=0, cooldown=300)
    entries = [Entry("paid", Adapter("Paid"), policy, cost_micros=100),
               Entry("down", Adapter("Down"), policy),
               Entry("free", Adapter("Free"), policy)]

    def run(adapter):
        calls.append(adapter.name)
        if adapter.name == "Down":
            raise ProviderError("could not connect")
        return "ok"

    result, entry = manager.execute(entries, "separating", run, duration=60, notify=events.append)
    assert (result, entry.id) == ("ok", "free")
    assert calls == ["Down", "Down", "Free"]
    assert {event["outcome"] for event in events} >= {"skipped", "retry", "failed", "ok"}
    manager.execute(entries, "separating", run, duration=60)
    assert calls[-1] == "Free" and calls.count("Down") == 2


def test_rate_limit_and_free_daily_quota_are_honored():
    from backend.riffly.provider_rotation import Entry, Policy, Rotation

    class Adapter:
        name = "Test"

    calls = []
    manager = Rotation()
    first = Entry("first", Adapter(), Policy())
    second = Entry("second", Adapter(), Policy(daily_limit=1))

    def limit(_):
        calls.append(True)
        raise ProviderError("rate limit", retry_after=60)

    with pytest.raises(ProviderError, match="rate limit"):
        manager.execute([first], "separating", limit, duration=10)
    with pytest.raises(ProviderError, match="No hay proveedores"):
        manager.execute([first], "separating", limit, duration=10)
    assert len(calls) == 1
    manager.execute([second], "separating", lambda _: "ok", duration=10)
    with pytest.raises(ProviderError, match="No hay proveedores"):
        manager.execute([second], "separating", lambda _: pytest.fail("quota bypass"), duration=10)


def test_pipeline_uses_original_and_reuses_completed_notes(tmp_path):
    import numpy as np
    import soundfile as sf

    from backend.riffly.music import Detection
    from backend.riffly.pipeline import transcribe
    from backend.riffly.providers import RemoteProviders, Transcription

    class NullSeparator:
        name = "Bad separator"
        stems = ("guitar",)

        def separate(self, audio, stem, output):
            # Neither a successfully decoded stem nor a provider failure may suppress draft output.
            output.write_bytes(b"not audio")

    class GoodTranscriber:
        name = "Mock transcriber"

        def transcribe(self, audio, track, duration):
            calls.append(audio.name)
            return Transcription([Detection(start=0.1, end=0.4, pitch=55, confidence=1)], 120)

    calls = []
    source = tmp_path / "source.wav"
    sf.write(source, np.sin(2 * np.pi * 220 * np.arange(44100) / 44100), 44100)
    job = {"track": "guitar", "separate": True, "bpm": 120, "_provider_event": lambda data: events.append(data)}
    events = []
    providers = RemoteProviders(GoodTranscriber(), NullSeparator())
    first = transcribe(tmp_path, source, job, lambda stage: None, providers)
    second = transcribe(tmp_path, source, job, lambda stage: None, providers)
    assert first == second and first[1].notes
    assert "audio original" in first[2]
    assert calls == ["source.wav"]
    assert any(event["outcome"] == "cache" for event in events)


def test_pipeline_resumes_validated_stem_without_another_upload(tmp_path):
    import shutil
    import numpy as np
    import soundfile as sf

    from backend.riffly.music import Detection
    from backend.riffly.pipeline import AudioError, transcribe
    from backend.riffly.providers import RemoteProviders, Transcription

    class GoodSeparator:
        name = "Good separator"
        stems = ("guitar",)

        def separate(self, audio, stem, output):
            calls.append("separate")
            shutil.copyfile(audio, output)

    class FlakyTranscriber:
        name = "Flaky transcriber"

        def transcribe(self, audio, track, duration):
            calls.append(audio.name)
            if calls.count("guitar.wav") == 1:
                raise ProviderError("transcriber failed")
            return Transcription([Detection(start=0.1, end=0.4, pitch=55, confidence=1)], 120)

    calls = []
    source = tmp_path / "source.wav"
    sf.write(source, np.sin(2 * np.pi * 220 * np.arange(44100) / 44100), 44100)
    job = {"track": "guitar", "separate": True, "bpm": 120}
    providers = RemoteProviders(FlakyTranscriber(), GoodSeparator())
    with pytest.raises(AudioError, match="transcriber failed"):
        transcribe(tmp_path, source, job, lambda stage: None, providers)
    assert transcribe(tmp_path, source, job, lambda stage: None, providers)[1].notes
    assert calls == ["separate", "guitar.wav", "guitar.wav"]


def test_mvsep_requires_explicit_selection_and_free_account_confirmation(monkeypatch):
    from backend.riffly.providers import RemoteProviders

    for key in ("RIFFLY_SEPARATOR", "RIFFLY_TRANSCRIBER", "RIFFLY_SEPARATOR_FALLBACKS",
                "RIFFLY_TRANSCRIBER_FALLBACKS", "RIFFLY_MVSEP_FREE_CONFIRMED"):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("RIFFLY_MVSEP_API_TOKEN", "test-token")
    providers = RemoteProviders.from_env()
    assert [entry["id"] for entry in providers.options()] == ["demucs-six"]
    assert providers.transcribers[0].id == "muscriptor"

    monkeypatch.setenv("RIFFLY_SEPARATOR_FALLBACKS", "mvsep")
    with pytest.raises(ValueError, match="RIFFLY_MVSEP_FREE_CONFIRMED"):
        RemoteProviders.from_env()
    monkeypatch.setenv("RIFFLY_MVSEP_FREE_CONFIRMED", "1")
    monkeypatch.setenv("RIFFLY_TRANSCRIBER_FALLBACKS", "mvsep-basic-pitch")
    providers = RemoteProviders.from_env()
    assert [entry["id"] for entry in providers.options()] == ["demucs-six", "mvsep"]
    assert [entry.id for entry in providers.transcribers] == ["muscriptor", "mvsep-basic-pitch"]
