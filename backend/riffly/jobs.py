import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

STAGES = {
    "queued": 0, "importing": 4, "decoding": 8, "separating": 25, "detecting": 65,
    "arranging": 90, "ready": 100, "failed": 0, "cancelling": 0, "cancelled": 0,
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
            for name, datatype in {
                "provider": "TEXT NOT NULL DEFAULT 'auto'", "provider_event": "TEXT",
                "separator_used": "TEXT", "started": "REAL", "finished": "REAL", "retries": "INTEGER NOT NULL DEFAULT 0",
                "provider_retries": "INTEGER NOT NULL DEFAULT 0", "has_isolated": "INTEGER",
            }.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {datatype}")
            db.execute("DROP INDEX IF EXISTS active_imports")
            db.execute("CREATE UNIQUE INDEX active_imports ON jobs(cache_key) "
                       "WHERE cache_key IS NOT NULL AND status NOT IN ('failed','cancelled','cancelling')")
            db.execute("UPDATE jobs SET status='cancelled',finished=? WHERE status='cancelling'", (time.time(),))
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
        if job.get("provider_event"):
            job["provider_event"] = json.loads(job["provider_event"])
        if job.get("has_isolated") is not None:
            job["has_isolated"] = bool(job["has_isolated"])
        started, finished = job.get("started"), job.get("finished")
        job["elapsed"] = max(0, (finished if finished is not None else time.time()) - started) if started else 0
        job["progress"] = STAGES[job["status"]]
        return job

    def create(self, job):
        with self.connection() as db:
            db.execute("INSERT INTO jobs(id,name,extension,track,separate,bpm,created,provider) "
                       "VALUES (:id,:name,:extension,:track,:separate,:bpm,:created,:provider)", {"provider": "auto"} | job)
        return self.get(job["id"])

    def create_import(self, job):
        with self.connection() as db:
            row = db.execute("""
                INSERT INTO jobs(id,name,extension,track,separate,bpm,created,origin,cache_key,provider)
                VALUES (:id,:name,:extension,:track,:separate,:bpm,:created,:origin,:cache_key,:provider)
                ON CONFLICT DO NOTHING RETURNING *
            """, {"provider": "auto"} | job).fetchone()
            if row:
                return self.serialize(row) | {"reused": False}
            existing = db.execute("SELECT * FROM jobs WHERE cache_key=? AND status NOT IN ('failed','cancelled','cancelling')",
                                  (job["cache_key"],)).fetchone()
            return self.serialize(existing) | {"reused": True}

    def get(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list(self, limit=50, offset=0):
        with self.connection() as db:
            rows = db.execute(
                "SELECT id,name,track,separate,bpm,created,status,duration,error,warning,revision,origin,"
                "provider,provider_event,separator_used,started,finished,retries,provider_retries,has_isolated,NULL AS score "
                "FROM jobs ORDER BY created DESC,id DESC LIMIT ? OFFSET ?", (limit, offset),
            )
            return [self.serialize(row) for row in rows]

    def previous_imports(self, origin, except_id):
        # The same authorised clip can be reused across tracks or tempo settings,
        # without retaining an extra, orphaned copy after its jobs are deleted.
        with self.connection() as db:
            return [row["id"] for row in db.execute(
                "SELECT id FROM jobs WHERE origin=? AND id<>? ORDER BY created DESC",
                (json.dumps(origin), except_id),
            )]

    def count(self):
        with self.connection() as db:
            return db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    def cancel(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute(
                "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancelling' END, "
                "finished=CASE WHEN status='queued' THEN ? ELSE finished END "
                "WHERE id=? AND status IN ('queued','importing','decoding','separating','detecting','arranging','cancelling') "
                "RETURNING *", (time.time(), job_id),
            ).fetchone())

    def finalize_cancel(self, job_id):
        with self.connection() as db:
            db.execute("UPDATE jobs SET status='cancelled',finished=? WHERE id=? AND status='cancelling'",
                       (time.time(), job_id))

    def cancellation_requested(self, job_id):
        with self.connection() as db:
            row = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            return row is None or row["status"] in {"cancelling", "cancelled"}

    def retry(self, job_id):
        with self.connection() as db:
            return self.serialize(db.execute(
                "UPDATE jobs SET status='queued', started=NULL, finished=NULL, duration=NULL, score=NULL, "
                "error=NULL,warning=NULL,provider_event=NULL,separator_used=NULL,provider_retries=0,has_isolated=NULL,retries=retries+1 "
                "WHERE id=? AND status IN ('failed','cancelled') RETURNING *", (job_id,),
            ).fetchone())

    def delete(self, job_id):
        with self.connection() as db:
            return db.execute("DELETE FROM jobs WHERE id=? AND status IN ('ready','failed','cancelled')",
                              (job_id,)).rowcount > 0

    def record_provider(self, job_id, event):
        safe = {
            key: value for key, value in event.items()
            if key in {"stage", "provider", "provider_id", "attempt", "outcome", "event", "elapsed_ms",
                       "input_seconds", "requests_today", "estimated_cost_usd"}
            and isinstance(value, (str, int, float))
        }
        outcome = safe.get("outcome", safe.get("event"))
        separator = safe.get("provider") if safe.get("stage") == "separating" and outcome in {"ok", "cache"} else None
        with self.connection() as db:
            db.execute(
                "UPDATE jobs SET provider_event=?,provider_retries=provider_retries+?, "
                "separator_used=COALESCE(?,separator_used) WHERE id=? AND status IN ('separating','detecting')",
                (json.dumps(safe), int(outcome == "retry"), separator, job_id),
            )

    def detections(self, job_id):
        with self.connection() as db:
            row = db.execute("SELECT detections FROM jobs WHERE id=?", (job_id,)).fetchone()
            return row["detections"] if row is not None else None

    def claim(self):
        with self.connection() as db:
            row = db.execute("""
                UPDATE jobs SET status='decoding', started=COALESCE(started, ?)
                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1)
                RETURNING *
            """, (time.time(),)).fetchone()
            return self.serialize(row)

    def set_stage(self, job_id, stage, *, duration=None, score=None, error=None, warning=None,
                  detections=None, has_isolated=None):
        with self.connection() as db:
            bpm = json.loads(score)["bpm"] if score is not None else None
            finished = time.time() if stage in {"ready", "failed"} else None
            return db.execute(
                "UPDATE jobs SET status=?,duration=?,score=?,error=?,warning=?,bpm=COALESCE(?,bpm), "
                "detections=COALESCE(?,detections),finished=?,has_isolated=COALESCE(?,has_isolated) "
                "WHERE id=? AND status IN ('decoding','importing','separating','detecting','arranging')",
                (stage, duration, score, error, warning, bpm, detections, finished, has_isolated, job_id),
            ).rowcount > 0

    def save(self, job_id, revision, score):
        with self.connection() as db:
            updated = db.execute(
                "UPDATE jobs SET score=?,bpm=?,revision=revision+1 WHERE id=? AND revision=? AND status='ready'",
                (score.model_dump_json(), score.bpm, job_id, revision),
            )
            if updated.rowcount:
                return self.serialize(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
            return None
