"""Strict evidence registry for documentary claim research.

This module records provenance; it does not itself browse, fact-check, or certify claims.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ClaimStatus = Literal["unverified", "supported", "conflicting", "unsupported", "needs_human_review"]
SourceKind = Literal["primary", "institutional", "academic", "dataset", "secondary", "other"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class EvidenceSource(StrictModel):
    source_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=500)
    publisher: str = Field(min_length=1, max_length=250)
    url: str = Field(min_length=8, max_length=2048)
    accessed_at: datetime
    source_kind: SourceKind
    publication_date: datetime | None = None
    notes: str = Field(default="", max_length=2000)

    @field_validator("url")
    @classmethod
    def require_http_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Evidence URL must be an absolute HTTP(S) URL.")
        return value


class ClaimEvidence(StrictModel):
    source_id: str = Field(min_length=1, max_length=120)
    relation: Literal["supports", "contradicts", "contextualizes"]
    evidence_excerpt: str = Field(min_length=1, max_length=2000)
    locator: str = Field(default="", max_length=500)
    reviewer_note: str = Field(default="", max_length=2000)


class ResearchClaim(StrictModel):
    claim_id: str = Field(min_length=1, max_length=120)
    script_id: str = Field(min_length=1, max_length=120)
    source_start: int = Field(ge=0)
    source_end: int = Field(gt=0)
    exact_text: str = Field(min_length=1, max_length=5000)
    claim_type: Literal["date", "number", "scientific", "historical", "geographic", "causal", "definition", "other"]
    status: ClaimStatus = "unverified"
    evidence: list[ClaimEvidence] = Field(default_factory=list)
    review_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_range_and_status(self):
        if self.source_end <= self.source_start:
            raise ValueError("Claim source_end must be greater than source_start.")
        if len(self.exact_text) != self.source_end - self.source_start:
            raise ValueError("Claim range length must match exact_text length.")
        if self.status == "supported" and not any(item.relation == "supports" for item in self.evidence):
            raise ValueError("A supported claim must have supporting evidence.")
        if self.status == "conflicting" and not (
            any(item.relation == "supports" for item in self.evidence)
            and any(item.relation == "contradicts" for item in self.evidence)
        ):
            raise ValueError("A conflicting claim needs both supporting and contradicting evidence.")
        if self.status == "unsupported" and not self.evidence:
            raise ValueError("An unsupported claim must record what sources were checked.")
        return self


class ResearchReport(StrictModel):
    contract_version: Literal["1.0"] = "1.0"
    project_id: str = Field(min_length=1, max_length=120)
    script_id: str = Field(min_length=1, max_length=120)
    script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    researcher_id: str = Field(min_length=1, max_length=120)
    researcher_version: str = Field(min_length=1, max_length=80)
    status: Literal["not_started", "in_progress", "needs_review", "completed", "failed"]
    claims: list[ResearchClaim] = Field(default_factory=list)
    sources: list[EvidenceSource] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_evidence_references(self):
        source_ids = [source.source_id for source in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("Evidence source IDs must be unique.")
        known = set(source_ids)
        for claim in self.claims:
            for item in claim.evidence:
                if item.source_id not in known:
                    raise ValueError(f"Claim {claim.claim_id} references an unknown source.")
        if self.status == "completed" and any(
            claim.status in {"unverified", "needs_human_review"} for claim in self.claims
        ):
            raise ValueError("A completed report cannot contain unverified or review-pending claims.")
        return self


def validate_claims_against_script(report: ResearchReport, source_text: str) -> None:
    """Ensure claim text and offsets are exact slices of the immutable narration."""
    for claim in report.claims:
        if claim.source_end > len(source_text):
            raise ValueError(f"Claim {claim.claim_id} exceeds the script length.")
        if source_text[claim.source_start:claim.source_end] != claim.exact_text:
            raise ValueError(f"Claim {claim.claim_id} does not match the exact script excerpt.")
