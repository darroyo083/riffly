"""Original simple exercise fixtures: no external music."""
from pathlib import Path
import numpy as np
import pretty_midi
import pytest
import soundfile as sf

from benchmarks.metal_training.multitrack_import_bundle import import_bundle


def fixture(root,seconds=2.,midi_end=.8):
    root.mkdir()
    t=np.arange(round(seconds*22050))/22050
    for i,midi in ((1,60),(2,64)):
        x=(.12*np.sin(2*np.pi*(440*2**((midi-69)/12))*t)).astype(np.float32)
        sf.write(root/f'guitar{i}.wav',x,22050)
        m=pretty_midi.PrettyMIDI();ins=pretty_midi.Instrument(30)
        ins.notes.append(pretty_midi.Note(velocity=90,pitch=midi,start=.1,end=midi_end));m.instruments.append(ins)
        m.write(str(root/f'guitar{i}.mid'))

def test_bundle_exact_sum_and_split_protection(tmp_path):
    source=tmp_path/'source';fixture(source)
    raw=(source/'guitar1.wav').read_bytes()
    out=tmp_path/'intake';row=import_bundle(source,out,'original-artist','train')
    p=out/row['path']
    read=lambda file:sf.read(p/file,dtype='int16')[0].astype(np.int32)
    assert np.array_equal(read('mix.wav'),read('guitar1.wav')+read('guitar2.wav')+read('backing.wav'))
    assert row['note_counts']==[1,1]
    assert (source/'guitar1.wav').read_bytes()==raw
    with pytest.raises(ValueError,match='different split'):
        import_bundle(source,out,'original-artist','test')

def test_incompatible_reference_never_creates_output(tmp_path):
    source=tmp_path/'source';fixture(source,midi_end=2.5)
    out=tmp_path/'intake'
    with pytest.raises(ValueError,match='exceeds'):
        import_bundle(source,out,'example','test')
    assert not out.exists()


def test_44100_resample_preserves_annotated_time(tmp_path):
    pytest.importorskip("scipy.signal", exc_type=ImportError)
    source=tmp_path/'source';fixture(source)
    for i in (1,2):
        x,sr=sf.read(source/f'guitar{i}.wav',dtype='float32')
        sf.write(source/f'guitar{i}.wav',np.repeat(x,2),44100)
    out=tmp_path/'intake';row=import_bundle(source,out,'resampled','test')
    info=sf.info(out/row['path']/'guitar1.wav')
    assert info.samplerate==22050 and abs(info.duration-2.)<.001
    assert row['note_counts']==[1,1]


def test_retry_windows_transient_share_violation(monkeypatch):
    from benchmarks.metal_training import multitrack_import_bundle as module
    calls=[]
    def move():
        calls.append(True)
        if len(calls)<3:
            e=PermissionError('temporary sharing violation');e.winerror=32;raise e
        return 'published'
    monkeypatch.setattr(module.time,'sleep',lambda delay:None)
    assert module.retry_windows_sharing(move)=='published'
    assert len(calls)==3


def test_retry_does_not_swallow_permission_failure(monkeypatch):
    from benchmarks.metal_training import multitrack_import_bundle as module
    monkeypatch.setattr(module.time,'sleep',lambda delay:None)
    calls=[]
    def move():
        calls.append(True);e=PermissionError('persistent violation');e.winerror=5;raise e
    with pytest.raises(PermissionError):module.retry_windows_sharing(move)
    assert len(calls)==6


def test_publisher_does_not_replace_existing_bundle(tmp_path):
    from benchmarks.metal_training.multitrack_import_bundle import publish_directory
    a=tmp_path/'a';b=tmp_path/'b';a.mkdir();b.mkdir();(b/'keep').write_text('existing')
    with pytest.raises(ValueError,match='already exists'):publish_directory(a,b)
    assert a.is_dir() and (b/'keep').read_text()=='existing'
