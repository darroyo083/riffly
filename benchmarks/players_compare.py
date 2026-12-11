"""Evaluate source assignment after matching tracks by audio alone."""
import json
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.optimize import linear_sum_assignment
from benchmarks.music_precision import load, arrange_case, match, placed, tuning_for
from benchmarks.isolation_quality import si_sdr

OUT = Path(".lab/music-precision/players")


def mono(path):
    return sf.read(path, always_2d=True)[0].mean(axis=1)


def evaluate(case, paths):
    stems = sorted(OUT.glob(f"{case}-*.wav"))
    refs = [mono(path) for path in stems]
    estimates = [mono(path) for path in paths]
    matrix = np.array([[si_sdr(ref, est) for est in estimates] for ref in refs])
    matrix = np.clip(matrix, -100, 100)
    rows, cols = linear_sum_assignment(-matrix)
    mapping = dict(zip(cols.tolist(), rows.tolist()))
    result = {"tracks":len(paths), "si_sdr":(matrix[:,0] if len(paths)==1 else matrix[rows,cols]).tolist()}
    if not stems[0].with_suffix(".json").exists():
        return result
    annotations = [load(path.with_suffix(".json")) for path in stems]
    expected = [dict(n, player=i) for i, ref in enumerate(annotations) for n in ref["notes"]]
    actual = []
    for i, path in enumerate(paths):
        raw = load(path.with_suffix(".dettato.json"))["notes"]
        hints = load(path.with_suffix(".tabcnn.json"))["notes"]
        score = arrange_case({"bpm":120,"instrument":"electric"},raw,hints)
        actual.extend(dict(n,player=mapping.get(i,-1)) for n in placed(score.notes,tuning_for("guitar")))
        path.with_suffix(".score.json").write_text(score.model_dump_json())
    pairs = match(expected, actual)
    correct = [(i,j) for i,j in pairs if expected[i]["player"] == actual[j]["player"]]
    positions = sum(all(expected[i][k]==actual[j][k] for k in ("string","fret")) for i,j in pairs)
    hits = {j for _,j in pairs}
    upper = sum(any(n["pitch"]-r["pitch"] in (12,19,24) and abs(n["start"]-r["start"])<=.05
                    for r in expected) for j,n in enumerate(actual) if j not in hits)
    return result | dict(reference=len(expected), written=len(actual), hits=len(pairs), positions=positions,
                         assigned=len(correct), upper_fp=upper)


def main():
    report = {}
    for mix in sorted((OUT/"inputs").glob("*-mix.wav")):
        case = mix.stem.split("-")[0]
        for method in ("mix","inverse","mask","neural"):
            paths = [mix] if method=="mix" else sorted(mix.parent.glob(f"{case}-{method}-*.wav"))
            if not paths:
                continue
            row = evaluate(case,paths)
            report[f"{case}/{method}"] = row
            print(case,method,np.round(row["si_sdr"],1),list(row.values())[2:],flush=True)
    (OUT/"results.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
