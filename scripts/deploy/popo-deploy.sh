#!/usr/bin/env bash
# POPO 서버 배포 진입점. GitHub Actions 배포 키의 강제 명령(authorized_keys command=)으로만 실행된다.
#   command="/usr/local/sbin/popo-deploy frontend"     → frontend만 허용
#   command="/usr/local/sbin/popo-deploy backend,ai"   → backend, ai 허용
# 클라이언트가 보낸 명령(SSH_ORIGINAL_COMMAND)은 "<대상> <40자리 커밋 SHA>"만 받는다.
# 산출물(tar.gz)은 표준 입력으로 받는다. 실패하면 직전 상태로 되돌리고 0이 아닌 값으로 끝난다.
set -Eeuo pipefail
umask 022

RELEASES=/home/popo/releases
NODE_BIN=/opt/popo-node24/bin/node
BACKEND_DIR=/home/popo/backend
AI_DIR=/home/popo/ai_engine
FRONTEND_OVERRIDE=/etc/systemd/system/popo-frontend.service.d/99-main-release.conf
KEEP_FRONTEND=3
KEEP_BACKEND=3
MAX_UPLOAD_BYTES=$((400 * 1024 * 1024))

die() { echo "배포 실패: $*" >&2; exit 1; }
log() { echo "[$(date -u +%H:%M:%SZ)] $*"; }

[ "$(id -u)" -eq 0 ] || die 'root로 실행해야 합니다.'
allowed=${1:-}
[ -n "$allowed" ] || die '허용 대상이 지정되지 않았습니다.'

read -r target sha extra <<<"${SSH_ORIGINAL_COMMAND:-}" || true
[ -z "${extra:-}" ] || die '알 수 없는 인자가 있습니다.'
[[ "${target:-}" =~ ^(frontend|backend|ai)$ ]] || die "알 수 없는 대상: ${target:-없음}"
[[ ",$allowed," == *",$target,"* ]] || die "이 키로는 $target 배포가 허용되지 않습니다."
[[ "${sha:-}" =~ ^[0-9a-f]{40}$ ]] || die '커밋 SHA 형식이 올바르지 않습니다.'
short=${sha:0:7}
stamp=$(date -u +%Y%m%dT%H%M%SZ)

exec 9>"/run/lock/popo-deploy-$target.lock"
flock -w 600 9 || die '다른 배포가 끝나지 않았습니다.'

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
chmod 0755 "$work"

# 표준 입력 → 작업 폴더. 크기 제한을 넘으면 중단한다.
receive() {
  head -c "$((MAX_UPLOAD_BYTES + 1))" > "$work/upload.tar.gz"
  [ "$(stat -c %s "$work/upload.tar.gz")" -le "$MAX_UPLOAD_BYTES" ] || die '산출물이 너무 큽니다.'
  [ -s "$work/upload.tar.gz" ] || die '산출물이 비어 있습니다.'
  mkdir "$1"
  tar -xzf "$work/upload.tar.gz" -C "$1" --no-same-owner --no-same-permissions
  chown -R popo:popo "$1"
}

wait_http() { # url, 시도 횟수
  local i
  for ((i = 1; i <= $2; i++)); do
    if curl -fsS --max-time 5 -o "$work/probe" "$1"; then return 0; fi
    sleep 2
  done
  return 1
}

prune() { # 폴더, 유지 개수, 제외 경로
  local dir=$1 keep=$2 current=${3:-}
  find "$dir" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort -r | tail -n +"$((keep + 1))" |
    while read -r name; do
      [ "$dir/$name" = "$current" ] && continue
      rm -rf -- "${dir:?}/$name"
    done
}

deploy_frontend() {
  local root=$RELEASES/frontend release previous=''
  mkdir -p "$root"
  [ -x "$NODE_BIN" ] || die "Node 실행 파일이 없습니다: $NODE_BIN"
  release="$root/$stamp-$short"
  discard() { rm -rf -- "$release"; die "$1"; }
  receive "$release"
  [ -f "$release/server.js" ] || discard 'server.js가 없습니다.'
  [ -d "$release/.next/static" ] || discard '.next/static이 없습니다.'
  echo "$sha" > "$release/REVISION"
  chown popo:popo "$release/REVISION"
  chmod 0755 "$release"

  mkdir -p "$(dirname "$FRONTEND_OVERRIDE")"
  [ -f "$FRONTEND_OVERRIDE" ] && cp -p "$FRONTEND_OVERRIDE" "$work/previous.conf"
  [ -f "$work/previous.conf" ] && previous=$(sed -n 's/^WorkingDirectory=//p' "$work/previous.conf")

  rollback() {
    trap - ERR
    if [ -f "$work/previous.conf" ]; then cp -p "$work/previous.conf" "$FRONTEND_OVERRIDE"; else rm -f "$FRONTEND_OVERRIDE"; fi
    systemctl daemon-reload
    systemctl restart popo-frontend || true
    discard "헬스체크 실패로 이전 프론트(${previous:-기본 설정})로 복원했습니다."
  }
  trap rollback ERR

  printf '[Service]\nWorkingDirectory=%s\n' "$release" > "$FRONTEND_OVERRIDE"
  systemctl daemon-reload
  systemctl restart popo-frontend
  log '프론트 재시작, 헬스체크 중'
  wait_http http://127.0.0.1:3001/admin 15
  local asset
  asset=$(grep -oE 'href="/_next/static/[^"]+\.css"' "$work/probe" | head -n1 | cut -d'"' -f2)
  [ -n "$asset" ]
  curl -fsS --max-time 8 -o /dev/null "http://127.0.0.1:3001$asset"
  curl -fsS --max-time 10 -o /dev/null http://127.0.0.1/admin
  # 빌드 시점에 고정된 NEXT_PUBLIC_API_BASE_URL로 백엔드 프록시가 동작하는지 확인
  curl -fsS --max-time 10 http://127.0.0.1:3001/api/v1/marine-observation |
    python3 -c 'import json, sys; assert "status" in json.load(sys.stdin)'
  trap - ERR

  prune "$root" "$KEEP_FRONTEND" "$release"
  log "프론트 배포 완료 $sha → $release"
}

BACKEND_RSYNC_EXCLUDES=(--exclude=/.venv/ --exclude=/data/ --exclude=/.git/ --exclude=/REVISION
  --exclude=__pycache__/ --exclude=/.ruff_cache/ --exclude=/.DS_Store)

backend_healthy() {
  local i
  for ((i = 1; i <= 15; i++)); do
    if systemctl is-active --quiet popo && curl -fsS --max-time 5 -o /dev/null http://127.0.0.1:3000/openapi.json; then
      return 0
    fi
    sleep 2
  done
  return 1
}

deploy_backend() {
  local root=$RELEASES/backend backup
  mkdir -p "$root"
  [ -x "$BACKEND_DIR/.venv/bin/python" ] || die '백엔드 가상환경이 없습니다.'
  receive "$work/new"
  [ -f "$work/new/requirements.txt" ] && [ -f "$work/new/app/api/main.py" ] || die '백엔드 산출물 구조가 예상과 다릅니다.'

  backup="$root/$stamp-before-$short"
  mkdir "$backup"
  rsync -a "${BACKEND_RSYNC_EXCLUDES[@]}" "$BACKEND_DIR/" "$backup/"
  [ -f "$BACKEND_DIR/REVISION" ] && cp -p "$BACKEND_DIR/REVISION" "$backup/REVISION"

  rollback() {
    trap - ERR
    rsync -a --checksum --delete "${BACKEND_RSYNC_EXCLUDES[@]}" "$backup/" "$BACKEND_DIR/"
    if [ -f "$backup/REVISION" ]; then cp -p "$backup/REVISION" "$BACKEND_DIR/REVISION"; else rm -f "$BACKEND_DIR/REVISION"; fi
    runuser -u popo -- "$BACKEND_DIR/.venv/bin/python" -m pip install -q -r "$BACKEND_DIR/requirements.txt" || true
    systemctl restart popo || true
    die "실패하여 이전 백엔드 코드($backup)로 복원했습니다."
  }
  trap rollback ERR

  # 내용 비교: git archive는 모든 파일 시각을 커밋 시각으로 맞추므로 크기·시각 비교만으로는 변경을 놓칠 수 있다
  rsync -a --checksum --delete "${BACKEND_RSYNC_EXCLUDES[@]}" "$work/new/" "$BACKEND_DIR/"
  chown -R popo:popo "$BACKEND_DIR"
  if ! cmp -s "$backup/requirements.txt" "$BACKEND_DIR/requirements.txt"; then
    log 'requirements.txt 변경, 의존성 설치'
  fi
  runuser -u popo -- "$BACKEND_DIR/.venv/bin/python" -m pip install -q -r "$BACKEND_DIR/requirements.txt"
  echo "$sha" > "$BACKEND_DIR/REVISION"
  chown popo:popo "$BACKEND_DIR/REVISION"
  systemctl restart popo
  log '백엔드 재시작, 헬스체크 중'
  backend_healthy
  trap - ERR

  prune "$root" "$KEEP_BACKEND"
  log "백엔드 배포 완료 $sha"
}

deploy_ai() {
  local files=(server.py inference_engine.py requirements-serve.txt) f expected actual
  receive "$work/new"
  for f in "${files[@]}" MODEL_SHA256; do [ -f "$work/new/$f" ] || die "$f가 없습니다."; done
  expected=$(tr -d '[:space:]' < "$work/new/MODEL_SHA256")
  actual=$(sha256sum "$AI_DIR/transformer_b200.pt" | cut -d' ' -f1)
  [ "$actual" = "$expected" ] || die '모델 해시가 기대값과 달라 popo-ai를 재시작하지 않습니다.'

  mkdir -p "$work/backup"
  for f in "${files[@]}"; do cp -p "$AI_DIR/$f" "$work/backup/$f"; done
  rollback() {
    trap - ERR
    for f in "${files[@]}"; do cp -p "$work/backup/$f" "$AI_DIR/$f"; done
    runuser -u popo -- "$AI_DIR/.venv/bin/python" -m pip install -q -r "$AI_DIR/requirements-serve.txt" || true
    systemctl restart popo-ai || true
    die '실패하여 이전 popo-ai 소스로 복원했습니다.'
  }
  trap rollback ERR
  for f in "${files[@]}"; do install -o popo -g popo -m 0644 "$work/new/$f" "$AI_DIR/$f"; done
  runuser -u popo -- "$AI_DIR/.venv/bin/python" -m pip install -q -r "$AI_DIR/requirements-serve.txt"
  systemctl restart popo-ai
  log 'popo-ai 재시작, 헬스체크 중'
  wait_http http://127.0.0.1:8000/health 20
  trap - ERR
  log "popo-ai 배포 완료 $sha"
}

log "$target 배포 시작 ($short)"
"deploy_$target"
