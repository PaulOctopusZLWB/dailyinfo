from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime, time, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from info_radar.config import load_registry
from info_radar.dedupe import dedupe_items, item_identity_key
from info_radar.directions import DIRECTIONS
from info_radar.fetchers import HostRateLimiter, fetch_source_with_result
from info_radar.importers import import_items_safe
from info_radar.models import DirectionSummary, FetchFailure, SourceHealth, SourceRunRecord
from info_radar.render import (
    render_candidate_packet_markdown,
    render_candidate_packet_payload,
    write_candidate_packet,
)
from info_radar.scoring import DIRECTION_HINT_BONUS, score_item
from info_radar.store import RadarStore


LOW_SIGNAL_CAP_SOURCES = frozenset({"cisa-ics-advisories"})
MAX_LOW_SIGNAL_PER_DIRECTION = 2
DEFAULT_SOURCE_CAPS = {"cisa-ics-advisories": MAX_LOW_SIGNAL_PER_DIRECTION}


def group_ranked_items(
    items,
    per_direction_limit: int = 10,
    per_source_limit: int | None = None,
    per_source_overrides: Optional[Dict[str, int]] = None,
):
    grouped = {direction_id: [] for direction_id in DIRECTIONS}
    used_clusters = set()
    used_urls = set()
    source_counts = {direction_id: {} for direction_id in DIRECTIONS}
    issue_counts = {direction_id: 0 for direction_id in DIRECTIONS}

    active_sources_per_dir: Dict[str, set[str]] = {direction_id: set() for direction_id in DIRECTIONS}
    for item in items:
        d_id = item.primary_direction if item.primary_direction in grouped else "macro_ai"
        active_sources_per_dir[d_id].add(item.source_id)

    for item in sorted(items, key=lambda scored: scored.score, reverse=True):
        identity = item.cluster_id or item.url
        if identity in used_clusters or item.url in used_urls:
            continue

        candidate_directions = _candidate_directions_for_item(item, grouped)
        placed = False
        for direction_id in candidate_directions:
            if len(grouped[direction_id]) >= per_direction_limit:
                continue
            if not _within_source_and_kind_caps(
                item=item,
                direction_id=direction_id,
                per_source_limit=per_source_limit,
                per_direction_limit=per_direction_limit,
                source_counts=source_counts,
                issue_counts=issue_counts,
                active_sources_count=len(active_sources_per_dir.get(direction_id, ())),
                per_source_overrides=per_source_overrides,
            ):
                continue
            placed_item = item if item.primary_direction == direction_id else replace(item, primary_direction=direction_id)
            grouped[direction_id].append(placed_item)
            source_counts[direction_id][item.source_id] = source_counts[direction_id].get(item.source_id, 0) + 1
            if getattr(item, "item_kind", "") == "issue":
                issue_counts[direction_id] += 1
            used_clusters.add(identity)
            used_urls.add(item.url)
            placed = True
            break
        if not placed:
            continue
    return grouped


def _candidate_directions_for_item(item, grouped: Dict[str, list]) -> List[str]:
    primary = item.primary_direction if item.primary_direction in grouped else "macro_ai"
    ordered = [primary]
    scores = getattr(item, "direction_scores", None) or {}
    secondaries = [
        direction_id
        for direction_id, score in sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
        if direction_id in grouped
        and direction_id != primary
        and score >= DIRECTION_HINT_BONUS
    ]
    ordered.extend(secondaries)
    return ordered


def _within_source_and_kind_caps(
    *,
    item,
    direction_id: str,
    per_source_limit: Optional[int],
    per_direction_limit: int,
    source_counts: Dict[str, Dict[str, int]],
    issue_counts: Dict[str, int],
    active_sources_count: int,
    per_source_overrides: Optional[Dict[str, int]] = None,
) -> bool:
    if getattr(item, "item_kind", "") == "issue" and issue_counts[direction_id] >= MAX_LOW_SIGNAL_PER_DIRECTION:
        return False
    count = source_counts[direction_id].get(item.source_id, 0)
    if per_source_overrides and item.source_id in per_source_overrides:
        return count < per_source_overrides[item.source_id]
    if per_source_limit is None:
        return True
    effective_limit = per_source_limit
    if active_sources_count <= 2 and item.source_id not in LOW_SIGNAL_CAP_SOURCES:
        effective_limit = min(per_direction_limit, max(per_source_limit, 6))
    return count < effective_limit


def run_pipeline(
    report_date: str,
    registry_path: Path,
    imports_dir: Path,
    staging_dir: Path,
    db_path: Path,
    per_direction_limit: int = 10,
    per_source_limit: int = 4,
    lookback_days: int = 15,
    fetch_workers: int = 12,
    fetch_enabled: bool = True,
):
    registry = load_registry(registry_path)
    store = RadarStore(db_path)
    store.initialize()

    previous_health = store.get_all_source_health()
    enabled_sources = registry.enabled_sources()
    raw_items = []
    failures: List[FetchFailure] = []
    run_records: List[SourceRunRecord] = []
    health_updates: Dict[str, Dict[str, str]] = {}

    if fetch_enabled:
        fetched_items, failures, run_records, health_updates = fetch_enabled_sources(
            enabled_sources,
            max_workers=fetch_workers,
            report_date=report_date,
            lookback_days=lookback_days,
            previous_health=previous_health,
        )
        raw_items.extend(fetched_items)

    imported_items, import_failures = load_imports_with_failures(imports_dir)
    raw_items.extend(imported_items)
    failures.extend(import_failures)
    failures.sort(key=lambda failure: failure.source_id)

    windowed_items = filter_recent_items(raw_items, report_date=report_date, lookback_days=lookback_days)
    deduped = dedupe_items(windowed_items)
    history_start_date = history_window_start_date(report_date, lookback_days)
    seen_item_keys = store.get_item_identity_keys_before(report_date, since_date=history_start_date)
    fresh_items = exclude_previously_seen_items(deduped, seen_item_keys)
    priority_by_source = {source.id: source.priority for source in registry.sources}
    scored = [score_item(item, source_priority=priority_by_source.get(item.source_id, 50)) for item in fresh_items]
    grouped = group_ranked_items(
        scored,
        per_direction_limit=per_direction_limit,
        per_source_limit=per_source_limit,
        per_source_overrides=DEFAULT_SOURCE_CAPS,
    )
    summaries = build_summaries(grouped, per_direction_limit)
    staged_items = [item for direction_items in grouped.values() for item in direction_items]
    staged_keys = {item_identity_key(item) for item in staged_items}

    enriched_records = _enrich_source_run_counts(
        run_records,
        windowed_items=windowed_items,
        fresh_items=fresh_items,
        staged_items=staged_items,
    )
    status_counts = Counter(record.status for record in enriched_records)

    metadata = {
        "enabled_sources": len(enabled_sources),
        "active_sources": sum(
            status_counts[s] for s in ("ok", "not_modified", "empty_feed", "http_error", "error", "bozo_parse_error")
        ),
        "completed_active_sources": sum(status_counts[s] for s in ("ok", "not_modified", "empty_feed")),
        "not_modified_sources": status_counts["not_modified"],
        "empty_sources": status_counts["empty_feed"],
        "skipped_no_auth_sources": status_counts["skipped_no_auth"],
        "skipped_manual_sources": status_counts["skipped_manual"],
        "quarantined_sources": status_counts["quarantined"],
        "bozo_parse_errors": status_counts["bozo_parse_error"],
        "fetched": len(raw_items),
        "within_window": len(windowed_items),
        "lookback_days": lookback_days,
        "deduped": len(deduped),
        "history_window_start": history_start_date,
        "previously_seen": len(seen_item_keys),
        "cross_day_excluded": len(deduped) - len(fresh_items),
        "fresh": len(fresh_items),
        "rendered": len(staged_items),
        "failures": len(failures),
    }
    store.save_items(report_date, scored, staged_keys=staged_keys)
    store.record_run(report_date, metadata)
    if enriched_records:
        store.record_source_runs(report_date, enriched_records)
        store.update_source_health_from_runs(report_date, enriched_records, health_updates, previous_health)

    markdown = render_candidate_packet_markdown(
        report_date=report_date,
        grouped_items=grouped,
        summaries=summaries,
        failures=failures,
        run_metadata=metadata,
    )
    payload = render_candidate_packet_payload(
        report_date=report_date,
        grouped_items=grouped,
        summaries=summaries,
        failures=failures,
        run_metadata=metadata,
    )
    markdown_path, json_path = write_candidate_packet(staging_dir, report_date, markdown, payload)
    return {"candidate_markdown_path": markdown_path, "candidate_json_path": json_path}, metadata


def fetch_enabled_sources(
    sources,
    max_workers: int = 12,
    *,
    report_date: Optional[str] = None,
    lookback_days: Optional[int] = None,
    previous_health: Optional[Dict[str, SourceHealth]] = None,
):
    if not sources:
        return [], [], [], {}
    health_map = previous_health or {}
    rate_limiter = HostRateLimiter()
    items = []
    failures: List[FetchFailure] = []
    records: List[SourceRunRecord] = []
    health_updates: Dict[str, Dict[str, str]] = {}

    to_fetch = []
    for source in sources:
        health = health_map.get(source.id)
        if report_date and health and health.quarantined_until and health.quarantined_until > report_date:
            records.append(
                SourceRunRecord(
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    status="quarantined",
                    error_message=f"quarantined until {health.quarantined_until}: {health.last_error}",
                )
            )
            continue
        to_fetch.append(source)

    if to_fetch:
        workers = max(1, min(max_workers, len(to_fetch)))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    fetch_source_with_result,
                    source,
                    report_date=report_date,
                    lookback_days=lookback_days,
                    health=health_map.get(source.id),
                    rate_limiter=rate_limiter,
                ): source
                for source in to_fetch
            }
            for future in as_completed(futures):
                source = futures[future]
                try:
                    fetched, record, updates = future.result()
                except Exception as exc:  # noqa: BLE001 - failures must be visible.
                    record = SourceRunRecord(
                        source_id=source.id,
                        source_name=source.name,
                        source_type=source.type,
                        status="error",
                        error_message=str(exc),
                    )
                    fetched, updates = [], {}
                records.append(record)
                if updates:
                    health_updates[source.id] = updates
                if record.status in {"http_error", "error", "bozo_parse_error"}:
                    failures.append(FetchFailure(source.id, source.name, record.error_message))
                else:
                    items.extend(fetched)

    return (
        items,
        sorted(failures, key=lambda failure: failure.source_id),
        sorted(records, key=lambda rec: rec.source_id),
        health_updates,
    )


def _enrich_source_run_counts(
    records: List[SourceRunRecord],
    *,
    windowed_items,
    fresh_items,
    staged_items,
) -> List[SourceRunRecord]:
    windowed_by_src = Counter(item.source_id for item in windowed_items)
    fresh_by_src = Counter(item.source_id for item in fresh_items)
    staged_by_src = Counter(item.source_id for item in staged_items)
    return [
        replace(
            rec,
            windowed_count=windowed_by_src.get(rec.source_id, 0),
            fresh_count=fresh_by_src.get(rec.source_id, 0),
            staged_count=staged_by_src.get(rec.source_id, 0),
        )
        for rec in records
    ]


def filter_recent_items(items, report_date: str, lookback_days: int = 15):
    if lookback_days <= 0:
        return list(items)
    cutoff, window_end = _window_bounds(report_date, lookback_days)
    recent = []
    for item in items:
        published_at = parse_item_datetime(item.published_at)
        if published_at is None:
            recent.append(item)
            continue
        if cutoff <= published_at < window_end:
            recent.append(item)
    return recent


def exclude_previously_seen_items(items, seen_item_keys: set[str]):
    if not seen_item_keys:
        return list(items)
    return [item for item in items if item_identity_key(item) not in seen_item_keys]


def history_window_start_date(report_date: str, lookback_days: int) -> str:
    if lookback_days <= 0:
        return ""
    report_day = datetime.strptime(report_date, "%Y-%m-%d").date()
    return (report_day - timedelta(days=lookback_days)).isoformat()


def _window_bounds(report_date: str, lookback_days: int):
    timezone = ZoneInfo("Asia/Shanghai")
    report_day = datetime.strptime(report_date, "%Y-%m-%d").date()
    window_end = datetime.combine(report_day + timedelta(days=1), time.min, tzinfo=timezone)
    cutoff = window_end - timedelta(days=lookback_days)
    return cutoff.astimezone(ZoneInfo("UTC")), window_end.astimezone(ZoneInfo("UTC"))


def parse_item_datetime(value: str):
    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        normalized = text.replace("Z", "+00:00").replace("z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            # Handle YYYY-MM-DD HH:MM:SS without timezone or fractional quirks
            for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
                try:
                    parsed = datetime.strptime(text[:19], fmt)
                    break
                except ValueError:
                    parsed = None
            if parsed is None:
                return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("UTC"))
    return parsed.astimezone(ZoneInfo("UTC"))


def load_imports(imports_dir: Path):
    items, _ = load_imports_with_failures(imports_dir)
    return items


def load_imports_with_failures(imports_dir: Path) -> Tuple[list, List[FetchFailure]]:
    if not imports_dir.exists():
        return [], []
    items = []
    failures: List[FetchFailure] = []
    for path in sorted(imports_dir.rglob("*")):
        if not _is_import_file(path):
            continue
        source_id = path.stem
        loaded, file_failures = import_items_safe(path, source_id=source_id)
        items.extend(loaded)
        failures.extend(file_failures)
    return items, failures


def _is_import_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.name.startswith("."):
        return False
    if path.name.lower() in {"readme.md", "readme.markdown"}:
        return False
    return path.suffix.lower() in {".jsonl", ".md", ".markdown"}


def build_summaries(grouped, per_direction_limit: int):
    summaries = {}
    for direction_id, items in grouped.items():
        shortage = per_direction_limit - len(items)
        summaries[direction_id] = DirectionSummary(
            direction_id=direction_id,
            target=per_direction_limit,
            actual=len(items),
            shortage_reason=f"候选不足 {shortage} 条" if shortage > 0 else "",
        )
    return summaries
