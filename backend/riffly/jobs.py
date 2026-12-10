import json
import sqlite3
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
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            if "warning" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN warning TEXT")
            if "detections" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN detections TEXT")
            for name in ("origin", "cache_key"):
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_imports ON jobs(cache_key) "
                       "WHERE cache_key IS NOT NULL AND status <> 'failed'")
            db.execute("UPDATE jobs SET status='queued' WHERE status IN "
                       "('importing','decoding','separating','detecting','arranging')")

    @staticmethod
    def serialize(row):
        if row is None:
            return None
        job = dict(row)
        if "origin" in job:
            job["origin"] = json.loads(job["origin"]) if job["origin"] else None
        job.pop("cache_key", None)
        if "detections" in job:
            job["has_detections"] = job.pop("detections") is not None
        job["score"] = json.loads(job["score"]) if job["score"] is not None else None
        job["separate"] = bool(job["separate"])
        job["progress"] = STAGES[job["status"]]
        return job

    def create(self, job):
        with self.connection() as db:
            db.execute("INSERT INTO jobs(id,name,extension,track,separate,bpm,created) "
                       "VALUES (:id,:name,:extension,:track,:separate,:bpm,:created)", job)
        return self.get(job["id"])

    def create_import(self, job):
        with self.connection() as db:
            row = db.execute("""
                INSERT INTO jobs(id,name,extension,track,separate,bpm,created,origin,cache_key)
                VALUES (:id,:name,:extension,:track,:separate,:bpm,:created,:origin,:cache_key)
                ON CONFLICT DO NOTHING RETURNING *
            """, job).fetchone()
            if row:
                return self.serialize(row) | {"reused": False}
            existing = db.execute("SELECT * FROM jobs WHERE cache_key=? AND status <> 'failed'",
                                  (job["cache_key"],)).fetchone()
            return self.serialize(existing) | {"reused": True}

    def get(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list(self):
        with self.connection() as db:
            rows = db.execute("SELECT id,name,track,separate,bpm,created,status,duration,error,warning,revision,origin,"
                              "NULL AS score FROM jobs ORDER BY created DESC LIMIT 50")
            return [self.serialize(row) for row in rows]

    def detections(self, job_id):
        with self.connection() as db:
            row = db.execute("SELECT detections FROM jobs WHERE id=?", (job_id,)).fetchone()
            return row["detections"] if row is not None else None

    def claim(self):
        with self.connection() as db:
            row = db.execute("""
                UPDATE jobs SET status='decoding'
                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1)
                RETURNING *
            """).fetchone()
            return self.serialize(row)

    def set_stage(self, job_id, stage, *, duration=None, score=None, error=None, warning=None,
                  detections=None):
        with self.connection() as db:
            bpm = json.loads(score)["bpm"] if score is not None else None
            db.execute("UPDATE jobs SET status=?,duration=?,score=?,error=?,warning=?,bpm=COALESCE(?,bpm), "
                       "detections=COALESCE(?,detections) WHERE id=?",
                       (stage, duration, score, error, warning, bpm, detections, job_id))

    def save(self, job_id, revision, score):
        with self.connection() as db:
            updated = db.execute(
                "UPDATE jobs SET score=?,bpm=?,revision=revision+1 WHERE id=? AND revision=? AND status='ready'",
                (score.model_dump_json(), score.bpm, job_id, revision),
            )
            if updated.rowcount:
                return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
            return None
