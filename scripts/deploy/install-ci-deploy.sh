#!/usr/bin/env bash
# GitHub Actions SSH 자동 배포를 서버에 설치한다. root로 한 번 실행하며 다시 실행해도 안전하다.
#   sudo bash scripts/deploy/install-ci-deploy.sh <서버 공인 주소>
# 하는 일
#   1. popo-deploy.sh를 /usr/local/sbin/popo-deploy로 설치
#   2. 저장소별 전용 키(frontend, backend)를 만들고, 강제 명령·restrict 옵션으로 root authorized_keys에 등록
#   3. GitHub Secrets에 넣을 값(개인 키 파일 경로, known_hosts 한 줄)을 출력
# 개인 키는 /root/popo-ci-keys/에 0600으로 남는다. GitHub에 등록한 뒤 이 폴더를 지운다.
set -euo pipefail

host=${1:-}
[ "$(id -u)" -eq 0 ] || { echo 'root로 실행하세요.' >&2; exit 1; }
[ -n "$host" ] || { echo "사용법: $0 <서버 공인 주소>" >&2; exit 1; }

here=$(cd "$(dirname "$0")" && pwd)
install -o root -g root -m 0755 "$here/popo-deploy.sh" /usr/local/sbin/popo-deploy
install -d -o popo -g popo -m 0755 /home/popo/releases

keys=/root/popo-ci-keys
auth=/root/.ssh/authorized_keys
install -d -o root -g root -m 0700 "$keys" /root/.ssh
touch "$auth" && chmod 0600 "$auth"

register() { # 이름, 허용 대상
  local name=$1 allowed=$2 key=$keys/popo-deploy-$1 line
  [ -f "$key" ] || ssh-keygen -q -t ed25519 -N '' -C "popo-deploy-$name" -f "$key"
  line="restrict,command=\"/usr/local/sbin/popo-deploy $allowed\" $(cat "$key.pub")"
  if grep -qF " popo-deploy-$name" "$auth"; then
    grep -vF " popo-deploy-$name" "$auth" > "$auth.tmp"
    cat "$auth.tmp" > "$auth" && rm -f "$auth.tmp"
  fi
  echo "$line" >> "$auth"
  echo "  - $name 저장소 DEPLOY_SSH_KEY: $key 파일 내용 전체"
}

echo '설치 완료. GitHub 저장소 Settings → Environments → production 에 다음을 등록하세요.'
register frontend frontend
register backend backend,ai
echo "  - 두 저장소 공통 DEPLOY_HOST: $host"
echo "  - 두 저장소 공통 DEPLOY_KNOWN_HOSTS:"
echo "      $host $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"
echo '  - 프론트 저장소 변수(Variables) NEXT_PUBLIC_API_BASE_URL: 운영 백엔드 주소 (예: http://<서버 주소>)'
echo "등록이 끝나면 개인 키를 지우세요: rm -rf $keys"
