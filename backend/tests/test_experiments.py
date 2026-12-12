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
        for profile in ("precision", "multi", "both", "precision-strict", "precision-medium", "both-large", "unknown"):
            response = client.post("/api/youtube/jobs", json={"profile": profile, "url": "https://youtu.be/TestVideo01"})
            assert response.status_code == 422
            response = client.post("/api/jobs", data={"profile": profile}, files={"audio": ("test.wav", b"wav")})
            assert response.status_code == 422
        assert client.get("/api/jobs").json() == []


def test_consensus_preserves_recoverable_notes_and_requires_independent_attacks():
    from backend.riffly.ensemble import apply_consensus, consensus_indices

    notes = [note(52, 0), note(64, 0), note(52, .08), note(59, .5)]
    evidence = [dict(note(52, .035), string=4, fret=2)]
    data = {"notes": notes, "tab": evidence, "supported": list(consensus_indices(notes, evidence))}
    apply_consensus(data, [note(64, .02)])
    assert data["original_notes"] == notes
    assert [n["pitch"] for n in data["notes"]] == [52, 64]
    assert data["notes"][0]["position_hint"] == [4, 2]
    assert "position_hint" not in notes[0]


def test_empty_consensus_keeps_the_complete_draft():
    from backend.riffly.ensemble import apply_consensus

    notes = [note(52, 0)]
    data = {"notes": notes, "tab": [], "supported": []}
    apply_consensus(data)
    assert data == {"notes": notes}


def test_muscriptor_requires_local_config_and_weights_for_the_requested_size(tmp_path):
    import pytest
    from backend.riffly.local_muscriptor import available, weights

    path = weights(tmp_path, "medium")
    path.parent.mkdir()
    path.touch()
    assert not available(tmp_path, "medium")
    path.with_name("config.json").touch()
    assert available(tmp_path, "medium")
    assert not available(tmp_path, "large")
    with pytest.raises(ValueError):
        weights(tmp_path, "../medium")


def test_low_coverage_fallback_preserves_dettato_even_without_muscriptor_matches():
    from backend.riffly.ensemble import apply_consensus, consensus_indices

    base = [note(52, 0), note(64, .02), note(52, .12)]
    notes = combine(base, [note(52, 0)], [])
    data = {"notes": notes, "tab": [], "supported": list(consensus_indices(notes, base))}
    apply_consensus(data, [note(52, .12)])
    assert data == {"notes": base}
