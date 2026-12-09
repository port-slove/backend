# API 명세서 — 문서 관리 규칙

- **계약의 단일 기준:** `openapi.json`. `python -m scripts.export_openapi`로 실제 애플리케이션에서 생성한다.
- `GET /v1/marine-observation`: 최근 수집 결과의 상태, 수집 시각 및 관측 정보를 반환한다. 공급자가 설정되지 않으면 `status=unavailable`, `reason=not_configured`, `observation=null`이다. 수집 실패 시 `collection_failed`, 마지막 수집 시도 후 10분이 지나면 `collection_overdue`이며 이전 값을 현재 성공값으로 표시하지 않는다. 수집 시각이 무효이거나 미래면 `invalid_collection_time`이다. `freshness=not_assessed`는 수집 시도 주기와 원천 관측의 신선도가 다르다는 뜻이다. 서버 환경변수 `POPO_KMA_API_KEY`, `POPO_KMA_STATION_ID`를 둘 다 설정하면 서버 시작 시 해당 단일 지점의 기상청 수집을 시작한다. 관측 원본은 EUC-KR 인코딩의 쉼표 구분 표로 받으며, 지정 지점의 행을 `TM`(KST)·풍향·풍속·유의파고로 정규화한다. 빈 측정값은 None(비가용)이고, 형식 불일치·음수·미래 시각·디코딩 실패는 비가용이다. 결측 표기 규칙은 공식 활용가이드 확인 전까지 샘플 기준 가정이다.
- 관측 시각·수신 시각은 UTC이며 풍향은 degree, 풍속은 m/s, 유의파고는 m이다. 결측 관측 항목은 null이다. 아직 조류·가시거리·파주기는 제공하지 않는다.
- 외부 연동 없이 제공된 형식을 검증하는 POST 경로는 `/v1/simulation/sea-observation`, `/v1/simulation/buoy-observation`, `/v1/simulation/sea-forecast`, `/v1/simulation/small-zone-forecast`이다. 입력은 저장하거나 실제 기상청을 호출하지 않으며, 응답에는 항상 `source_mode=simulation`과 `data_kind=observation` 또는 `forecast`가 포함된다. 모의값은 실측으로 이용하면 안 된다.
- `/v1/simulation/sea-forecast-page`는 해상예보 항목 목록과 `resultCode`, `resultMsg`, `numOfRows`, `pageNo`, `totalCount`, `dataType`을 함께 보존한다. 이 평평한 묶음은 시뮬레이션 입력을 위한 자체 형식이며 공급자의 실제 응답 중첩 구조를 검증한 것은 아니다.
- `POST /v1/simulation/marine-series`는 요청에 포함된 모의 기상 종합 또는 부이 관측 목록에서 지정된 관측소·조회 시각 이전의 마지막 값을 반환한다. 서로 다른 값이 같은 지점·시각에 있으면 비가용이다. 관측 경과 초와 600초 수집 주기 안내를 제공하지만, 관측장비의 생산주기는 다를 수 있으므로 신선도는 평가하지 않는다. 저장·자동 수집은 하지 않는다.
- 종합·부이 관측의 `TM`은 KST `yyyyMMddHHmm`으로 받아 `observed_at`을 UTC로 제공한다. 부이는 두 센서와 유의파고·파주기 등 입력 필드를 각각 보존한다. 해상예보의 `tmFc`는 시간대 정보가 제공되지 않아 원문 그대로 보존한다. 소해구 예측의 `tma_fc`, `tma_ef`는 UTC `yyyyMMddHH`이며 발표 후 75시간 이내 3시간 간격을 검증한다. 예측값은 실제 선박 위치의 관측값과 다를 수 있다.
- 시뮬레이션 입력의 결측 측정값은 `null`이며 알 수 없는 필드, 범위를 벗어난 방향·좌표·음수 속도·파고는 HTTP 422로 거절한다. 공급자별 결측 코드 의미가 확정되지 않았으므로 음수 결측 코드를 임의로 해석하지 않는다.
- `POST /v1/simulation/ais-position`은 AISStream `PositionReport` 형태의 모의 메시지에 대해 원문과 기본 좌표 검사 결과를 반환한다. 정상 좌표도 독립 위치 검증 전에는 `unverified`이며 권고·선석 배정 상태는 `held`다. AIS 위치 미제공 코드와 범위 초과는 별도 사유다. 단일 AIS UTC 초 값으로 관측 날짜와 시각을 알 수 없어 `observed_at`은 null이고 서버 수신 시각은 UTC로 표시한다. 이 경로는 메시지를 저장하거나 실제 AIS를 수집하지 않는다.
- `POST /v1/simulation/ais-track-validation`은 전체 관측·수신 시각이 제공된 모의 위경도 목록의 입력 순서를 보존하며 중복, 동일 시각 상충, 시간 역행, 좌표 결측·범위와 모의 최대속도 초과를 구분한다. 속도는 구면 최단거리와 관측 간격의 예시값이며 잘못된 공급자 데이터는 비교 기준으로 사용하지 않는다. 실제 항로·육지 통과·독립 위치 검증이 아니므로 위치는 항상 미검증, 권고·배정은 보류다.
- `POST /v1/simulation/radar-crosscheck`는 사용자가 짝지은 모의 AIS·레이더 관측의 구면 근사 거리와 관측 시각 차이를 입력된 모의 한도와 비교한다. 시각 차이가 한도를 넘으면 `inconclusive`이며 거리 불일치로 취급하지 않는다. 일치해도 실제 검증이 아니므로 위치는 미검증이고 권고·배정은 보류다. 다중 레이더 대상 자동 매칭·실제 레이더 수집은 수행하지 않는다.
- `POST /v1/simulation/radar-objects`는 사용자가 제공한 모의 센서·객체 ID와 좌표·속도·침로·시각 목록을 입력 순서대로 보존한다. 좌표가 없으면 위치 비가용, 좌표가 있어도 위치 미검증과 선박 연결 미확정이다. 실제 레이더 공급자 메시지 스키마를 구현한 것은 아니며 자동 수집·매칭·저장을 하지 않는다.
- `POST /v1/simulation/ais-analysis`는 모의 항적 검사와 선택적 레이더 비교, 예시 신뢰도 점수를 같은 계산시각에 연결한다. 레이더의 AIS 측 좌표·관측·수신시각과 선박 ID는 항적의 마지막 관측과 일치해야 한다. 거리 기반 이동 이상과 AIS 보고 대지속력 이상은 서로 다른 모의 근거다. 관측이 한 건이거나 보고 속도가 없으면 필요한 근거가 부족해 신뢰도 점수와 경고 유무를 임의로 확정하지 않는다. AIS 대지속력 102.3kn은 미제공, 102.2kn은 포화값으로 취급한다. 확인된 항적 이상은 점수가 없더라도 경고한다.
- `POST /v1/simulation/alerts`는 모의 점수 40점 미만 또는 모의 항적 이상을 확인 필요 목록과 `red_diamond` 표시 힌트로 제공한다. 목록은 호출자가 입력한 모의 심각도 순이며 실제 심각도는 산출하지 않는다. 조건 판정에 필요한 정보가 부족하면 별도 `unresolved`에 둔다. 실제 지도 표시·외부 알림은 하지 않는다.
- `POST /v1/simulation/jit`은 입력받은 **모의 검증 상태**, 거리·속도·선석 가용시각·기상·연료 계수로 ETA, Target ETA, 예시 권고속도와 연료·CO₂ 추정치를 계산한다. 응답은 언제나 `source_mode=simulation`, `kind=example_estimate`, `model_version=example-jit-v3`이다. 입력된 `verified`는 시뮬레이션에서 사용자가 지정한 상태일 뿐 실제 위치 검증의 증거가 아니다. 미검증 위치는 보류하고, 목표가 불가능하면 속도를 강제로 최저·최고에 맞추지 않는다.
- 예시 속도 손실률은 `min(0.3, 0.005 × 풍속(m/s) × max(0, cos(상대풍향)) + 0.02 × 파고(m))`, 연료 사용률은 `기준 사용률 × (선속 / 기준 선속)^3`이다. 상대풍향은 바람이 불어오는 방향과 진행 방향의 각도로 0°는 정면, 180°는 후방이다. 예시식은 후풍의 이득을 따로 계산하지 않는다. 대지 진행 속도는 손실 적용 후 대수속력에 입력된 항로 방향 조류 성분(kn)을 더한다. 항해 연료와 입력된 대기 연료를 같은 비교 조건에서 더하고 입력된 연료별 tCO₂/t 계수를 적용한다. 음수 절감도 보존한다. 개별 선박 실측 성능은 반영하지 않고 CII를 CO₂ 계수로 취급하지 않는다. 이 값은 시연용 가상 추정치이며 실제 항해 권고가 아니다.
- JIT의 `distance_nm`은 관측시각 기준 잔여 항로 거리이며 `current_speed_kn`은 예시 기상 손실 적용 전의 모의 대수속력이다. 계산시각까지 같은 속도·기상이 유지됐다고 가정해 잔여 거리를 갱신한다. 이미 도착했거나 관측이 오래돼 잔여 거리를 산출할 수 없으면 비가용이다. AIS 대지속력(SOG)을 그대로 대수속력으로 간주해서는 안 된다.
- ETA·JIT의 필수 `current_along_track_kn`은 항로 진행 방향 조류 성분(kn)으로, 순방향은 양수·역방향은 음수다. 값이 없으면 임의로 0을 사용하지 않는다. 조류를 포함한 진행 속도가 0 이하이면 비가용이다. 조류 성분은 모의 입력이며 조류 관측 연동은 아직 없다.
- `POST /v1/simulation/ocean-current`는 입력된 모의 조류 속도(m/s), 조류가 향하는 방향과 계획 침로로 항로 방향 조류 성분(kn)을 계산한다. 방향 정의는 `towards`를 명시해야 하며 바람이 불어오는 방향과 혼동하지 않는다. 속도·방향·침로가 누락되면 성분은 null이다. 실제 조류는 수집하지 않는다.
- `POST /v1/simulation/current-vessel-decision`은 같은 관측시각의 모의 조류와 운항 스냅샷을 받아 조류 성분 → ETA → 선석 → JIT 예시를 연결한다. 조류 입력이 불충분하거나 관측시각이 다르면 결정을 만들지 않는다. 서로 다른 관측소·선박 위치 사이의 지리적 유효성과 항로 전 구간의 조류는 검증하지 않는다.
- `POST /v1/simulation/eta`는 선석 조건 없이 같은 모의 현재 속도·기상 산식으로 ETA를 반환한다. JIT의 ETA와 같은 계산을 사용하며, 미검증 위치 또는 오래된 관측은 각각 보류·비가용이다. 반환값은 실제 ETA가 아닌 시뮬레이션 예시다.
- `POST /v1/simulation/reliability`는 호출자가 제공한 모의 증거에 대해 `example-reliability-v2` 점수를 계산한다. 100점에서 좌표 부적합 60점, 공급자 실패 40점, 위치 급변 35점, 속도 이상 25점, 레이더 불일치 40점을 감점하고 최저 0점으로 한다. 위치 급변 또는 속도 이상 근거가 null이면 점수는 비가용이다. 점수가 40점 미만이거나 위치 급변이면 경고한다. 시간 경과에 따른 점수 가산은 없다. 모의 증거를 입력받을 뿐 실제 이상탐지·레이더 검증을 수행하지 않으므로 위치는 미검증이며 권고·배정은 보류다.
- `POST /v1/simulation/berth-recommendation`은 입력된 모의 ETA·선박 제원과 후보 선석의 선종·길이·흘수·가용시각을 비교한다. 적합한 후보 중 예상 대기가 가장 짧은 선석을 추천하고, 대기가 같으면 선석 ID 사전순으로 선택한다. `target_eta`는 모의 ETA와 선석 가용시각 중 늦은 시각이다. 후보가 없거나 ETA가 과거이면 비가용이고, 미검증 위치는 보류한다. 이 결과는 `simulation` 예시이며 실제 선석 배정을 변경하지 않는다. 복수 선박 동시 배정·하역시간·향후 선석 점유는 계산하지 않는다.
- `POST /v1/simulation/cargo-prediction`은 모의 선박·선석·화물·진행률과 과거 이력으로 하역 종료를 추정한다. 같은 선석·선종·화물 이력의 처리량에 최근성·선박 유사도·동일 선박 여부를 반영한 가중 중앙값을 구하고 현재까지 누적 처리량과 진행률로 혼합한다. 이력은 최소 3건, 유효 표본수는 최소 2가 필요하다. 관측시각 이후의 이력은 거절한다. 총 물량과 이력은 톤 기준이며 결과는 `uncalibrated_example_estimate`다. 완료로 관측된 경우 실제 종료시각을 추정해 넣지 않는다.
- 하역 예측은 [하역·접안 시간 연구](https://doi.org/10.1016/j.cstp.2024.101351)와 [선박별·선석별 이력의 중요성을 분석한 연구](https://www.mdpi.com/2305-6290/10/10/221)를 참고한 자체 예시다. 논문 모델의 구현이 아니며 실제 항만 데이터나 시계열 검증으로 정확도 개선을 입증하지 않았다. 날씨·장비 변동, 자동 선석 일정 변경·영향 선박 재계산은 포함하지 않는다.
- `POST /v1/simulation/cargo-impact`는 모의 하역 예측의 종료시각을 입력된 같은 선석의 모의 선박별 JIT 가용시각으로 적용해 이전·이후 결과를 각각 계산한다. 하역 예측이 비가용이면 영향 계산도 비가용이다. 수동 요청 내 결과이며 실제 선석 일정이나 권고를 저장·변경·전송하지 않는다.
- `POST /v1/simulation/arrival-order`는 사용자가 승인한 **전체 모의 선박의 총 대기시간 최소화**를 목표로 적합한 선석 배정과 순서를 전수 탐색한다. 처리량 제한을 위해 선박 1~6척, 선석 1~3개, 선박별 하역시간 1~10080분을 받는다. 동일 선석 동시 점유를 허용하지 않으며 선박 하역시간은 선석과 무관한 고정 입력이다. 미래 선박을 위해 선석을 비워두는 순서도 고려한다. 미검증 선박이 하나라도 있으면 전체 계획을 보류한다. 이 최적성은 입력된 작은 모의 문제에만 적용되며 실제 배정을 변경하지 않는다.
- `POST /v1/simulation/vsr-check`은 호출자가 제공한 모의 해역 포함 여부, 속도와 제한속도를 비교한다. 해역 내에서 속도가 제한을 초과할 때 `exceeded`, 같거나 낮으면 `compliant`, 해역 밖이면 `outside`다. 미검증 위치는 `held`다. 모의 제한속도와 해역 여부는 실제 VSR 규정이나 지리 판정을 의미하지 않는다.
- `POST /v1/simulation/kpis`는 모의 스냅샷을 집계한다. 접근·묘박·확인 필요 건수, 묘박 평균 대기시간, 전송·수용 건수와 수용률을 반환한다. 수용률 분모는 응답 대기를 포함한 전송 건 전체이고 미전송 초안은 제외한다. 전송 건이 없거나 묘박 시각이 불완전할 때 해당 비율·평균은 null이다.
- 당일 연료·CO₂ 값은 입력된 **모의 추정 절감량**이며 실제 절감량이 아니다. 날짜 경계는 한국시간이다. 입력 집계가 완전하다고 명시된 경우에만 총량을 반환하고 음수도 보존한다. 응답의 `refresh_interval_seconds=300`은 클라이언트 갱신 간격 안내이며 서버가 자동 수집하거나 갱신하지 않는다.
- `POST /v1/simulation/berth-timeline`은 입력된 모의 하역·접안 예정·대기 구간을 `today`, `12h`, `48h` 범위로 반환한다. 오늘은 한국시간 자정부터 다음 자정, 12/48시간은 계산 시각부터다. 표시 범위에 걸친 구간은 잘린 표시 시간과 원본 시간을 함께 반환하며, 같은 선석에서 하역·접안 예정 구간이 겹치면 충돌을 표시한다. 대기 구간은 선석 점유로 계산하지 않는다. 실제 선석 배정을 조회하거나 변경하지 않는다.
- `POST /v1/simulation/reoptimization`은 같은 모의 선박의 이전·변경 JIT 입력을 같은 계산시각에 각각 산출하고 변경된 필드를 제공한다. 변경 입력의 관측·수신시각은 이전보다 역행할 수 없다. 변경 후 위치 미검증이나 불가능 상태가 되면 이전 권고를 새 결과로 대체하지 않는다. 자동 이벤트 수집이나 저장·실제 전송은 하지 않는다.
- `POST /v1/simulation/vessel-decision`은 하나의 모의 운항 스냅샷으로 ETA → 적합 선석 추천 → 그 선석의 목표시각을 이용한 JIT 예시를 연결한다. 각 단계는 같은 계산시각과 입력 출처를 사용한다. 미검증·후보 없음·불가능한 속도는 후속 단계를 보류하거나 실패를 전달한다. 입력된 위치 검증 상태는 모의 시나리오일 뿐 실제 검증 증거가 아니며 실제 배정·전송을 하지 않는다.
- `POST /v1/simulation/vessel-track`은 사용자가 지정한 출발항·경유항·도착항과 시각별 위경도를 보존하면서 과거 2시간부터 미래 6시간 범위의 한 시각을 선형 보간한다. 경로 목표 순서와 시각이 맞지 않거나 보수적 구면 근사 속도 상한이 모의 선박 최대속도를 초과하면 입력을 거절한다. 이 검사는 실제 항로 길이나 육지 통과를 증명하지 않는다. 결과는 항상 지리·위치 `unverified`, 권고 `held`이며 실제 위치나 정상 운항 경로로 표시하면 안 된다.
- `POST /v1/simulation/fleet`은 사용자가 선박별로 지정한 출발·경유·도착항과 경로점, 시작시각, 속도 범위를 받아 seed와 선박 ID로 재현 가능한 모의 속도와 경로점 시각을 생성한다. 동일 seed·입력·모형 버전이면 선박 입력 순서와 무관하게 각 선박 결과가 같다. 지도·해안선 검증은 하지 않으므로 모든 결과는 지리·위치 미검증 및 권고 보류다. 실제 항로로 간주하지 않는다.
- `POST /v1/simulation/vessel-map`은 모의 선박 스냅샷의 항해·대기 예상·묘박·위치 검증 필요 상태와 경고 표시 힌트를 만든다. 좌표가 없으면 `position_available=false`, 경고 근거가 부족하면 `alert_status=unknown`이다. 점수 40점 미만 또는 항적 이상에는 `red_diamond` 힌트를 준다. 실제 위치 검증, 지도 타일·UI나 외부 수집은 제공하지 않는다.
- `POST /v1/simulation/vessel-details`는 한 모의 선박의 항적·선택 레이더·신뢰도 분석과 같은 마지막 관측의 지도 표시 힌트를 함께 반환한다. 좌표가 부적합하면 지도 좌표를 제공하지 않고 위치 검증·권고·배정 보류 상태를 유지한다. 실시간 선박 검색이나 저장된 항적 조회는 아니다.
- `POST /v1/simulation/vessel-history`는 요청에 포함된 모의 선박 제원과 과거 2시간 이내 모의 관측을 관측시각 순으로 반환한다. 같은 시각의 중복은 삭제하지 않고 원래 입력 인덱스를 함께 보존한다. 좌표 결측·공급자 오류는 표시 불가능으로 구분하며 위치는 항상 미검증, 권고·배정은 보류다. 실제 선박 데이터베이스나 항적 저장소를 조회하지 않는다.
- 엔드포인트, 메서드, 요청/응답 모델, HTTP 상태 코드, 오류 스키마, 인증 방식이 변경되면 같은 변경에서 명세를 동기화한다. 기존 계약을 유지한 내부 구현만 변경하면 `docs/changes/`에 **계약 영향 없음**과 이유를 기록한다.
- FastAPI가 구현되면 `app.openapi()` 기반 **실제 OpenAPI를 생성하는 명령**을 `config/doc-exporters.json`에 등록하고 명세와 비교한다. 수작업으로 명세를 맞췄다는 주장만으로 실제 코드 일치를 증명할 수 없다.
- `source_mode`, 시간·단위·식별자 의미는 [데이터 계약](../engineering/contracts.md)과 일치해야 한다.
- 새 API는 요청/응답 예시, 정상·오류·경계 테스트를 함께 작성한다. 파괴적인 변경은 소비자 호환성·마이그레이션을 검토한다.
- API 개발 경로가 `config/docs-sync.json`의 패턴에 해당하지 않으면 반드시 패턴을 등록한다.

### 모의 권고 및 이상 선박 조치
`POST /v1/simulation/recommendation-record`는 클라이언트가 제공한 순서별 `events`를 검증한다. `create → approve → send → accept/reject` 순서이며 send 이후 응답이 없으면 pending이다. `position_verified=false`이면 초안만 허용한다. `POST /v1/simulation/incident-record`는 `target`이 `vts` 또는 `coast_guard`인 `create → complete` 기록을 검증한다. 각 이벤트에는 UTC 오프셋이 있는 시각, actor, 선택적인 note가 필요하다. 시간 역행·미래 시각과 잘못된 상태 전이는 422다. 두 API는 입력 이력을 재계산할 뿐 저장, 인증, 실제 승인, 외부 전송을 하지 않는다. 클라이언트 입력의 검증 여부와 actor는 신뢰된 운영 증거가 아니다. KPI의 draft와 approved는 미전송이다.

### 실제 AISStream 수집
`GET /v1/ais/positions`는 Redis 스냅샷(`real:state:{mmsi}`)에서 선박별 최신 위치를 읽어 반환한다. 메모리 내 값을 쓰지 않는다. `POPO_AISSTREAM_API_KEY`와 `POPO_AISSTREAM_BBOX`(최소위도,최소경도,최대위도,최대경도) 또는 `POPO_AISSTREAM_PORT`를 설정해야 하고, Redis는 `POPO_REDIS_URL`(기본 `redis://127.0.0.1:6379/0`)로 연결한다. 상태는 미설정, 설정 오류, 의존성 미설치, 저장소 오류, Redis 연결 불가, 연결 중, 구독 확인 또는 연결 끊김을 구분한다. 수신시각은 UTC이며 단일 AIS 초만으로 전체 관측시각을 복원할 수 없으므로 null이다. 신선도 미평가, 위치 미검증, 권고·배정 보류다.

`GET /v1/ais/analysis`는 선박별 최신 판정(`real:analysis:{mmsi}`)을 반환한다. `status`가 `ok`일 때만 `alert_level`이 NORMAL/WARNING/CRITICAL이다. `unavailable`(popo-ai 응답 실패), `rejected_input`, `not_judged_*`는 `alert_level`이 null이며 정상으로 해석하지 않는다. `alert_level`은 참고 신호이고 권고는 항상 `held`다. 모든 결과에 `model`, `latency_ms`, `observed_at`, `computed_at`을 포함한다.

`GET /v1/ais/analysis/history?mmsi=<숫자>&limit=<1~500>`은 SQLite `ai_analysis_history`에서 해당 선박의 최근 판정 이력을 최신순으로 반환한다. 보관 기간은 7일이다.

`popo-ai` 서비스 주소는 `POPO_AI_URL`(기본 `http://127.0.0.1:8000`)이다. 요청 제한 시간은 0.5초이며 실패하면 정상으로 바꾸지 않고 `unavailable`로 기록한다.

### 인천 기준 MVP 수직 흐름 (`/v1/mvp/*`)
- 모든 결과는 저장된 AISStream 원본 관측(`source_mode=live`)과 요청에 명시된 모의 입력(`source=simulation`)에서만 계산한다. 응답의 `assumptions`에 가정 A1–A14가 함께 나온다. 가정은 설계 값이며 공식 기준이 아니다.
- `GET /v1/mvp/vessels?port=incheon|busan`: 선박별 최신 위치, `freshness`(최신 관측이 30분 넘으면 `stale`, 점수는 바뀌지 않음), 지도 상태(`under_way`·`stationary`·`verification_required`), 신뢰도 점수·상태·감점 근거를 반환한다. 관측이 없으면 `data_status=no_observations`이다.
- `GET /v1/mvp/alerts?port=`: 신뢰도 점수 40 미만 또는 항적 이상 선박을 심각도 순(`high` → `medium`)으로 반환한다. 조치는 `verification_required`이며 실제 VTS·해경 통보는 하지 않는다.
- `GET /v1/mvp/kpis?port=`: 접근(기준점 30 nm 이내·신선) 선박 수, 정지 접근 선박 수, 경고 수. 최근 권고 실행 결과가 있으면 권고·보류 수, 평균 현재 대기시간(h), 연료 절감(t), CO₂ 절감(tCO₂)을 더한다. 권고 전송이 범위 밖이므로 `acceptance_rate`는 항상 `null`이며 사유는 `no_transmission_in_mvp`다. 실행 결과가 없으면 값은 `null`이다.
- `POST /v1/mvp/recommendations`: 요청의 선석 가용시각(`berths[].available_at_utc`, 반드시 시간대 포함)과 선박 제원(속도 범위, 기준 속도·연료)으로 선박별 계획을 계산해 실행 결과를 `mvp_recommendation_runs`에 저장한다.
  - `eta_utc`: 현재 속도로 기준점에 도착하는 시각. `target_eta_utc`: `max(eta, 선석 가용시각)`. 두 값은 별도 필드다.
  - `required_speed_kn`: 목표 도착까지 필요한 속도. 최소·최대 범위를 벗어나도 클램프하지 않는다.
  - `status`: `advised`(권고속도 제시), `held`(신뢰도 경고 또는 최신 위치 무효), `infeasible`(목표 과거 또는 최대 속도 초과), `review`(최소 속도 미만이면 묘박 대기 검토), `eta_unavailable`(정지), `spec_missing`(제원 누락), `berth_unavailable`(선석 입력 없음), `no_observation`(관측 없음).
  - 응답의 `berth_timeline[].source`는 항상 `simulation`이다. 이 API는 권고를 전송하거나 선석을 배정하지 않는다.
- 연료는 `기준 연료 × (속도/기준 속도)³`로 가정했고, 묘박 대기 연료는 반영하지 않는다. CO₂는 3.114 tCO₂/t 환산 가정을 쓴다.

`GET /v1/ops/health`는 운영 상태 요약을 반환한다. 구성 요소는 백엔드, Redis, `workers`(State Consumer와 Analytics Worker의 소비자 그룹이 붙어 있고 미확인 메시지가 50개 이하인지), `popo_ai`(모델 이름, 임계값, 왕복 시간), `ai_link`(백엔드에서 popo-ai에 닿는지와 최근 15분 판정 실패 비율, 마지막 성공 판정 이후 경과 시간), AISStream 구독, 최근 수신 이벤트(120초 초과면 주의), 최근 15분 판정 파이프라인이다. `ai_link`는 실패 비율이 10%를 넘으면 주의, 성공 판정이 0건이면 장애다. 각 구성 요소는 `ok`, `degraded`, `unavailable` 중 하나와 사유를 가진다. 전체 상태는 가장 나쁜 구성 요소를 따른다. 키, 메시지 내용은 포함하지 않는다.

`GET /ops`는 같은 데이터를 10초마다 갱신해 보여 주는 HTML 페이지다. 외부 자산을 쓰지 않는다. 백엔드는 `127.0.0.1`에만 열려 있으므로 서버에서 SSH 터널로 접근한다(예: `ssh -L 3000:127.0.0.1:3000 root@<서버>` 후 `http://127.0.0.1:3000/ops`).

`GET /v1/ops/ping`은 의존성을 호출하지 않고 `{"service":"popo-backend"}`를 반환한다. 공개 Nginx 주소의 `/ops`는 같은 오리진의 `/`에서 Next.js HTML을, `/api/v1/ops/ping`에서 프론트 프록시를 거친 백엔드 응답을 검사한다. 두 결과는 브라우저가 운영 화면에 합산하며 `/v1/ops/health`의 서버 응답에는 포함되지 않는다. 백엔드 직접 접속에서는 프론트 검사 경로를 사용할 수 없다. AI 검사는 JSON 응답에 모델 식별자가 없으면 비가용으로 표시한다.

### JIT 권고 비교 페이지

`GET /v1/mvp/jit-recommendations?port=incheon&page=1&page_size=10`은 항해 중이고 최근 30분 이내에 유효한 AIS 위치를 받았으며 SOG가 3 kn 이상인 선박을 포함한다. 거리(nm) 오름차순으로 정렬하고 같은 거리는 MMSI로 정렬한다. `total`은 기준에 맞는 전체 수이고, `items`는 요청한 페이지에서만 계산한 결과다. `page`는 1부터 시작하고 `page_size`는 1~50이다. 범위를 벗어난 페이지는 빈 목록을 반환한다. 매 요청에서 새 스냅샷을 쓰므로 AIS가 바뀌면 페이지 사이에서 순서나 전체 수가 달라질 수 있다.

각 항목은 실제 AIS 관측·수신 시각, 원래 위치 검증 상태, 거리와 SOG, 예시 Target ETA 및 JIT의 상태·사유를 반환한다. 선석 가용 시각, 기상, 선박 속도 범위, 연료 계수는 기존 JIT 비교 시나리오의 가정으로 `jit.inputs`에 포함된다. 계산은 선박별 독립 시뮬레이션이며 실제 선석 배정 또는 운항 권고가 아니다. `operational_recommendation_status`는 `held`이고, 계산 불가 결과도 페이지에서 유지한다.

### 관리자 권고 전송과 선장 응답

- `POST /v1/ops/recommendations`은 인증된 관리자의 승인 버튼에 연결한다. 입력은 `request_id`(동일 승인 재시도에 사용할 UUID), `source_mode: "live"`, `port`(기본 인천), `mmsi`, `current_speed_kn`, `recommended_speed_kn`, `eta`, `target_eta`, `distance_nm`, `fuel_saved_t`, `co2_saved_t`다. `vessel_name`, `imo`, `berth`, `note`는 선택이다. ETA와 Target ETA에 시간대 오프셋을 포함한다. 보낸 사람과 전송 시각은 서버가 기록한다.
- 첫 승인은 `201`로 권고 ID·MMSI·응답 상태·전송 및 목표 도착 시각을 반환한다. 같은 관리자의 동일 요청 ID와 내용은 기존 행을 `200`으로 반환하고, 다른 내용 재사용은 `409 REQUEST_ID_CONFLICT`다. 미검증·부적합·오래된 위치와 지난 Target ETA는 `409`다. 관리자가 승인한 입력값은 저장되며, 전송 API 자체는 JIT 산식을 다시 계산하거나 실제 선석을 배정하지 않는다.
- `GET /v1/ops/captain/recommendation`은 관리자가 연결한 선장 계정의 MMSI로 가장 최근 권고와 이전 5건을 조회한다. 기존 표시 시각은 KST이며 현재·목표 도착 및 수신 시간의 전체 UTC 값도 반환한다. MMSI가 미승인 상태거나 권고가 없으면 `recommendation: null`, `history: []`다.
- `POST /v1/ops/captain/recommendations/{dispatch_id}/respond`는 연결된 선박의 `pending` 권고에 `accept`, `adjust`, `reject` 중 하나를 기록한다. 다른 선박 또는 존재하지 않는 권고는 `404`, 이미 응답한 권고는 `409`다. 관리자 전용 `GET /v1/ops/recommendations/history`는 새 승인 기록과 선장 응답만 집계한다.
- 운영 권고 API에는 `POPO_AUTH_SECRET`과 기본 비밀번호가 아닌 관리자 계정이 필요하다. 새 계정이나 기존 선장의 MMSI는 관리자 `PATCH /v1/auth/users/{user_id}/role`에서 `role: "captain"` 및 MMSI를 지정해 승인한다. 회원가입의 MMSI는 자체 신고값이다.
- 현재 AIS 수집기는 위치를 `unverified`로 저장한다. 따라서 검증된 실제 관측이 공급되기 전에는 승인 요청이 `409 VERIFIED_POSITION_REQUIRED`로 보류된다. 기존 JIT 비교 페이지의 결과는 `simulation`이다. 프론트는 운영 전송 조건을 충족한 상태에서만 새 POST를 호출해야 한다.

### 기존 입항 최적화·선장 화면의 시연 선박

`POPO_JIT_DEMO_DB`로 별도 시연 DB를 설정하고 5척을 준비한 경우, 기존 관리자의 `GET /v1/demo/jit` 및 `POST /v1/demo/jit/{mmsi}/approve`로 모의 권고를 조회·승인한다. 기존 `/login`을 사용하는 지정된 테스트 선장만 `GET /v1/demo/captain`과 `POST /v1/demo/captain/respond`로 본인 선박의 승인된 모의 권고를 조회·응답한다. 실제 AIS 관측, 운영 승인 이력, 실제 선박 전송에는 반영하지 않는다.
