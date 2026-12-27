"""Deterministic candidate-claim extraction; not a fact checker."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from app.semantic_planner import sentence_ranges

DATE_CUES = re.compile(
    r"\b(?:19|20)\d{2}\b|\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b|"
    r"\b(?:जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)\b",
    re.IGNORECASE,
)
NUMBER_CUES = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|percent|km|kilometers?|miles?|meters?|kg|tons?|million|billion|लाख|करोड़|प्रतिशत)?\b",
    re.IGNORECASE,
)
CAUSAL_CUES = re.compile(
    r"\b(?:because|therefore|caused|leads? to|result(?:ed)? in|due to|as a result)\b|"
    r"(?:क्योंकि|इसलिए|की वजह से|के कारण|नतीजा)",
    re.IGNORECASE,
)
SCIENTIFIC_CUES = re.compile(
    r"\b(?:scientists?|researchers?|study|studies|theory|discovered|measured|temperature|mass|distance|speed|energy|gravity|orbit|planet|galaxy|black hole|telescope|NASA|ESA)\b|"
    r"(?:वैज्ञानिक|शोध|अध्ययन|सिद्धांत|खोज|तापमान|द्रव्यमान|दूरी|गति|ऊर्जा|गुरुत्वाकर्षण|कक्षा|ग्रह|आकाशगंगा|दूरबीन)",
    re.IGNORECASE,
)
DEFINITION_CUES = re.compile(
    r"\b(?:is defined as|means|refers to|is called|known as)\b|"
    r"(?:का अर्थ है|कहलाता है|कहा जाता है)",
    re.IGNORECASE,
)


def _claim_type(excerpt: str) -> str | None:
    if DATE_CUES.search(excerpt):
        return "date"
    if NUMBER_CUES.search(excerpt):
        return "number"
    if CAUSAL_CUES.search(excerpt):
        return "causal"
    if DEFINITION_CUES.search(excerpt):
        return "definition"
    if SCIENTIFIC_CUES.search(excerpt):
        return "scientific"
    return None


class HeuristicClaimExtractor:
    """Find likely factual sentences while retaining exact original source ranges."""

    provider_id = "heuristic_claim_extractor"
    provider_version = "1.0"

    def extract(self, request: dict[str, Any]) -> dict[str, Any]:
        source = request["source_text"]
        claims = []
        for start, end in sentence_ranges(source):
            excerpt = source[start:end]
            claim_type = _claim_type(excerpt)
            if claim_type is None:
                continue
            claim_number = len(claims) + 1
            claims.append({
                "claim_id": f"claim-{claim_number}",
                "script_id": request["script_id"],
                "source_start": start,
                "source_end": end,
                "exact_text": excerpt,
                "claim_type": claim_type,
                "status": "unverified",
                "evidence": [],
                "review_flags": [
                    "candidate_extracted_by_heuristic",
                    "human_fact_check_required",
                ],
            })
        return {
            "contract_version": "1.0",
            "project_id": request["project_id"],
            "script_id": request["script_id"],
            "script_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            "researcher_id": self.provider_id,
            "researcher_version": self.provider_version,
            "status": "needs_review" if claims else "not_started",
            "claims": claims,
            "sources": [],
            "warnings": [
                "Candidate claims are selected by keyword rules, not verified facts.",
                "Every candidate must be checked against sources actually opened by a researcher.",
                "Sentences without recognised cues may still contain factual claims and need editorial review.",
            ],
        }
