import numpy as np
import pytest
import soundfile as sf

from backend.riffly.music import Detection, default_fingering
from backend.riffly.pipeline import arrange_score
from backend.riffly.tuning import estimate_tuning, pedal_indices


def fixture(path, shift=0, audio_shift=None):
    rate = 22050
    audio = np.zeros(7 * rate)
    sequence = [(float(i), 40) for i in range(5)]
    sequence.extend((5+i*.1, p) for i, p in enumerate([59, 64, 59, 67, 59, 66, 59, 69, 59]))
    events = []
    for start, pitch in sequence:
        length = .2 if start < 5 else .09
        events.append(Detection(start=start, end=start+length, pitch=pitch-shift))
        t = np.arange(round(rate*length))/rate
        hz = 440 * 2 ** ((pitch-(shift if audio_shift is None else audio_shift)-69)/12)
        signal = sum(np.sin(t*2*np.pi*hz*h)/h for h in range(1,6))
        audio[round(start*rate):round(start*rate)+len(t)] = .3*signal
    sf.write(path, audio, rate)
    return events


@pytest.mark.parametrize('down', [0, 1, 2])
def test_estimated_tuning_preserves_pitch_and_uses_open_pedal(tmp_path, down):
    wav = tmp_path / 'guitar.wav'
    events = fixture(wav, down)
    settings = estimate_tuning(events, wav, default_fingering('guitar'))
    assert settings.tuning == tuple(p-down for p in (64, 59, 55, 50, 45, 40))
    notes = arrange_score(events, 150, settings).notes
    assert [(n.start, settings.tuning[n.string-1]+n.fret) for n in notes] == [(n.start, n.pitch) for n in events]
    assert all(n.string == 2 and n.fret == 0 for n in notes[5::2])
    assert all(n.string == 1 for n in notes[6::2])


@pytest.mark.parametrize('down', [1, 2])
def test_disagreement_missing_evidence_and_manual_settings(tmp_path, down):
    path = tmp_path / 'control.wav'
    settings = default_fingering('guitar')
    events = fixture(path, down, audio_shift=0)
    assert estimate_tuning(events, path, settings) == settings
    events = fixture(path, down)
    assert estimate_tuning(events[:5], path, settings) == settings
    assert estimate_tuning(events[5:], path, settings) == settings
    assert estimate_tuning(events, tmp_path / 'missing.wav', settings) == settings
    for other in (default_fingering('bass'), settings.model_copy(update={'tuning': (64,59,55,50,45,38)})):
        assert estimate_tuning(events, path, other) == other


def test_chord_strums_are_not_pedal_figures(tmp_path):
    events = fixture(tmp_path / 'riff.wav')[5:]
    chords = sorted(events + [n.model_copy(update={'start':n.start+.01,'pitch':n.pitch+4})
                              for n in events], key=lambda e:e.start)
    assert not pedal_indices(chords)


@pytest.mark.parametrize('down', [0, 1, 2])
def test_power_chord_evidence_recognizes_drop_tuning(tmp_path, monkeypatch, down):
    from backend.riffly import tuning
    path=tmp_path/'exercise.wav'
    sf.write(path,np.zeros(22050*9),22050)
    base=tuple(p-down for p in (64,59,55,50,45,40))
    root=base[-1]-2
    events=[Detection(start=t,end=t+.2,pitch=p) for t in (0,1.3,2.6,3.9,5.2,6.5)
            for p in (root,root+7,root+12)]
    monkeypatch.setattr(tuning,'supported',lambda audio,n:n.start in (0,2.6,5.2))
    assert tuning.detect_drop_tuning(events,path,base)==base[:-1]+(root,)
    settings=tuning.estimate_tuning(events,path,default_fingering('guitar'),grid_vote=down)
    assert settings.tuning==base[:-1]+(root,)
    assert tuning.tuning_name(settings.tuning)==('Drop D','Drop C#','Drop C')[down]
    # Octave leakage on its own must not change tuning.
    assert tuning.detect_drop_tuning([n for n in events if n.pitch!=root+7],path,base)==base
    monkeypatch.setattr(tuning,'supported',lambda audio,n:False)
    assert tuning.detect_drop_tuning(events,path,base)==base
    assert tuning.detect_drop_tuning(events,tmp_path/'missing.wav',base)==base


def test_ambiguity_only_resolves_with_strong_independent_open_string_evidence():
    from backend.riffly.tuning import disambiguate_uniform
    eb=(63,58,54,49,44,39); d=(62,57,53,48,43,38)
    strong=(eb,120,40,48,12,5)
    weak=(d,12,10,12,4,5)
    assert disambiguate_uniform([strong,weak])==eb
    assert disambiguate_uniform([weak,strong])==eb
    assert disambiguate_uniform([strong,(d,90,40,48,10,5)]) is None
    assert disambiguate_uniform([(eb,120,40,48,3,5),weak]) is None
    assert disambiguate_uniform([(eb,120,40,48,12,2),weak]) is None
    assert disambiguate_uniform([strong]) is None


@pytest.mark.parametrize('down,name', [(3,'Drop B'),(4,'Drop A#'),(5,'Drop A')])
def test_extended_drop_names(down,name):
    from backend.riffly.tuning import tuning_name
    tuning=tuple(p-down for p in (64,59,55,50,45,38))
    assert tuning_name(tuning)==name


def test_low_register_warning_is_not_automatic_retuning(tmp_path, monkeypatch):
    from backend.riffly import tuning
    path=tmp_path/'exercise.wav';sf.write(path,np.zeros(22050*20),22050)
    notes=[Detection(start=i*.3,end=i*.3+.12,pitch=33) for i in range(40)]
    notes.extend(Detection(start=i*.1,end=i*.1+.08,pitch=64) for i in range(100))
    settings=default_fingering('guitar')
    monkeypatch.setattr(tuning,'supported',lambda audio,n: True)
    assert tuning.suspected_low_pitch(notes,path,settings)==33
    assert tuning.suspected_low_pitch(notes,path,settings.model_copy(update={'tuning':(59,54,50,45,40,33)})) is None
    assert tuning.suspected_low_pitch(notes[:5]+notes[40:],path,settings) is None
    monkeypatch.setattr(tuning,'supported',lambda audio,n: False)
    assert tuning.suspected_low_pitch(notes,path,settings) is None


def test_dense_mix_low_register_requires_confirmed_power_chord_evidence(tmp_path, monkeypatch):
    from backend.riffly import tuning
    path=tmp_path/'dense.wav';sf.write(path,np.zeros(22050*25),22050)
    low=[Detection(start=i*.4,end=i*.4+.1,pitch=34) for i in range(50)]
    highs=[Detection(start=i*.01,end=i*.01+.06,pitch=64) for i in range(1400)]
    fifth=[Detection(start=n.start,end=n.end,pitch=41) for n in low]
    settings=default_fingering('guitar')
    monkeypatch.setattr(tuning,'supported',lambda audio,n: True)
    assert tuning.suspected_low_pitch(low+highs,path,settings) is None
    assert tuning.suspected_low_pitch(low+highs+fifth,path,settings)==34
    # Even recurrent fifths must not bypass the harmonic check.
    monkeypatch.setattr(tuning,'supported',lambda audio,n: False)
    assert tuning.suspected_low_pitch(low+highs+fifth,path,settings) is None
