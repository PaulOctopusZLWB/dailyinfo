#!/bin/zsh
# Versioned daily pipeline runner for Mac mini hosted execution.
# Stage 1: runs `info-radar run` to fetch/dedupe/score and write staging candidates.
# Stage 2 (optional): if INFO_RADAR_PROCESSOR_CMD is configured, invokes it with
#   CANDIDATE_JSON, CANDIDATE_MD, PROCESSED_OUT, REPORT_DATE, then validates & publishes.
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_DIR="${INFO_RADAR_PROJECT_DIR:-${SCRIPT_DIR:h:h}}"
LOG_DIR="${INFO_RADAR_LOG_DIR:-$HOME/Library/Logs/InfoRadar}"
REPORT_DATE="${1:-$(TZ=Asia/Shanghai date +%Y-%m-%d)}"
PYTHON_BIN="${INFO_RADAR_PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"

mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/daily-$REPORT_DATE.log"

cd "$PROJECT_DIR"
export PYTHONPATH="$PROJECT_DIR/src"

{
  printf '[%s] info-radar daily run start (date=%s)\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$REPORT_DATE"
  "$PYTHON_BIN" -m info_radar.cli run --date "$REPORT_DATE"

  if [[ -n "${INFO_RADAR_PROCESSOR_CMD:-}" ]]; then
    export REPORT_DATE
    export CANDIDATE_JSON="$PROJECT_DIR/.info_radar/staging/$REPORT_DATE-candidates.json"
    export CANDIDATE_MD="$PROJECT_DIR/.info_radar/staging/$REPORT_DATE-candidates.md"
    export PROCESSED_OUT="$PROJECT_DIR/.info_radar/processed/$REPORT_DATE-processed.md"
    mkdir -p "$(dirname "$PROCESSED_OUT")"

    eval "$INFO_RADAR_PROCESSOR_CMD"

    "$PYTHON_BIN" -m info_radar.cli validate --date "$REPORT_DATE" --final-file "$PROCESSED_OUT"
    "$PYTHON_BIN" -m info_radar.cli publish --date "$REPORT_DATE" --final-file "$PROCESSED_OUT" \
      --candidate-json "$CANDIDATE_JSON"
  fi

  "$PYTHON_BIN" -m info_radar.cli audit-sources --days 30 --only-issues || true
  printf '[%s] info-radar daily run complete (date=%s)\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$REPORT_DATE"
} >>"$LOG_FILE" 2>&1
