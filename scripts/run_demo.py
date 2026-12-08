from __future__ import annotations

import json
from pathlib import Path
import tempfile

from app.cache import SQLiteTTLCache
from app.collectors import EvidenceCollector
from app.ingest import extract_keywords
from app.models import MarketClaim
from app.packager import package_evidence_bundle
from app.scoring import deduplicate_and_score


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    markets_data = json.loads((root / "data/demo_markets.json").read_text(encoding="utf-8"))
    fallback_path = str(root / "data/fallback_evidence.json")

    with tempfile.TemporaryDirectory() as tmpdir:
        cache = SQLiteTTLCache(db_path=f"{tmpdir}/demo_cache.sqlite", default_ttl_seconds=300)
        collector = EvidenceCollector(fallback_path=fallback_path, cache=cache)

        for row in markets_data:
            market = MarketClaim(**row)
            keywords = extract_keywords(market)
            raw_items, warnings = collector.collect(market)
            scored = deduplicate_and_score(market, keywords, raw_items)
            bundle = package_evidence_bundle(market, keywords, scored, warnings)

            print("=" * 72)
            print(f"MARKET   : {market.market_id} -> {market.question}")
            print(f"STATUS   : {bundle.verification_status.value}")
            print(
                f"CONF/UNC : {bundle.overall_confidence:.4f} / {bundle.uncertainty:.4f} "
                f"(Net Support: {bundle.arguments.net_support_score:+.4f})"
            )
            print(f"HASH     : {bundle.bundle_hash}")
            print(f"ITEMS    : {len(bundle.evidence_items)} unique sources")


if __name__ == "__main__":
    main()
