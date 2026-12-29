"""Replay the balanced note refinement on frozen, local benchmark captures."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from backend.riffly.ensemble import balanced_combination, combine, sectional_combination
from benchmarks.music_precision import load, score_case, summarize


def evaluate(folder):
    scores = defaultdict(list)
    for path in sorted(folder.glob("*.reference.json")):
        name = path.name.removesuffix(".reference.json")
        paths = [folder / f"{name}.{source}.json" for source in ("dettato", "yourmt3", "tabcnn")]
        if not all(p.is_file() for p in paths):
            continue
        reference = load(path)
        baseline, candidate, evidence = [load(p)["notes"] for p in paths]
        for label, method in (("previous", combine), ("balanced", balanced_combination),
                              ("sectional", lambda a, b, t: sectional_combination(a, b, t)[0])):
            scores[label].append(score_case(reference, method(baseline, candidate, evidence), evidence))
    if not scores:
        raise ValueError(f"No hay capturas comparables en {folder}")
    return {name: summarize(rows) for name, rows in scores.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".lab/music-precision"))
    args = parser.parse_args()
    for split in ("development", "holdout", "confirmation"):
        print(json.dumps({split: evaluate(args.root / split)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
