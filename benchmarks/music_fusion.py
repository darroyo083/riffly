"""Fit note arbitration on development tracks and score independently captured tracks."""
import argparse
from collections import defaultdict
from pathlib import Path
import json

from benchmarks.fingering_compare import match
from benchmarks.music_precision import load

SOURCES = ("dettato", "basic", "tabcnn")
ONSET_WINDOW = 0.045


def candidates(records):
    by_pitch = defaultdict(list)
    for source in SOURCES:
        for note in records[source]:
            by_pitch[note["pitch"]].append((source, note))
    for sequence in by_pitch.values():
        clusters = []
        for source, note in sorted(sequence, key=lambda item: item[1]["start"]):
            nearest = min(
                (cluster for cluster in clusters
                 if source not in cluster and note["start"] - min(n["start"] for n in cluster.values()) <= ONSET_WINDOW),
                key=lambda cluster: min(abs(note["start"] - n["start"]) for n in cluster.values()), default=None,
            )
            if nearest is None:
                clusters.append({source: note})
            else:
                nearest[source] = note
        for cluster in clusters:
            representative = next(cluster[source] for source in SOURCES if source in cluster)
            starts = [n["start"] for n in cluster.values()]
            duration = [cluster[source]["end"] - cluster[source]["start"] if source in cluster else 0
                        for source in SOURCES]
            feature = [int(source in cluster) for source in SOURCES] + duration + [
                max(starts) - min(starts), max(duration) - min(d for d in duration if d > 0),
                cluster.get("basic", {}).get("confidence", 0), representative["pitch"],
            ]
            yield representative, feature


def read_cases(folder):
    for path in sorted(folder.glob("*.reference.json")):
        key = path.name.removesuffix(".reference.json")
        files = {source: folder / f"{key}.{source}.json" for source in SOURCES}
        records = {source: load(file)["notes"] for source, file in files.items()}
        events = list(candidates(records))
        notes = [note for note, _ in events]
        labels = {j for _, j in match(load(path)["notes"], notes)}
        yield key, events, [int(i in labels) for i in range(len(notes))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path)
    parser.add_argument("evaluation", type=Path)
    args = parser.parse_args()
    if args.development.resolve() == args.evaluation.resolve():
        parser.error("Use carpetas distintas para ajuste y evaluación.")

    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    features, targets, groups = [], [], []
    for key, events, labels in read_cases(args.development):
        features.extend(v for _, v in events)
        targets.extend(labels)
        groups.extend([key] * len(events))
    classifier = make_pipeline(StandardScaler(), LogisticRegression(max_iter=400, random_state=17))
    probabilities = cross_val_predict(classifier, features, targets, groups=groups,
                                      cv=GroupKFold(4), method="predict_proba")[:, 1]
    threshold = max((0.4, 0.45, 0.5, 0.55, 0.6, 0.65),
                    key=lambda cut: (f1_score(targets, probabilities >= cut), cut))
    print(f"development={len(set(groups))} candidates={len(targets)} "
          f"threshold={threshold} candidate_f1={f1_score(targets, probabilities >= threshold):.4f}", flush=True)
    classifier.fit(features, targets)

    for key, events, _ in read_cases(args.evaluation):
        notes = [note for note, _ in events]
        accepted = classifier.predict_proba([v for _, v in events])[:, 1] >= threshold if events else np.array([])
        outputs = {
            "arbitrated": [note for note, keep in zip(notes, accepted) if keep],
            "consensus": [note for note, feature in events if feature[0] or sum(feature[:3]) >= 2],
        }
        for name, result in outputs.items():
            path = args.evaluation / f"{key}.{name}.json"
            path.write_text(json.dumps({"notes": result}), encoding="utf-8")


if __name__ == "__main__":
    main()
