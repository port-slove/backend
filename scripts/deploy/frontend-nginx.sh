#!/usr/bin/env bash
# POPO 프론트 연결. root로 실행하며 실패 시 기존 Nginx 설정을 복원한다.
set -euo pipefail

CONFIG=/etc/nginx/conf.d/popo.conf
BACKUP=$(mktemp /etc/nginx/popo.conf.backup.XXXXXX)
cp -p "$CONFIG" "$BACKUP"
changed=0

rollback() {
  if [ "$changed" = 1 ]; then
    cp -p "$BACKUP" "$CONFIG"
    nginx -t && systemctl reload nginx
    echo "실패: 기존 Nginx 설정으로 복원했습니다."
  fi
}
trap rollback EXIT
changed=1

python3 - "$CONFIG" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
matches = list(re.finditer(r'location\s+/\s*\{([^{}]*)\}', text))
if len(matches) != 1:
    raise SystemExit('location / 블록을 하나로 확인할 수 없습니다.')
match = matches[0]
block = match.group(0)
old = 'proxy_pass http://127.0.0.1:3000;'
if block.count(old) != 1:
    raise SystemExit('예상한 백엔드 proxy_pass를 확인할 수 없습니다.')
if re.search(r'location\s+(?:\^~\s+)?/v1/', text):
    raise SystemExit('/v1/ 설정이 이미 있어 자동 변경을 중단합니다.')
frontend = block.replace(old, 'proxy_pass http://127.0.0.1:3001;')
backend = '''location ^~ /v1/ { proxy_pass http://127.0.0.1:3000; }
    location = /docs { proxy_pass http://127.0.0.1:3000; }
    location = /redoc { proxy_pass http://127.0.0.1:3000; }
    location = /openapi.json { proxy_pass http://127.0.0.1:3000; }
    location = /ops { proxy_pass http://127.0.0.1:3000; }

    '''
path.write_text(text[:match.start()] + backend + frontend + text[match.end():])
PY
nginx -t
systemctl reload nginx
sleep 3

for path in / /v1/marine-observation /api/v1/marine-observation; do
  code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "http://127.0.0.1$path") || code=000
  echo "$path: HTTP $code"
  if [ "$code" != 200 ]; then
    exit 1
  fi
done

changed=0
echo "Nginx 연결 완료. 기존 설정 백업: $BACKUP"
