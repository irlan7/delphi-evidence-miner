# Delphi Evidence Miner

Auditable evidence mining agent for prediction markets built for **Agent Arena Competition: Evidence Mining (Gensyn AI x Delphi)**.

## Demo & Links

- **Live Demo:** https://delphi.quantumpaychain.org
- **Demo Video:** https://youtu.be/8t6imCuEKU0?si=6VIVUeQMnhaY4UNX
- **GitHub Repository:** https://github.com/irlan7/delphi-evidence-miner

## Architecture Pipeline

1. **Ingestion (`app/ingest.py`):** Extracts keywords and parses ISO-8601 timestamps relative to the market resolution cutoff.
2. **Collection (`app/collectors.py`):** Fetches optional external JSON feeds with token-bucket rate limiting, retries, SQLite TTL caching (`app/cache.py`), and deterministic fallback to `data/fallback_evidence.json`.
3. **Deduplication & Scoring (`app/scoring.py`):** Canonicalizes URLs (stripping `utm_*` parameters and trailing slashes), merges near-duplicate claims, and computes per-item confidence scores from source credibility, stance alignment, relevance, and corroboration.
4. **Packaging (`app/packager.py`):** Aggregates `PRO` vs `CONTRA` weights into `net_support_score`, `overall_confidence`, `uncertainty`, `verification_status` (`SUPPORTED`, `REFUTED`, `DISPUTED`, `INSUFFICIENT_EVIDENCE`), and a SHA-256 `bundle_hash`.
5. **API & Dashboard (`app/api.py`, `web/index.html`):** Exposes `/health`, `/api/markets`, `/api/mine`, `/api/evidence/{bundle_id}`, and a web UI at `/`.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .

pytest -v
python -m scripts.run_demo
uvicorn app.api:app --host 0.0.0.0 --port 8000
curl -s [http://127.0.0.1:8000/api/markets](http://127.0.0.1:8000/api/markets) | head -c 300; echo ""
curl -s -X POST [http://127.0.0.1:8000/api/mine](http://127.0.0.1:8000/api/mine) \
  -H "Content-Type: application/json" \
  -d '{"market":{"market_id":"delphi-eth-etf-inflows-q4-2026","question":"Will US spot Ethereum ETFs record net positive inflows across Q4 2026 prior to December 12, 2026?","resolution_criteria":"Resolves YES if cumulative net flows reported by primary issuer/market trackers between Oct 1, 2026 and Dec 12, 2026 are strictly positive.","cutoff_iso":"2026-12-12T00:00:00+07:00","outcomes":["YES","NO"]}}'
