# 변경 기록: 수동 배포 워크플로 추가

## 변경 사항
- `.github/workflows/deploy.yml`을 추가했다. `workflow_dispatch`로만 실행되며 push에는 반응하지 않는다.
- 동작: 저장소를 SSH rsync로 서버 `/home/popo/backend/`에 동기화한다(`--delete`, `data/`, `.venv/`, `.git` 등은 제외). 이후 서버에서 `requirements.txt`를 설치하고 `systemctl restart popo`를 실행한 뒤 `http://127.0.0.1:3000/docs` 응답으로 상태를 확인한다.
- 필요한 GitHub Secrets: `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_USER`. 값은 저장소와 로그에 남기지 않는다.

## 반영 문서
- `docs/harness/VALIDATION.md`: 배포 워크플로가 수동 실행 전용이며 필요한 Secrets 이름과 제외 대상을 설명하는 항목을 추가했다.

## 영향 없음

## 검증
- YAML 문법을 파이썬 `yaml.safe_load`로 확인했다. 트리거는 `workflow_dispatch` 하나다.
- `python3 scripts/harness/check_python_quality.py`: 통과.
- 실제 GitHub Actions 실행, Secrets 등록, 서버 배포는 아직 수행하지 않았다. 머지 후 수동 실행으로 검증해야 한다.
