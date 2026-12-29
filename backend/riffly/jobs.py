import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

STAGES = {
    "queued": 0, "importing": 4, "decoding": 8, "separating": 25, "detecting": 65,
    "arranging": 90, "ready": 100, "failed": 0,
}


class Jobs:
    def __init__(self, root: Path):
        self.root = root

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.root / "jobs.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, extension TEXT NOT NULL,
                    track TEXT NOT NULL, separate INTEGER NOT NULL, bpm INTEGER NOT NULL,
                    created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
                    duration REAL, score TEXT, error TEXT, warning TEXT, detections TEXT,
                    origin TEXT, cache_key TEXT,
                    revision INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS manual_references (
                    job_id TEXT NOT NULL, revision INTEGER NOT NULL, saved_at REAL NOT NULL,
                    isolated_by TEXT, transcribed_by TEXT, before_score TEXT NOT NULL, after_score TEXT NOT NULL,
                    PRIMARY KEY(job_id, revision)
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            if "warning" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN warning TEXT")
            if "detections" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN detections TEXT")
            for name in ("origin", "cache_key", "profile"):
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT")
            for name, kind in (("started", "REAL"), ("finished", "REAL"), ("detail", "TEXT"),
                               ("isolated_by", "TEXT"), ("isolation_model", "TEXT"),
                               ("work_progress", "REAL"), ("eta_at", "REAL"), ("transcribed_by", "TEXT")):
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {kind}")
                    if name == "isolated_by":
                        db.execute("UPDATE jobs SET isolated_by='Separador anterior' WHERE status='ready' AND separate=1")
            db.execute("DROP INDEX IF EXISTS active_imports")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS reusable_imports ON jobs(cache_key) "
                       "WHERE cache_key IS NOT NULL AND status NOT IN ('failed','deleting')")
            db.execute("UPDATE jobs SET status='queued' WHERE status IN "
                       "('importing','decoding','separating','detecting','arranging')")

    @staticmethod
    def serialize(row):
        if row is None:
            return None
        job = dict(row)
        job["profile"] = job.get("profile") or "stable"
        if "origin" in job:
            job["origin"] = json.loads(job["origin"]) if job["origin"] else None
        job.pop("cache_key", None)
        if "detections" in job:
            job["has_detections"] = job.pop("detections") is not None
        job["score"] = json.loads(job["score"]) if job["score"] is not None else None
        job["separate"] = bool(job["separate"])
        job["has_isolated"] = bool(job.get("isolated_by"))
        start = job.get("started")
        job["elapsed"] = max(0, (job.get("finished") or time.time()) - start) if start is not None else None
        measured = job.pop("work_progress", None)
        job["progress"] = measured if measured is not None else STAGES[job["status"]]
        eta = job.pop("eta_at", None)
        job["eta"] = eta - time.time() if eta is not None and eta > time.time() else None
        return job

    def create(self, job):
        with self.connection() as db:
            db.execute("INSERT INTO jobs(id,name,extension,track,separate,bpm,created,isolation_model,profile) "
                       "VALUES (:id,:name,:extension,:track,:separate,:bpm,:created,:isolation_model,:profile)",
                       {"isolation_model": None, "profile": "stable"} | job)
        return self.get(job["id"])

    def create_import(self, job):
        with self.connection() as db:
            row = db.execute("""
                INSERT INTO jobs(id,name,extension,track,separate,bpm,created,origin,cache_key,isolation_model,profile)
                VALUES (:id,:name,:extension,:track,:separate,:bpm,:created,:origin,:cache_key,:isolation_model,:profile)
                ON CONFLICT DO NOTHING RETURNING *
            """, {"isolation_model": None, "profile": "stable"} | job).fetchone()
            if row:
                return self.serialize(row) | {"reused": False}
            existing = db.execute("SELECT * FROM jobs WHERE cache_key=? AND status NOT IN ('failed','deleting')",
                                  (job["cache_key"],)).fetchone()
            return self.serialize(existing) | {"reused": True}

    def get(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute("SELECT * FROM jobs WHERE id=? AND status <> 'deleting'", (job_id,)).fetchone())

    def list(self):
        with self.connection() as db:
            rows = db.execute("SELECT id,name,track,separate,bpm,created,status,duration,error,warning,revision,origin,"
                              "started,finished,detail,isolated_by,isolation_model,profile,work_progress,eta_at,transcribed_by,"
                              "NULL AS score FROM jobs "
                              "WHERE status <> 'deleting' ORDER BY created DESC")
            return [self.serialize(row) for row in rows]

    def detections(self, job_id):
        with self.connection() as db:
            row = db.execute("SELECT detections FROM jobs WHERE id=?", (job_id,)).fetchone()
            return row["detections"] if row is not None else None

    def matching_imports(self, origin, excluding):
        with self.connection() as db:
            return [row["id"] for row in db.execute("""
                SELECT id FROM jobs WHERE id<>? AND status IN ('ready', 'failed')
                AND json_extract(origin, '$.video_id')=? AND json_extract(origin, '$.start')=?
                AND json_extract(origin, '$.end')=? ORDER BY created DESC
            """, (excluding, origin["video_id"], origin["start"], origin["end"]))]

    def claim(self):
        with self.connection() as db:
            row = db.execute("""
                UPDATE jobs SET status='decoding',started=?,finished=NULL,detail=NULL,work_progress=NULL,eta_at=NULL
                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1)
                RETURNING *
            """, (time.time(),)).fetchone()
            return self.serialize(row)

    def set_stage(self, job_id, stage, *, duration=None, score=None, error=None, warning=None,
                  detections=None, detail=None, isolated_by=None, work_progress=None, eta=None, transcribed_by=None):
        with self.connection() as db:
            bpm = json.loads(score)["bpm"] if score is not None else None
            finished = time.time() if stage in {"ready", "failed"} else None
            db.execute("UPDATE jobs SET status=?,duration=?,score=?,error=?,warning=COALESCE(?,warning),"
                       "bpm=COALESCE(?,bpm),detections=COALESCE(?,detections),detail=?,finished=?,isolated_by=?,"
                       "work_progress=?,eta_at=?,transcribed_by=? WHERE id=?",
                       (stage, duration, score, error, warning, bpm, detections, detail, finished, isolated_by,
                        work_progress, time.time() + eta if eta is not None else None, transcribed_by, job_id))

    def retry(self, job_id, cache_key=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE id=? AND status <> 'deleting'", (job_id,)).fetchone()
            if row is None:
                return "missing", None
            if row["status"] != "failed":
                return "busy", None
            cache_key = cache_key or row["cache_key"]
            if cache_key:
                existing = db.execute("SELECT * FROM jobs WHERE cache_key=? AND status NOT IN ('failed','deleting')",
                                      (cache_key,)).fetchone()
                if existing:
                    return "reused", self.serialize(existing)
            queued = db.execute("""
                UPDATE jobs SET status='queued', started=NULL, finished=NULL, error=NULL, warning=NULL, detail=NULL,
                                duration=NULL, score=NULL, isolated_by=NULL, cache_key=?,work_progress=NULL,eta_at=NULL
                WHERE id=? RETURNING *
            """, (cache_key, job_id)).fetchone()
            return "queued", self.serialize(queued)

    def mark_deleting(self, job_id):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                return "missing"
            if row["status"] not in {"ready", "failed", "deleting"}:
                return "busy"
            db.execute("UPDATE jobs SET status='deleting' WHERE id=?", (job_id,))
            return "deleting"

    def deletions(self):
        with self.connection() as db:
            return [row["id"] for row in db.execute("SELECT id FROM jobs WHERE status='deleting'")]

    def finish_delete(self, job_id):
        with self.connection() as db:
            if db.execute("DELETE FROM jobs WHERE id=? AND status='deleting'", (job_id,)).rowcount:
                db.execute("DELETE FROM manual_references WHERE job_id=?", (job_id,))

    def save(self, job_id, revision, score, baseline=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT score, isolated_by, transcribed_by FROM jobs WHERE id=?", (job_id,)).fetchone()
            updated = db.execute(
                "UPDATE jobs SET score=?,bpm=?,revision=revision+1 WHERE id=? AND revision=? AND status='ready'",
                (score.model_dump_json(), score.bpm, job_id, revision),
            )
            if updated.rowcount:
                before = baseline.model_dump_json() if baseline is not None else row["score"]
                after = score.model_dump_json()
                if json.loads(before)["notes"] != json.loads(after)["notes"]:
                    db.execute("INSERT INTO manual_references VALUES (?,?,?,?,?,?,?)",
                               (job_id, revision + 1, time.time(), row["isolated_by"], row["transcribed_by"],
                                before, after))
                return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
            return None
