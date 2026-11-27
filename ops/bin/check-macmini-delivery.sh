#!/bin/zsh
# Daily read-only delivery probe for Mac mini hosted Info Radar (+ optional local Vault sync).
# Emits machine-readable JSON on stdout and exits:
#   0 -> Mac mini delivery healthy for requested date window
#   1 -> Mac mini reachable, but delivery check failed (missing/stale/hash mismatch/web down)
#   2 -> Mac mini unreachable via SSH (both primary Tailscale and fallback LAN hosts failed)
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
DAYS=3
END_DATE="$(TZ=Asia/Shanghai date +%Y-%m-%d)"
START_DATE=""
SYNC_LOCAL=0
SSH_HOSTS=(macmini Macmini)

while (( $# > 0 )); do
  case "$1" in
    --days) DAYS="${2:?--days requires a value}"; shift 2 ;;
    --start) START_DATE="${2:?--start requires a value}"; shift 2 ;;
    --end) END_DATE="${2:?--end requires a value}"; shift 2 ;;
    --sync-local) SYNC_LOCAL=1; shift ;;
    --host) SSH_HOSTS=("${2:?--host requires a value}"); shift 2 ;;
    *) print -u2 "Unknown option: $1"; exit 2 ;;
  esac
done

if [[ -z "$START_DATE" ]]; then
  START_DATE="$(python3 -c "from datetime import date, timedelta; print((date.fromisoformat('$END_DATE') - timedelta(days=max(1, int('$DAYS')) - 1)).isoformat())")"
fi

SELECTED_HOST=""
for candidate in "${SSH_HOSTS[@]}"; do
  if ssh -o BatchMode=yes -o ConnectTimeout=5 "$candidate" 'true' 2>/dev/null; then
    SELECTED_HOST="$candidate"
    break
  fi
done

if [[ -z "$SELECTED_HOST" ]]; then
  python3 - "$START_DATE" "$END_DATE" "${SSH_HOSTS[@]}" <<'PY'
import json, sys
print(json.dumps({
    "status": "macmini_unreachable",
    "start": sys.argv[1],
    "end": sys.argv[2],
    "tried_hosts": sys.argv[3:],
}, ensure_ascii=False, indent=2))
PY
  exit 2
fi

REMOTE_JSON="$(ssh -o BatchMode=yes -o ConnectTimeout=15 "$SELECTED_HOST" \
  "cd ~/Documents/info_radar && .venv/bin/python ops/bin/check-delivery.py --start '$START_DATE' --end '$END_DATE'" 2>&1)" && REMOTE_RC=0 || REMOTE_RC=$?

LOCK_INFO="$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$SELECTED_HOST" \
  'if [ -d ~/Documents/info_radar/.info_radar/daily-publish.lock ]; then cat ~/Documents/info_radar/.info_radar/daily-publish.lock/owner.json 2>/dev/null || echo "{\"locked\":true}"; fi' 2>/dev/null || true)"

SYNC_STATUS="skipped"
if (( REMOTE_RC == 0 && SYNC_LOCAL == 1 )); then
  if "$SCRIPT_DIR/pull-obsidian-from-host.sh" --ssh-alias "$SELECTED_HOST" >/dev/null 2>&1; then
    SYNC_STATUS="synced"
  else
    SYNC_STATUS="sync_failed"
  fi
fi

python3 - "$SELECTED_HOST" "$START_DATE" "$END_DATE" "$REMOTE_RC" "$REMOTE_JSON" "$LOCK_INFO" "$SYNC_STATUS" <<'PY'
import json, sys
host, start, end, rc_str, raw_json, lock_raw, sync_status = sys.argv[1:8]
rc = int(rc_str)
try:
    delivery = json.loads(raw_json)
except Exception:
    delivery = {"status": "failed", "raw_output": raw_json[-1000:]}
lock = None
if lock_raw.strip():
    try:
        lock = json.loads(lock_raw)
    except Exception:
        lock = {"raw": lock_raw.strip()}
out = {
    "status": "ok" if rc == 0 else "macmini_failed",
    "ssh_host": host,
    "start": start,
    "end": end,
    "sync_local": sync_status,
    "active_lock": lock,
    "delivery": delivery,
}
print(json.dumps(out, ensure_ascii=False, indent=2))
PY

exit $(( REMOTE_RC == 0 ? 0 : 1 ))
