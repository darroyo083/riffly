"""Capture one independently prealigned local diagnostic for frozen event models.
Supply paths explicitly. No URLs, no score use in feature extraction.
"""
import argparse,json
from pathlib import Path
import numpy as np
import torch
from dettato.transcriber import Transcriber
from expanded_head import model_maps
from transfer import Adapter
from tta import input_clip
from pitchnet import WORK, SR
from multitrack_event_verifier import S,create_row,save_row
from multitrack_real_conservative import mix_features

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--audio',type=Path,required=True)
    ap.add_argument('--reference',type=Path,required=True)
    ap.add_argument('--probability-directory',type=Path,required=True)
    args=ap.parse_args()
    p=args.probability_directory
    ref=json.loads(args.reference.read_text())
    x=input_clip(args.audio)
    standard=np.load(p/'stem.npy').astype(np.float32)
    mix=np.load(p/'mix.npy').astype(np.float32)
    torch.set_num_threads(3);device=torch.device('cuda')
    engine=Transcriber.from_pretrained('cuda')
    head=Adapter(engine.channels).to(device)
    head.load_state_dict(torch.load(S/'head.pt',weights_only=True,map_location=device));head.eval()
    with torch.no_grad():robust=model_maps(engine,head,x,device)
    row=create_row('prospective-00','real',dict(reference=ref['reference'],raw=ref['raw'],duration=len(x)/SR),standard,robust,x,json.loads((S/'frozen.json').read_text())['policy'],ref['regions'])
    save_row(row,p/'event-candidates.json')
    np.save(p/'event-extra.npy',mix_features(row['pool'],standard,mix))
    print('prospective features ready',len(row['pool']),flush=True)

if __name__=='__main__':main()
