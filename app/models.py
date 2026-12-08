from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class Stance(str, Enum):
    PRO = "PRO"
    CONTRA = "CONTRA"
    NEUTRAL = "NEUTRAL"


class VerificationStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    REFUTED = "REFUTED"
    DISPUTED = "DISPUTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class MarketClaim(BaseModel):
    market_id: str = Field(..., min_length=2)
    question: str = Field(..., min_length=5)
    resolution_criteria: str = ""
    cutoff_iso: str = "2026-12-31T23:59:59+07:00"
    outcomes: List[str] = Field(default_factory=lambda: ["YES", "NO"])


class RawEvidenceItem(BaseModel):
    market_id: str
    source_name: str
    source_url: str
    source_tier: float = Field(0.7, ge=0.0, le=1.0)
    published_at: str
    claim_text: str
    stance: Stance = Stance.NEUTRAL
    collector_origin: str = "fallback"


class ScoredEvidenceItem(BaseModel):
    evidence_id: str
    source_name: str
    canonical_url: str
    source_url: str
    published_at: str
    claim_text: str
    stance: Stance
    collector_origin: str
    credibility_score: float = Field(..., ge=0.0, le=1.0)
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    corroboration_score: float = Field(..., ge=0.0, le=1.0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    duplicate_count: int = Field(1, ge=1)
    within_cutoff: bool = True


class ArgumentSummary(BaseModel):
    pro_summary: str
    contra_summary: str
    pro_weight: float
    contra_weight: float
    net_support_score: float = Field(..., ge=-1.0, le=1.0)


class EvidenceBundle(BaseModel):
    bundle_id: str
    bundle_hash: str
    generated_at: datetime
    market: MarketClaim
    extracted_keywords: List[str]
    verification_status: VerificationStatus
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    uncertainty: float = Field(..., ge=0.0, le=1.0)
    arguments: ArgumentSummary
    evidence_items: List[ScoredEvidenceItem]
    warnings: List[str] = Field(default_factory=list)


class MineRequest(BaseModel):
    market: MarketClaim
    extra_sources_url: Optional[str] = None
