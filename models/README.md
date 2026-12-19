# EasyRep 모델 안내

웹의 **습도 예측**에 쓰는 파일은 [최종 Smooth L1 가중치](environment-mlp/2026-12-03-smooth-l1-final/final_mlp_smooth_l1_seed17.npz)입니다. 서버가 [추론 코드](environment-mlp/2026-12-03-smooth-l1-final/predict.py)를 불러와 실행합니다. [웹 배포 안내](../web/server/docs/humidity-forecast.md)에서 필요한 파일과 확인 방법을 볼 수 있습니다.

| 용도 | 입력과 결과 | 실행 위치 |
|---|---|---|
| [5시간 습도 예측](environment-mlp/2026-12-03-smooth-l1-final/) | CAGE-002의 30분 실측에서 5분 간격의 습도 60개 예측 | Django 서버 |
| [60분 분무 계획 비교](environment-mlp/2026-10-01/) | 환경 이력과 가상 분무 계획에 따른 온습도 및 표면 온도 변화 | [합성 환경 실험](../gateway/experiments/environment_sim/) |
| [손 분무 보정 연구](environment-mlp/2026-11-30-manual-mist-research/) | 특정 손 분무 사례로 기존 예측에 더할 보정값 추정 | 과거 실험 자료, 웹에 미적용 |
| [공간 온도 추정](thermal-air/) | 세 지점 온도로 공간 온도를 추정하고 별도 수식으로 냉난방 부하 계산 | [열전달 모델](../gateway/habitat/digital_twin/air/), 학습 가중치 불필요 |
| [개체 탐지](lizard-hybrid-hinge-v1/) | 탐지 후보 판별 및 점수 결합 | [영상 분석 프로그램](../behavior-recorder/) |

[두 환경 모델 비교](environment-mlp/)에서 학습 자료와 평가 조건을 구분합니다. 예측값은 실제 측정 기록과 별도로 저장하며 펌프 작동을 승인하지 않습니다.

## 개체 탐지 자료

작은 판별기와 결합 모델인 `verifier.json`, `joint.json`을 제공합니다. 대형 탐지기와 특징 추출기 가중치는 별도로 준비해야 합니다. [파일 명세](lizard-hybrid-hinge-v1/manifest.json)의 해시와 일치하는 구성요소를 [패키징 도구](../behavior-recorder/scripts/package_hybrid_model.py)로 묶어 사용하세요.

[평가 요약](RESULTS.md)과 [집계 자료](evaluation-summary.json)는 당시의 개발 평가 결과입니다. 원본 영상과 학습 데이터, 중간 체크포인트는 공개본에서 제외했습니다.
