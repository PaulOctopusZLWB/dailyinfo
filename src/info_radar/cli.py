import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from info_radar.config import load_registry
from info_radar.fetchers import HostRateLimiter, fetch_source, fetch_source_with_result
from info_radar.importers import import_items
from info_radar.pipeline import run_pipeline
from info_radar.publish import validate_processed_morning_brief
from info_radar.published_report import parse_published_report, write_published_report_json
from info_radar.render import render_structured_brief_to_markdown, write_markdown
from info_radar.store import RadarStore


DEFAULT_OUTPUT_DIR = Path(".info_radar/reports")
DEFAULT_STAGING_DIR = Path(".info_radar/staging")
DEFAULT_WEB_OUTPUT_DIR = Path(".info_radar/published")
DEFAULT_ANALYTICS_PATH = Path(".info_radar/analytics/events.jsonl")
DEFAULT_STATIC_DIR = Path("web")
DEFAULT_DB_PATH = Path(".info_radar/radar.sqlite")
DEFAULT_RUNTIME_DIR = Path.home() / "Library" / "Application Support" / "InfoRadar"
DEFAULT_CREDENTIALS_PATH = DEFAULT_RUNTIME_DIR / ".env"


def main(argv=None):
    credentials_path = Path(os.environ.get("INFO_RADAR_CREDENTIALS_PATH", DEFAULT_CREDENTIALS_PATH))
    load_local_env(credentials_path)
    load_local_env(Path(".env"))
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            paths, metadata = run_pipeline(
                report_date=args.date or today_shanghai(),
                registry_path=args.registry,
                imports_dir=args.imports_dir,
                staging_dir=args.staging_dir,
                db_path=args.db,
                lookback_days=args.lookback_days,
                fetch_workers=args.fetch_workers,
            )
            print(
                json.dumps(
                    {
                        "candidate_markdown_path": str(paths["candidate_markdown_path"]),
                        "candidate_json_path": str(paths["candidate_json_path"]),
                        "metadata": metadata,
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "fetch":
            registry = load_registry(args.registry)
            source = registry.get(args.source)
            items = fetch_source(source)
            print(json.dumps([item.__dict__ for item in items], ensure_ascii=False))
            return 0
        if args.command == "import":
            items = import_items(args.file, source_id=args.source)
            print(json.dumps([item.__dict__ for item in items], ensure_ascii=False))
            return 0
        if args.command == "clip":
            return _handle_clip(args)
        if args.command == "render":
            paths, metadata = run_pipeline(
                report_date=args.date or today_shanghai(),
                registry_path=args.registry,
                imports_dir=args.imports_dir,
                staging_dir=args.staging_dir,
                db_path=args.db,
                lookback_days=args.lookback_days,
                fetch_enabled=False,
            )
            print(
                json.dumps(
                    {
                        "candidate_markdown_path": str(paths["candidate_markdown_path"]),
                        "candidate_json_path": str(paths["candidate_json_path"]),
                        "metadata": metadata,
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "publish":
            report_date = args.date or today_shanghai()
            final_markdown = _load_final_markdown(
                args.final_file,
                report_date=report_date,
                candidate_json_path=args.candidate_json,
            )
            validate_processed_morning_brief(final_markdown)
            run_stats = build_publish_run_stats(report_date, args.registry, args.candidate_json)
            report_path = write_markdown(args.output_dir, report_date, final_markdown)
            published_report = parse_published_report(
                final_markdown,
                report_date=report_date,
                source_markdown_path=str(args.final_file),
                run_stats=run_stats,
            )
            published_report = _sync_published_lineage(published_report, report_date=report_date, db_path=args.db)
            web_report_path = write_published_report_json(args.web_output_dir, published_report)
            print(
                json.dumps(
                    {
                        "report_path": str(report_path),
                        "web_report_path": str(web_report_path),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "validate":
            report_date = args.date or today_shanghai()
            final_markdown = _load_final_markdown(
                args.final_file,
                report_date=report_date,
                candidate_json_path=getattr(args, "candidate_json", None),
            )
            validate_processed_morning_brief(final_markdown)
            report = parse_published_report(final_markdown, report_date=report_date)
            print(
                json.dumps(
                    {
                        "status": "quality_gate_passed",
                        "date": report_date,
                        "core_items": len(report.core_items),
                        "deep_items": len(report.deep_items),
                        "evidence_items": len(report.evidence_items),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.command == "audit-sources":
            return _handle_audit_sources(args)
        if args.command == "check-sources":
            return _handle_check_sources(args)
        if args.command == "web":
            import uvicorn

            from info_radar.web_app import create_app

            app = create_app(
                reports_dir=args.reports_dir,
                static_dir=args.static_dir,
                analytics_path=args.analytics_path,
                credentials_path=args.credentials_path,
            )
            uvicorn.run(app, host=args.host, port=args.port)
            return 0
        parser.print_help()
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI should return readable failures.
        print(f"info-radar: error: {exc}", file=sys.stderr)
        return 1


def _load_final_markdown(final_file: Path, *, report_date: str, candidate_json_path: Path | None) -> str:
    raw = final_file.read_text(encoding="utf-8")
    if final_file.suffix.lower() != ".json":
        return raw
    brief = json.loads(raw)
    if not isinstance(brief, dict):
        raise ValueError("Structured brief JSON must be an object")
    candidate_payload = None
    resolved_candidate = candidate_json_path or DEFAULT_STAGING_DIR / f"{report_date}-candidates.json"
    if resolved_candidate.exists():
        candidate_payload = json.loads(resolved_candidate.read_text(encoding="utf-8"))
    return render_structured_brief_to_markdown(
        brief,
        report_date=report_date,
        candidate_payload=candidate_payload,
    )


def _sync_published_lineage(published_report, *, report_date: str, db_path: Path | None):
    if db_path is None or not db_path.exists():
        return published_report
    try:
        store = RadarStore(db_path)
        store.initialize()
        enriched_evidence = []
        for item in published_report.evidence_items:
            if item.source_id or not item.url:
                enriched_evidence.append(item)
                continue
            found_source_id = store.lookup_source_id_by_url(item.url, item.title)
            enriched_evidence.append(replace(item, source_id=found_source_id) if found_source_id else item)
        updated = replace(published_report, evidence_items=enriched_evidence)
        store.record_published_evidence(report_date, updated.evidence_items)
        return updated
    except Exception:  # noqa: BLE001 - DB sync must never block publication.
        return published_report


def _handle_audit_sources(args) -> int:
    registry = load_registry(args.registry)
    store = RadarStore(args.db)
    store.initialize()
    rows = store.audit_sources(days=args.days, registry_sources=registry.sources)
    if args.only_issues:
        rows = [row for row in rows if row["recommendation"] != "keep"]
    if args.format == "json":
        print(json.dumps({"days": args.days, "sources": rows}, ensure_ascii=False, indent=2))
        return 0
    print(f"Info Radar Source Audit (last {args.days} days, {len(rows)} sources)")
    print(f"{'SOURCE_ID':36s} {'TYPE':9s} {'DAYS':>4s} {'FAIL':>4s} {'STAGED':>6s} {'PUB':>4s} {'ACTION'}")
    for row in rows:
        print(
            f"{str(row['source_id'])[:36]:36s} "
            f"{str(row['type'])[:9]:9s} "
            f"{int(row['run_days']):4d} "
            f"{int(row['fail_days']):4d} "
            f"{int(row['staged_total']):6d} "
            f"{int(row['published_total']):4d} "
            f"{row['recommendation']}"
        )
    return 0


def _handle_check_sources(args) -> int:
    registry = load_registry(args.registry)
    targets = [registry.get(args.source)] if args.source else registry.enabled_sources()
    rate_limiter = HostRateLimiter()
    records = []
    workers = max(1, min(args.fetch_workers, len(targets) or 1))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                fetch_source_with_result,
                src,
                report_date=today_shanghai(),
                lookback_days=15,
                rate_limiter=rate_limiter,
            ): src
            for src in targets
        }
        for future in as_completed(futures):
            _, record, _ = future.result()
            records.append(record)
    records.sort(key=lambda rec: rec.source_id)
    payload = [rec.__dict__ for rec in records]
    print(json.dumps({"checked": len(payload), "results": payload}, ensure_ascii=False, indent=2))
    return 0


def _handle_clip(args) -> int:
    inbox_path = Path(args.imports_dir) / "inbox.jsonl"
    inbox_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "title": args.title or "",
        "url": args.url,
        "source_name": args.source_name or "",
        "published_at": args.published_at or datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "content_or_excerpt": args.note,
        "direction_hint": args.direction or "",
    }
    with inbox_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps({"status": "clipped", "inbox_path": str(inbox_path), "record": record}, ensure_ascii=False))
    return 0


def build_parser():
    configured_output_dir = Path(os.environ.get("INFO_RADAR_OUTPUT_DIR", DEFAULT_OUTPUT_DIR))
    configured_web_output_dir = Path(os.environ.get("INFO_RADAR_WEB_OUTPUT_DIR", DEFAULT_WEB_OUTPUT_DIR))
    configured_analytics_path = Path(os.environ.get("INFO_RADAR_ANALYTICS_PATH", DEFAULT_ANALYTICS_PATH))
    configured_credentials_path = Path(
        os.environ.get("INFO_RADAR_CREDENTIALS_PATH", DEFAULT_CREDENTIALS_PATH)
    )
    parser = argparse.ArgumentParser(prog="info-radar")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Fetch/import, score, and write a staging candidate packet.")
    add_common_run_args(run_parser, configured_output_dir)

    fetch_parser = subparsers.add_parser("fetch", help="Fetch one source and print normalized items as JSON.")
    fetch_parser.add_argument("--source", required=True)
    fetch_parser.add_argument("--registry", type=Path, default=Path("config/source_registry.yml"))

    import_parser = subparsers.add_parser("import", help="Parse a manual JSONL/Markdown import file.")
    import_parser.add_argument("--file", type=Path, required=True)
    import_parser.add_argument("--source", required=True)

    clip_parser = subparsers.add_parser("clip", help="Quick-capture a restricted URL/note into imports/inbox.jsonl.")
    clip_parser.add_argument("--url", required=True)
    clip_parser.add_argument("--note", required=True, help="Core summary or excerpt (do not paste paywalled full text).")
    clip_parser.add_argument("--title", default="")
    clip_parser.add_argument("--source-name", default="")
    clip_parser.add_argument("--direction", default="")
    clip_parser.add_argument("--published-at", default="")
    clip_parser.add_argument("--imports-dir", type=Path, default=Path("imports"))

    render_parser = subparsers.add_parser(
        "render", help="Write a staging candidate packet from manual imports without network fetch."
    )
    add_common_run_args(render_parser, configured_output_dir)

    publish_parser = subparsers.add_parser(
        "publish", help="Publish an already processed Markdown or JSON IR report to Obsidian and Web."
    )
    publish_parser.add_argument("--date", default=None, help="Report date in YYYY-MM-DD. Defaults to Asia/Shanghai today.")
    publish_parser.add_argument("--final-file", type=Path, required=True)
    publish_parser.add_argument("--output-dir", type=Path, default=configured_output_dir)
    publish_parser.add_argument("--web-output-dir", type=Path, default=configured_web_output_dir)
    publish_parser.add_argument("--candidate-json", type=Path, default=None)
    publish_parser.add_argument("--registry", type=Path, default=Path("config/source_registry.yml"))
    publish_parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)

    validate_parser = subparsers.add_parser(
        "validate", help="Run the Chinese readability and structure gate without publishing."
    )
    validate_parser.add_argument("--date", default=None)
    validate_parser.add_argument("--final-file", type=Path, required=True)
    validate_parser.add_argument("--candidate-json", type=Path, default=None)

    audit_parser = subparsers.add_parser(
        "audit-sources", help="Report 30-day per-source failure rates, candidate staging, and published yield."
    )
    audit_parser.add_argument("--days", type=int, default=30)
    audit_parser.add_argument("--registry", type=Path, default=Path("config/source_registry.yml"))
    audit_parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    audit_parser.add_argument("--only-issues", action="store_true")
    audit_parser.add_argument("--format", choices=("text", "json"), default="text")

    check_parser = subparsers.add_parser(
        "check-sources", help="Probe enabled sources (or one --source) live without writing staging packets."
    )
    check_parser.add_argument("--source", default="")
    check_parser.add_argument("--registry", type=Path, default=Path("config/source_registry.yml"))
    check_parser.add_argument("--fetch-workers", type=int, default=8)

    web_parser = subparsers.add_parser("web", help="Serve the reader-facing internal web page and read-only API.")
    web_parser.add_argument("--host", default="127.0.0.1")
    web_parser.add_argument("--port", type=int, default=8787)
    web_parser.add_argument("--reports-dir", type=Path, default=configured_web_output_dir)
    web_parser.add_argument("--static-dir", type=Path, default=DEFAULT_STATIC_DIR)
    web_parser.add_argument("--analytics-path", type=Path, default=configured_analytics_path)
    web_parser.add_argument("--credentials-path", type=Path, default=configured_credentials_path)
    return parser


def add_common_run_args(parser, configured_output_dir: Path):
    parser.add_argument("--date", default=None, help="Report date in YYYY-MM-DD. Defaults to Asia/Shanghai today.")
    parser.add_argument("--registry", type=Path, default=Path("config/source_registry.yml"))
    parser.add_argument("--imports-dir", type=Path, default=Path("imports"))
    parser.add_argument("--output-dir", type=Path, default=configured_output_dir)
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--lookback-days", type=int, default=15, help="Keep dated fetched/imported items from the last N days. Unknown dates are retained.")
    parser.add_argument("--fetch-workers", type=int, default=12, help="Parallel network fetch workers for enabled sources.")


def today_shanghai() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def build_publish_run_stats(report_date: str, registry_path: Path, candidate_json_path: Path | None) -> dict:
    stats = {}
    try:
        registry = load_registry(registry_path)
    except Exception:  # noqa: BLE001 - stats should not block publishing.
        registry = None
    if registry is not None:
        enabled_sources = registry.enabled_sources()
        stats["total_sources"] = len(registry.sources)
        stats["enabled_sources"] = len(enabled_sources)

    resolved_candidate_json = candidate_json_path or DEFAULT_STAGING_DIR / f"{report_date}-candidates.json"
    if resolved_candidate_json.exists():
        payload = json.loads(resolved_candidate_json.read_text(encoding="utf-8"))
        metadata = payload.get("metadata", {}) if isinstance(payload, dict) else {}
        failures = payload.get("failures", []) if isinstance(payload, dict) else []
        failed_sources = int(metadata.get("failures", len(failures)) or 0)
        stats.update(
            {
                "candidate_json_path": str(resolved_candidate_json),
                "fetched_items": int(metadata.get("fetched", 0) or 0),
                "within_window_items": int(metadata.get("within_window", 0) or 0),
                "lookback_days": int(metadata.get("lookback_days", 0) or 0),
                "deduped_items": int(metadata.get("deduped", 0) or 0),
                "previously_seen_items": int(metadata.get("previously_seen", 0) or 0),
                "cross_day_excluded_items": int(metadata.get("cross_day_excluded", 0) or 0),
                "fresh_items": int(metadata.get("fresh", metadata.get("deduped", 0)) or 0),
                "rendered_candidates": int(metadata.get("rendered", 0) or 0),
                "failed_sources": failed_sources,
            }
        )
        for key in (
            "active_sources",
            "completed_active_sources",
            "skipped_no_auth_sources",
            "skipped_manual_sources",
            "quarantined_sources",
            "empty_sources",
            "not_modified_sources",
            "bozo_parse_errors",
        ):
            if key in metadata:
                stats[key] = int(metadata.get(key, 0) or 0)
    else:
        stats["candidate_json_path"] = ""
        stats.setdefault("failed_sources", 0)

    if "completed_active_sources" in stats:
        stats["completed_sources"] = stats["completed_active_sources"]
    else:
        enabled = stats.get("enabled_sources")
        failed = stats.get("failed_sources")
        if isinstance(enabled, int) and isinstance(failed, int):
            stats["completed_sources"] = max(enabled - failed, 0)
    return stats


def load_local_env(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = _strip_env_value(value.strip())


def _strip_env_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


if __name__ == "__main__":
    raise SystemExit(main())
