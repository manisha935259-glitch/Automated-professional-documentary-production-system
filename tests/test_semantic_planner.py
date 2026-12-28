from app.semantic_planner import HeuristicSemanticProvider, sentence_ranges


def make_request(source):
    return {
        "project_id": "project-1",
        "script_id": "script-1",
        "script_sha256": "a" * 64,
        "source_text": source,
        "timing_rate_wpm": 150,
    }


def test_sentence_ranges_preserve_all_whitespace_and_unicode():
    source = "First line. 🌌\r\n\r\nदूसरी line।  Third line!"
    ranges = sentence_ranges(source)
    assert "".join(source[start:end] for start, end in ranges) == source
    assert ranges[0][0] == 0
    assert ranges[-1][1] == len(source)


def test_semantic_provider_selects_visual_types_from_explicit_cues():
    source = (
        "Hubble telescope ka mirror space mein hai. "
        "Yeh process kaise kaam karta hai? "
        "Mission 1990 mein launch hua. "
        "Earth ke orbit ka map dekhiye. "
        "Data mein 25 percent ka difference hai."
    )
    plan = HeuristicSemanticProvider().plan(make_request(source))
    types = [scene["visual_type"] for scene in plan["scenes"]]
    assert types == ["3d", "diagram", "archive", "map", "chart"]
    assert "".join(scene["narration_excerpt"] for scene in plan["scenes"]) == source
    assert all("human_visual_review_required" in scene["review_flags"] for scene in plan["scenes"])


def test_semantic_provider_is_deterministic_and_warns_about_heuristics():
    source = "A quiet scene without a specific visual cue."
    provider = HeuristicSemanticProvider()
    first = provider.plan(make_request(source))
    second = provider.plan(make_request(source))
    assert first == second
    assert first["status"] == "warning"
    assert first["scenes"][0]["visual_type"] == "footage"
    assert "low_confidence_visual_classification" in first["scenes"][0]["review_flags"]
