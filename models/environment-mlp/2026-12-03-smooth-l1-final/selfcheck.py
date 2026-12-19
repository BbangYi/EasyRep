"""Check hashes and inference using a fully synthetic, non-operational fixture."""
from pathlib import Path
import hashlib
import json
import numpy as np
from predict import load_model,predict_history

HERE=Path(__file__).resolve().parent
manifest=json.loads((HERE/'model_manifest.json').read_text(encoding='utf8'))
for name,expected in manifest['file_sha256'].items():
    assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==expected,name
sample=json.loads((HERE/'example_input.json').read_text(encoding='utf8'))
fixture=json.loads((HERE/'synthetic_expected_predictions.json').read_text(encoding='utf8'))
curve=json.loads((HERE/'comparison_first_5h.json').read_text(encoding='utf8'))
assert sample['data_kind']=='synthetic' and fixture['data_kind']=='synthetic_model_output'
assert 'forecast_origin_kst' not in sample
expected_history=[[round(24+.01*i,3),round(65-.1*i,3),round(23.5+.008*i,3),round(25+.012*i,3)] for i in range(30)]
assert sample['history']==expected_history
actual=predict_history(sample['history'],load_model())
assert np.allclose(actual,fixture['final_mlp_rh_percent'],rtol=0,atol=2e-5)
assert fixture['minutes_ahead']==list(range(5,301,5))
assert [row['minutes_after_prediction_start'] for row in curve]==list(range(5,301,5))
assert len(curve)==60 and manifest['representative_seed']==17
assert manifest['training_objective']['temporal_loss_coefficient']==0
base=HERE/'reproducibility/baseline_old_seed17.npz'
with np.load(base,allow_pickle=False) as z:weights={k:z[k] for k in z.files}
x=np.asarray(sample['history'],dtype='float32')
h=((x-weights['mean'])/weights['scale']).reshape(1,120)
for layer in range(3):
    h=h@weights[f'w{layer}'].T+weights[f'b{layer}']
    if layer<2:h=np.tanh(h)
old=(h.reshape(1,60,4)*weights['scale']+x[-1,:])[0,:,1]
assert np.allclose(old,fixture['old_mlp_rh_percent'],rtol=0,atol=2e-5)
summary=json.loads((HERE/'evaluation_summary.json').read_text(encoding='utf8'))
for split in ('train','validation','test'):
    a=summary['final_model_three_seed_summary'][split]
    assert np.isclose(np.mean(a['seed_values']),a['mean'],rtol=0,atol=1e-12)
    assert np.isclose(np.std(a['seed_values'],ddof=1),a['sample_std'],rtol=0,atol=1e-12)
print('PASS: hashes, synthetic fixture predictions for both models, metadata, 60 horizons, and three-seed summaries. Measured-curve inference is not reproduced without its private sensor input.')
