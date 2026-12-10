import io

import httpx
import pretty_midi
import pytest

from backend.riffly.hosted_mvsep import MVSepSeparator, MVSepTranscriber
from backend.riffly.providers import ProviderError


def fake_mvsep(*, premium=0, minutes=0, url=None, timeout_after_submit=False, midi=False):
    calls = []
    output = url or ("https://de2.mvsep.com/storage/processed/t/test.mid" if midi else
                     "https://de2.mvsep.com/storage/processed/t/test.wav")
    if midi:
        song = pretty_midi.PrettyMIDI()
        for program, pitch in [(24, 64), (0, 60)]:
            inst = pretty_midi.Instrument(program)
            inst.notes.append(pretty_midi.Note(90, pitch, 0.1, 0.4))
            song.instruments.append(inst)
        buffer = io.BytesIO()
        song.write(buffer)
        content = buffer.getvalue()
    else:
        content = b"example audio bytes; integration checks WAV through FFmpeg"

    def handler(req):
        calls.append(req.url.path)
        if req.url.path == "/api/app/user":
            assert req.url.params["api_token"] == "secret"
            return httpx.Response(200, json={"success": True, "data": {
                "premium_enabled": premium, "premium_minutes": minutes}})
        if req.url.path == "/api/separation/create":
            assert 'name="is_demo"\r\n\r\n0' in req.content.decode()
            assert ('147' if midi else '31') in req.content.decode()
            if timeout_after_submit:
                raise httpx.ReadTimeout("unstable", request=req)
            return httpx.Response(200, json={"success": True, "data": {"hash": "some-job-hash"}})
        if req.url.path == "/api/separation/get":
            assert req.url.params["hash"] == "some-job-hash"
            assert "api_token" not in req.url.params
            return httpx.Response(200, json={"success": True, "status": "done", "data": {
                "files": [{"type": "Mixture" if midi else "Guitar", "url": output}]}})
        assert req.url.host == "de2.mvsep.com" and "api_token" not in req.url.params
        return httpx.Response(200, content=content)

    return calls, httpx.MockTransport(handler)


def test_separation_reads_real_file_schema(tmp_path):
    src, dest = tmp_path / "source.wav", tmp_path / "stem.wav"
    src.write_bytes(b"synthetic test source")
    calls, transport = fake_mvsep()
    MVSepSeparator("secret", transport=transport).separate(src, "guitar", dest)
    assert dest.stat().st_size > 0
    assert calls == ["/api/app/user", "/api/separation/create", "/api/separation/get",
                     "/storage/processed/t/test.wav"]


def test_transcription_selects_labelled_guitar_from_mixture(tmp_path):
    src = tmp_path / "source.wav"
    src.write_bytes(b"synthetic test source")
    _, transport = fake_mvsep(midi=True)
    data = MVSepTranscriber("secret", transport=transport).transcribe(src, "guitar", 1)
    assert [n.pitch for n in data.notes] == [64]


@pytest.mark.parametrize("premium,minutes", [(1, 0), (0, 60), (None, None)])
def test_fail_closed_before_upload(tmp_path, premium, minutes):
    src = tmp_path / "source.wav"
    src.write_bytes(b"synthetic test source")
    calls, transport = fake_mvsep(premium=premium, minutes=minutes)
    with pytest.raises(ProviderError, match="sin créditos"):
        MVSepSeparator("secret", transport=transport).separate(src, "guitar", tmp_path / "stem")
    assert calls == ["/api/app/user"]


def test_foreign_download_and_ambiguous_submission_are_not_retried(tmp_path):
    src = tmp_path / "source.wav"
    src.write_bytes(b"synthetic test source")
    for args in ({"url": "https://evil.example/storage/processed/t/test.wav"}, {"timeout_after_submit": True}):
        calls, transport = fake_mvsep(**args)
        with pytest.raises(ProviderError) as caught:
            MVSepSeparator("secret", transport=transport).separate(src, "guitar", tmp_path / "stem")
        assert not caught.value.retryable
        assert calls.count("/api/separation/create") == 1
        assert not any(path.endswith(".wav") for path in calls)
