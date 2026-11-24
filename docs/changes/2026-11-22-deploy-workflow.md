# 수동 배포 워크플로 추가

- `.github/workflows/deploy.yml`을 추가했다. GitHub Actions에서 `Run workflow`를 눌러야만 실행되며 push에는 반응하지 않는다.
- 동작: 저장소를 SSH(rsync)로 서버 `/home/popo/backend/`에 동기화(`--delete`, 단 `data/`, `.venv/`, `.git` 등은 제외), 서버에서 `requirements.txt` 설치 후 `systemctl restart popo`, `http://127.0.0.1:3000/docs` 응답으로 상태 확인.
- 필요한 GitHub Secrets: `DEPLOY_SSH_KEY`(전용 배포 키의 개인키), `DEPLOY_KNOWN_HOSTS`(`ssh-keyscan -H <서버 IP>` 결과), `DEPLOY_HOST`(서버 IP), `DEPLOY_USER`(배포 계정). 값은 저장소·로그에 남기지 않는다.
- 서버 측 준비: 배포 계정은 `root`로 접속하고 `systemctl restart`를 실행한다. 더 안전하게 하려면 `popo` 같은 전용 계정에 `systemctl restart popo`만 허용하는 sudoers 규칙을 주는 것이 좋다. 이 경우 워크플로의 명령에 `sudo`를 추가해야 한다.
- 검증 상태: YAML 문법만 로컬에서 확인했다. 실제 GitHub 실행, Secrets 등록, 서버 배포는 아직 수행하지 않았다.
- 범위 제한: `/etc/popo.env`(키·지점 번호)와 서버의 `data/`는 워크플로가 관리하지 않는다. API 응답·DB 스키마·앱 동작은 변하지 않아 OpenAPI와 ERD는 갱신하지 않았다.
