"""Shared HTTP client for the CLI and MCP server."""

from __future__ import annotations



import argparse

import os

import re

import sqlite3

import subprocess

import time

from pathlib import Path

from urllib.parse import parse_qs, urlsplit

from uuid import UUID



import httpx



ROOT = Path(__file__).resolve().parents[1]

DEFAULT_API = "http://127.0.0.1:8087"

TERMINAL = {"ready", "failed", "error"}

PROFILES = ("stable", "metal", "metal-robust", "metal-verified", "precision", "multi", "both", "precision-balanced", "both-balanced",

            "precision-strict", "both-strict", "precision-medium", "both-medium", "precision-large", "both-large")

TRACKS = ("guitar", "lead", "rhythm", "bass")

META = ("id", "name", "track", "status", "created", "duration", "bpm", "profile", "progress",

        "eta", "error", "warning", "revision", "isolated_by", "isolation_model", "transcribed_by", "origin")





class ControlError(RuntimeError):

    pass





def api_base(value: str) -> str:

    try:

        u = urlsplit(value)

        port = u.port

    except ValueError as exc:

        raise ControlError("Invalid local API URL.") from exc

    if (u.scheme != "http" or u.hostname not in {"127.0.0.1", "localhost"} or u.username is not None

            or u.password is not None or not port or u.path not in {"", "/"} or u.query or u.fragment):

        raise ControlError("API must be an explicit HTTP loopback address and port (no credentials or path).")

    # Avoid DNS resolution and environment proxies, even when localhost is used.

    return f"http://127.0.0.1:{port}"





def youtube_id(value: str) -> str | None:

    """Parse an identifier purely locally. Never contact YouTube."""

    if len(value) > 2048:

        return None

    u = urlsplit(value)

    if u.scheme not in {"https", "http"} or u.username is not None or u.password is not None:

        return None

    host = u.hostname or ""

    if host == "youtu.be":

        candidate = u.path.strip("/")

    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:

        if u.path == "/watch":

            candidates = parse_qs(u.query).get("v", [])

            candidate = candidates[0] if len(candidates) == 1 else ""

        else:

            match = re.fullmatch(r"/(?:shorts|embed|live)/([^/]+)/?", u.path)

            candidate = match[1] if match else ""

    else:

        return None

    return candidate if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate) else None





def job_id(value: str, base: str) -> str:

    try:

        return str(UUID(value))

    except (ValueError, AttributeError):

        pass

    try:

        u = urlsplit(value)

        if api_base(f"{u.scheme}://{u.netloc}") != base:

            raise ControlError("Job link belongs to a different Riffly instance.")

        if u.path in {"", "/"} and u.fragment.startswith("job=") and not u.query:

            return str(UUID(u.fragment[4:]))

        if not u.query and not u.fragment:

            match = re.fullmatch(r"/api/jobs/([^/]+)/?", u.path)

            if match:

                return str(UUID(match[1]))

    except (ValueError, ControlError):

        pass

    raise ControlError("Use a job UUID or a link to this local Riffly job.")





def summary(job: dict, base: str) -> dict:

    result = {k: job[k] for k in META if k in job}

    result["url"] = f"{base}/#job={job['id']}"

    score = job.get("score")

    if isinstance(score, dict):

        result["score_summary"] = {"notes": len(score.get("notes", [])), "bpm": score.get("bpm"),

                                   "fingering": score.get("fingering"), "unplaced_notes": score.get("unplaced_notes"),

                                   "unplaced_techniques": score.get("unplaced_techniques")}

    if "parts" in job:

        result["parts_count"] = len(job["parts"] or [])

    return result





def allowed_roots() -> tuple[Path, ...]:

    configured = os.getenv("RIFFLY_MEDIA_ROOTS")

    roots = configured.split(os.pathsep) if configured else (

        Path.home() / "Documents" / "GuitarProTabs", Path.home() / "Music", Path.home() / "Downloads", ROOT / ".lab")

    resolved = []

    for value in roots:

        if not value:

            continue

        root = Path(value).expanduser()

        if not root.is_absolute() or str(root).startswith(("\\\\", "//")):

            raise ControlError("RIFFLY_MEDIA_ROOTS must contain absolute local directories.")

        root = root.resolve()

        if str(root).startswith(("\\\\", "//")):

            raise ControlError("RIFFLY_MEDIA_ROOTS must not resolve to network directories.")

        resolved.append(root)

    return tuple(resolved)





def local_file(value: str, suffixes: set[str], roots: tuple[Path, ...] | None = None, limit: int = 100 * 1024**2) -> Path:

    try:

        path = Path(value).expanduser()

        if not path.is_absolute() or value.startswith(("\\\\", "//")):

            raise ControlError("Supply an absolute path to a local file, not a network path or URL.")

        path = path.resolve(strict=True)

        if str(path).startswith(("\\\\", "//")):

            raise ControlError("Network paths are not supported.")

        if roots is not None and not any(path.is_relative_to(r) for r in roots):

            raise ControlError("File is outside the configured RIFFLY_MEDIA_ROOTS.")

        if not path.is_file() or path.suffix.lower() not in suffixes:

            raise ControlError("Unsupported file type; expected " + ", ".join(sorted(suffixes)))

        if not 0 < path.stat().st_size <= limit:

            raise ControlError("File is empty or exceeds the size limit.")

        return path

    except (OSError, ValueError, RuntimeError) as exc:

        if isinstance(exc, ControlError):

            raise

        raise ControlError("The local file could not be opened.") from exc





class Client:

    def __init__(self, base: str | None = None, *, roots: tuple[Path, ...] | None = None,

                 link_db: Path | None = None, transport=None):

        self.base = api_base(base or os.getenv("RIFFLY_API", DEFAULT_API))

        self.roots = roots

        self.link_db = link_db if link_db is not None else ROOT / ".lab" / "riffly-control" / "links.sqlite3"

        self.http = httpx.Client(base_url=self.base, timeout=httpx.Timeout(30, connect=3),

                                 follow_redirects=False, trust_env=False, transport=transport)



    def __enter__(self): return self

    def __exit__(self, *_): self.http.close()



    def request(self, method: str, route: str, **kwargs):

        try:

            response = self.http.request(method, route, **kwargs)

        except httpx.RequestError as exc:

            raise ControlError("Riffly is unreachable or timed out. Check the local service. A timed-out submit may have queued; list jobs before retrying.") from exc

        if not response.is_success:

            try:

                detail = response.json().get("detail", "")

            except (ValueError, AttributeError):

                detail = ""

            raise ControlError(f"Riffly HTTP {response.status_code}: {str(detail)[:500]}")

        try:

            return response.json()

        except ValueError as exc:

            raise ControlError("Riffly returned invalid JSON.") from exc



    def health(self): return self.request("GET", "/api/health")

    def capabilities(self): return self.request("GET", "/api/capabilities")

    def jobs(self): return self.request("GET", "/api/jobs")

    def get(self, identifier: str): return self.request("GET", f"/api/jobs/{job_id(identifier, self.base)}")

    def status(self, identifier: str): return summary(self.get(identifier), self.base)



    def list(self, query: str = "", status: str | None = None, limit: int = 25):

        if not 1 <= limit <= 100:

            raise ControlError("Limit must be 1-100.")

        rows = [j for j in self.jobs() if (not status or j.get("status") == status) and query.casefold() in j.get("name", "").casefold()]

        return {"total": len(rows), "jobs": [summary(j, self.base) for j in rows[:limit]]}



    def _links(self, create: bool):

        if not create and not self.link_db.is_file():

            return None

        self.link_db.parent.mkdir(parents=True, exist_ok=True)

        db = sqlite3.connect(self.link_db, timeout=5)

        db.execute("CREATE TABLE IF NOT EXISTS links (instance TEXT, video TEXT, job TEXT, PRIMARY KEY(instance,video,job))")

        return db



    def associate(self, identifier: str, link: str):

        video = youtube_id(link)

        if video is None:

            raise ControlError("Only recognized YouTube video identifiers can be associated; no media is fetched.")

        job = self.get(identifier)

        db = self._links(True)

        try:

            with db:

                db.execute("INSERT OR IGNORE INTO links VALUES (?,?,?)", (self.base, video, job["id"]))

        finally:

            db.close()

        return {"job": summary(job, self.base), "source_link": f"https://www.youtube.com/watch?v={video}"}



    def find(self, link: str):

        try:

            video = youtube_id(link)

        except ValueError as exc:

            raise ControlError("Invalid link.") from exc

        if video:

            known = set()

            db = self._links(False)

            if db is not None:

                try:

                    known = {row[0] for row in db.execute("SELECT job FROM links WHERE instance=? AND video=?", (self.base, video))}

                finally:

                    db.close()

            jobs = [j for j in self.jobs() if j["id"] in known or (j.get("origin") or {}).get("video_id") == video]

            return {"found": bool(jobs), "jobs": [summary(j, self.base) for j in jobs],

                    "message": "Matched existing local jobs." if jobs else "No local job for this link. Supply the corresponding local audio file; no media was fetched."}

        return {"found": True, "jobs": [self.status(link)]}



    def submit(self, path: str, track: str = "guitar", profile: str = "stable", isolation_model: str | None = "bs-roformer-6s",

               bpm: int | None = None, source_link: str | None = None):

        audio = local_file(path, {".wav", ".mp3"}, self.roots)

        if track not in TRACKS or profile not in PROFILES:

            raise ControlError("Unknown instrument or profile.")

        if not isolation_model or not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", isolation_model):

            raise ControlError("Choose a local isolation model. Off-device transcription is disabled here.")

        if bpm is not None and (isinstance(bpm, bool) or not isinstance(bpm, int) or not 40 <= bpm <= 240):

            raise ControlError("BPM must be an integer from 40 to 240.")

        if source_link and not youtube_id(source_link):

            raise ControlError("Invalid source link; no audio will be submitted.")

        capabilities = self.capabilities()

        if not capabilities.get("local_transcriber"):

            raise ControlError("No local transcriber is active; media will not be sent to a remote provider.")

        available = {m['id']: m for m in capabilities.get('local_models', [])}

        stem = 'bass' if track == 'bass' else 'guitar'

        if isolation_model not in available or stem not in available[isolation_model].get('stems', []):

            raise ControlError('Local model is unavailable for this instrument.')

        # The server validates device, track and profile. Streaming multipart avoids loading the entire audio into RAM.

        form = {"track": track, "profile": profile, "separate": "false", "isolation_model": isolation_model}

        if bpm is not None: form["bpm"] = str(bpm)

        with audio.open("rb") as handle:

            job = self.request("POST", "/api/jobs", data=form, files={"audio": (audio.name, handle, "audio/wav" if audio.suffix.lower()==".wav" else "audio/mpeg")})

        result = summary(job, self.base)

        if source_link:

            try:

                self.associate(job["id"], source_link)

            except (ControlError, OSError, sqlite3.Error) as exc:

                result["link_warning"] = f"Job queued but could not associate link: {exc}"

        return result



    def wait(self, identifier: str, seconds: int = 60, interval: float = 2):

        if not 1 <= seconds <= 600 or not .25 <= interval <= 30:

            raise ControlError("Wait 1-600 seconds, interval 0.25-30 seconds.")

        deadline = time.monotonic() + seconds

        identifier = job_id(identifier, self.base)

        while True:

            status = self.status(identifier)

            if status["status"] in TERMINAL:

                return {**status, "timed_out": False}

            left = deadline - time.monotonic()

            if left <= 0:

                return {**status, "timed_out": True}

            time.sleep(min(interval, left))



    def benchmark(self, identifier: str, reference_path: str, anchors: list[str] | None = None,

                  tracks: list[int] | None = None, tolerance_ms: float = 50., estimate_alignment: bool = False, reference_tuning: bool = False, fingering_mode: str = "auto", fingering_source: str = "original"):

        from benchmarks.compare_gp import reference, align, merge_unisons, compare, from_score, parse_anchor

        import hashlib

        path = local_file(reference_path, {".gp", ".gp3", ".gp4", ".gp5", ".gpx", ".musicxml", ".xml"}, self.roots, 20 * 1024**2)

        if not 0 < tolerance_ms <= 200:

            raise ControlError("Tolerance must be greater than 0 and at most 200 ms.")

        if tracks and (len(tracks) > 32 or any(t < 0 for t in tracks)):

            raise ControlError("Invalid track indices.")

        job = self.get(identifier)

        if job.get("status") != "ready" or not job.get("score"):

            raise ControlError("The transcription is not ready.")

        try:

            parsed = [parse_anchor(a) for a in (anchors or [])]

        except argparse.ArgumentTypeError as exc:

            raise ControlError(str(exc)) from exc

        if not (job["score"].get("fingering") or {}).get("tuning"):

            raise ControlError("This score lacks a recorded tuning. Set its tuning in the editor before benchmarking.")

        try:

            ref = reference(path, tracks or [])

        except subprocess.TimeoutExpired as exc:

            raise ControlError("Reference parsing exceeded 60 seconds.") from exc

        except subprocess.CalledProcessError as exc:

            raise ControlError("Reference cannot be parsed; check the GP/MusicXML file, guitar track selection and unfolded repeats.") from exc

        merged = merge_unisons(ref["notes"], .020)

        predicted = from_score(job["score"])

        estimated = None

        if estimate_alignment:

            if parsed:

                raise ControlError("Use either fixed anchors or estimated alignment, not both.")

            from benchmarks.auto_alignment import estimate_affine

            estimated = estimate_affine(merged, predicted)

            parsed = estimated["anchors"]

        evaluation_settings = job["score"]["fingering"]

        if reference_tuning:

            if fingering_source not in ('original','draft'):

                raise ControlError('Fingering source must be original or draft.')

            if fingering_mode not in ("auto", "beginner", "authentic", "solo", "rhythm"):

                raise ControlError("Invalid fingering mode.")

            tunings = {tuple(t) for track in ref["tracks"] for t in track.get("tuning", []) if t}

            if len(tunings) != 1:

                raise ControlError("Reference tracks have different tunings; select compatible tracks with --track.")

            tuning = list(next(iter(tunings)))

            evaluation_settings = {"instrument": "bass" if job["track"] == "bass" else "electric", "mode": fingering_mode, "tuning": tuning}

            draft = self.request("POST", f"/api/jobs/{job['id']}/fingering", json={"revision": job["revision"], "source": fingering_source, "settings": evaluation_settings}, timeout=60)

            predicted = from_score(draft)

        expected = align(merged, parsed)

        result = {"job_id": job["id"], "reference_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),

                "reference_duration": ref["duration"], "tracks": ref["tracks"], "anchors": parsed,

                "tolerance_ms": tolerance_ms, "unison_ms": 20, "draft_only": reference_tuning, "evaluation_fingering": evaluation_settings, "fingering_source": fingering_source if reference_tuning else None,

                "metrics": compare(expected, predicted, tolerance_ms/1000)}

        if estimated:

            result["estimated_alignment"] = estimated

            result["odd_pitch_holdout"] = compare([n for n in expected if n["pitch"] % 2 == 1],

                                                   [n for n in predicted if n["pitch"] % 2 == 1], tolerance_ms/1000)

        return result
