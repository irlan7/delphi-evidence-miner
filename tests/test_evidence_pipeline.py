from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from app.api import app
from app.cache import SQLiteTTLCache
from app.collectors import EvidenceCollector
from app.ingest import extract_keywords
from app.models import MarketClaim, RawEvidenceItem, Stance, VerificationStatus
from app.packager import package_evidence_bundle
from app.scoring import canonicalize_url, deduplicate_and_score


def test_canonicalize_url_strips_utm_and_trailing_slash() -> None:
    url = "https://Example.ORG/report/2026/?utm_source=twitter&utm_medium=social&id=42"
    assert canonicalize_url(url) == "https://example.org/report/2026?id=42"


def test_deduplication_and_confidence_scoring() -> None:
    market = MarketClaim(
        market_id="test-market",
        question="Will verifiable compute benchmarks succeed in 2026?",
        resolution_criteria="Requires reproducible benchmark reports in 2026.",
        cutoff_iso="2026-12-31T23:59:59+00:00",
    )
    items = [
        RawEvidenceItem(
            market_id="test-market",
            source_name="Source A",
            source_url="https://source-a.org/bench",
            source_tier=0.90,
            published_at="2026-10-01T00:00:00+00:00",
            claim_text="Verifiable compute benchmarks achieved reproducible results in 2026.",
            stance=Stance.PRO,
        ),
        RawEvidenceItem(
            market_id="test-market",
            source_name="Source A Mirror",
            source_url="https://source-a.org/bench?utm_source=feed",
            source_tier=0.85,
            published_at="2026-10-01T01:00:00+00:00",
            claim_text="Verifiable compute benchmarks achieved reproducible results in 2026.",
            stance=Stance.PRO,
        ),
        RawEvidenceItem(
            market_id="test-market",
            source_name="Source B",
            source_url="https://source-b.org/note",
            source_tier=0.75,
            published_at="2026-10-02T00:00:00+00:00",
            claim_text="Verifiable compute benchmarks still face latency constraints on small nodes.",
            stance=Stance.CONTRA,
        ),
    ]
    keywords = extract_keywords(market)
    scored = deduplicate_and_score(market, keywords, items)

    assert len(scored) == 2
    assert scored[0].duplicate_count == 2
    assert 0.0 <= scored[0].confidence_score <= 1.0

    bundle = package_evidence_bundle(market, keywords, scored, warnings=[])
    assert len(bundle.bundle_hash) == 64
    assert bundle.verification_status in {
        VerificationStatus.SUPPORTED,
        VerificationStatus.DISPUTED,
    }


def test_collector_fallback_on_unreachable_remote_url(tmp_path: Path) -> None:
    cache = SQLiteTTLCache(db_path=str(tmp_path / "cache.sqlite"))
    collector = EvidenceCollector(
        fallback_path="data/fallback_evidence.json",
        cache=cache,
        timeout_seconds=0.5,
        max_retries=1,
    )
    market = MarketClaim(
        market_id="delphi-eth-etf-inflows-q4-2026",
        question="Will US spot Ethereum ETFs record net positive inflows across Q4 2026?",
    )
    items, warnings = collector.collect(
        market, extra_sources_url="http://127.0.0.1:59999/nonexistent.json"
    )
    assert len(items) >= 2
    assert any("fallback" in w.lower() for w in warnings)


def test_api_endpoints_end_to_end() -> None:
    client = TestClient(app)
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"

    markets_resp = client.get("/api/markets")
    assert markets_resp.status_code == 200
    markets = markets_resp.json()
    assert len(markets) >= 3

    mine_resp = client.post("/api/mine", json={"market": markets[0]})
    assert mine_resp.status_code == 200
    bundle = mine_resp.json()
    assert "bundle_id" in bundle
    assert len(bundle["bundle_hash"]) == 64

    fetch_resp = client.get(f"/api/evidence/{bundle['bundle_id']}")
    assert fetch_resp.status_code == 200
    assert fetch_resp.json()["bundle_hash"] == bundle["bundle_hash"]
