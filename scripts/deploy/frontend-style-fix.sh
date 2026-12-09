#!/usr/bin/env bash
# Webpack에서 Tailwind CSS를 생성하고 검증된 별도 빌드로 전환한다.
set -euo pipefail

SOURCE=/home/popo/frontend
NODE_DIR=/opt/popo-node24/bin
DROPIN_DIR=/etc/systemd/system/popo-frontend.service.d
DROPIN="$DROPIN_DIR/10-style-fix.conf"
[ "$(id -u)" = 0 ] || { echo 'root로 실행하세요.'; exit 1; }
[ -d "$SOURCE" ] || { echo '프론트 소스가 없습니다.'; exit 1; }
[ ! -e "$DROPIN" ] || { echo '기존 설정이 있어 중단합니다.'; exit 1; }

RELEASE=$(mktemp -d /home/popo/frontend-stylefix.XXXXXX)
chown popo:popo "$RELEASE"
echo "빌드 경로: $RELEASE"
tar -C "$SOURCE" --exclude='./.git' --exclude='./node_modules' --exclude='./.next' -cf - . | tar -C "$RELEASE" -xf -
chown -R popo:popo "$RELEASE"
printf '%s\n' 'export default { plugins: { "@tailwindcss/postcss": {} } };' > "$RELEASE/postcss.config.mjs"
chown popo:popo "$RELEASE/postcss.config.mjs"

cd "$RELEASE"
runuser -u popo -- env PATH="$NODE_DIR:/usr/bin:/bin" pnpm add -D @tailwindcss/postcss@4.3.3 'postcss@^8'
runuser -u popo -- env PATH="$NODE_DIR:/usr/bin:/bin" \
  NEXT_PUBLIC_API_BASE_URL=http://211.233.206.91 pnpm exec next build --webpack

if ! grep -lE '\.flex[[:space:]]*\{' .next/static/css/*.css >/dev/null; then
  echo 'Tailwind 스타일 검증에 실패했습니다. 기존 서비스는 변경하지 않았습니다.'
  exit 1
fi
runuser -u popo -- cp -a public .next/standalone/
runuser -u popo -- cp -a .next/static .next/standalone/.next/

mkdir -p "$DROPIN_DIR"
printf '[Service]\nWorkingDirectory=%s/.next/standalone\n' "$RELEASE" > "$DROPIN"
rollback() {
  rm -f "$DROPIN"
  systemctl daemon-reload
  systemctl restart popo-frontend
  echo '실패하여 기존 프론트 서비스로 복원했습니다.'
}
trap rollback ERR
systemctl daemon-reload
systemctl restart popo-frontend
sleep 3
systemctl is-active --quiet popo-frontend
curl -fsS --max-time 10 -o /dev/null http://127.0.0.1:3001/
curl -fsS --max-time 10 -o /dev/null http://127.0.0.1/api/v1/marine-observation
trap - ERR
echo '스타일 빌드와 프론트 서비스 전환이 완료됐습니다.'
