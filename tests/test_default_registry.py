from pathlib import Path

from info_radar.config import load_registry
from info_radar.directions import DIRECTIONS


CRYPTO_MARKERS = (
    "coindesk",
    "theblock",
    "decrypt",
    "cointelegraph",
    "messari",
    "thedefiant",
    "a16zcrypto",
    "bankless",
    "go-ethereum",
    "solidity",
    "foundry",
    "eips",
    "zeroclaw",
)


def test_default_registry_satisfies_signal_and_hygiene_invariants() -> None:
    registry = load_registry(Path("config/source_registry.yml"))
    enabled = registry.enabled_sources()

    assert len(enabled) >= 100
    # No silent no-op paid X, unauthenticated 429 Reddit, broken YouTube RSS, or naive web_list enabled by default
    assert not [s.id for s in enabled if s.type in {"x", "reddit", "youtube", "web_list"}]
    # No crypto/Web3 feeds active in decision directions
    assert not [
        s.id for s in enabled if any(marker in s.id.lower() for marker in CRYPTO_MARKERS)
    ]

    # Every registered direction must have at least 8 active automated non-manual sources
    for direction_id in DIRECTIONS:
        active_auto = [
            s for s in enabled if direction_id in s.directions and s.type not in {"manual", "bilibili", "zsxq"}
        ]
        assert len(active_auto) >= 8, f"direction {direction_id} has only {len(active_auto)} active auto sources"

    # Chinese-named feeds must carry zh language_hint
    for source in registry.sources:
        if source.id in {"tnd-36kr-rss", "tnd-synced-rss", "tnd-qbitai-rss", "tnd-infoq-rss", "tnd-ifanr-rss", "tnd-sspai-rss", "rss-ruanyifeng"}:
            assert source.language_hint == "zh", f"{source.id} has language_hint={source.language_hint}"

    # Verify newly activated & added high-signal primary sources across starved directions
    assert registry.get("siemens-blog").enabled is True
    assert registry.get("siemens-blog").include_any
    assert registry.get("palantir-blog").enabled is True
    assert registry.get("databricks-blog").type == "rss"
    assert registry.get("databricks-blog").enabled is True
    assert registry.get("rss-inductive-automation").enabled is True
    assert registry.get("rss-iiot-world").enabled is True
    assert registry.get("openalex-industrial-control-ai").include_title_any
    assert registry.get("arxiv-eess-sy-dynamics").enabled is True
    assert registry.get("arxiv-math-ds-nlin-dynamics").enabled is True
    assert registry.get("github-pysindy").github_include_issues is False
    assert registry.get("rss-ink-and-switch").enabled is True
    assert registry.get("aeon").enabled is True and registry.get("aeon").include_any
    assert registry.get("psyche").enabled is True and registry.get("psyche").include_any
    assert registry.get("openai-news").enabled is True
    assert registry.get("tnd-openai-rss").enabled is False
    assert registry.get("rss-anthropic-engineering").enabled is True
    assert registry.get("seeq-blog").enabled is False
    assert registry.get("tnd-hn-rss").enabled is False
