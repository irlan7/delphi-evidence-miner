from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from app.cache import SQLiteTTLCache
from app.collectors import EvidenceCollector
from app.ingest import extract_keywords
from app.models import EvidenceBundle, MarketClaim, MineRequest
from app.packager import package_evidence_bundle
from app.scoring import deduplicate_and_score

BASE_DIR = Path(__file__).resolve().parent.parent
DEMO_MARKETS_PATH = os.getenv("DEMO_MARKETS_PATH", str(BASE_DIR / "data/demo_markets.json"))
FALLBACK_EVIDENCE_PATH = os.getenv(
    "FALLBACK_EVIDENCE_PATH", str(BASE_DIR / "data/fallback_evidence.json")
)
CACHE_DB_PATH = os.getenv("CACHE_DB_PATH", str(BASE_DIR / ".cache/evidence_cache.sqlite"))
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "900"))
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "4.0"))
HTTP_MAX_RETRIES = int(os.getenv("HTTP_MAX_RETRIES", "2"))

cache = SQLiteTTLCache(db_path=CACHE_DB_PATH, default_ttl_seconds=CACHE_TTL_SECONDS)
collector = EvidenceCollector(
    fallback_path=FALLBACK_EVIDENCE_PATH,
    cache=cache,
    timeout_seconds=HTTP_TIMEOUT_SECONDS,
    max_retries=HTTP_MAX_RETRIES,
)
BUNDLE_STORE: Dict[str, EvidenceBundle] = {}

app = FastAPI(
    title="Delphi Evidence Miner API",
    version="0.1.0",
    description="Auditable Evidence Mining Agent for Prediction Markets (Gensyn AI x Delphi)",
)


def load_demo_markets() -> List[MarketClaim]:
    path = Path(DEMO_MARKETS_PATH)
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [MarketClaim(**r) for r in rows]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "delphi-evidence-miner", "cached_bundles": len(BUNDLE_STORE)}


@app.get("/api/markets", response_model=List[MarketClaim])
def list_markets() -> List[MarketClaim]:
    return load_demo_markets()


@app.post("/api/mine", response_model=EvidenceBundle)
def mine_evidence(req: MineRequest) -> EvidenceBundle:
    keywords = extract_keywords(req.market)
    raw_items, warnings = collector.collect(
        req.market, extra_sources_url=req.extra_sources_url
    )
    scored_items = deduplicate_and_score(req.market, keywords, raw_items)
    bundle = package_evidence_bundle(req.market, keywords, scored_items, warnings)
    BUNDLE_STORE[bundle.bundle_id] = bundle
    return bundle


@app.get("/api/evidence/{bundle_id}", response_model=EvidenceBundle)
def get_evidence_bundle(bundle_id: str) -> EvidenceBundle:
    bundle = BUNDLE_STORE.get(bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Evidence bundle not found")
    return bundle


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    html_path = BASE_DIR / "web/index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
