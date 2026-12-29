from backend.riffly.attack_diff import attack_changes


def n(p,t):return dict(pitch=p,start=t,end=t+.1)


def test_matching_ignores_fingering_and_keeps_distinct_repeated_attacks():
    a=[n(52,0),n(52,.06),n(55,.2)]
    b=[n(52,.04),n(52,.10),n(57,.2)]
    z=attack_changes(a,b)
    assert (z['matched'],z['omitted'],z['added'],z['shifted'])==(2,1,1,2)
    assert {q['pitch'] for q in z['changes'] if q['kind']=='added'}=={57}
    assert {q['pitch'] for q in z['changes'] if q['kind']=='omitted'}=={55}


def test_empty_and_exact_are_not_marked_as_changed():
    assert attack_changes([],[])['changes']==[]
    assert attack_changes([n(40,.2)],[n(40,.2)])['changes']==[]
