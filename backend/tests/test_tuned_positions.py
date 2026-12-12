from backend.riffly.fingering import finger_notes
from backend.riffly.music import Detection, default_fingering
from backend.riffly.tabcnn import attach_grids
from backend.riffly.tuning import estimate_tuning


def test_grids_are_attached_after_consensus_and_restore_without_pitch_changes():
    note = dict(start=.1, end=.5, pitch=63, position_hint=[2,4])
    tab = dict(start=.11, pitch=63, string=2, fret=5)
    data = dict(notes=[note.copy()], original_notes=[note.copy()],
                grids={'eb_hint':[tab], 'd_hint':[dict(tab, fret=6)]})
    attach_grids(data)
    for result in ('notes','original_notes'):
        events = [Detection.model_validate(data[result][0])]
        standard = default_fingering('guitar')
        for down in (1, 2, 0):
            settings = standard.model_copy(update={'tuning':tuple(p-down for p in standard.tuning)})
            rendered, = finger_notes(events, settings).notes
            assert (rendered.string, rendered.fret) == (2,4+down)
        assert events[0].position_hint == (2,4)


def test_grid_tuning_needs_audio_confirmation_and_upper_strings(monkeypatch, tmp_path):
    import numpy as np
    import soundfile as sf
    wav = tmp_path / 'evidence.wav'
    sf.write(wav, np.zeros(44100), 22050)
    settings = default_fingering('guitar')
    events = [Detection(start=t, end=t+.15, pitch=p, eb_hint=(s,0)) for t,p,s in
              [(0,39,6), (.3,44,5), (.6,49,4), (1.4,39,6)]]
    assert estimate_tuning(events, wav, settings) == settings
    monkeypatch.setattr('backend.riffly.tuning.supported', lambda audio, n: True)
    assert estimate_tuning(events, wav, settings).tuning[-1] == 39
    assert estimate_tuning(events[1:], wav, settings) == settings
    assert estimate_tuning(events[:1]+events[2:], wav, settings) == settings
