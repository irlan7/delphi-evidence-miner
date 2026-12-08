from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher
from typing import List
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.ingest import parse_iso_timestamp
from app.models import MarketClaim, RawEvidenceItem, ScoredEvidenceItem, Stance


def canonicalize_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_")
    ]
    cleaned_query = urlencode(filtered_params)
    return urlunparse(
        (
            parsed.scheme.lower() or "https",
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            "",
            cleaned_query,
            "",
        )
    )


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def compute_relevance(claim_text: str, keywords: List[str], within_cutoff: bool) -> float:
    norm_claim = _normalize_text(claim_text)
    if not keywords:
        base = 0.6
    else:
        hits = sum(1 for kw in keywords if kw in norm_claim)
        ratio = hits / max(len(keywords), 1)
        base = min(1.0, 0.35 + 0.65 * min(1.0, ratio * 1.6))
    return round(base * (1.0 if within_cutoff else 0.65), 4)


def deduplicate_and_score(
    market: MarketClaim,
    keywords: List[str],
    raw_items: List[RawEvidenceItem],
) -> List[ScoredEvidenceItem]:
    cutoff_dt = parse_iso_timestamp(market.cutoff_iso)
    groups: List[dict] = []

    for item in raw_items:
        canon_url = canonicalize_url(item.source_url)
        norm_text = _normalize_text(item.claim_text)
        matched_group = None

        for grp in groups:
            same_url = grp["canonical_url"] == canon_url
            sim = SequenceMatcher(None, grp["norm_text"], norm_text).ratio()
            if same_url or sim >= 0.86:
                matched_group = grp
                break

        if matched_group is None:
            groups.append(
                {
                    "canonical_url": canon_url,
                    "norm_text": norm_text,
                    "primary": item,
                    "count": 1,
                    "sources": {item.source_name},
                }
            )
        else:
            matched_group["count"] += 1
            matched_group["sources"].add(item.source_name)
            if item.source_tier > matched_group["primary"].source_tier:
                matched_group["primary"] = item

    total_unique = max(len(groups), 1)
    scored_list: List[ScoredEvidenceItem] = []

    for idx, grp in enumerate(groups):
        primary: RawEvidenceItem = grp["primary"]
        try:
            pub_dt = parse_iso_timestamp(primary.published_at)
            within_cutoff = pub_dt <= cutoff_dt
        except ValueError:
            within_cutoff = True

        credibility = round(min(1.0, max(0.0, primary.source_tier)), 4)
        relevance = compute_relevance(primary.claim_text, keywords, within_cutoff)

        same_stance_sources = sum(
            1 for other in groups if other["primary"].stance == primary.stance
        )
        corroboration = round(
            min(1.0, 0.35 + 0.65 * (same_stance_sources / total_unique)), 4
        )

        stance_bonus = 0.90 if primary.stance != Stance.NEUTRAL else 0.55
        raw_conf = (
            0.40 * credibility
            + 0.25 * stance_bonus
            + 0.20 * relevance
            + 0.15 * corroboration
        )
        confidence = round(min(1.0, max(0.0, raw_conf)), 4)

        ev_id = hashlib.sha256(
            f"{market.market_id}:{grp['canonical_url']}:{idx}".encode("utf-8")
        ).hexdigest()[:12]

        scored_list.append(
            ScoredEvidenceItem(
                evidence_id=f"ev_{ev_id}",
                source_name=primary.source_name,
                canonical_url=grp["canonical_url"],
                source_url=primary.source_url,
                published_at=primary.published_at,
                claim_text=primary.claim_text,
                stance=primary.stance,
                collector_origin=primary.collector_origin,
                credibility_score=credibility,
                relevance_score=relevance,
                corroboration_score=corroboration,
                confidence_score=confidence,
                duplicate_count=grp["count"],
                within_cutoff=within_cutoff,
            )
        )

    scored_list.sort(key=lambda x: x.confidence_score, reverse=True)
    return scored_list
