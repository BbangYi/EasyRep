"""NumPy inference for the frozen Smooth L1-only, seed-17 humidity MLP."""
from pathlib import Path
import argparse
import hashlib
import json
import numpy as np

HERE=Path(__file__).resolve().parent
CHANNELS=['T1','RH1','T2','T3']


def load_model():
    manifest=json.loads((HERE/'model_manifest.json').read_text(encoding='utf8'))
    entry=manifest['final_weights'];path=HERE/entry['file']
    if hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:
        raise ValueError('Model checksum mismatch')
    with np.load(path,allow_pickle=False) as z:weights={k:z[k] for k in z.files}
    if json.loads(str(weights['objective_json'].item()))!={'main':'smooth_l1','temporal':False}:
        raise ValueError('This package requires Smooth L1 only, with no temporal loss')
    expected={'w0':(64,120),'b0':(64,),'w1':(64,64),'b1':(64,),'w2':(60,64),'b2':(60,),'mean':(4,),'scale':(4,)}
    for name,shape in expected.items():
        if weights[name].shape!=shape or not np.isfinite(weights[name]).all():
            raise ValueError('Invalid model tensor: '+name)
    if np.any(weights['scale']<=0):raise ValueError('Invalid normalization scale')
    return weights


def predict_history(history,weights):
    """30 chronological one-minute rows, columns T1/RH1/T2/T3, in °C/%RH."""
    x=np.asarray(history,dtype='float32')
    if x.shape!=(30,4) or not np.isfinite(x).all():
        raise ValueError('Expected 30 finite rows with four channels, oldest to newest')
    h=((x-x[-1:,:])/weights['scale']).reshape(1,120)
    for layer in range(3):
        h=h@weights[f'w{layer}'].T+weights[f'b{layer}']
        if layer<2:h=np.tanh(h)
    return (h*weights['scale'][1]+x[-1,1])[0]


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path)
    args=parser.parse_args();record=json.loads(args.input.read_text(encoding='utf8'))
    if record.get('channels')!=CHANNELS:raise ValueError('Channel order must be T1, RH1, T2, T3')
    forecast=predict_history(record['history'],load_model())
    result={'forecast_origin_kst':record.get('forecast_origin_kst'),'minutes_ahead':list(range(5,301,5)),
            'predicted_rh_percent':forecast.tolist(),'model':'Smooth L1 only, seed 17','temporal_loss_coefficient':0}
    text=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
    if args.output:args.output.write_text(text,encoding='utf8')
    else:print(text)
