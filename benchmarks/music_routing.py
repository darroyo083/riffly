"""Replay a fixed coverage gate for combining Dettato and YourMT3+."""
import argparse
import json
from pathlib import Path

from benchmarks.fingering_compare import match
from benchmarks.music_precision import load

MINIMUM_COVERAGE = 0.70


def route(current, candidate, independent):
    if not candidate or len(candidate) < MINIMUM_COVERAGE * len(current):
        return current, current, "dettato"
    matched = {i for i, _ in match(current, candidate)}
    confirmed = {i for i, _ in match(current, independent)}
    extra = [note for i, note in enumerate(current) if i in confirmed and i not in matched]
    return candidate, candidate + extra, "yourmt3"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    for path in sorted(args.folder.glob("*.dettato.json")):
        name = path.name.removesuffix(".dettato.json")
        current, candidate, independent = [
            load(args.folder / f"{name}.{source}.json")["notes"] for source in ("dettato", "yourmt3", "tabcnn")
        ]
        selected, augmented, source = route(current, candidate, independent)
        for label, notes in (("routed", selected), ("routed-confirmed", augmented)):
            (args.folder / f"{name}.{label}.json").write_text(
                json.dumps({"notes": notes, "source": source}), encoding="utf-8",
            )
        print(name, source, len(selected), len(augmented), flush=True)


if __name__ == "__main__":
    main()
