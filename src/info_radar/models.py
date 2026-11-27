from dataclasses import dataclass, field
from typing import Mapping, Optional, Tuple


@dataclass(frozen=True)
class RadarItem:
    source_id: str
    source_name: str
    source_type: str
    title: str
    url: str
    published_at: str
    content_or_excerpt: str
    direction_hints: Tuple[str, ...]
    cluster_id: str = ""
    duplicate_count: int = 1
    item_kind: str = ""
    corroborating_sources: Tuple[str, ...] = ()
    canonical_key: str = ""


@dataclass(frozen=True)
class ScoredItem(RadarItem):
    primary_direction: str = ""
    score: float = 0.0
    evidence_type: str = ""
    ad_risk: str = ""
    core_argument: str = ""
    recommendation_reason: str = ""
    direction_scores: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class DirectionSummary:
    direction_id: str
    target: int
    actual: int
    shortage_reason: str


@dataclass(frozen=True)
class FetchFailure:
    source_id: str
    source_name: str
    reason: str


@dataclass(frozen=True)
class SourceRunRecord:
    source_id: str
    source_name: str
    source_type: str
    status: str
    http_status: Optional[int] = None
    raw_count: int = 0
    filtered_count: int = 0
    windowed_count: int = 0
    fresh_count: int = 0
    staged_count: int = 0
    latency_ms: int = 0
    error_message: str = ""
    etag: str = ""
    last_modified: str = ""


@dataclass(frozen=True)
class SourceHealth:
    source_id: str
    etag: str = ""
    last_modified: str = ""
    consecutive_failures: int = 0
    last_status: str = ""
    last_http_status: Optional[int] = None
    last_error: str = ""
    last_success_at: str = ""
    quarantined_until: str = ""
    cached_user_id: str = ""
    last_since_id: str = ""
