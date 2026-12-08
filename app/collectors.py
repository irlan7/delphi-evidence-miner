from __future__ import annotations

import json
import time
from pathlib import Path
from typing import List, Optional, Tuple
import httpx

from app.cache import SQLiteTTLCache
from app.models import MarketClaim, RawEvidenceItem, Stance


class TokenBucketLimiter:
    def __init__(self, rate_per_sec: float = 5.0, capacity: float = 5.0) -> None:
        self.rate = rate_per_sec
        self.capacity = capacity
        self.tokens = capacity
        self.last_refill = time.monotonic()

    def acquire(self) -> None:
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.last_refill = now
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        if self.tokens < 1.0:
            sleep_for = (1.0 - self.tokens) / max(self.rate, 0.1)
            time.sleep(min(sleep_for, 0.5))
            self.tokens = 0.0
        else:
            self.tokens -= 1.0


class EvidenceCollector:
    def __init__(
        self,
        fallback_path: str,
        cache: SQLiteTTLCache,
        timeout_seconds: float = 4.0,
        max_retries: int = 2,
    ) -> None:
        self.fallback_path = Path(fallback_path)
        self.cache = cache
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.limiter = TokenBucketLimiter(rate_per_sec=4.0, capacity=4.0)

    def _load_fallback_records(self, market_id: str) -> List[RawEvidenceItem]:
        if not self.fallback_path.exists():
            return []
        raw_data = json.loads(self.fallback_path.read_text(encoding="utf-8"))
        items: List[RawEvidenceItem] = []
        for entry in raw_data:
            if entry.get("market_id") == market_id:
                items.append(
                    RawEvidenceItem(
                        market_id=entry["market_id"],
                        source_name=entry["source_name"],
                        source_url=entry["source_url"],
                        source_tier=float(entry.get("source_tier", 0.75)),
                        published_at=entry["published_at"],
                        claim_text=entry["claim_text"],
                        stance=Stance(entry.get("stance", "NEUTRAL")),
                        collector_origin="curated_fallback",
                    )
                )
        return items

    def _fetch_remote_json(self, url: str) -> Tuple[Optional[list], Optional[str]]:
        cache_key = f"remote_json:{url}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached, None

        last_err: Optional[str] = None
        for attempt in range(self.max_retries + 1):
            self.limiter.acquire()
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    data = resp.json()
                    if isinstance(data, list):
                        self.cache.set(cache_key, data)
                        return data, None
                    return None, "Remote JSON root must be a list"
            except Exception as exc:
                last_err = f"Attempt {attempt + 1} failed for {url}: {exc}"
                time.sleep(min(0.25 * (2**attempt), 1.0))

        return None, last_err

    def collect(
        self, claim: MarketClaim, extra_sources_url: Optional[str] = None
    ) -> Tuple[List[RawEvidenceItem], List[str]]:
        warnings: List[str] = []
        collected: List[RawEvidenceItem] = []

        cache_key = f"collected:{claim.market_id}:{extra_sources_url or 'none'}"
        cached_items = self.cache.get(cache_key)
        if cached_items is not None:
            return [RawEvidenceItem(**row) for row in cached_items], ["Served from TTL cache"]

        if extra_sources_url:
            remote_rows, err = self._fetch_remote_json(extra_sources_url)
            if err:
                warnings.append(f"Remote source fallback triggered: {err}")
            elif remote_rows:
                for row in remote_rows:
                    try:
                        collected.append(
                            RawEvidenceItem(
                                market_id=row.get("market_id", claim.market_id),
                                source_name=row.get("source_name", "External Feed"),
                                source_url=row.get("source_url", extra_sources_url),
                                source_tier=float(row.get("source_tier", 0.72)),
                                published_at=row.get(
                                    "published_at", "2026-12-01T00:00:00+00:00"
                                ),
                                claim_text=row["claim_text"],
                                stance=Stance(row.get("stance", "NEUTRAL")),
                                collector_origin="external_feed",
                            )
                        )
                    except Exception as exc:
                        warnings.append(f"Skipped malformed remote record: {exc}")

        fallback_items = self._load_fallback_records(claim.market_id)
        if not collected:
            warnings.append("Using deterministic curated evidence dataset.")
        collected.extend(fallback_items)

        self.cache.set(cache_key, [item.model_dump() for item in collected])
        return collected, warnings
