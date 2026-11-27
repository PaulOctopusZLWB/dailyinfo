from pathlib import Path

import pytest

from info_radar.config import RegistryError, load_registry


def test_registry_loads_enabled_sources_and_validates_required_fields(tmp_path: Path) -> None:
    registry_file = tmp_path / "source_registry.yml"
    registry_file.write_text(
        """
sources:
  - id: arxiv-ai
    name: arXiv AI
    type: arxiv
    url: https://export.arxiv.org/api/query?search_query=cat:cs.AI
    directions: [macro_ai, temporal]
    language_hint: en
    priority: 90
    enabled: true
    notes: AI research feed.
    include_any: [foundation model, forecasting]
    include_title_any: [foundation model]
    exclude_any: [sponsored]
  - id: disabled-source
    name: Disabled
    type: rss
    url: https://example.com/feed.xml
    directions: [macro_ai]
    language_hint: en
    priority: 10
    enabled: false
    notes: Not active yet.
""",
        encoding="utf-8",
    )

    registry = load_registry(registry_file)

    assert [source.id for source in registry.enabled_sources()] == ["arxiv-ai"]
    assert registry.get("arxiv-ai").priority == 90
    assert registry.get("arxiv-ai").directions == ("macro_ai", "temporal")
    assert registry.get("arxiv-ai").include_any == ("foundation model", "forecasting")
    assert registry.get("arxiv-ai").include_title_any == ("foundation model",)
    assert registry.get("arxiv-ai").exclude_any == ("sponsored",)


def test_registry_rejects_unknown_direction(tmp_path: Path) -> None:
    registry_file = tmp_path / "source_registry.yml"
    registry_file.write_text(
        """
sources:
  - id: bad
    name: Bad
    type: rss
    url: https://example.com/feed.xml
    directions: [not_a_direction]
    language_hint: en
    priority: 10
    enabled: true
    notes: Invalid.
""",
        encoding="utf-8",
    )

    with pytest.raises(RegistryError, match="unknown direction"):
        load_registry(registry_file)


def test_registry_rejects_duplicate_enabled_urls(tmp_path: Path) -> None:
    registry_file = tmp_path / "source_registry.yml"
    registry_file.write_text(
        """
sources:
  - id: feed-a
    name: Feed A
    type: rss
    url: https://www.example.com/feed/
    directions: [macro_ai]
    language_hint: en
    priority: 70
    enabled: true
    notes: A
  - id: feed-b
    name: Feed B
    type: rss
    url: http://example.com/feed
    directions: [ai_agents]
    language_hint: en
    priority: 70
    enabled: true
    notes: B
""",
        encoding="utf-8",
    )

    with pytest.raises(RegistryError, match="duplicate enabled source url"):
        load_registry(registry_file)
