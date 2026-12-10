import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

STAGES = {
    "queued": 0, "decoding": 8, "separating": 25, "detecting": 65,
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
                    duration REAL, score TEXT, error TEXT, warning TEXT,
                    revision INTEGER NOT NULL DEFAULT 0
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            if "warning" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN warning TEXT")
            db.execute("UPDATE jobs SET status='queued' WHERE status IN "
                       "('decoding','separating','detecting','arranging')")

    @staticmethod
    def serialize(row):
        if row is None:
            return None
        job = dict(row)
        job["score"] = json.loads(job["score"]) if job["score"] is not None else None
        job["separate"] = bool(job["separate"])
        job["progress"] = STAGES[job["status"]]
        return job

    def create(self, job):
        with self.connection() as db:
            db.execute("INSERT INTO jobs(id,name,extension,track,separate,bpm,created) "
                       "VALUES (:id,:name,:extension,:track,:separate,:bpm,:created)", job)
        return self.get(job["id"])

    def get(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list(self):
        with self.connection() as db:
            rows = db.execute("SELECT id,name,track,separate,bpm,created,status,duration,error,warning,revision,"
                              "NULL AS score FROM jobs ORDER BY created DESC LIMIT 50")
            return [self.serialize(row) for row in rows]

    def claim(self):
        with self.connection() as db:
            row = db.execute("""
                UPDATE jobs SET status='decoding'
                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1)
                RETURNING *
            """).fetchone()
            return self.serialize(row)

    def set_stage(self, job_id, stage, *, duration=None, score=None, error=None, warning=None):
        with self.connection() as db:
            bpm = json.loads(score)["bpm"] if score is not None else None
            db.execute("UPDATE jobs SET status=?,duration=?,score=?,error=?,warning=?,bpm=COALESCE(?,bpm) WHERE id=?",
                       (stage, duration, score, error, warning, bpm, job_id))

    def save(self, job_id, revision, score):
        with self.connection() as db:
            updated = db.execute(
                "UPDATE jobs SET score=?,bpm=?,revision=revision+1 WHERE id=? AND revision=? AND status='ready'",
                (score.model_dump_json(), score.bpm, job_id, revision),
            )
            if updated.rowcount:
                return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
            return None
