from datetime import datetime, timedelta
import json
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence
from zoneinfo import ZoneInfo

from info_radar.dedupe import item_identity_key, item_identity_key_from_values
from info_radar.models import SourceHealth, SourceRunRecord


QUARANTINE_FAILURE_THRESHOLD = 5
QUARANTINE_COOLDOWN_DAYS = 7


class RadarStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)

    def initialize(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS run_metadata (
                    report_date TEXT PRIMARY KEY,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS radar_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_date TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    published_at TEXT,
                    content_or_excerpt TEXT,
                    direction_hints_json TEXT NOT NULL,
                    primary_direction TEXT,
                    score REAL,
                    evidence_type TEXT,
                    ad_risk TEXT,
                    core_argument TEXT,
                    recommendation_reason TEXT,
                    cluster_id TEXT,
                    duplicate_count INTEGER,
                    canonical_key TEXT DEFAULT '',
                    was_staged INTEGER DEFAULT NULL,
                    was_published INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS source_health (
                    source_id TEXT PRIMARY KEY,
                    etag TEXT NOT NULL DEFAULT '',
                    last_modified TEXT NOT NULL DEFAULT '',
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    last_status TEXT NOT NULL DEFAULT '',
                    last_http_status INTEGER,
                    last_error TEXT NOT NULL DEFAULT '',
                    last_success_at TEXT NOT NULL DEFAULT '',
                    quarantined_until TEXT NOT NULL DEFAULT '',
                    cached_user_id TEXT NOT NULL DEFAULT '',
                    last_since_id TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS source_runs (
                    report_date TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    http_status INTEGER,
                    raw_count INTEGER NOT NULL DEFAULT 0,
                    filtered_count INTEGER NOT NULL DEFAULT 0,
                    windowed_count INTEGER NOT NULL DEFAULT 0,
                    fresh_count INTEGER NOT NULL DEFAULT 0,
                    staged_count INTEGER NOT NULL DEFAULT 0,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (report_date, source_id)
                );

                CREATE TABLE IF NOT EXISTS published_evidence (
                    report_date TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    source_id TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    canonical_key TEXT NOT NULL DEFAULT '',
                    direction_id TEXT NOT NULL DEFAULT '',
                    source_category TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (report_date, evidence_id)
                );
                """
            )
            self._ensure_column(connection, "radar_items", "core_argument", "TEXT")
            self._ensure_column(connection, "radar_items", "canonical_key", "TEXT DEFAULT ''")
            self._ensure_column(connection, "radar_items", "was_staged", "INTEGER DEFAULT NULL")
            self._ensure_column(connection, "radar_items", "was_published", "INTEGER DEFAULT 0")
            connection.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_radar_items_report_date ON radar_items (report_date);
                CREATE INDEX IF NOT EXISTS idx_radar_items_canonical_key ON radar_items (canonical_key);
                CREATE INDEX IF NOT EXISTS idx_radar_items_source_date ON radar_items (source_id, report_date);
                CREATE INDEX IF NOT EXISTS idx_source_runs_source_date ON source_runs (source_id, report_date);
                CREATE INDEX IF NOT EXISTS idx_published_evidence_source ON published_evidence (source_id, report_date);
                """
            )

    def record_run(self, report_date, metadata):
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO run_metadata (report_date, metadata_json)
                VALUES (?, ?)
                ON CONFLICT(report_date) DO UPDATE SET
                    metadata_json = excluded.metadata_json,
                    created_at = CURRENT_TIMESTAMP
                """,
                (report_date, json.dumps(metadata, ensure_ascii=False, sort_keys=True)),
            )

    def get_run(self, report_date):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT metadata_json FROM run_metadata WHERE report_date = ?",
                (report_date,),
            ).fetchone()
        if row is None:
            return {}
        return json.loads(row[0])

    def save_items(self, report_date, items, staged_keys: Optional[set[str]] = None):
        with self._connect() as connection:
            connection.execute("DELETE FROM radar_items WHERE report_date = ?", (report_date,))
            rows = []
            for item in items:
                canonical_key = item_identity_key(item)
                was_staged = 1 if (staged_keys is None or canonical_key in staged_keys) else 0
                rows.append(
                    (
                        report_date,
                        item.source_id,
                        item.source_name,
                        item.source_type,
                        item.title,
                        item.url,
                        item.published_at,
                        item.content_or_excerpt,
                        json.dumps(list(item.direction_hints), ensure_ascii=False),
                        getattr(item, "primary_direction", ""),
                        getattr(item, "score", 0),
                        getattr(item, "evidence_type", ""),
                        getattr(item, "ad_risk", ""),
                        getattr(item, "core_argument", ""),
                        getattr(item, "recommendation_reason", ""),
                        item.cluster_id,
                        item.duplicate_count,
                        canonical_key,
                        was_staged,
                        0,
                    )
                )
            connection.executemany(
                """
                INSERT INTO radar_items (
                    report_date, source_id, source_name, source_type, title, url,
                    published_at, content_or_excerpt, direction_hints_json,
                    primary_direction, score, evidence_type, ad_risk,
                    core_argument, recommendation_reason, cluster_id, duplicate_count,
                    canonical_key, was_staged, was_published
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get_item_identity_keys_before(self, report_date: str, since_date: str | None = None) -> set[str]:
        """Exclude only previously staged/published items (or legacy NULL rows), never unselected overflow."""
        query = (
            "SELECT canonical_key, url, title FROM radar_items "
            "WHERE report_date < ? AND (was_staged IS NULL OR was_staged = 1 OR was_published = 1)"
        )
        params: list[str] = [report_date]
        if since_date:
            query += " AND report_date >= ?"
            params.append(since_date)
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        keys = set()
        for canonical_key, url, title in rows:
            if canonical_key:
                keys.add(canonical_key)
            else:
                keys.add(item_identity_key_from_values(url, title))
        return keys

    def get_all_source_health(self) -> Dict[str, SourceHealth]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT source_id, etag, last_modified, consecutive_failures, last_status,
                       last_http_status, last_error, last_success_at, quarantined_until,
                       cached_user_id, last_since_id
                FROM source_health
                """
            ).fetchall()
        return {
            row[0]: SourceHealth(
                source_id=row[0],
                etag=row[1] or "",
                last_modified=row[2] or "",
                consecutive_failures=int(row[3] or 0),
                last_status=row[4] or "",
                last_http_status=row[5],
                last_error=row[6] or "",
                last_success_at=row[7] or "",
                quarantined_until=row[8] or "",
                cached_user_id=row[9] or "",
                last_since_id=row[10] or "",
            )
            for row in rows
        }

    def update_source_health_from_runs(
        self,
        report_date: str,
        records: Sequence[SourceRunRecord],
        health_updates: Dict[str, Dict[str, str]],
        previous_health: Dict[str, SourceHealth],
    ) -> None:
        with self._connect() as connection:
            for record in records:
                if record.status in {"skipped_manual", "skipped_no_auth", "quarantined"}:
                    continue
                prev = previous_health.get(record.source_id, SourceHealth(source_id=record.source_id))
                updates = health_updates.get(record.source_id, {})
                etag = updates.get("etag", prev.etag)
                last_modified = updates.get("last_modified", prev.last_modified)
                cached_user_id = updates.get("cached_user_id", prev.cached_user_id)
                last_since_id = updates.get("last_since_id", prev.last_since_id)

                if record.status in {"ok", "not_modified", "empty_feed"}:
                    consecutive_failures = 0
                    last_error = ""
                    last_success_at = report_date
                    quarantined_until = ""
                else:
                    consecutive_failures = prev.consecutive_failures + 1
                    last_error = record.error_message[:400]
                    last_success_at = prev.last_success_at
                    quarantined_until = prev.quarantined_until
                    if consecutive_failures >= QUARANTINE_FAILURE_THRESHOLD:
                        quarantined_until = _add_days(report_date, QUARANTINE_COOLDOWN_DAYS)

                connection.execute(
                    """
                    INSERT INTO source_health (
                        source_id, etag, last_modified, consecutive_failures, last_status,
                        last_http_status, last_error, last_success_at, quarantined_until,
                        cached_user_id, last_since_id, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(source_id) DO UPDATE SET
                        etag = excluded.etag,
                        last_modified = excluded.last_modified,
                        consecutive_failures = excluded.consecutive_failures,
                        last_status = excluded.last_status,
                        last_http_status = excluded.last_http_status,
                        last_error = excluded.last_error,
                        last_success_at = excluded.last_success_at,
                        quarantined_until = excluded.quarantined_until,
                        cached_user_id = excluded.cached_user_id,
                        last_since_id = excluded.last_since_id,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        record.source_id,
                        etag,
                        last_modified,
                        consecutive_failures,
                        record.status,
                        record.http_status,
                        last_error,
                        last_success_at,
                        quarantined_until,
                        cached_user_id,
                        last_since_id,
                    ),
                )

    def record_source_runs(self, report_date: str, records: Sequence[SourceRunRecord]) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM source_runs WHERE report_date = ?", (report_date,))
            connection.executemany(
                """
                INSERT INTO source_runs (
                    report_date, source_id, source_name, source_type, status, http_status,
                    raw_count, filtered_count, windowed_count, fresh_count, staged_count,
                    latency_ms, error_message
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        report_date,
                        rec.source_id,
                        rec.source_name,
                        rec.source_type,
                        rec.status,
                        rec.http_status,
                        rec.raw_count,
                        rec.filtered_count,
                        rec.windowed_count,
                        rec.fresh_count,
                        rec.staged_count,
                        rec.latency_ms,
                        rec.error_message[:400],
                    )
                    for rec in records
                ],
            )

    def lookup_source_id_by_url(self, url: str, title: str = "") -> str:
        key = item_identity_key_from_values(url, title)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT source_id FROM radar_items
                WHERE canonical_key = ? OR url = ?
                ORDER BY report_date DESC, id DESC
                LIMIT 1
                """,
                (key, url),
            ).fetchone()
        return str(row[0]) if row and row[0] else ""

    def record_published_evidence(self, report_date: str, evidence_items: Iterable[object]) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM published_evidence WHERE report_date = ?", (report_date,))
            rows = []
            published_keys = []
            for item in evidence_items:
                url = getattr(item, "url", "")
                title = getattr(item, "title", "")
                canonical_key = item_identity_key_from_values(url, title)
                source_id = getattr(item, "source_id", "") or ""
                if not source_id and url:
                    found = connection.execute(
                        """
                        SELECT source_id FROM radar_items
                        WHERE canonical_key = ? OR url = ?
                        ORDER BY report_date DESC, id DESC
                        LIMIT 1
                        """,
                        (canonical_key, url),
                    ).fetchone()
                    if found and found[0]:
                        source_id = str(found[0])
                rows.append(
                    (
                        report_date,
                        getattr(item, "id", ""),
                        source_id,
                        url,
                        canonical_key,
                        getattr(item, "direction_id", ""),
                        getattr(item, "source_category", ""),
                        title,
                    )
                )
                if canonical_key:
                    published_keys.append(canonical_key)

            connection.executemany(
                """
                INSERT INTO published_evidence (
                    report_date, evidence_id, source_id, url, canonical_key,
                    direction_id, source_category, title
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            for key in published_keys:
                connection.execute(
                    "UPDATE radar_items SET was_published = 1 WHERE canonical_key = ?",
                    (key,),
                )

    def audit_sources(self, days: int = 30, registry_sources: Optional[Sequence[object]] = None) -> List[Dict[str, object]]:
        cutoff = (datetime.now(ZoneInfo("Asia/Shanghai")).date() - timedelta(days=max(1, days) - 1)).isoformat()
        with self._connect() as connection:
            run_rows = connection.execute(
                """
                SELECT source_id, source_name, source_type,
                       COUNT(*) AS run_days,
                       SUM(CASE WHEN status IN ('http_error', 'error', 'bozo_parse_error') THEN 1 ELSE 0 END) AS fail_days,
                       SUM(CASE WHEN status = 'quarantined' THEN 1 ELSE 0 END) AS quarantined_days,
                       SUM(raw_count) AS raw_total,
                       SUM(staged_count) AS staged_total
                FROM source_runs
                WHERE report_date >= ?
                GROUP BY source_id
                """,
                (cutoff,),
            ).fetchall()
            pub_rows = connection.execute(
                """
                SELECT source_id, COUNT(*) AS published_total
                FROM published_evidence
                WHERE report_date >= ? AND source_id != ''
                GROUP BY source_id
                """,
                (cutoff,),
            ).fetchall()
            health_map = self.get_all_source_health()

        pub_by_source = {row[0]: int(row[1]) for row in pub_rows}
        runs_by_source = {
            row[0]: {
                "source_name": row[1],
                "source_type": row[2],
                "run_days": int(row[3] or 0),
                "fail_days": int(row[4] or 0),
                "quarantined_days": int(row[5] or 0),
                "raw_total": int(row[6] or 0),
                "staged_total": int(row[7] or 0),
            }
            for row in run_rows
        }

        source_ids = set(runs_by_source) | set(pub_by_source) | set(health_map)
        registry_map: Dict[str, object] = {}
        if registry_sources is not None:
            for src in registry_sources:
                registry_map[src.id] = src
                if getattr(src, "enabled", False):
                    source_ids.add(src.id)

        results: List[Dict[str, object]] = []
        for source_id in sorted(source_ids):
            reg = registry_map.get(source_id)
            run = runs_by_source.get(source_id, {})
            health = health_map.get(source_id)
            run_days = int(run.get("run_days", 0))
            fail_days = int(run.get("fail_days", 0))
            staged_total = int(run.get("staged_total", 0))
            published_total = pub_by_source.get(source_id, 0)
            fail_rate = round(fail_days / run_days, 3) if run_days else 0.0
            recommendation = _audit_recommendation(
                run_days=run_days,
                fail_rate=fail_rate,
                staged_total=staged_total,
                published_total=published_total,
                last_status=health.last_status if health else "",
                quarantined_until=health.quarantined_until if health else "",
            )
            results.append(
                {
                    "source_id": source_id,
                    "name": getattr(reg, "name", run.get("source_name", source_id)),
                    "type": getattr(reg, "type", run.get("source_type", "")),
                    "enabled": bool(getattr(reg, "enabled", True)),
                    "run_days": run_days,
                    "fail_days": fail_days,
                    "fail_rate": fail_rate,
                    "raw_total": int(run.get("raw_total", 0)),
                    "staged_total": staged_total,
                    "published_total": published_total,
                    "last_status": health.last_status if health else "",
                    "consecutive_failures": health.consecutive_failures if health else 0,
                    "quarantined_until": health.quarantined_until if health else "",
                    "recommendation": recommendation,
                }
            )
        return sorted(
            results,
            key=lambda row: (-row["fail_days"], -row["published_total"], -row["staged_total"], row["source_id"]),
        )

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _ensure_column(self, connection, table_name: str, column_name: str, column_type: str) -> None:
        columns = [row[1] for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()]
        if column_name not in columns:
            connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")


def _add_days(report_date: str, days: int) -> str:
    try:
        base = datetime.strptime(report_date, "%Y-%m-%d").date()
        return (base + timedelta(days=days)).isoformat()
    except ValueError:
        return ""


def _audit_recommendation(
    *,
    run_days: int,
    fail_rate: float,
    staged_total: int,
    published_total: int,
    last_status: str,
    quarantined_until: str,
) -> str:
    if quarantined_until or (run_days >= 3 and fail_rate >= 0.7):
        return "disable_or_repair"
    if last_status in {"skipped_no_auth", "skipped_manual"}:
        return "inactive_or_unconfigured"
    if run_days >= 14 and staged_total == 0 and published_total == 0:
        return "review_zero_yield"
    if staged_total >= 10 and published_total == 0:
        return "add_filter_high_noise"
    return "keep"
