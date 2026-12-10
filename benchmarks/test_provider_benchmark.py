import numpy as np
import pytest

from benchmarks.provider_benchmark import overlap_add, separation_metrics, timed_pairs


def test_overlap_preserves_positions_and_length():
    audio = np.random.default_rng(42).normal(size=(607, 2)).astype(np.float32)
    restored = overlap_add(audio, lambda chunk: chunk, 100, 2, .4)
    np.testing.assert_array_equal(restored, audio)


def test_overlap_rejects_bad_audio():
    with pytest.raises(ValueError):
        overlap_add(np.ones((607, 2)), lambda chunk: chunk[:-1], 100, 2, .4)


def test_sdr_and_si_sdr_differ_for_gain_error():
    reference = np.sin(np.arange(100) / 5)
    scores = separation_metrics(reference, reference * 2)
    assert scores["sdr_db"] == pytest.approx(0)
    assert scores["si_sdr_db"] > 200


def test_duplicate_note_only_matches_once():
    ref = [{"pitch": 60, "start": .51, "string": 2, "fret": 1}]
    estimate = [
        {"pitch": 60, "start": .5, "string": 3, "fret": 5},
        {"pitch": 60, "start": .51, "string": 3, "fret": 5},
    ]
    assert len(timed_pairs(ref, estimate, ("pitch",))) == 1
    assert len(timed_pairs(ref, estimate, ("pitch", "string", "fret"))) == 0
