import hashlib

from app.claim_extractor import HeuristicClaimExtractor
from app.research import ResearchReport, validate_claims_against_script


def test_extractor_finds_candidate_claims_without_rewriting_source():
    source = (
        "A quiet opening scene. "
        "Hubble launched in 1990. "
        "Scientists measured a distant galaxy. "
        "The mirror became blurry because of a measurement error."
    )
    request = {
        "project_id": "project-1",
        "script_id": "script-1",
        "source_text": source,
    }
    result = HeuristicClaimExtractor().extract(request)

    assert [claim["claim_type"] for claim in result["claims"]] == ["date", "scientific", "causal"]
    assert "".join(
        source[item["source_start"]:item["source_end"]]
        for item in result["claims"]
    ) != source  # Non-claim narration is intentionally not represented as a claim.
    for claim in result["claims"]:
        assert source[claim["source_start"]:claim["source_end"]] == claim["exact_text"]
        assert claim["status"] == "unverified"
        assert "human_fact_check_required" in claim["review_flags"]


def test_extractor_output_is_a_valid_unverified_research_report():
    source = "Hubble launched in 1990."
    result = HeuristicClaimExtractor().extract({
        "project_id": "project-1",
        "script_id": "script-1",
        "source_text": source,
    })
    assert result["script_sha256"] == hashlib.sha256(source.encode()).hexdigest()
    report = ResearchReport.model_validate(result)
    validate_claims_against_script(report, source)
    assert report.status == "needs_review"


def test_extractor_is_deterministic_and_does_not_claim_verification():
    request = {
        "project_id": "p",
        "script_id": "s",
        "source_text": "The planet is 100 km away.",
    }
    extractor = HeuristicClaimExtractor()
    assert extractor.extract(request) == extractor.extract(request)
    assert extractor.extract(request)["claims"][0]["status"] == "unverified"


def test_extractor_returns_no_claims_for_plain_narrative():
    result = HeuristicClaimExtractor().extract({
        "project_id": "p",
        "script_id": "s",
        "source_text": "A quiet opening. Then the camera moves across a dark sky.",
    })
    assert result["claims"] == []
    assert result["status"] == "not_started"
