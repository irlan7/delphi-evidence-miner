from __future__ import annotations

import re
from datetime import datetime
from typing import List

from app.models import MarketClaim

STOPWORDS = {
    "will", "the", "and", "or", "of", "to", "in", "on", "for", "with", "at",
    "by", "from", "as", "is", "are", "be", "an", "a", "prior", "across",
    "least", "two", "major", "record", "net", "positive", "resolves", "yes", "no",
}


def extract_keywords(claim: MarketClaim, limit: int = 8) -> List[str]:
    text = f"{claim.question} {claim.resolution_criteria}".lower()
    tokens = re.findall(r"[a-z0-9\-]{3,}", text)
    seen = set()
    keywords: List[str] = []
    for tok in tokens:
        if tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        keywords.append(tok)
        if len(keywords) >= limit:
            break
    return keywords


def parse_iso_timestamp(ts: str) -> datetime:
    normalized = ts.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt
