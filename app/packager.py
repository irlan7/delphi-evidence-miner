from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import List

from app.models import (
    ArgumentSummary,
    EvidenceBundle,
    MarketClaim,
    ScoredEvidenceItem,
    Stance,
    VerificationStatus,
)


def package_evidence_bundle(
    market: MarketClaim,
    keywords: List[str],
    scored_items: List[ScoredEvidenceItem],
    warnings: List[str],
) -> EvidenceBundle:
    pro_items = [x for x in scored_items if x.stance == Stance.PRO]
    contra_items = [x for x in scored_items if x.stance == Stance.CONTRA]

    pro_weight = round(sum(x.confidence_score for x in pro_items), 4)
    contra_weight = round(sum(x.confidence_score for x in contra_items), 4)
    denom = max(pro_weight + contra_weight, 1e-6)

    net_support = round((pro_weight - contra_weight) / denom, 4) if scored_items else 0.0

    if len(scored_items) < 2:
        status = VerificationStatus.INSUFFICIENT_EVIDENCE
    elif abs(net_support) < 0.18:
        status = VerificationStatus.DISPUTED
    elif net_support >= 0.18:
        status = VerificationStatus.SUPPORTED
    else:
        status = VerificationStatus.REFUTED

    overall_conf = (
        round(
            min(
                1.0,
                (sum(x.confidence_score for x in scored_items) / len(scored_items))
                * (0.85 if status == VerificationStatus.DISPUTED else 1.0),
            ),
            4,
        )
        if scored_items
        else 0.0
    )
    uncertainty = round(max(0.0, 1.0 - overall_conf), 4)

    pro_summary = (
        " | ".join(f"[{x.source_name} ({x.confidence_score:.2f})] {x.claim_text}" for x in pro_items)
        or "No supporting evidence collected."
    )
    contra_summary = (
        " | ".join(
            f"[{x.source_name} ({x.confidence_score:.2f})] {x.claim_text}" for x in contra_items
        )
        or "No contradicting evidence collected."
    )

    arguments = ArgumentSummary(
        pro_summary=pro_summary,
        contra_summary=contra_summary,
        pro_weight=pro_weight,
        contra_weight=contra_weight,
        net_support_score=net_support,
    )

    generated_at = datetime.now(timezone.utc)
    canonical_payload = json.dumps(
        {
            "market": market.model_dump(),
            "keywords": keywords,
            "verification_status": status.value,
            "overall_confidence": overall_conf,
            "arguments": arguments.model_dump(),
            "evidence_items": [item.model_dump() for item in scored_items],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    bundle_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    bundle_id = f"bnd_{bundle_hash[:14]}"

    return EvidenceBundle(
        bundle_id=bundle_id,
        bundle_hash=bundle_hash,
        generated_at=generated_at,
        market=market,
        extracted_keywords=keywords,
        verification_status=status,
        overall_confidence=overall_conf,
        uncertainty=uncertainty,
        arguments=arguments,
        evidence_items=scored_items,
        warnings=warnings,
    )
