import io
import shutil
import time
import wave
from threading import Event

from fastapi.testclient import TestClient

from backend.riffly.main import create_app
from backend.riffly.music import Detection
from backend.riffly.providers import ProviderError, RemoteProviders, Transcription


class FixtureTranscriber:
    name = "Fixture de prueba"

    def transcribe(self, audio, track, duration):
        assert audio.is_file()
        return Transcription([Detection(start=0.1, end=0.4, pitch=40, confidence=1)], 98)


class FixtureSeparator:
    name = "Fixture de separación"
    stems = ("bass",)

    def separate(self, audio, stem, destination, *, timeout=90):
        assert stem == "bass"
        shutil.copyfile(audio, destination)


def fixture_audio():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 8000)
    return buffer.getvalue()


def finish(client, job_id):
    for _ in range(160):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"ready", "failed"}:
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
        assert job["transcribed_by"] == FixtureTranscriber.name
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
        import sqlite3
        import json
        with sqlite3.connect(tmp_path / "jobs.sqlite3") as db:
            [(rev, before, after)] = db.execute("SELECT revision, before_score, after_score FROM manual_references")
            assert rev == 1
            assert json.loads(before)["notes"] == job["score"]["notes"]
            assert json.loads(after)["notes"] == persisted["score"]["notes"]
        assert persisted["revision"] == 1
        assert persisted["score"]["notes"][0]["fret"] == 3
        [history] = restarted.get("/api/jobs").json()
        assert history["transcribed_by"] == FixtureTranscriber.name
        assert history["isolated_by"] == FixtureSeparator.name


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

        def separate(self, audio, stem, destination, *, timeout=90):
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


def test_fallback_uses_compatible_providers_before_retrying_transient_failure(tmp_path):
    attempts = []

    class Primary(FixtureSeparator):
        name = "Primario"

        def separate(self, audio, stem, destination, *, timeout):
            attempts.append((self.name, timeout))
            if len(attempts) == 1:
                raise ProviderError("Agotado", retryable=True)
            super().separate(audio, stem, destination)

    class Backup(Primary):
        name = "Suplente"

        def separate(self, audio, stem, destination, *, timeout):
            attempts.append((self.name, timeout))
            destination.write_bytes(b"not audio")

    providers = RemoteProviders(FixtureTranscriber(), Primary(), (Backup(),), separation_timeout=5,
                                separation_budget=7, separation_retry_delay=0)
    with TestClient(create_app(tmp_path, providers)) as client:
        submitted = client.post("/api/jobs", files={"audio": ("mix.wav", fixture_audio())},
                                data={"track": "bass", "separate": "true"}).json()
        job = finish(client, submitted["id"])
        assert job["status"] == "ready"
        assert job["has_isolated"] and job["isolated_by"] == "Primario"
        assert job["elapsed"] > 0
        assert [name for name, _ in attempts] == ["Primario", "Suplente", "Primario"]
        assert 0 < attempts[0][1] <= 3.5


def test_exhausted_separators_transcribe_original_without_exposing_a_stem(tmp_path):
    attempts, transcription = [], []

    class Unavailable(FixtureSeparator):
        def separate(self, audio, stem, destination, *, timeout):
            attempts.append(self.name)
            raise ProviderError("Cuota agotada")

    class MuScriptor(FixtureTranscriber):
        name = "MuScriptor"

        def transcribe(self, audio, track, duration):
            transcription.append(audio.name)
            return super().transcribe(audio, track, duration)

    primary, backup = Unavailable(), Unavailable()
    primary.name, backup.name = "Primario", "Suplente"
    providers = RemoteProviders(None, primary, (backup,), original_transcription=MuScriptor())
    with TestClient(create_app(tmp_path, providers)) as client:
        submitted = client.post("/api/jobs", files={"audio": ("mix.wav", fixture_audio())},
                                data={"track": "bass", "separate": "true"}).json()
        job = finish(client, submitted["id"])
        assert job["status"] == "ready"
        assert not job["has_isolated"]
        assert "audio original" in job["warning"]
        assert attempts == ["Primario", "Suplente"]
        assert transcription == ["source.wav"]
        assert client.get(f"/api/jobs/{job['id']}/audio/original").status_code == 200
        assert client.get(f"/api/jobs/{job['id']}/audio/isolated").status_code == 404


def test_delete_rejects_active_work_and_removes_failed_audio(tmp_path):
    entered, finish_attempt = Event(), Event()

    class Failing(FixtureTranscriber):
        def transcribe(self, audio, track, duration):
            entered.set()
            finish_attempt.wait(3)
            raise ProviderError("Falló la detección")

    with TestClient(create_app(tmp_path, RemoteProviders(Failing(), None))) as client:
        submitted = client.post("/api/jobs", files={"audio": ("mix.wav", fixture_audio())}).json()
        path = f"/api/jobs/{submitted['id']}"
        try:
            assert entered.wait(3)
            assert client.delete(path).status_code == 409
            assert client.post(f"{path}/retry").status_code == 409
        finally:
            finish_attempt.set()
        job = finish(client, submitted["id"])
        assert job["status"] == "failed"
        assert client.delete(path).status_code == 204
        assert not (tmp_path / submitted["id"]).exists()
        assert client.get("/api/jobs").json() == []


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
        assert job["score"]["out_of_range_notes"] == 1
        settings = {"mode": "rhythm", "instrument": "acoustic", "tuning": [64, 59, 55, 50, 45, 38]}
        regen = {"settings": settings, "source": "original", "revision": 0}
        result = client.post(url + "/fingering", json=regen)
        assert result.status_code == 200, result.text
        score = result.json()
        assert score["bpm"] == 124
        assert score["unplaced_notes"] == 0
        assert score["out_of_range_notes"] == 0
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


def test_model_reporting():
    from backend.riffly.ensemble import has_coverage
    from backend.riffly.local_transcription import model_report
    assert has_coverage(range(10), range(7))
    assert not has_coverage(range(10), range(6))
    assert model_report({}, "") == ("Dettato · local", "")
    label, warning = model_report({"used_tabcnn": True, "coverage": [100, 69, False]}, "large")
    assert "TabCNN" in label and "descartado" in label and "MuScriptor Large" in label
    assert "69/100" in warning and "No se aplicó" in warning
    label, warning = model_report({"coverage": [100, 70, True]}, "strict")
    assert "sin cambios" in label and not warning


def test_consensus_notice_and_manual_reference_lifecycle(tmp_path):
    import json
    import sqlite3

    class Reported(FixtureTranscriber):
        def transcribe(self, audio, track, duration):
            return Transcription([Detection(start=.1, end=.4, pitch=55)], 120,
                                 model_report="Dettato · YourMT3+ (descartado)",
                                 coverage_warning="No se aplicó el consenso.")

    app = create_app(tmp_path, RemoteProviders(Reported(), None))
    with TestClient(app) as client, sqlite3.connect(tmp_path / "jobs.sqlite3") as db:
        job_id = client.post("/api/jobs", files={"audio": ("sample.wav", fixture_audio())}).json()["id"]
        job = finish(client, job_id)
        assert "descartado" in job["transcribed_by"]
        assert "No se aplicó el consenso." in job["warning"]
        url = f"/api/jobs/{job_id}"
        regenerated = job["score"] | {"notes": [job["score"]["notes"][0] | {"string": 3, "fret": 0}]}
        assert client.patch(url + "/score", json=regenerated | {"revision": 0, "regenerated": regenerated}).is_success
        assert not db.execute("SELECT * FROM manual_references").fetchall()
        assert client.patch(url + "/score", json=regenerated | {"revision": 1, "notes": []}).is_success
        [(before, after)] = db.execute("SELECT before_score, after_score FROM manual_references")
        assert json.loads(before)["notes"] == regenerated["notes"]
        assert json.loads(after)["notes"] == []
        assert client.delete(url).is_success
        assert not db.execute("SELECT * FROM manual_references").fetchall()


def test_metal_profile_never_imports_external_audio(tmp_path):
    app=create_app(tmp_path,RemoteProviders(FixtureTranscriber(),FixtureSeparator()))
    with TestClient(app) as client:
        denied=client.post('/api/youtube/jobs',json={'url':'https://youtu.be/AbCdEf_123-','profile':'metal'})
        assert denied.status_code==422
        assert 'archivo local' in denied.json()['detail']
        unavailable=client.post('/api/jobs',data={'profile':'metal'},files={'audio':('fixture.wav',fixture_audio(),'audio/wav')})
        assert unavailable.status_code==422

def test_saved_low_register_diagnostic_is_read_only(tmp_path, monkeypatch):
    import json, sqlite3
    from backend.riffly import tuning
    class GuitarSeparator(FixtureSeparator):
        stems = ("guitar",)
        def separate(self, audio, stem, destination, *, timeout=90):
            shutil.copyfile(audio,destination)
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), GuitarSeparator()))
    with TestClient(app) as client:
        j = client.post("/api/jobs",files={"audio":("riff.wav",fixture_audio(),"audio/wav")},
                        data={"track":"guitar","separate":"true"}).json()
        job=finish(client,j["id"]);assert job["status"]=="ready"
        assert client.get(f"/api/jobs/{j['id']}/tuning-suggestions").json()=={"low_register_pitch":None}
        score=job["score"];score["out_of_range_notes"]=10
        with sqlite3.connect(tmp_path/"jobs.sqlite3") as db:
            db.execute("UPDATE jobs SET score=? WHERE id=?",(json.dumps(score),j["id"]))
        def diagnostic(events,audio,settings):
            assert audio.name=="guitar.wav" and audio.is_file()
            return 33
        monkeypatch.setattr(tuning,"suspected_low_pitch",diagnostic)
        assert client.get(f"/api/jobs/{j['id']}/tuning-suggestions").json()=={"low_register_pitch":33}
        after=client.get(f"/api/jobs/{j['id']}").json()
        assert after["revision"]==job["revision"]
        assert after["score"]==score


def test_robust_profile_requires_local_audio_and_checkpoint(tmp_path):
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))
    with TestClient(app) as client:
        caps = client.get('/api/capabilities').json()
        assert caps['metal_robust_ready'] is False
        denied = client.post('/api/youtube/jobs', json={'url': 'https://youtu.be/AbCdEf_123-', 'profile': 'metal-robust'})
        assert denied.status_code == 422 and 'archivo local' in denied.json()['detail']
        denied = client.post('/api/jobs', data={'profile': 'metal-robust'}, files={'audio': ('fixture.wav', fixture_audio(), 'audio/wav')})
        assert denied.status_code == 422


def test_verified_profile_is_local_only_and_requires_bundle(tmp_path):
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))
    with TestClient(app) as client:
        assert client.get('/api/capabilities').json()['metal_verified_ready'] is False
        denied = client.post('/api/youtube/jobs', json={'url': 'https://youtu.be/AbCdEf_123-', 'profile': 'metal-verified'})
        assert denied.status_code == 422 and 'archivo local' in denied.json()['detail']
        denied = client.post('/api/jobs', data={'profile': 'metal-verified'}, files={'audio': ('fixture.wav', fixture_audio(), 'audio/wav')})
        assert denied.status_code == 422


def test_attack_review_is_read_only_and_respects_revision(tmp_path):
    app = create_app(tmp_path, RemoteProviders(FixtureTranscriber(), FixtureSeparator()))
    with TestClient(app) as c:
        j=c.post("/api/jobs",files={"audio":("fixture.wav",fixture_audio(),"audio/wav")}).json()
        original=finish(c,j["id"])
        assert original["status"]=="ready"
        draft=original["score"] | {"notes":[original["score"]["notes"][0] | {"fret":original["score"]["notes"][0]["fret"]+2}]}
        res=c.post(f"/api/jobs/{j['id']}/attack-review",json={"revision":original["revision"],"draft":draft})
        assert res.status_code==200,res.text
        assert res.json()["added"]==1 and res.json()["omitted"]==1
        after=c.get(f"/api/jobs/{j['id']}").json()
        assert after["score"]==original["score"] and after["revision"]==original["revision"]
        assert c.post(f"/api/jobs/{j['id']}/attack-review",json={"revision":original["revision"]+1}).status_code==409
