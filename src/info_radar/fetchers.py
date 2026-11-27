import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlencode, urljoin, urlparse
from xml.etree import ElementTree

import feedparser
import requests

from info_radar.config import Source
from info_radar.models import RadarItem, SourceHealth, SourceRunRecord


REQUEST_TIMEOUT = 20
MAX_RETRIES = 3
RETRY_SLEEP_SECONDS = 2
MAX_RETRY_AFTER_SECONDS = 15
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
USER_AGENT = "info-radar/0.2 (+https://local.invalid; personal research radar)"
SECRET_ENV_KEYS = (
    "GITHUB_TOKEN",
    "OPENALEX_API_KEY",
    "X_BEARER_TOKEN",
    "TWITTER_BEARER_TOKEN",
)
OPENALEX_LOOKBACK_DAYS = 15
PERMANENT_HTTP_STATUSES = frozenset({400, 401, 403, 404, 410, 451})
TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
PERMANENT_SSL_MARKERS = (
    "certificate_verify_failed",
    "certificate verify failed",
    "certificateerror",
    "hostname",
    "doesn't match",
    "self-signed",
)
HIGH_SIGNAL_ISSUE_LABELS = frozenset(
    {"rfc", "announcement", "proposal", "security", "breaking", "breaking-change", "roadmap"}
)
MIN_GITHUB_ISSUE_COMMENTS = 3
MIN_GITHUB_ISSUE_REACTIONS = 5

# (max_concurrency, min_interval_seconds) per host
HOST_POLICIES: Dict[str, Tuple[int, float]] = {
    "export.arxiv.org": (1, 3.2),
    "arxiv.org": (1, 3.2),
    "api.github.com": (2, 0.15),
    "api.openalex.org": (3, 0.15),
    "www.reddit.com": (1, 3.0),
    "reddit.com": (1, 3.0),
    "api.x.com": (1, 1.0),
}
DEFAULT_HOST_POLICY: Tuple[int, float] = (2, 0.05)


class FeedParseError(RuntimeError):
    pass


class PermanentFetchError(requests.RequestException):
    def __init__(self, message: str, *, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class HostRateLimiter:
    """Thread-safe per-host concurrency and pacing controller."""

    def __init__(self, policies: Optional[Dict[str, Tuple[int, float]]] = None) -> None:
        self._policies = dict(policies) if policies is not None else dict(HOST_POLICIES)
        self._guard = threading.Lock()
        self._semaphores: Dict[str, threading.Semaphore] = {}
        self._spacing_locks: Dict[str, threading.Lock] = {}
        self._last_request_at: Dict[str, float] = {}

    def acquire(self, url: str) -> "_HostPermit":
        host = (urlparse(url).netloc or "").lower()
        concurrency, min_interval = self._policies.get(host, DEFAULT_HOST_POLICY)
        with self._guard:
            semaphore = self._semaphores.get(host)
            if semaphore is None:
                semaphore = threading.Semaphore(max(1, concurrency))
                self._semaphores[host] = semaphore
            spacing_lock = self._spacing_locks.get(host)
            if spacing_lock is None:
                spacing_lock = threading.Lock()
                self._spacing_locks[host] = spacing_lock
        return _HostPermit(self, host, semaphore, spacing_lock, min_interval)

    def _pace(self, host: str, spacing_lock: threading.Lock, min_interval: float) -> None:
        if min_interval <= 0:
            return
        with spacing_lock:
            now = time.monotonic()
            last = self._last_request_at.get(host, 0.0)
            wait = (last + min_interval) - now
            if wait > 0:
                time.sleep(wait)
            self._last_request_at[host] = time.monotonic()


class _HostPermit:
    def __init__(
        self,
        limiter: HostRateLimiter,
        host: str,
        semaphore: threading.Semaphore,
        spacing_lock: threading.Lock,
        min_interval: float,
    ) -> None:
        self._limiter = limiter
        self._host = host
        self._semaphore = semaphore
        self._spacing_lock = spacing_lock
        self._min_interval = min_interval

    def __enter__(self) -> None:
        self._semaphore.acquire()
        try:
            self._limiter._pace(self._host, self._spacing_lock, self._min_interval)
        except Exception:
            self._semaphore.release()
            raise

    def __exit__(self, exc_type, exc, tb) -> None:
        self._semaphore.release()


def fetch_source(source: Source) -> List[RadarItem]:
    return filter_source_items(_fetch_source_unfiltered(source), source)


def fetch_source_with_result(
    source: Source,
    *,
    report_date: Optional[str] = None,
    lookback_days: Optional[int] = None,
    health: Optional[SourceHealth] = None,
    rate_limiter: Optional[HostRateLimiter] = None,
) -> Tuple[List[RadarItem], SourceRunRecord, Dict[str, str]]:
    started = time.monotonic()
    health_updates: Dict[str, str] = {}

    if source.type in {"manual", "bilibili", "zsxq"}:
        return (
            [],
            SourceRunRecord(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                status="skipped_manual",
                latency_ms=_elapsed_ms(started),
            ),
            health_updates,
        )

    if source.type == "x":
        token = _x_bearer_token()
        if not token:
            return (
                [],
                SourceRunRecord(
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    status="skipped_no_auth",
                    latency_ms=_elapsed_ms(started),
                ),
                health_updates,
            )

    try:
        raw_items, meta = _fetch_source_unfiltered_with_meta(
            source,
            report_date=report_date,
            lookback_days=lookback_days,
            health=health,
            rate_limiter=rate_limiter,
            strict_bozo=True,
        )
        health_updates.update(meta.get("health_updates", {}))
        if meta.get("not_modified"):
            return (
                [],
                SourceRunRecord(
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    status="not_modified",
                    http_status=304,
                    latency_ms=_elapsed_ms(started),
                    etag=health_updates.get("etag", ""),
                    last_modified=health_updates.get("last_modified", ""),
                ),
                health_updates,
            )
        filtered_items = filter_source_items(raw_items, source)
        status = "ok" if raw_items else "empty_feed"
        return (
            filtered_items,
            SourceRunRecord(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                status=status,
                http_status=meta.get("http_status", 200),
                raw_count=len(raw_items),
                filtered_count=len(filtered_items),
                latency_ms=_elapsed_ms(started),
                etag=health_updates.get("etag", ""),
                last_modified=health_updates.get("last_modified", ""),
            ),
            health_updates,
        )
    except FeedParseError as exc:
        return (
            [],
            SourceRunRecord(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                status="bozo_parse_error",
                http_status=200,
                latency_ms=_elapsed_ms(started),
                error_message=str(exc),
            ),
            health_updates,
        )
    except Exception as exc:  # noqa: BLE001 - failures must be captured cleanly.
        http_status = _extract_http_status(exc)
        status = "http_error" if http_status is not None else "error"
        return (
            [],
            SourceRunRecord(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                status=status,
                http_status=http_status,
                latency_ms=_elapsed_ms(started),
                error_message=_sanitize_request_error(exc),
            ),
            health_updates,
        )


def _fetch_source_unfiltered(source: Source) -> List[RadarItem]:
    items, _ = _fetch_source_unfiltered_with_meta(source, strict_bozo=False)
    return items


def _fetch_source_unfiltered_with_meta(
    source: Source,
    *,
    report_date: Optional[str] = None,
    lookback_days: Optional[int] = None,
    health: Optional[SourceHealth] = None,
    rate_limiter: Optional[HostRateLimiter] = None,
    strict_bozo: bool = False,
) -> Tuple[List[RadarItem], Dict[str, object]]:
    meta: Dict[str, object] = {"health_updates": {}}
    if source.type in {"manual", "bilibili", "zsxq"}:
        return [], meta
    if source.type == "x":
        items, x_updates = _fetch_x_source_with_meta(source, health=health, rate_limiter=rate_limiter)
        meta["health_updates"] = x_updates
        return items, meta
    if source.type in {"rss", "atom", "youtube"}:
        cond_headers = _conditional_headers(health)
        response = request_with_retries(
            source.url,
            headers=cond_headers,
            rate_limiter=rate_limiter,
            allow_not_modified=bool(cond_headers),
        )
        meta["http_status"] = getattr(response, "status_code", 200)
        meta["health_updates"] = _extract_cache_headers(response, health)
        if getattr(response, "status_code", 200) == 304:
            meta["not_modified"] = True
            return [], meta
        return parse_rss_feed(response.text, source, strict_bozo=strict_bozo), meta
    if source.type == "arxiv":
        response = request_with_retries(source.url, rate_limiter=rate_limiter)
        meta["http_status"] = getattr(response, "status_code", 200)
        return parse_arxiv_feed(response.text, source), meta
    if source.type == "openalex":
        items = fetch_openalex_source(
            source,
            report_date=report_date,
            lookback_days=lookback_days,
            rate_limiter=rate_limiter,
        )
        return items, meta
    if source.type == "github":
        items = []
        headers = _github_headers()
        for api_url in build_github_api_urls(source):
            params = {"per_page": "10"} if api_url.endswith("/releases") else None
            response = request_with_retries(api_url, headers=headers, params=params, rate_limiter=rate_limiter)
            meta["http_status"] = getattr(response, "status_code", 200)
            items.extend(parse_github_items(response.json(), source))
        return items, meta
    if source.type == "reddit":
        try:
            response = request_with_retries(source.url, rate_limiter=rate_limiter)
            meta["http_status"] = getattr(response, "status_code", 200)
            return parse_reddit_items(response.json(), source), meta
        except requests.RequestException as exc:
            if _extract_http_status(exc) == 429:
                raise
            response = request_with_retries(build_reddit_rss_url(source.url), rate_limiter=rate_limiter)
            meta["http_status"] = getattr(response, "status_code", 200)
            return parse_rss_feed(response.text, source, strict_bozo=strict_bozo), meta
    if source.type == "web_list":
        response = request_with_retries(source.url, rate_limiter=rate_limiter)
        meta["http_status"] = getattr(response, "status_code", 200)
        return parse_web_list(response.text, source), meta
    raise ValueError(f"unsupported source type: {source.type}")


def request_with_retries(
    url: str,
    headers: Optional[dict] = None,
    params: Optional[dict] = None,
    *,
    rate_limiter: Optional[HostRateLimiter] = None,
    allow_not_modified: bool = False,
):
    request_headers = default_headers()
    if headers:
        request_headers.update(headers)
    last_error: Optional[BaseException] = None
    last_status: Optional[int] = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if rate_limiter is not None:
                with rate_limiter.acquire(url):
                    response = requests.get(url, headers=request_headers, params=params, timeout=REQUEST_TIMEOUT)
            else:
                response = requests.get(url, headers=request_headers, params=params, timeout=REQUEST_TIMEOUT)

            status_code = getattr(response, "status_code", 200)
            if allow_not_modified and status_code == 304:
                return response

            _check_response_size(response)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            last_status = _extract_http_status(exc)
            if not _should_retry_exception(exc, last_status) or attempt == MAX_RETRIES:
                break
            sleep_seconds = _compute_retry_sleep(exc, attempt)
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

    sanitized = _sanitize_request_error(last_error)
    if last_status in PERMANENT_HTTP_STATUSES or _is_permanent_ssl_error(last_error):
        raise PermanentFetchError(sanitized, status_code=last_status) from None
    err = requests.RequestException(sanitized)
    if last_status is not None:
        err.status_code = last_status  # type: ignore[attr-defined]
    raise err from None


def _should_retry_exception(exc: requests.RequestException, status_code: Optional[int]) -> bool:
    if status_code in PERMANENT_HTTP_STATUSES:
        return False
    if _is_permanent_ssl_error(exc):
        return False
    if status_code is not None and status_code not in TRANSIENT_HTTP_STATUSES:
        return False
    return True


def _is_permanent_ssl_error(exc: Optional[BaseException]) -> bool:
    if not isinstance(exc, requests.exceptions.SSLError):
        return False
    lowered = str(exc).lower()
    return any(marker in lowered for marker in PERMANENT_SSL_MARKERS)


def _compute_retry_sleep(exc: requests.RequestException, attempt: int) -> float:
    if RETRY_SLEEP_SECONDS <= 0:
        return 0.0
    response = getattr(exc, "response", None)
    if response is not None:
        headers = getattr(response, "headers", None) or {}
        retry_after = headers.get("Retry-After")
        if retry_after:
            try:
                parsed = float(str(retry_after).strip())
                if parsed > 0:
                    return min(parsed, float(MAX_RETRY_AFTER_SECONDS))
            except ValueError:
                pass
    return float(RETRY_SLEEP_SECONDS * attempt)


def _check_response_size(response) -> None:
    headers = getattr(response, "headers", None) or {}
    content_length = headers.get("Content-Length") or headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_RESPONSE_BYTES:
                raise PermanentFetchError(
                    f"response too large ({content_length} bytes > {MAX_RESPONSE_BYTES})",
                    status_code=413,
                )
        except ValueError:
            pass


def _conditional_headers(health: Optional[SourceHealth]) -> Dict[str, str]:
    if health is None:
        return {}
    headers: Dict[str, str] = {}
    if health.etag:
        headers["If-None-Match"] = health.etag
    if health.last_modified:
        headers["If-Modified-Since"] = health.last_modified
    return headers


def _extract_cache_headers(response, health: Optional[SourceHealth]) -> Dict[str, str]:
    headers = getattr(response, "headers", None) or {}
    etag = str(headers.get("ETag") or headers.get("etag") or (health.etag if health else "") or "").strip()
    last_modified = str(
        headers.get("Last-Modified") or headers.get("last-modified") or (health.last_modified if health else "") or ""
    ).strip()
    updates: Dict[str, str] = {}
    if etag:
        updates["etag"] = etag
    if last_modified:
        updates["last_modified"] = last_modified
    return updates


def _extract_http_status(exc: Optional[BaseException]) -> Optional[int]:
    if exc is None:
        return None
    direct = getattr(exc, "status_code", None)
    if isinstance(direct, int):
        return direct
    response = getattr(exc, "response", None)
    if response is not None:
        code = getattr(response, "status_code", None)
        if isinstance(code, int):
            return code
    match = re.search(r"\b([45]\d{2})\s+(?:Client|Server)\s+Error\b", str(exc))
    if match:
        return int(match.group(1))
    return None


def default_headers() -> dict:
    return {"User-Agent": USER_AGENT}


def parse_rss_feed(xml: str, source: Source, *, strict_bozo: bool = False) -> List[RadarItem]:
    parsed = feedparser.parse(xml)
    if strict_bozo and not parsed.entries:
        if getattr(parsed, "bozo", False):
            reason = getattr(parsed, "bozo_exception", None) or "malformed feed"
            raise FeedParseError(f"RSS/Atom parse failed: {reason}")
        if not getattr(parsed, "version", ""):
            raise FeedParseError("RSS/Atom parse failed: response is not a valid RSS/Atom feed")
    items = []
    for entry in parsed.entries:
        title = _entry_value(entry, "title")
        url = _entry_value(entry, "link")
        if not title or not url:
            continue
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type=source.type,
                title=title,
                url=url,
                published_at=_entry_value(entry, "published") or _entry_value(entry, "updated"),
                content_or_excerpt=_entry_body(entry),
                direction_hints=source.directions,
                item_kind="article",
            )
        )
    return items


def _entry_body(entry) -> str:
    candidates: List[str] = []
    content_blocks = entry.get("content")
    if isinstance(content_blocks, list):
        for block in content_blocks:
            if isinstance(block, dict):
                value = str(block.get("value") or "").strip()
                if value:
                    candidates.append(value)
    for key in ("summary", "description"):
        value = _entry_value(entry, key)
        if value:
            candidates.append(value)
    if not candidates:
        return ""
    return max(candidates, key=len)


def parse_arxiv_feed(xml: str, source: Source) -> List[RadarItem]:
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml, flags=re.IGNORECASE):
        raise FeedParseError("unsafe XML declaration in arXiv feed")
    root = ElementTree.fromstring(xml)
    namespace = {"atom": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall("atom:entry", namespace):
        title = _xml_text(entry, "atom:title", namespace)
        url = _xml_text(entry, "atom:id", namespace)
        if not title or not url:
            continue
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="arxiv",
                title=" ".join(title.split()),
                url=url,
                published_at=_xml_text(entry, "atom:published", namespace),
                content_or_excerpt=" ".join(_xml_text(entry, "atom:summary", namespace).split()),
                direction_hints=source.directions,
                item_kind="paper",
            )
        )
    return items


def fetch_openalex_source(
    source: Source,
    *,
    report_date: Optional[str] = None,
    lookback_days: Optional[int] = None,
    rate_limiter: Optional[HostRateLimiter] = None,
) -> List[RadarItem]:
    api_key = (os.environ.get("OPENALEX_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("OPENALEX_API_KEY is not configured")
    if report_date:
        end_date = datetime.strptime(report_date, "%Y-%m-%d").date()
    else:
        end_date = datetime.now(timezone.utc).date()
    days = lookback_days if lookback_days and lookback_days > 0 else OPENALEX_LOOKBACK_DAYS
    window_start = end_date - timedelta(days=days)
    params = {
        "api_key": api_key,
        "sort": "publication_date:desc",
        "filter": (
            f"from_publication_date:{window_start.isoformat()},"
            f"to_publication_date:{end_date.isoformat()},"
            "has_abstract:true,type:article|preprint"
        ),
    }
    response = request_with_retries(source.url, params=params, rate_limiter=rate_limiter)
    return parse_openalex_items(response.json(), source)


def parse_openalex_items(payload: object, source: Source) -> List[RadarItem]:
    if not isinstance(payload, dict):
        return []
    rows = payload.get("results", [])
    if not isinstance(rows, list):
        return []

    items = []
    seen_titles = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("display_name") or row.get("title") or "").strip()
        title_key = re.sub(r"\s+", " ", title).casefold()
        primary_location = row.get("primary_location")
        landing_page_url = ""
        if isinstance(primary_location, dict):
            landing_page_url = str(primary_location.get("landing_page_url") or "").strip()
        url = str(row.get("doi") or landing_page_url or row.get("id") or "").strip()
        if not title or not url or title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="openalex",
                title=title,
                url=url,
                published_at=str(row.get("publication_date") or ""),
                content_or_excerpt=_openalex_abstract(row.get("abstract_inverted_index")),
                direction_hints=source.directions,
                item_kind="paper",
            )
        )
    return items


def build_github_api_urls(source: Source) -> List[str]:
    parsed = urlparse(source.url)
    path_parts = [part for part in parsed.path.split("/") if part]
    if parsed.netloc != "github.com" or len(path_parts) < 2:
        raise ValueError(f"github source url must be https://github.com/owner/repo: {source.url}")
    owner, repo = path_parts[0], path_parts[1]
    base = f"https://api.github.com/repos/{owner}/{repo}"
    urls = [f"{base}/releases"]
    if source.github_include_issues is True:
        urls.append(f"{base}/issues?state=open&per_page=20")
    return urls


def filter_source_items(items: Iterable[RadarItem], source: Source) -> List[RadarItem]:
    include_terms = tuple(term.casefold() for term in source.include_any)
    include_title_terms = tuple(term.casefold() for term in source.include_title_any)
    exclude_terms = tuple(term.casefold() for term in source.exclude_any)
    filtered = []
    for item in items:
        title = re.sub(r"\s+", " ", item.title.casefold())
        haystack = re.sub(
            r"\s+",
            " ",
            f"{item.title}\n{item.content_or_excerpt}".casefold(),
        )
        if exclude_terms and any(_term_matches(term, haystack) for term in exclude_terms):
            continue
        if include_terms and not any(_term_matches(term, haystack) for term in include_terms):
            continue
        if include_title_terms and not any(_term_matches(term, title) for term in include_title_terms):
            continue
        filtered.append(item)
    return filtered


def _term_matches(term: str, haystack: str) -> bool:
    if not term:
        return False
    if re.search(r"[\u4e00-\u9fff]", term):
        return term in haystack
    left_boundary = r"(?<!\w)" if re.match(r"^\w", term, flags=re.UNICODE) else ""
    right_boundary = r"(?!\w)" if re.search(r"\w$", term, flags=re.UNICODE) else ""
    pattern = rf"{left_boundary}{re.escape(term)}{right_boundary}"
    return re.search(pattern, haystack, flags=re.UNICODE) is not None


def parse_github_items(payload: object, source: Source) -> List[RadarItem]:
    if not isinstance(payload, list):
        return []
    items = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        if "pull_request" in row:
            continue
        if row.get("draft") is True or row.get("prerelease") is True:
            continue
        title = str(row.get("name") or row.get("title") or row.get("tag_name") or "").strip()
        url = str(row.get("html_url") or "").strip()
        if not title or not url:
            continue
        is_issue = ("/issues/" in url) or ("number" in row and "tag_name" not in row)
        if is_issue and not _github_issue_has_traction(row):
            continue
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="github",
                title=title,
                url=url,
                published_at=str(row.get("published_at") or row.get("created_at") or row.get("updated_at") or ""),
                content_or_excerpt=str(row.get("body") or ""),
                direction_hints=source.directions,
                item_kind="issue" if is_issue else "release",
            )
        )
    return items


def _github_issue_has_traction(row: dict) -> bool:
    labels = row.get("labels")
    if isinstance(labels, list):
        for label in labels:
            name = str(label.get("name") if isinstance(label, dict) else label or "").strip().lower()
            if name in HIGH_SIGNAL_ISSUE_LABELS:
                return True
    has_comments = "comments" in row
    has_reactions = isinstance(row.get("reactions"), dict)
    if not has_comments and not has_reactions:
        return True
    comments = int(row.get("comments") or 0) if has_comments else 0
    reactions = int((row.get("reactions") or {}).get("total_count") or 0) if has_reactions else 0
    return comments >= MIN_GITHUB_ISSUE_COMMENTS or reactions >= MIN_GITHUB_ISSUE_REACTIONS


def fetch_x_source(source: Source) -> List[RadarItem]:
    items, _ = _fetch_x_source_with_meta(source)
    return items


def _fetch_x_source_with_meta(
    source: Source,
    *,
    health: Optional[SourceHealth] = None,
    rate_limiter: Optional[HostRateLimiter] = None,
) -> Tuple[List[RadarItem], Dict[str, str]]:
    updates: Dict[str, str] = {}
    token = _x_bearer_token()
    if not token:
        return [], updates
    username = parse_x_username(source.url)
    if not username:
        return [], updates
    headers = {"Authorization": f"Bearer {token}"}
    user_id = (health.cached_user_id if health else "") or ""
    if not user_id:
        user_response = request_with_retries(
            build_x_user_lookup_url(username),
            headers=headers,
            rate_limiter=rate_limiter,
        )
        user_payload = user_response.json()
        _raise_on_x_api_errors(user_payload)
        user_id = parse_x_user_id(user_payload)
        if not user_id:
            return [], updates
        updates["cached_user_id"] = user_id
    since_id = (health.last_since_id if health else "") or ""
    tweets_response = request_with_retries(
        build_x_user_tweets_url(user_id, since_id=since_id),
        headers=headers,
        rate_limiter=rate_limiter,
    )
    tweets_payload = tweets_response.json()
    _raise_on_x_api_errors(tweets_payload)
    items = parse_x_tweets(tweets_payload, source, username=username)
    newest_id = _extract_newest_tweet_id(tweets_payload)
    if newest_id:
        updates["last_since_id"] = newest_id
    return items, updates


def _raise_on_x_api_errors(payload: object) -> None:
    if isinstance(payload, dict) and payload.get("errors") and not payload.get("data"):
        first = payload["errors"][0] if isinstance(payload["errors"], list) and payload["errors"] else payload["errors"]
        raise RuntimeError(f"X API error: {first}")


def _extract_newest_tweet_id(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    meta = payload.get("meta")
    if isinstance(meta, dict) and meta.get("newest_id"):
        return str(meta["newest_id"]).strip()
    rows = payload.get("data")
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return str(rows[0].get("id") or "").strip()
    return ""


def parse_x_username(url: str) -> str:
    text = (url or "").strip()
    if not text or text.startswith("x://"):
        return ""
    if text.startswith("@"):
        return text[1:].strip()
    parsed = urlparse(text)
    if parsed.netloc not in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
        return ""
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        return ""
    if parts[0] in {"i", "intent", "search", "home", "explore"}:
        return ""
    return parts[0].lstrip("@")


def build_x_user_lookup_url(username: str) -> str:
    query = urlencode({"user.fields": "id,name,username,verified"})
    return f"https://api.x.com/2/users/by/username/{username}?{query}"


def build_x_user_tweets_url(user_id: str, max_results: int = 10, since_id: str = "") -> str:
    params = {
        "max_results": str(max_results),
        "exclude": "retweets,replies",
        "tweet.fields": "created_at,lang,public_metrics,referenced_tweets",
    }
    if since_id:
        params["since_id"] = since_id
    query = urlencode(params)
    return f"https://api.x.com/2/users/{user_id}/tweets?{query}"


def parse_x_user_id(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    data = payload.get("data")
    if not isinstance(data, dict):
        return ""
    return str(data.get("id") or "").strip()


def parse_x_tweets(payload: object, source: Source, username: str) -> List[RadarItem]:
    if not isinstance(payload, dict):
        return []
    rows = payload.get("data", [])
    if not isinstance(rows, list):
        return []
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        tweet_id = str(row.get("id") or "").strip()
        text = _clean_x_text(str(row.get("text") or ""))
        if not tweet_id or not text:
            continue
        metrics = row.get("public_metrics", {})
        excerpt = text
        if isinstance(metrics, dict):
            metric_text = "; ".join(
                f"{key}={metrics.get(key)}"
                for key in ["retweet_count", "reply_count", "like_count", "quote_count"]
                if metrics.get(key) is not None
            )
            if metric_text:
                excerpt = f"{text}\n\nX public metrics: {metric_text}"
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="x",
                title=_x_title(username, text),
                url=f"https://x.com/{username}/status/{tweet_id}",
                published_at=str(row.get("created_at") or ""),
                content_or_excerpt=excerpt,
                direction_hints=source.directions,
                item_kind="social",
            )
        )
    return items


def parse_reddit_items(payload: object, source: Source) -> List[RadarItem]:
    if not isinstance(payload, dict):
        return []
    children = payload.get("data", {}).get("children", [])
    if not isinstance(children, list):
        return []

    items = []
    for child in children:
        if not isinstance(child, dict):
            continue
        row = child.get("data", {})
        if not isinstance(row, dict) or row.get("stickied"):
            continue
        title = str(row.get("title") or "").strip()
        permalink = str(row.get("permalink") or "").strip()
        url = str(row.get("url") or "").strip()
        if permalink.startswith("/"):
            permalink = f"https://www.reddit.com{permalink}"
        canonical_url = permalink or url
        if not title or not canonical_url:
            continue
        created = row.get("created_utc")
        published_at = ""
        if isinstance(created, (int, float)):
            published_at = datetime.fromtimestamp(created, timezone.utc).isoformat()
        score = row.get("score", 0)
        comments = row.get("num_comments", 0)
        body = str(row.get("selftext") or row.get("link_flair_text") or "")
        excerpt = f"Reddit score={score}; comments={comments}. {body}".strip()
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="reddit",
                title=title,
                url=canonical_url,
                published_at=published_at,
                content_or_excerpt=excerpt,
                direction_hints=source.directions,
                item_kind="community",
            )
        )
    return items


def build_reddit_rss_url(url: str) -> str:
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "r":
        return f"https://www.reddit.com/r/{parts[1]}/.rss"
    return url


def parse_web_list(html: str, source: Source) -> List[RadarItem]:
    parser = _LinkParser()
    parser.feed(html)
    items = []
    for title, url in parser.links[:50]:
        resolved_url = urljoin(source.url, url)
        if not title or not resolved_url.startswith("http"):
            continue
        items.append(
            RadarItem(
                source_id=source.id,
                source_name=source.name,
                source_type="web_list",
                title=title,
                url=resolved_url,
                published_at="",
                content_or_excerpt="网页列表链接，需后续人工或 LLM 补充摘要。",
                direction_hints=source.directions,
                item_kind="web_list",
            )
        )
    return items


def _entry_value(entry, key: str) -> str:
    value = entry.get(key, "")
    return str(value).strip()


def _xml_text(entry, path: str, namespace) -> str:
    element = entry.find(path, namespace)
    return element.text.strip() if element is not None and element.text else ""


def _github_headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _x_bearer_token() -> str:
    return (os.environ.get("X_BEARER_TOKEN") or os.environ.get("TWITTER_BEARER_TOKEN") or "").strip()


def _clean_x_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _openalex_abstract(value: object) -> str:
    if not isinstance(value, dict):
        return ""
    positioned_words = []
    for word, positions in value.items():
        if not isinstance(positions, list):
            continue
        for position in positions:
            if isinstance(position, int):
                positioned_words.append((position, str(word)))
    positioned_words.sort(key=lambda pair: pair[0])
    return " ".join(word for _, word in positioned_words)[:4000]


def _sanitize_request_error(error: Optional[BaseException]) -> str:
    text = str(error or "request failed")
    for key in SECRET_ENV_KEYS:
        secret = (os.environ.get(key) or "").strip()
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return re.sub(r"([?&](?:api_key|access_token|token)=)[^&\s]+", r"\1[REDACTED]", text)


def _x_title(username: str, text: str) -> str:
    title = text[:118].rstrip()
    if len(text) > 118:
        title = f"{title}..."
    return f"@{username}: {title}"


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links = []
        self._current_href = ""
        self._current_text = []

    def handle_starttag(self, tag, attrs) -> None:
        if tag != "a":
            return
        attrs_dict = dict(attrs)
        href = attrs_dict.get("href", "")
        if href:
            self._current_href = href
            self._current_text = []

    def handle_data(self, data) -> None:
        if self._current_href:
            self._current_text.append(data)

    def handle_endtag(self, tag) -> None:
        if tag == "a" and self._current_href:
            title = re.sub(r"\s+", " ", "".join(self._current_text)).strip()
            self.links.append((title, self._current_href))
            self._current_href = ""
            self._current_text = []
