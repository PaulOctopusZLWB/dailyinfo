#!/bin/zsh
# Push local gitignored judgment context (.info_radar/judgment_context.md) to the hosted Info Radar node.
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_DIR="${INFO_RADAR_PROJECT_DIR:-${SCRIPT_DIR:h:h}}"
CONFIG_PATH="${INFO_RADAR_REMOTE_CONFIG:-$HOME/.config/info-radar/remote.env}"
if [[ -f "$CONFIG_PATH" ]]; then
  source "$CONFIG_PATH"
fi

SOURCE_FILE="${INFO_RADAR_CONTEXT_FILE:-$PROJECT_DIR/.info_radar/judgment_context.md}"
REMOTE_USER="${INFO_RADAR_REMOTE_USER:-$USER}"
REMOTE_HOST="${INFO_RADAR_REMOTE_HOST:-}"
REMOTE_PROJECT="${INFO_RADAR_REMOTE_PROJECT:-/Users/$REMOTE_USER/Documents/info_radar}"
HOST_KEY_ALIAS="${INFO_RADAR_SSH_HOST_KEY_ALIAS:-info-radar-mini}"
KNOWN_HOSTS="${INFO_RADAR_SSH_KNOWN_HOSTS:-$HOME/.config/info-radar/known_hosts}"
SSH_ALIAS=""
DRY_RUN=0

while (( $# > 0 )); do
  case "$1" in
    --ssh-alias) SSH_ALIAS="${2:?--ssh-alias requires a value}"; shift 2 ;;
    --source) SOURCE_FILE="${2:?--source requires a value}"; shift 2 ;;
    --remote-project) REMOTE_PROJECT="${2:?--remote-project requires a value}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    *) print -u2 "Unknown option: $1"; exit 2 ;;
  esac
done

if [[ ! -f "$SOURCE_FILE" ]]; then
  print -u2 "info-radar context sync: source file not found at $SOURCE_FILE"
  exit 1
fi

if [[ -n "$SSH_ALIAS" ]]; then
  SSH_ARGS=(-o BatchMode=yes)
  SSH_TARGET="$SSH_ALIAS"
  RSYNC_SSH="/usr/bin/ssh -o BatchMode=yes"
else
  if [[ -z "$REMOTE_HOST" ]]; then
    print -u2 "Set --ssh-alias or INFO_RADAR_REMOTE_HOST in $CONFIG_PATH or the environment"
    exit 1
  fi
  if [[ ! -f "$KNOWN_HOSTS" ]]; then
    print -u2 "info-radar context sync: known-hosts file not found at $KNOWN_HOSTS"
    exit 1
  fi
  SSH_ARGS=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o "HostKeyAlias=$HOST_KEY_ALIAS" -o "UserKnownHostsFile=$KNOWN_HOSTS")
  SSH_TARGET="$REMOTE_USER@$REMOTE_HOST"
  RSYNC_SSH="/usr/bin/ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o HostKeyAlias=$HOST_KEY_ALIAS -o UserKnownHostsFile=$KNOWN_HOSTS"
fi

REMOTE_DEST="$REMOTE_PROJECT/.info_radar/judgment_context.md"
RSYNC_ARGS=(--archive --itemize-changes)
if (( DRY_RUN )); then
  RSYNC_ARGS+=(--dry-run)
fi

if (( ! DRY_RUN )); then
  /usr/bin/ssh "${SSH_ARGS[@]}" "$SSH_TARGET" "mkdir -p '${REMOTE_PROJECT}/.info_radar'"
fi

/usr/bin/rsync -e "$RSYNC_SSH" "${RSYNC_ARGS[@]}" \
  "$SOURCE_FILE" \
  "$SSH_TARGET:$REMOTE_DEST"

if (( ! DRY_RUN )); then
  LOCAL_SHA="$(/usr/bin/shasum -a 256 "$SOURCE_FILE" | awk '{print $1}')"
  REMOTE_SHA="$(/usr/bin/ssh "${SSH_ARGS[@]}" "$SSH_TARGET" "/usr/bin/shasum -a 256 '$REMOTE_DEST' | awk '{print \$1}'")"
  if [[ "$LOCAL_SHA" != "$REMOTE_SHA" ]]; then
    print -u2 "info-radar context sync: SHA-256 mismatch (local=$LOCAL_SHA remote=$REMOTE_SHA)"
    exit 1
  fi
  printf 'Info Radar judgment context synced to %s:%s (sha256=%s)\n' "$SSH_TARGET" "$REMOTE_DEST" "$LOCAL_SHA"
else
  printf 'Info Radar judgment context dry-run complete for %s:%s\n' "$SSH_TARGET" "$REMOTE_DEST"
fi
