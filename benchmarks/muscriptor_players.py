"""Compare model instrument groups and spatial isolation on matched guitar pairs."""
from collections import defaultdict
from pathlib import Path

from benchmarks.music_precision import load
from backend.riffly.tabcnn import match_attacks
from benchmarks.muscriptor_compare import vote


def compare(folder, case, model):
    # Pan direction defines the ordering in the controlled mixes.
    references = [load(folder/"players"/f"{case}-{i}.json")["notes"] for i in range(2)]
    expected = [dict(n, player=i) for i, notes in enumerate(references) for n in notes]

    def read(stem):
        def capture(source):
            directory = "players/inputs" if source in ("dettato", "tabcnn") else "ms-poly"
            return load(folder / directory / f"{case}-{stem}.{source}.json")["notes"]

        if model == "dual":
            return vote(capture("dettato"), capture("medium-auto"), capture("large-auto"))
        if model.startswith("vote-"):
            return vote(capture("dettato"), capture("tabcnn"), capture(model.removeprefix("vote-")))
        return capture(model)

    mix = read("mix")
    parts = [dict(n, player=i) for i in range(2) for n in read(f"inverse-{i}")]
    matched = list(match_attacks(expected, mix))
    pairs = list(match_attacks(expected, parts))
    assigned = sum(expected[i]["player"] == parts[j]["player"] for i,j in pairs)
    # Even an oracle assigning instrument classes to players cannot split
    # a class shared by two performers.
    votes = defaultdict(lambda: [0, 0])
    for i, j in matched:
        votes[mix[j].get("instrument", "guitar")][expected[i]["player"]] += 1
    return (len(expected), len(mix), len(matched), sum(max(row) for row in votes.values()),
            len(parts), len(pairs), assigned)


if __name__ == "__main__":
    folder = Path(".lab/music-precision")
    for model in ("dettato", "medium-auto", "large-auto", "dual", "vote-medium-auto", "vote-large-auto"):
        total = []
        for case in ("electric", "mixed", "drive", "parallel12"):
            row = compare(folder, case, model)
            print(model, case, row)
            total.append(row)
        n, m, h, oracle, w, p, a = map(sum, zip(*total))
        print(model, "mix F1", 2*h/(m+n), "oracle", oracle, h,
              "separate F1", 2*p/(w+n), "assigned", a, p)
