"""Compare a local, supplied Guitar Pro reference with a saved Riffly score.

No network music access. The only optional HTTP request is localhost's Riffly
job API. The output contains aggregate metrics, never reference note events.
Provide the same explicit alignment anchors for every candidate tested.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from pathlib import Path
import argparse
import hashlib
import json
import math
import subprocess
import urllib.request
from uuid import UUID


def reference(path, tracks=()):
    importer = Path(__file__).with_name('gp_reference.cjs')
    result = subprocess.run(['node', str(importer), str(path), *map(str, tracks)],
                            capture_output=True, check=True, text=True, encoding='utf-8', timeout=60)
    return json.loads(result.stdout)


def merge_unisons(notes, tolerance=.020):
    """Merge only simultaneous, cross-guitar unisons, retaining all positions."""
    groups = defaultdict(list)
    for note in sorted(notes, key=lambda n: n['start']):
        rows = groups[note['pitch']]
        track = note['track']
        position = (note['string'], note['fret'])
        if rows and note['start'] - rows[-1]['start'] <= tolerance and track not in rows[-1]['tracks']:
            rows[-1]['tracks'].add(track)
            rows[-1]['positions'].add(position)
            rows[-1]['end'] = max(rows[-1]['end'], note['end'])
        else:
            rows.append(dict(note, tracks={track}, positions={position}))
    return sorted((note for rows in groups.values() for note in rows), key=lambda n: n['start'])


def offset_at(time, anchors):
    if not anchors:
        return 0.
    if time <= anchors[0][0]:
        return anchors[0][1]
    for (a, x), (b, y) in zip(anchors, anchors[1:]):
        if time <= b:
            return x + (y-x)*(time-a)/(b-a)
    return anchors[-1][1]


def align(notes, anchors):
    anchors = sorted(anchors)
    if any(b <= a or b+y <= a+x for (a,x),(b,y) in zip(anchors,anchors[1:])):
        raise ValueError('Alignment anchors must preserve increasing time.')
    return [dict(n, start=n['start']+offset_at(n['start'],anchors),
                 end=n['end']+offset_at(n['end'],anchors)) for n in notes]


def pair(reference, predicted, tolerance=.05):
    """Historical nearest-first pairing, kept for reproducible old experiments."""
    by_pitch = defaultdict(list)
    for j,n in enumerate(predicted):
        by_pitch[n['pitch']].append((n['start'],j))
    for group in by_pitch.values():
        group.sort()
    candidates = []
    for i,n in enumerate(reference):
        group=by_pitch[n['pitch']]; t=n['start']
        a=bisect_left(group,(t-tolerance,-1)); b=bisect_right(group,(t+tolerance,len(predicted)))
        candidates.extend((abs(t-s),i,j) for s,j in group[a:b])
    left,right=set(),set()
    for _,i,j in sorted(candidates):
        if i not in left and j not in right:
            left.add(i);right.add(j);yield i,j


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


def compare(expected, actual, tolerance=.05):
    matches=list(optimal_pair(expected,actual,tolerance)); n=len(matches)
    legacy_matches = list(pair(expected, actual, tolerance))
    legacy = len(legacy_matches)
    position = legacy_position = None
    if actual and all('string' in v and 'fret' in v for v in actual):
        position=sum((actual[j]['string'],actual[j]['fret']) in expected[i]['positions'] for i,j in matches)
        legacy_position=sum((actual[j]['string'],actual[j]['fret']) in expected[i]['positions'] for i,j in legacy_matches)
    return {'reference':len(expected),'predicted':len(actual),'true_positive':n,
            'false_positive':len(actual)-n,'false_negative':len(expected)-n,
            'precision':n/max(1,len(actual)),'recall':n/max(1,len(expected)),
            'note_f1':2*n/max(1,len(expected)+len(actual)),
            'matching_algorithm':'optimal-onset-v2',
            'legacy_note_f1':2*legacy/max(1,len(expected)+len(actual)),
            'mean_onset_error_ms':1000*sum(abs(expected[i]['start']-actual[j]['start']) for i,j in matches)/n if n else None,
            'positions_correct':position,
            'tab_f1':2*position/max(1,len(expected)+len(actual)) if position is not None else None,
            'legacy_tab_f1':2*legacy_position/max(1,len(expected)+len(actual)) if legacy_position is not None else None}


def reference_scope(expected, actual, tracks, *, selected_tracks=False):
    """Describe comparator coverage without claiming unmatched notes are false.

    A single reference track can be complete for a solo recording, so neither
    track count nor density establishes incompleteness on its own. A mismatch
    warns that full-guitar precision/F1 may not represent audio accuracy.
    """
    count=len(tracks);ratio=len(actual)/max(1,len(expected));warnings=[]
    if selected_tracks:
        warnings.append("Only selected reference tracks are represented.")
    if count==1:
        warnings.append("Reference contains one guitar track; verify that it covers all guitars in the evaluated audio.")
    if ratio>1.75:
        warnings.append("Detections greatly outnumber reference attacks; check arrangement coverage, bleed and false detections before interpreting precision.")
    return {"reference_track_count":count,"predicted_to_reference_ratio":ratio,
            "scope_unverified":bool(warnings),"warnings":warnings,
            "interpretation":"Unmatched detections are disagreements with the supplied reference, not independently confirmed false notes."}


def from_score(score):
    tuning=score['fingering']['tuning']
    return [dict(n,pitch=tuning[n['string']-1]+n['fret']) for n in score['notes']]


def parse_anchor(text):
    try:
        a,b=map(float,text.split(':'))
    except (ValueError,TypeError) as e:
        raise argparse.ArgumentTypeError('Expected seconds:offset (e.g. 240:-1.57)') from e
    if not math.isfinite(a) or not math.isfinite(b) or a<0:
        raise argparse.ArgumentTypeError('Anchor values must be finite; seconds must be nonnegative.')
    return a,b


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference',type=Path)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--job',type=UUID,help='Existing ready job on localhost:8087')
    source.add_argument('--score',type=Path,help='Local score JSON')
    source.add_argument('--detections',type=Path,help='Local raw detections JSON')
    parser.add_argument('--track',action='append',type=int,default=[])
    timing=parser.add_mutually_exclusive_group()
    timing.add_argument('--anchor',action='append',type=parse_anchor,default=[],help='Fixed alignment: reference seconds:offset seconds. Repeat for piecewise alignment.')
    timing.add_argument('--estimate-alignment',action='store_true',help='Estimate a global affine alignment on even pitch classes; freeze anchors before comparing variants.')
    parser.add_argument('--tolerance-ms',type=float,default=50.)
    parser.add_argument('--merge-unison-ms',type=float,default=20.)
    args=parser.parse_args()
    if not args.reference.is_file() or not 0<args.tolerance_ms<=200 or not 0<=args.merge_unison_ms<=50:
        parser.error('Invalid reference path or evaluation tolerance.')
    ref=reference(args.reference,args.track)
    merged=merge_unisons(ref['notes'],args.merge_unison_ms/1000)
    if args.job:
        with urllib.request.urlopen(f'http://127.0.0.1:8087/api/jobs/{args.job}',timeout=15) as response:
            job=json.load(response)
        if job['status']!='ready':parser.error('Job is not ready.')
        actual=from_score(job['score'])
    elif args.score:
        data=json.loads(args.score.read_text(encoding='utf-8-sig'));actual=from_score(data.get('score',data))
    else:
        data=json.loads(args.detections.read_text(encoding='utf-8-sig'));actual=data.get('notes',data) if isinstance(data,dict) else data
    estimated=None
    if args.estimate_alignment:
        if __package__:
            from .auto_alignment import estimate_affine
        else:
            from auto_alignment import estimate_affine
        estimated=estimate_affine(merged,actual)
        args.anchor=estimated['anchors']
    expected=align(merged,args.anchor)
    report={'reference_sha256':hashlib.sha256(args.reference.read_bytes()).hexdigest(),
            'reference_duration':ref['duration'],'tracks':ref['tracks'],'anchors':args.anchor,
            'tolerance_ms':args.tolerance_ms,'unison_ms':args.merge_unison_ms,
            'metrics':compare(expected,actual,args.tolerance_ms/1000),
            'reference_scope':reference_scope(expected,actual,ref['tracks'],selected_tracks=bool(args.track))}
    if estimated:
        report['estimated_alignment']=estimated
        report['odd_pitch_holdout']=compare([n for n in expected if n['pitch']%2==1],
                                            [n for n in actual if n['pitch']%2==1],args.tolerance_ms/1000)
    print(json.dumps(report,ensure_ascii=True,indent=2))


if __name__ == '__main__':
    main()
