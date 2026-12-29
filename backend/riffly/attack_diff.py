"""Read-only comparison of current note attacks to stored original detections.

Matches pitch and onset only: alternate string/fret placements are not
incorrect notes. Differences are review suggestions, not correctness labels.
"""
from collections import defaultdict
from bisect import bisect_left,bisect_right
import math

def optimal_pair(reference, predicted, tolerance=.05):
    """Maximum-cardinality same-pitch matching, then minimum timing error.

    Sorting each pitch makes an optimal non-crossing assignment possible.
    A Fenwick prefix maximum over predicted indices considers only feasible
    edges; memory and runtime depend on local attack density, not song squared.
    """
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Invalid matching tolerance")
    left, right = defaultdict(list), defaultdict(list)
    for i, note in enumerate(reference):
        left[note["pitch"]].append((float(note["start"]), i))
    for j, note in enumerate(predicted):
        right[note["pitch"]].append((float(note["start"]), j))
    for pitch, refs in left.items():
        preds = sorted(right[pitch])
        if not preds:
            continue
        # A state is (match count, negative total absolute error, edge index).
        # Deterministic indexing resolves exact ties without using fingering.
        empty = (0, 0., -1)
        tree = [empty] * (len(preds) + 1)
        edges = []

        def prefix(k):
            answer = empty
            while k:
                answer = max(answer, tree[k])
                k -= k & -k
            return answer

        def update(k, state):
            while k < len(tree):
                tree[k] = max(tree[k], state)
                k += k & -k

        for t, i in sorted(refs):
            lo = bisect_left(preds, (t - tolerance, -1))
            hi = bisect_right(preds, (t + tolerance, len(predicted)))
            pending = []
            for k in range(lo, hi):
                s, j = preds[k]
                count, cost, parent = prefix(k)
                edge = len(edges)
                edges.append((i, j, parent))
                pending.append((k + 1, (count + 1, cost - abs(s - t), edge)))
            # A reference may contribute at most one edge to a path.
            for k, state in pending:
                update(k, state)
        edge = prefix(len(preds))[2]
        selected = []
        while edge != -1:
            i, j, edge = edges[edge]
            selected.append((i, j))
        yield from reversed(selected)



def attack_changes(original, current, tolerance=.05):
    pairs=list(optimal_pair(original,current,tolerance))
    left={i for i,j in pairs};right={j for i,j in pairs}
    def event(n,kind):
        return {"kind":kind,"pitch":n["pitch"],"start":n["start"],"end":n["end"]}
    result=[event(n,"omitted") for i,n in enumerate(original) if i not in left]
    result.extend(event(n,"added") for j,n in enumerate(current) if j not in right)
    moved=0
    for i,j in pairs:
        a,b=original[i],current[j]
        delta=b["start"]-a["start"]
        if abs(delta)>=.015:
            moved+=1
            result.append(dict(event(b,"shifted"),original_start=a["start"],delta_ms=round(1000*delta,1)))
    result.sort(key=lambda n:(n["start"],n["pitch"],n["kind"]))
    return {"original_count":len(original),"current_count":len(current),"matched":len(pairs),
            "added":len(current)-len(right),"omitted":len(original)-len(left),
            "shifted":moved,"changes":result}
