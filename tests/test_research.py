import hashlib

import pytest
from pydantic import ValidationError

from app.research import EvidenceSource, ResearchReport, validate_claims_against_script


def source_record(source_id="src-1"):
    return {
        "source_id": source_id,
        "title": "Official scientific report",
        "publisher": "Example Space Agency",
        "url": "https://example.org/report",
        "accessed_at": "2026-12-27T00:00:00Z",
        "source_kind": "primary",
    }


def report_payload(source_text="The telescope launched in 1990."):
    start = source_text.index("launched in 1990")
    excerpt = source_text[start:]
    return {
        "project_id": "project-1",
        "script_id": "script-1",
        "script_sha256": hashlib.sha256(source_text.encode()).hexdigest(),
        "researcher_id": "manual_registry",
        "researcher_version": "1.0",
        "status": "needs_review",
        "claims": [{
            "claim_id": "claim-1",
            "script_id": "script-1",
            "source_start": start,
            "source_end": len(source_text),
            "exact_text": excerpt,
            "claim_type": "date",
            "status": "unverified",
        }],
        "sources": [],
    }


def test_report_preserves_exact_claim_offsets():
    source_text = "The telescope launched in 1990."
    report = ResearchReport.model_validate(report_payload(source_text))
    validate_claims_against_script(report, source_text)


def test_rejects_claim_excerpt_that_is_not_exact_script_text():
    source_text = "The telescope launched in 1990."
    report = ResearchReport.model_validate(report_payload(source_text))
    with pytest.raises(ValueError, match="does not match"):
        validate_claims_against_script(report, "The telescope launched in 1991.")


def test_supported_claim_requires_supporting_evidence_and_known_source():
    payload = report_payload()
    payload["sources"] = [source_record()]
    payload["claims"][0]["status"] = "supported"
    payload["claims"][0]["evidence"] = [{
        "source_id": "src-1",
        "relation": "supports",
        "evidence_excerpt": "Mission launch record.",
        "locator": "Launch history section",
    }]
    report = ResearchReport.model_validate(payload)
    validate_claims_against_script(report, "The telescope launched in 1990.")


def test_rejects_claim_referencing_source_not_in_registry():
    payload = report_payload()
    payload["claims"][0]["evidence"] = [{
        "source_id": "not-present",
        "relation": "supports",
        "evidence_excerpt": "A purported source excerpt.",
    }]
    with pytest.raises(ValidationError, match="unknown source"):
        ResearchReport.model_validate(payload)


def test_rejects_completed_report_with_unverified_claims():
    payload = report_payload()
    payload["status"] = "completed"
    with pytest.raises(ValidationError, match="unverified"):
        ResearchReport.model_validate(payload)


def test_rejects_non_http_evidence_url():
    bad = source_record()
    bad["url"] = "javascript:alert(1)"
    with pytest.raises(ValidationError):
        EvidenceSource.model_validate(bad)


def test_conflicting_claim_requires_both_sides_of_evidence():
    payload = report_payload()
    payload["sources"] = [source_record()]
    payload["claims"][0]["status"] = "conflicting"
    payload["claims"][0]["evidence"] = [{
        "source_id": "src-1",
        "relation": "supports",
        "evidence_excerpt": "The date appears in this source.",
    }]
    with pytest.raises(ValidationError, match="both supporting"):
        ResearchReport.model_validate(payload)
