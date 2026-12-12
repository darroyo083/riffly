"""Compare local detectors and event-level votes on the same recorded inputs."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from backend.riffly.ensemble import combine, consensus_indices as supported
from benchmarks.music_precision import load, score_case, summarize


def vote(first, second, third):
    keep = supported(first, second, third)
    extra = supported(second, third) - supported(second, first)
    notes = [n for i, n in enumerate(first) if i in keep]
    notes.extend(n for i, n in enumerate(second) if i in extra)
    return sorted(notes, key=lambda n: n["start"])


def confirm(ensemble, base, candidate, tab, *models):
    if len(candidate) < .7 * len(base):
        return ensemble
    keep = supported(ensemble, base, tab, *models)
    return [n for i, n in enumerate(ensemble) if i in keep]


def variants(captures):
    base = captures["dettato"]
    tab = captures["tabcnn"]
    candidate = captures["yourmt3"]
    yield "dettato", base
    yield "tabcnn", tab
    yield "yourmt3", candidate
    ensemble = combine(base, candidate, tab)
    yield "ensemble", ensemble
    if "medium-auto" in captures and "large-auto" in captures:
        yield "dual", vote(base, captures["medium-auto"], captures["large-auto"])
        yield "joint", confirm(ensemble, base, candidate, tab, captures["medium-auto"], captures["large-auto"])
    yield "no-ms", confirm(ensemble, base, candidate, tab)
    for key in ("medium-auto", "medium-guitar", "large-auto", "large-guitar"):
        if key not in captures:
            continue
        model = captures[key]
        yield key, model
        yield key+"-confirmed", confirm(ensemble, base, candidate, tab, model)
        # Ablation of the low-coverage safeguard. Dettato cannot
        # corroborate itself when the ensemble falls back to it.
        if ensemble is base:
            keep = supported(base, candidate, tab, model)
            yield key+"-low-coverage", [n for i, n in enumerate(base) if i in keep]
            yield "baseline-" + key + "-low-coverage", base
        yield key+"-filtered", [n for n in model if "guitar" in n["instrument"]]
        yield key+"-vote", vote(base, model, candidate)
        extra = rescue_indices(model, base, candidate, tab)
        yield key+"-rescue", sorted(base+[n for i,n in enumerate(model)
            if i in extra], key=lambda n:n["start"])


def rescue_indices(model, base, candidate, tab):
    return supported(model, candidate, tab) - supported(model, base)


def benchmark(folder):
    results = defaultdict(list)
    details = {}
    for ref_path in sorted(folder.glob("*.reference.json")):
        ref = load(ref_path)
        name = ref_path.name.removesuffix(".reference.json")
        captures = {}
        for path in folder.glob(name+".*.json"):
            if path != ref_path and "notes" in (capture := load(path)):
                captures[path.name[len(name)+1:-5]] = capture["notes"]
        for label, notes in variants(captures):
            result = score_case(ref, notes, captures["tabcnn"])
            details[name+"/"+label] = result
            results["total/"+label].append(result)
            results[ref["dataset"]+"/"+label].append(result)
    report = {key:summarize(rows) for key,rows in results.items()}
    for key, row in report.items():
        if key.startswith("total/"):
            print(key,row["clips"],row["reference"],*(round(row[k]*100,2)
                  for k in ("raw_f1","note_f1","tab_f1","offset_f1")),row["false_positives"],flush=True)
    (folder/"ms-cases.json").write_text(json.dumps(details, indent=2))
    (folder/"ms-results.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    benchmark(parser.parse_args().folder)
