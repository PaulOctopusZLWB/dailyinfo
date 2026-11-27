#!/bin/zsh
set -euo pipefail

CONFIG_PATH="${INFO_RADAR_REMOTE_CONFIG:-$HOME/.config/info-radar/remote.env}"
if [[ -f "$CONFIG_PATH" ]]; then
  source "$CONFIG_PATH"
fi

REMOTE_HOST="${INFO_RADAR_REMOTE_HOST:?Set INFO_RADAR_REMOTE_HOST in $CONFIG_PATH or the environment}"
REMOTE_USER="${INFO_RADAR_REMOTE_USER:-$USER}"
REMOTE_VAULT="${INFO_RADAR_REMOTE_VAULT:-/Users/$REMOTE_USER/Documents/Obsidian/Supcon}"
LOCAL_VAULT="${INFO_RADAR_LOCAL_VAULT:-$HOME/Documents/工作项目/Supcon/知识库}"
RADAR_SUBDIR="${INFO_RADAR_OBSIDIAN_SUBDIR:-信息雷达}"
HOST_KEY_ALIAS="${INFO_RADAR_SSH_HOST_KEY_ALIAS:-info-radar-mini}"
KNOWN_HOSTS="${INFO_RADAR_SSH_KNOWN_HOSTS:-$HOME/.config/info-radar/known_hosts}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_ROOT="${INFO_RADAR_PULL_BACKUP_ROOT:-$HOME/.cache/info-radar/pull-backups}"
BACKUP_DIR="$BACKUP_ROOT/$TIMESTAMP"
DRY_RUN=0
OVERWRITE_EXISTING=0
SSH_ALIAS=""
RSYNC_ARGS=(--archive --itemize-changes)

while (( $# > 0 )); do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --overwrite-existing) OVERWRITE_EXISTING=1; shift ;;
    --ssh-alias) SSH_ALIAS="${2:?--ssh-alias requires a value}"; shift 2 ;;
    *) print -u2 "Unknown option: $1"; exit 2 ;;
  esac
done

if (( OVERWRITE_EXISTING )); then
  RSYNC_ARGS+=(--backup --backup-dir="$BACKUP_DIR")
else
  # Episodic snapshots in the local Obsidian vault are append-only; never clobber
  # locally lint-fixed historical notes during routine pulls.
  RSYNC_ARGS+=(--ignore-existing)
fi

if (( DRY_RUN )); then
  RSYNC_ARGS+=(--dry-run)
fi

if [[ -n "$SSH_ALIAS" ]]; then
  SSH_COMMAND="/usr/bin/ssh -o BatchMode=yes"
  REMOTE_SPEC="$SSH_ALIAS:$REMOTE_VAULT/$RADAR_SUBDIR/"
else
  if [[ ! -f "$KNOWN_HOSTS" ]]; then
    print -u2 "info-radar pull: known-hosts file not found at $KNOWN_HOSTS"
    exit 1
  fi
  SSH_COMMAND="/usr/bin/ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o HostKeyAlias=$HOST_KEY_ALIAS -o UserKnownHostsFile=$KNOWN_HOSTS"
  REMOTE_SPEC="$REMOTE_USER@$REMOTE_HOST:$REMOTE_VAULT/$RADAR_SUBDIR/"
fi

mkdir -p "$LOCAL_VAULT/$RADAR_SUBDIR"
if (( ! DRY_RUN && OVERWRITE_EXISTING )); then
  mkdir -p "$BACKUP_DIR"
fi

/usr/bin/rsync -e "$SSH_COMMAND" "${RSYNC_ARGS[@]}" \
  "$REMOTE_SPEC" \
  "$LOCAL_VAULT/$RADAR_SUBDIR/"

printf 'Info Radar Obsidian pull complete from %s\n' "$REMOTE_SPEC"
