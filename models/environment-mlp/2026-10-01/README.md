# 사육장 환경 예측 MLP

최근 환경 기록과 가상의 분무 계획을 바탕으로, 앞으로 60분 동안의 온도와 습도 변화를 예측하는 모델입니다. 이 폴더에는 온도 센서 구성별 학습 가중치와 학습 기록이 들어 있습니다.

> [!IMPORTANT]
> 이 모델은 **합성 데이터로만 학습**했으며 실제 사육장 환경에서 검증되지 않았습니다. 예측 결과는 시뮬레이션·관찰 용도로만 사용하고, 실제 장치의 제어 명령이나 안전 판단에 사용하지 마세요.

## 빠르게 확인하기

이 폴더는 가상 분무 실험용입니다. 웹 습도 예측은 [최종 5시간 모델](../2026-12-03-smooth-l1-final/)을 사용합니다. Linux 또는 WSL에서 저장소 루트를 기준으로 파일을 확인하세요.

```bash
cd models/environment-mlp/2026-10-01
sha256sum --check SHA256SUMS
```

네 파일 모두 `OK`로 표시되면 저장된 파일이 기록된 SHA-256과 일치합니다. 이 확인은 **파일이 기록된 해시와 일치하는지 확인하는 과정**이며, 추론이 정상 동작하거나 실제 환경에서 정확하다는 뜻은 아닙니다.

학습과 추론 코드는 [Gateway 환경 실험 폴더](../../../gateway/experiments/environment_sim/)에 있습니다.

## 들어 있는 파일

| 파일 | 용도 |
| --- | --- |
| [model_1sensors.npz](model_1sensors.npz) | 온도 센서 1개 구성의 가중치 |
| [model_2sensors.npz](model_2sensors.npz) | 온도 센서 2개 구성의 가중치 |
| [model_3sensors.npz](model_3sensors.npz) | 온도 센서 3개 구성의 가중치. Gateway의 CUDA 추론 코드가 사용 |
| [training_report.json](training_report.json) | 학습 시점, 데이터 분할, 검증 손실, 소스와 가중치 해시 |
| [SHA256SUMS](SHA256SUMS) | 가중치 3개와 학습 보고서의 무결성 확인값 |

각 가중치는 약 271 KiB입니다. 학습 데이터 원본과 중간 체크포인트는 포함하지 않습니다.

## 모델은 무엇을 예측하나요?

```text
최근 30분의 환경·분무 기록 + 앞으로 60분의 가상 분무 계획
                              ↓
                        환경 예측 MLP
                              ↓
      앞으로 60분의 공기 온도·습도·따뜻한 면 온도·차가운 면 온도
```

입력 기록은 1분 간격이며, 미래 입력에는 **후보 분무 동작만** 사용합니다. 미래의 센서 측정값이나 날씨를 미리 안다고 가정하지 않습니다. 출력은 미래 **예측값**으로, 현재 센서의 실측값과 구분해야 합니다.

모델 구조는 `210 → 128 → 128 → 240`이며 은닉층에 `tanh` 활성화 함수를 사용합니다. 210개 입력은 30분 이력 150개와 후보 동작 60개로, 240개 출력은 60분 × 4개 예측 채널로 구성됩니다.

## 학습과 검증 기록

2026년 10월 1일에 합성 데이터로 학습했습니다. 각 모델은 학습 구간 15,680개와 검증 구간 2,352개를 사용했으며, **검증 손실이 가장 낮은 시점**의 가중치를 선택했습니다.

| 온도 센서 구성 | 선택된 학습 epoch | 검증 손실: 스케일된 MSE |
| --- | ---: | ---: |
| 1개 | 109 | 0.007908 |
| 2개 | 120 | 0.003853 |
| 3개 | 105 | 0.003773 |

위 값은 스케일된 검증 손실로, 섭씨 온도 오차나 습도 오차를 직접 나타내지 않습니다. 실측 데이터 성능은 아직 확인되지 않았습니다. 자세한 데이터 분할과 원래 수치는 [학습 보고서](training_report.json)를 참고하세요.


## 합성 데이터 평가 결과

2026년 11월 26일, Gateway 코드와 가중치를 각각 고정한 뒤 `--evaluate --check`를 실행했습니다. 1·2·3개 온도 센서 모델을 각각 **합성 테스트 구간 2,352개**로 평가했고, 모델 로딩과 가상 제어 조건을 포함한 8가지 검사는 `PASS`였습니다.

아래는 **3센서 모델**의 평균 절대 오차(MAE)입니다. `%p`는 상대습도의 퍼센트포인트입니다.

| 예측 시점 | 공기 온도 MAE | 상대습도 MAE |
| --- | ---: | ---: |
| 5분 | 0.0429 °C | 0.2961 %p |
| 10분 | 0.0501 °C | 0.3538 %p |
| 30분 | 0.0728 °C | 0.5834 %p |
| 60분 | 0.1048 °C | 1.0235 %p |

이 수치는 현재 Gateway의 가상 환경에서 얻은 합성 테스트 결과입니다. **실제 사육장의 온습도 정확도나 물·전력 절감 효과를 보장하지 않습니다.**

- 환경: GitHub Actions Ubuntu 26.04.1, CPU, Python 3.10.22, NumPy 1.26.4
- 코드: Gateway 커밋 [`2f87006`](https://github.com/BbangYi/EasyRep/commit/2f87006b02e3afa26cd660c7103c4c14acc54452)
- 모델: [`c332f71`](https://github.com/BbangYi/EasyRep/tree/c332f71686992222867895e1554435fca17a9501/models/environment-mlp/2026-10-01)의 가중치와 보고서
- 확인 범위: 세 모델의 로딩·합성 예측, 가상 입력·동작 조건, 파일 무결성. CUDA 실행, 실물 GPIO·펌프·밸브, 동물 적합성, Pi·SaaS 연동은 이번에 검사하지 않았습니다.
- [평가 실행 로그](https://github.com/BbangYi/EasyRep/actions/runs/45836594258)

## Gateway·GPU 연동 상태

- 가중치와 학습 보고서의 해시는 GPU 데스크탑 원본 및 GitHub에 저장된 파일과 각각 대조했습니다.
- 확인한 Gateway 코드와 설정은 **학습 보고서에 기록된 당시 파일과 해시가 다릅니다**. 이번 CPU 합성 평가에서 세 모델의 로딩과 추론은 통과했지만, 학습 당시 파일과 동일하다는 뜻은 아닙니다. CUDA와 실제 환경은 별도 확인이 필요합니다.
- Gateway 코드는 `HABITAT_ENV_MODEL_DIR` 환경 변수로 모델 디렉터리를 지정합니다. 운영·평가 파일은 저장소 밖의 실행 디렉터리에서 관리하고, Pi·GPU·SaaS의 설정은 각 환경에 맞게 구성하세요.
- [파일 명세](../manifest.json)에 이 버전의 해시와 크기가 기록되어 있습니다.

### 추론 코드와 함께 검증하기

저장소 루트에서 Python과 NumPy가 준비된 시험 환경으로 실행합니다. 매번 빈 임시 폴더에 평가 파일을 만들어 이전 결과를 보존합니다.

```bash
(
  set -e
  m=models/environment-mlp/2026-10-01
  (cd "$m" && sha256sum --check SHA256SUMS)
  d=$(mktemp -d)
  export HABITAT_ENV_MODEL_DIR="$d"
  cp "$m"/model_*sensors.npz "$m/training_report.json" "$d/"
  echo "$d"
  cd gateway
  python3 experiments/environment_sim/predictive_misting.py --evaluate --check
)
```

이 명령은 합성 데이터로 평가·검사를 실행하고 `prediction_results.json`과 `prediction_checks.json`을 모델 폴더에 기록합니다. 위의 합성 데이터 평가는 격리된 임시 폴더에서 이 명령을 실행한 결과입니다.

<details>
<summary>학습 당시 파일과 Gateway 브랜치의 SHA-256 비교</summary>

비교한 Gateway 커밋: [`2f87006`](https://github.com/BbangYi/EasyRep/commit/2f87006b02e3afa26cd660c7103c4c14acc54452)

| 파일 | 학습 당시 보고서 | Gateway 브랜치 |
| --- | --- | --- |
| `predictive_misting.py` | `547efea658c3ae3870cee9b5eca4d4defe1921777a545feab64e37956f9c629c` | `9c97f1a7f36c361d8ec38aec04518be81f6ab289e195eb768a0949bac1773074` |
| `simulation_config.json` | `2d2f282603cc921c4e1e40ef060696a8861ada1b7cdb783d4639be1dc826c178` | `1d8666c0589904f960350fa37a03d400c7386b4738bae43169b65f68e62041be` |

</details>
