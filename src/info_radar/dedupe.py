import hashlib
import html
import re
from dataclasses import replace
from typing import Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "spm", "source", "s"}
ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", re.IGNORECASE)
ARXIV_DOI_RE = re.compile(r"doi\.org/10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)
DOI_URL_RE = re.compile(r"doi\.org/(10\.\d{4,9}/[^\s?#]+)", re.IGNORECASE)
MIN_TITLE_CLUSTER_LEN = 24


def dedupe_items(items):
    clusters: Dict[str, list] = {}
    title_to_key: Dict[str, str] = {}

    for item in items:
        key = item_identity_key(item)
        title_key = _normalized_title_key(item.title)
        if key not in clusters and len(title_key) >= MIN_TITLE_CLUSTER_LEN and title_key in title_to_key:
            key = title_to_key[title_key]
        clusters.setdefault(key, []).append(item)
        if len(title_key) >= MIN_TITLE_CLUSTER_LEN and title_key not in title_to_key:
            title_to_key[title_key] = key

    deduped = []
    for key, cluster_items in clusters.items():
        representative = max(cluster_items, key=_representative_rank)
        merged_hints: List[str] = []
        for member in cluster_items:
            for hint in member.direction_hints:
                if hint not in merged_hints:
                    merged_hints.append(hint)
        corroborating_sources = tuple(sorted({member.source_id for member in cluster_items if member.source_id}))
        cluster_id = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        deduped.append(
            replace(
                representative,
                direction_hints=tuple(merged_hints),
                cluster_id=cluster_id,
                duplicate_count=len(cluster_items),
                corroborating_sources=corroborating_sources,
                canonical_key=key,
            )
        )

    return sorted(deduped, key=lambda item: (item.published_at, item.title), reverse=True)


def canonicalize_url(url: str) -> str:
    stripped = (url or "").strip()
    if not stripped:
        return ""
    parts = urlsplit(stripped)
    scheme = parts.scheme.lower()
    if scheme == "http":
        scheme = "https"
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    )
    return urlunsplit((scheme, netloc, parts.path.rstrip("/"), urlencode(query), ""))


def extract_canonical_identifier(url: str) -> str:
    stripped = (url or "").strip()
    if not stripped:
        return ""
    for pattern in (ARXIV_URL_RE, ARXIV_DOI_RE):
        match = pattern.search(stripped)
        if match:
            return f"arxiv:{match.group(1).lower()}"
    doi_match = DOI_URL_RE.search(stripped)
    if doi_match:
        return f"doi:{doi_match.group(1).rstrip('/').lower()}"
    return ""


def item_identity_key(item) -> str:
    if getattr(item, "canonical_key", ""):
        return item.canonical_key
    return item_identity_key_from_values(item.url, item.title)


def item_identity_key_from_values(url: str, title: str) -> str:
    identifier = extract_canonical_identifier(url or "")
    if identifier:
        return identifier
    canonical_url = canonicalize_url(url or "")
    if canonical_url:
        return f"url:{canonical_url}"
    return f"title:{_normalized_title_key(title)}"


def _normalized_title_key(title: str) -> str:
    return re.sub(r"\W+", " ", (title or "").lower()).strip()


def _representative_rank(item) -> Tuple[int, int, int]:
    is_not_weblist = 0 if item.source_type == "web_list" else 1
    has_date = 1 if (item.published_at or "").strip() else 0
    cleaned = re.sub(r"<[^>]+>", " ", html.unescape(item.content_or_excerpt or ""))
    cleaned_len = min(len(re.sub(r"\s+", " ", cleaned).strip()), 1800)
    return (is_not_weblist, has_date, cleaned_len)
