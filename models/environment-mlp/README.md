# 환경 예측 MLP

**웹에서 볼 5시간 습도 예측**과 **분무 계획을 바꿔 보는 60분 실험**은 서로 다른 질문에 답합니다.

| 구분 | [최종 5시간 모델](2026-12-03-smooth-l1-final/) | [기존 60분 모델](2026-10-01/) |
|---|---|---|
| 목적 | 지금까지의 변화가 이어지면 습도가 어떻게 달라질까? | 분무 계획을 바꾸면 가상 사육장 환경이 어떻게 달라질까? |
| 학습 자료 | CAGE-002 온습도 실측 기록 | 가상 사육장에서 생성한 합성 자료 |
| 입력 | 1분 간격의 최근 30개 측정값, 각 행은 T1, RH1, T2, T3 순서 | 30분의 환경과 펌프 이력, 향후 60분의 분무 계획 |
| 출력 | 5분 간격으로 5시간의 상대습도 60개 | 1분 간격으로 60분의 공기 온도, 습도, 두 표면 온도 |
| 구조 | 120 → 64 → 64 → 60 | 210 → 128 → 128 → 240 |
| 실행 | Django 서버에서 NumPy로 추론 | Gateway 실험 코드로 CPU 평가 또는 별도 GPU에서 추론 |

## 웹에 표시되는 습도

Pi의 측정 기록이 저장되면 [서버](../../web/server/edge/forecast.py)가 연속된 30개 시점의 센서 품질과 배치 버전을 확인합니다. 각 채널의 마지막 측정값을 기준으로 최근 변화를 계산하고, 예측한 변화량을 기준 습도에 더합니다. 학습에는 Smooth L1 손실만 사용했습니다.

웹은 [최종 가중치](2026-12-03-smooth-l1-final/final_mlp_smooth_l1_seed17.npz) 한 개를 사용합니다. [손 분무 보정 실험](2026-11-30-manual-mist-research/)의 보정값을 더하지 않습니다. 미래의 환기나 분무 계획은 입력에 없으며, 이 예측으로 실제 펌프를 작동시키지 않습니다. 설치 절차는 [배포와 점검 방법](../../web/server/docs/humidity-forecast.md)에 있습니다.

### 평가표의 ‘기존 MLP’는 어떤 모델인가요?

[평가표](2026-12-03-smooth-l1-final/evaluation_summary.json)의 1.998%p와 1.691%p는 **동일한 5시간 실측 구간**에서 [비교용 5시간 MLP](2026-12-03-smooth-l1-final/reproducibility/baseline_old_seed17.npz)와 최종 모델의 평균절대오차를 비교한 결과입니다. 두 수치는 각각 세 번 학습한 결과의 평균입니다. 웹에서 사용하는 최종 가중치 한 개(seed 17)의 평가 오차는 1.690%p였습니다. 겹치는 2,308개 구간을 모델 개발 중에 검토한 결과로, 새 사육장에 대한 독립 평가나 아래 60분 모델과의 비교로 해석할 수 없습니다.

## 60분 분무 계획 실험

가상의 사육장에 같은 과거 이력을 주고 분무 계획만 바꿔 온습도 변화를 비교합니다. `SIMULATION_ONLY`는 가상 이력, `SHADOW_ONLY`는 실측 이력으로 예측합니다. 두 모드 모두 실물 제어에 사용하지 않습니다. [실험 기록과 파일 목록](2026-10-01/)에 평가 조건이 정리되어 있습니다.

[60분 모델 명세](manifest.json)는 `2026-10-01/`의 센서 구성별 가중치 3개와 학습 보고서를 가리킵니다. 네 파일의 해시는 일치하며 CPU에서 합성 입력으로 추론할 수 있습니다. 학습 당시와 현재의 실험 코드 및 설정은 해시가 다릅니다. 같은 학습 과정을 재현했다는 의미는 아닙니다. 5시간 모델은 [별도의 명세](2026-12-03-smooth-l1-final/model_manifest.json)를 사용합니다.

| 확인할 내용 | 코드 |
|---|---|
| 가상 환경·데이터 생성·학습·CPU 예측·평가 | [predictive_misting.py](../../gateway/experiments/environment_sim/predictive_misting.py) |
| GPU에서 예측하는 프로그램 | [gpu_predict.py](../../gateway/experiments/environment_sim/gpu_predict.py) |
| Pi의 요청과 결과 검사 | [environment.py](../../gateway/habitat/compute/environment.py) |
| GPU API와 예측 프로세스 관리 | [environment_api.py](../../gateway/habitat/gpu/environment_api.py) |
| 실험 조건 | [simulation_config.json](../../gateway/experiments/environment_sim/simulation_config.json) |

별도의 [데이터셋 생성 코드](../../gateway/habitat/compute/environment_dataset.py)와 [평가 코드](../../gateway/habitat/compute/environment_evaluation.py)도 있습니다. 이 도구가 있다는 사실만으로 실측 데이터 재학습이 완료된 것은 아닙니다.

[CPU 평가 절차](2026-10-01/#추론-코드와-함께-검증하기)는 저장소 밖의 임시 폴더에 결과를 남깁니다. GPU 서비스는 같은 폴더의 `model_3sensors.npz`와 `training_report.json`을 사용합니다. `HABITAT_ENV_MODEL_DIR`은 60분 모델용 설정입니다.

분무 시간 입력은 학습 당시와 같이 6초를 기준으로 나눕니다. 현재 가상 실험에서 비교하는 분무 시간은 최대 3초입니다. 6초는 숫자를 변환하는 기준이며 장치의 허용 시간이 아닙니다.
