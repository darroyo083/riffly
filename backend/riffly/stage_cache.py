"""Private, per-job checkpoints; deletion of a job also deletes its audio caches."""
import hashlib
import json
from pathlib import Path
from uuid import uuid4

CACHE_VERSION = 1
JSON_LIMIT = 16 * 1024 * 1024


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def key(*parts) -> str:
    blob = json.dumps([CACHE_VERSION, *parts], separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


def checkpoint_path(folder: Path, namespace: str, cache_key: str, suffix: str) -> Path:
    return folder / f".{namespace}-{cache_key}{suffix}"


def temp_path(target: Path) -> Path:
    return target.with_name(f".{uuid4().hex}{target.suffix}")


def load(path: Path):
    try:
        if path.stat().st_size <= JSON_LIMIT:
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return None


def save(path: Path, payload):
    tmp = temp_path(path)
    try:
        tmp.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
