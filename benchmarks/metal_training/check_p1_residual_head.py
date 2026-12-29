"""Lightweight synthetic checks for the direct residual-head experiment."""
import numpy as np
from p1_residual_head import soft_targets,propose,PITCH_LO



def note(pitch,start,end,attack=True):
    return dict(pitch=pitch,start=start,end=end,attack_observed=attack)


def test_soft_targets_preserve_pitch_and_ignore_clipped_attack():
    pitch=52;h=.01;meta={'tracks':[{'notes':[note(pitch,.1,.25),note(55,0,.2,False)]}]}
    y=soft_targets(meta,40,h)
    assert y[10,pitch-PITCH_LO,0]==1
    assert 0<y[7,pitch-PITCH_LO,0]<1
    assert y[:,55-PITCH_LO,0].sum()==0
    assert y[4,55-PITCH_LO,1]==1
    assert y[:,56-PITCH_LO].sum()==0


def test_supplement_does_not_replace_base_or_create_unobserved_pitch():
    p=np.ones((2,80,64),np.float32)
    base=note(52,.1,.2);close=dict(note(52,.115,.22),confidence=.9);new=dict(note(52,.16,.22),confidence=.9);other=dict(note(59,.1,.2),confidence=.9)
    row=dict(prob=p,robust=[base],alternatives=[close,new,other])
    out=propose(row,0,.65,.035)
    assert base in out and new in out and other in out and close not in out


if __name__=='__main__':
    test_soft_targets_preserve_pitch_and_ignore_clipped_attack()
    test_supplement_does_not_replace_base_or_create_unobserved_pitch()
    print('2 synthetic residual head checks passed')
