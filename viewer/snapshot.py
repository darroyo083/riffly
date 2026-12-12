"""Build a read-only snapshot of saved scores from the local Riffly instance."""
import json
from pathlib import Path
import re
from urllib.request import urlopen
from uuid import UUID


def fetch(suffix=""):
    with urlopen("http://127.0.0.1:8087/api/jobs" + suffix, timeout=15) as response:
        return json.load(response)


def score(draft):
    keys = ("start", "end", "string", "fret", "bend", "techniques")
    notes = [{k: n[k] for k in keys if k in n} for n in draft["notes"]]
    result = {"bpm": draft["bpm"], "notes": notes}
    if settings := draft.get("fingering"):
        result["fingering"] = {k: settings[k] for k in ("instrument", "tuning", "mode")}
    return result


def snapshot():
    library = []
    jobs = sorted(fetch(), key=lambda item: (item["revision"], item["created"]), reverse=True)
    for job in jobs:
        if job["status"] != "ready" or (job.get("duration") or 0) < 60:
            continue
        saved = fetch("/" + str(UUID(job["id"])))
        title = re.sub(r"\s*[\[(［]official music video[\])］]", "", Path(saved["name"]).stem, flags=re.I)
        library.append({
            "title": title + (" · Editada" if saved["revision"] else ""),
            "duration": saved["duration"], "track": saved["track"],
            "score": score(saved["score"]),
            "parts": [score(part) for part in saved.get("parts") or []],
        })
    if not library:
        raise ValueError("No hay tablaturas completas")
    return library


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / ".lab/viewer/dist/scores.json"
    songs = snapshot()
    target.write_text(json.dumps(songs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(songs), "tablaturas")
