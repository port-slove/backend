# 변경 기록: GitHub Actions SSH 자동 배포

## 변경 사항
- `.github/workflows/deploy.yml`: 수동 전용에서 main push 후 `Harness` 성공 시 자동 배포(`workflow_run`)로 바꿨다. 수동 재배포는 main에서만 허용한다. 코드는 rsync 대신 `git archive` 산출물을 SSH 표준 입력으로 보낸다. `DEPLOY_USER` Secret은 더 이상 쓰지 않는다.
- `.github/workflows/deploy-ai.yml`: 수동 실행 전용은 유지하고, 임의 원격 명령 대신 같은 서버 진입점으로 소스와 기대 모델 해시를 보낸다. main에서만 실행된다.
- `scripts/deploy/popo-deploy.sh`(신규): 서버 배포 진입점. 배포 키의 강제 명령으로만 실행되며 대상(`frontend`/`backend`/`ai`)과 40자리 SHA만 받는다. 대상별 잠금, 크기 제한, 백업·헬스체크·실패 시 복원, 오래된 릴리스 정리를 한다. 프론트 배포(standalone 산출물 교체, systemd override 전환)도 여기서 처리한다.
- `scripts/deploy/install-ci-deploy.sh`(신규): 진입점 설치, 저장소별 전용 키 생성과 `restrict,command=` 등록, Secrets 값 안내.

## 반영 문서
- `docs/harness/VALIDATION.md`: `deploy.yml`, `deploy-ai.yml` 설명을 자동 배포·강제 명령·복원 동작으로 갱신했다.
- `docs/engineering/stack-and-commands.md`: 자동 배포 흐름, 서버 설치 명령, 릴리스 보관 위치를 추가했다.

## 영향 없음
- `api`: 애플리케이션 코드를 바꾸지 않았다. 배포 경로(워크플로·서버 스크립트)만 바뀌어 외부 API 계약이 그대로다.
- `database`: DB 모델·마이그레이션을 바꾸지 않았고 배포는 `data/`를 제외한다.
- `simulation`: 시뮬레이션 코드를 바꾸지 않았다.

## 검증
- 워크플로 YAML을 `yaml.safe_load`로 확인하고 `bash -n`, shellcheck로 스크립트를 검사했다.
- `popo-deploy.sh`를 경로만 바꾼 격리 폴더에서 systemctl·curl·runuser를 대체해 실행했다. 잘못된 대상·SHA·추가 인자·허용되지 않은 대상 거부, 프론트 성공(최근 3개 보관)·헬스체크 실패 시 override 복원·불량 산출물 정리, 백엔드 성공(`data/`·`.venv/` 보존, 삭제된 파일 제거, 크기·시각이 같은 변경 반영)·실패 시 복원, popo-ai 해시 불일치 거부와 성공을 확인했다. 헬스체크 주소(`/admin`, CSS 자산, `/api/v1/marine-observation`, `:3000/openapi.json`, `:8000/health`)는 운영 서버에서 응답을 확인했다.
- 실제 GitHub Actions 실행과 Secrets 등록은 머지 후 확인해야 한다.
