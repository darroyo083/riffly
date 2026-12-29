from backend.riffly.harmony import conventional_grip


def test_power_grip_drop_but_not_uniform_tuning():
    for down in (0,1,2):
        uniform=tuple(p-down for p in (64,59,55,50,45,40))
        drop=uniform[:-1]+(uniform[-1]-2,)
        assert conventional_grip(drop,((5,7),(6,7)))
        assert conventional_grip(drop,((4,7),(5,7),(6,7)))
        assert not conventional_grip(drop,((5,6),(6,7)))
        assert not conventional_grip(uniform,((5,7),(6,7)))


def test_drop_uses_existing_upper_string_shape_only():
    tuning=(63,58,54,49,44,37)
    shape=((1,0),(2,1),(3,0),(4,2),(5,3))
    assert conventional_grip(tuning,shape)
    assert not conventional_grip(tuning,shape+((6,2),))
