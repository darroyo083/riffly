from fastapi.testclient import TestClient

from backend.riffly.ensemble import combine
from backend.riffly.main import create_app


def note(pitch, start):
    return {"pitch": pitch, "start": start, "end": start + .15}


def test_ensemble_retains_confirmed_octaves_and_repeated_attacks():
    current = [note(52, 0), note(64, 0), note(52, .17), note(59, .5)]
    candidate = [note(52, .01), note(52, .18), note(59, .5)]
    assert combine(current, candidate, [note(64, .02)]) == [
        current[1], candidate[0], candidate[1], candidate[2]]
    assert combine(current, candidate, []) == candidate
    assert combine(current, candidate[:2], []) == current


def test_experimental_profiles_require_local_processing(tmp_path, monkeypatch):
    monkeypatch.delenv("RIFFLY_LOCAL_TRANSCRIBER", raising=False)
    with TestClient(create_app(tmp_path)) as client:
        for profile in ("precision", "multi", "both", "unknown"):
            response = client.post("/api/youtube/jobs", json={"profile": profile, "url": "https://youtu.be/TestVideo01"})
            assert response.status_code == 422
            response = client.post("/api/jobs", data={"profile": profile}, files={"audio": ("test.wav", b"wav")})
            assert response.status_code == 422
        assert client.get("/api/jobs").json() == []
