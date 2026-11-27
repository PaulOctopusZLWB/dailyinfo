from datetime import datetime
import json
from pathlib import Path
from typing import Dict, List, Tuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from info_radar.models import FetchFailure, RadarItem


def import_items(path: Path, source_id: str) -> List[RadarItem]:
    if path.suffix.lower() == ".jsonl":
        return _import_jsonl(path, source_id)
    if path.suffix.lower() in {".md", ".markdown"}:
        return _import_markdown(path, source_id)
    raise ValueError(f"unsupported import file type: {path.suffix}")


def import_items_safe(path: Path, source_id: str) -> Tuple[List[RadarItem], List[FetchFailure]]:
    """Fault-isolated importer: isolates malformed entries instead of aborting the whole run."""
    items: List[RadarItem] = []
    failures: List[FetchFailure] = []
    default_ts = _file_mtime_iso(path)

    if path.suffix.lower() == ".jsonl":
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("JSONL row must be an object")
                items.append(_row_to_item(row, source_id, default_published_at=default_ts, relaxed=True))
            except Exception as exc:  # noqa: BLE001 - isolate bad manual entries.
                failures.append(FetchFailure(source_id, f"manual:{path.name}", f"line {line_number}: {exc}"))
        return items, failures

    if path.suffix.lower() in {".md", ".markdown"}:
        for index, (title, fields) in enumerate(_parse_markdown_sections(path), start=1):
            try:
                items.append(_row_to_item(fields, source_id, default_published_at=default_ts, relaxed=True))
            except Exception as exc:  # noqa: BLE001 - isolate bad manual entries.
                failures.append(
                    FetchFailure(source_id, f"manual:{path.name}", f"section #{index} ({title}): {exc}")
                )
        return items, failures

    failures.append(FetchFailure(source_id, f"manual:{path.name}", f"unsupported import file type: {path.suffix}"))
    return items, failures


def _import_jsonl(path: Path, source_id: str) -> List[RadarItem]:
    items = []
    default_ts = _file_mtime_iso(path)
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number} invalid JSONL") from exc
        items.append(_row_to_item(row, source_id, default_published_at=default_ts, relaxed=True))
    return items


def _import_markdown(path: Path, source_id: str) -> List[RadarItem]:
    items = []
    default_ts = _file_mtime_iso(path)
    for _, fields in _parse_markdown_sections(path):
        items.append(_row_to_item(fields, source_id, default_published_at=default_ts, relaxed=True))
    return items


def _parse_markdown_sections(path: Path) -> List[Tuple[str, Dict[str, str]]]:
    sections: List[Tuple[str, List[str]]] = []
    current_title = None
    current_lines: List[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if current_title is not None:
                sections.append((current_title, current_lines))
            current_title = line.removeprefix("## ").strip()
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)
    if current_title is not None:
        sections.append((current_title, current_lines))

    parsed: List[Tuple[str, Dict[str, str]]] = []
    for title, lines in sections:
        fields: Dict[str, str] = {"title": title}
        body_lines: List[str] = []
        reading_fields = True
        for line in lines:
            if reading_fields and not line.strip():
                reading_fields = False
                continue
            if reading_fields and ":" in line and not line.lstrip().startswith(("http://", "https://")):
                key, value = line.split(":", 1)
                if key.strip().replace("_", "").isalnum():
                    fields[key.strip()] = value.strip()
                    continue
            reading_fields = False
            body_lines.append(line)
        fields["content_or_excerpt"] = "\n".join(line for line in body_lines if line.strip()).strip()
        parsed.append((title, fields))
    return parsed


def _row_to_item(
    row: Dict[str, object],
    source_id: str,
    *,
    default_published_at: str = "",
    relaxed: bool = False,
) -> RadarItem:
    url = str(row.get("url") or "").strip()
    excerpt = str(row.get("content_or_excerpt") or row.get("excerpt") or row.get("note") or "").strip()
    title = str(row.get("title") or "").strip()
    if relaxed and not title and excerpt:
        title = excerpt.splitlines()[0][:80].strip()

    source_name = str(row.get("source_name") or "").strip()
    if relaxed and not source_name:
        host = urlparse(url).netloc.lower().removeprefix("www.") if url else ""
        source_name = host or f"手工导入:{source_id}"

    published_at = str(row.get("published_at") or "").strip()
    if relaxed and not published_at:
        published_at = default_published_at

    missing = []
    if not title:
        missing.append("title")
    if not url:
        missing.append("url")
    if not source_name:
        missing.append("source_name")
    if not published_at:
        missing.append("published_at")
    if not excerpt:
        missing.append("content_or_excerpt")
    if missing:
        raise ValueError(f"import item missing fields: {', '.join(missing)}")

    direction_hint = row.get("direction_hint", row.get("direction_hints", ()))
    return RadarItem(
        source_id=source_id,
        source_name=source_name,
        source_type="manual",
        title=title,
        url=url,
        published_at=published_at,
        content_or_excerpt=excerpt,
        direction_hints=_parse_direction_hints(direction_hint),
        item_kind="manual",
    )


def _file_mtime_iso(path: Path) -> str:
    try:
        mtime = path.stat().st_mtime
        return datetime.fromtimestamp(mtime, tz=ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    except OSError:
        return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def _parse_direction_hints(value: object) -> Tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, list):
        return tuple(str(part).strip() for part in value if str(part).strip())
    if isinstance(value, tuple):
        return tuple(str(part).strip() for part in value if str(part).strip())
    return ()
