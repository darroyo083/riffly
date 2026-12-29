from backend.riffly.ensemble import balanced_combination, combine


def note(pitch, start, duration=.1):
    return {"pitch": pitch, "start": start, "end": start + duration}


def test_balanced_preserves_corroborated_notes_and_aligns_onsets():
    dettato = [note(52, 0), note(64, .5), note(55, 1)]
    candidate = [note(52, .02), note(64, .5), note(60, .8, .05), note(69, 1.4, .3)]
    tab = [note(64, .51), note(55, 1.01)]
    refined = balanced_combination(dettato, candidate, tab)
    assert [n["pitch"] for n in refined] == [52, 64, 55, 69]
    assert refined[0]["start"] == .01
    assert refined[0]["end"] == candidate[0]["end"]
    assert candidate[0]["start"] == .02
    assert len(combine(dettato, candidate, tab)) == 5


def test_balanced_keeps_fast_repeated_attack_between_confirmed_neighbors():
    dettato = [note(52, 0), note(52, .24)]
    candidate = [note(52, 0), note(52, .12, .04), note(52, .24)]
    tab = [note(52, 0), note(52, .24)]
    assert balanced_combination(dettato, candidate, tab) == candidate


def test_balanced_keeps_original_if_coverage_or_independent_evidence_missing():
    base = [note(52, 0), note(64, .3), note(52, .6)]
    assert balanced_combination(base, [note(52, 0)], [note(52, 0)]) == base
    candidate = [note(52, .02), note(64, .31), note(67, .7, .05)]
    assert balanced_combination(base, candidate, []) == combine(base, candidate, [])


def test_refinement_never_creates_invalid_intervals():
    base = [note(52, .049, .01)]
    candidate = [note(52, 0, .01)]
    assert balanced_combination(base, candidate, [note(52, 0)]) == candidate


def test_balanced_review_saves_reversible_original_and_independent_position_hints():
    from backend.riffly.ensemble import apply_balanced_review

    base = [note(52, 0), note(64, .5)]
    candidate = [note(52, .02), note(64, .5), note(61, .8, .03)]
    evidence = [dict(note(52, .01), string=4, fret=2)]
    data = {}
    apply_balanced_review(data, base, candidate, evidence)
    assert [n["pitch"] for n in data["notes"]] == [52, 64]
    assert data["notes"][0]["position_hint"] == [4, 2]
    assert [n["pitch"] for n in data["original_notes"]] == [52, 64, 61]
    assert data["original_notes"][0]["start"] == .02
    assert data["notes"][0]["start"] == .01
    assert "position_hint" not in candidate[0]


def test_balanced_profiles_and_model_report():
    from pydantic import TypeAdapter
    from backend.riffly.main import Profile
    from backend.riffly.local_transcription import model_report

    assert TypeAdapter(Profile).validate_python("precision-balanced") == "precision-balanced"
    assert TypeAdapter(Profile).validate_python("both-balanced") == "both-balanced"
    data = {"coverage": [2, 2, True], "original_notes": [note(52, 0)]}
    assert "refinado equilibrado" in model_report(data, "balanced")[0]



def test_sectional_review_rescues_only_locally_supported_windows():
    from backend.riffly.ensemble import sectional_combination, apply_balanced_review
    # Globally only half the attacks were found, but all four in the first region.
    a = [note(52+i, i*.4, .4) for i in range(4)]
    b = [note(58+i, 4+i*.4, .3) for i in range(4)]
    candidate = [note(52+i, i*.4+.02, .38) for i in range(4)]
    tab = [dict(n, string=4, fret=2) for n in a]
    result, info = sectional_combination(a+b, candidate, tab)
    assert info == {"accepted": 1, "total": 2, "matched": 4}
    assert abs(result[0]["start"]-.01)<1e-8
    assert result[4:]==b
    data={}
    apply_balanced_review(data, a+b, candidate, tab)
    assert len(data["original_notes"])==8 and data["sections"]["accepted"]==1
    assert candidate[0]["start"]==.02


def test_sectional_requires_actual_attack_agreement_not_just_counts():
    from backend.riffly.ensemble import sectional_combination
    base = [note(52, i*.5) for i in range(4)]+[note(52, 4+i*.5) for i in range(8)]
    unrelated = [note(64, i*.5) for i in range(4)]
    out, info = sectional_combination(base, unrelated, base)
    assert out==base and info["accepted"]==0
    assert sectional_combination(base, unrelated, [])[0]==base


def test_sectional_preserves_a_match_crossing_window_boundary():
    from backend.riffly.ensemble import sectional_combination
    first = [note(52, s, .2) for s in (1, 2, 3, 3.99)]
    later = [note(64, 4.2+i*.2) for i in range(6)]
    candidate = [note(52, s, .2) for s in (1, 2, 3, 4.01)]
    out, info = sectional_combination(first+later, candidate, first)
    assert info["accepted"]==1 and len(out)==10
    assert sum(abs(n["start"]-4)<.05 and n["pitch"]==52 for n in out)==1


def test_sectional_global_success_matches_previous_and_reports_partial():
    from backend.riffly.ensemble import sectional_combination
    from backend.riffly.local_transcription import model_report
    base = [note(52, i*.5) for i in range(4)]
    candidate = [note(52, i*.5+.02) for i in range(4)]
    assert sectional_combination(base,candidate,base)==(balanced_combination(base,candidate,base),None)
    label, warning=model_report({"coverage":[8,4,False],"sections":{"accepted":1,"total":2,"matched":4},"original_notes":base},"balanced")
    assert "por secciones" in label and "1 de 2" in warning and "50.0%" in warning
