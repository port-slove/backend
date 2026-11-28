# 변경 기록: popo-ai 수동 배포 워크플로

## 변경 사항
- `.github/workflows/deploy-ai.yml`을 추가했다. `workflow_dispatch`로만 실행된다.
- 동작: `services/popo-ai`의 소스 3개를 서버 `/home/popo/ai_engine`으로 복사한 뒤, 서버의 모델 파일 SHA-256이 기대값과 같을 때만 가상환경 패키지를 갱신하고 `popo-ai`를 재시작하며 `/health`를 확인한다.
- 모델 파일, `.venv`, 상태 데이터는 복사 대상이 아니므로 건드리지 않는다.

## 반영 문서
- `docs/harness/VALIDATION.md`: `deploy-ai.yml`의 실행 조건과 모델 해시 검사를 추가했다.

## 영향 없음
- `api`: API 계약과 응답은 바뀌지 않았다. 배포 절차만 추가됐다.

## 검증
- `deploy-ai.yml`을 파이썬 `yaml.safe_load`로 파싱해 확인했다.
- 실제 실행은 머지 후 `main`에서 수동으로 한 번 해서 확인할 예정이다.
