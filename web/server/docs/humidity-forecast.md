# CAGE-002의 5시간 습도 예측

Pi가 기존 경로 `POST /v1/edge/sync`로 측정값을 보내면 Django가 저장을 마친 뒤 [Smooth L1 MLP](../../../models/environment-mlp/2026-12-03-smooth-l1-final/)를 실행한다. 브라우저를 닫아도 센서 기록이 도착하면 계산한다. Pi 재설치, 펌웨어 변경, 별도 GPU는 필요 없다.

## 배포 전 확인

1. 운영 버전과 이 변경을 비교한다. 특히 운영에만 있는 카메라 경로와 설정을 보존한다. 기존 가상환경과 동일한 설정을 갖춘 시험 서버에서 먼저 검증한다.
2. 저장소의 `web/server`와 `models/environment-mlp/2026-12-03-smooth-l1-final` 사이의 상대 경로를 유지한다. 실행에는 모델 폴더의 `predict.py`, `model_manifest.json`, `final_mlp_smooth_l1_seed17.npz`가 필요하다. 파일을 자동 변환하지 않는다. 아래 자체 검사는 모델 폴더 전체를 사용한다.
3. 같은 매장에 등록된 `PI-001`과 `CAGE-002`의 연결을 확인한다. 내부 사육장 ID의 기본값은 저장소의 공간 설정에 있는 `ef17c3f7-329b-4b14-8be4-b720c8666e31`이다. 운영 DB에서 해당 사육장 ID가 다르면 서버 환경변수 `HABITAT_FORECAST_ENCLOSURE_ID`에 실제 내부 ID를 지정한다. 수집 장치의 기하 설정과 센서 배치 버전은 모두 1이어야 한다.

저장소 루트에서 서버용 가상환경을 활성화한 뒤 다음 순서로 확인한다.

```sh
cd web/server
python -m pip install -r requirements.txt
python ../../models/environment-mlp/2026-12-03-smooth-l1-final/selfcheck.py
python manage.py check
python manage.py shell -c "from edge.forecast import load_release; load_release(); print('Model OK')"
python manage.py test habitat.test_camera_ir edge.test_forecast edge.test_mist_policy
python manage.py migrate --plan
cd ..
npm ci
npm run test:source
npm run build:static
```

카메라와 예측의 상호 영향을 확인하려면 웹 폴더에서 [브라우저 통합 시험](../../README.md#운영-카메라-재연결)도 실행한다. 이때 공개 모델의 합성 예시와 임시 영상만 사용한다.

## 운영 반영과 확인

1. 운영 DB를 백업하고 이전 버전으로 복구할 수 있는지 확인한다. 서버 의존성과 모델 파일을 준비한 뒤 마이그레이션 계획을 검토한다. 새 항목은 예측 전용 테이블을 만드는 `edge.0003_humidityforecast`다. `web/server`에서 `python manage.py migrate`를 실행하고 API 서버를 갱신한 뒤 `web/dist-static` 빌드를 배포한다.
2. 평소처럼 Pi가 전송한 측정 시각이 갱신되는지 확인한다. 권한이 있는 계정으로 **환경 → CAGE-002 → 습도 예측**을 연다. 직접 접근 경로는 `#environment/{내부 사육장 ID}?mode=forecast`다.
3. `GET /api/enclosures/{id}/forecast/`가 `ready`이면 기준 실측과 이후 5분부터 300분까지 60개 값을 확인한다. `origin_at`은 예측 기준, `measured_at`은 마지막 입력 샘플, `generated_at`은 계산 시각이다. 다음 5분 경계와 새 센서 전송 후 기준 시각이 바뀌는지 확인한다. 동일 전송을 재수신해도 같은 시각에 발행된 예측은 덮어쓰지 않는다.
4. 예측만 중단하려면 `HABITAT_FORECAST_ENCLOSURE_ID`를 명시적으로 빈 문자열로 설정하고 API 프로세스에 적용한다. 변수를 삭제하면 기본값이 적용된다. 측정값과 기존 예측 테이블을 지울 필요가 없다.

## 그래프가 비어 있을 때

매분 기준 시각까지 Pi가 수신한 최근 30초 이내 실측 중 마지막 값을 사용한다. 그 시각보다 뒤의 값으로 빈 곳을 채우지 않는다. 입력은 시간순 30행이며 열 순서는 T1, RH1, T2, T3다. 누락분이 뒤늦게 서버에 도착하면 같은 5분 구간 안에 다시 계산할 수 있다.

| 응답 사유 | 확인할 항목 |
| --- | --- |
| `waiting`, `history_incomplete` | 30분 연속 측정과 새 기준 시각 이후의 첫 전송 여부 |
| `stale`, `offline` | 측정 시각, MQTT 연결, Pi와 서버 시계, 동기화 응답 |
| `sensor_error`, `simulation`, `configuration_changed` | 센서 품질, 데이터 출처, 단위와 배치 버전 |
| `not_configured`, `model_unavailable` | 사육장 연결, 모델 파일 경로, 체크섬과 NumPy 설치 |

## 분무 판단 범위

모델은 최근 온습도로 습도 추세를 예측한다. 앞으로의 분무나 환기 일정은 입력에 없다. 공기 습도로 벽면과 바닥재의 건조 상태를 판정하지 않는다.

서버는 검증된 예측 오차 범위와 표면 상태가 없으면 분무 판단을 보류한다. `edge.mist_policy.simulate_cycle`은 시험용 조건에서만 분무 시간과 중단 사유를 계산한다. `hardware_execution_allowed`는 항상 거짓이다. 운영 전에는 실제 분사량과 표면 건조 이력으로 기준을 검증하고, 수위 저하, 누수, 통신 단절, 재시작과 중복 명령 시 실물 장치의 정지를 별도로 시험해야 한다.

이 배포에서 R15 분무 브리지를 활성화하지 않는다. 현재 웹 서버가 지원하지 않는 R15 전용 명령 상태가 센서와 한 묶음으로 전송되면 동기화 요청 전체가 거절될 수 있다. 브리지 도입 전에 양쪽의 명령 형식과 수신 시험을 먼저 맞춰야 한다.
