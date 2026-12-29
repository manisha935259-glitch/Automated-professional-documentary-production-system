from app.editorial_shot_planner import plan_editorial_shot


def beat(show_type="footage", kind="footage", mood="cinematic", scene="Moon surface", data=None, keywords=None):
    return {
        "show": {"type": show_type, "scene": scene, "data": data or {}},
        "visual": {"kind": kind, "mood": mood, "keywords": keywords or []},
    }


def test_photo_beat_gets_subtle_cinematic_treatment():
    result = plan_editorial_shot(beat())
    assert result["archetype"] == "cinematic_observation"
    assert result["motion_preset"] == "subtle_dolly"
    assert result["mask_preset"] == "soft_directional_reveal"
    assert result["layout"] == "full_bleed_editorial"


def test_moving_footage_uses_measured_drift_to_avoid_double_camera_motion():
    result = plan_editorial_shot(beat(show_type="video", kind="footage"))
    assert result["archetype"] == "cinematic_observation"
    assert result["motion_preset"] == "measured_camera_drift"


def test_chart_has_priority_over_generic_footage():
    result = plan_editorial_shot(beat(data={"chart": {"title": "Measured data"}}))
    assert result["archetype"] == "data_explainer"
    assert result["visual_layer"] == "chart"
    assert result["motion_preset"] == "staggered_data_reveal"


def test_diagram_and_spatial_beats_are_classified():
    diagram = plan_editorial_shot(beat("diagram", "diagram"))
    spatial = plan_editorial_shot(beat(scene="Earth orbit trajectory map"))
    assert diagram["archetype"] == "scientific_explainer"
    assert spatial["archetype"] == "geographic_or_spatial"
    assert spatial["layout"] == "split_editorial"


def test_story_mood_changes_only_restrained_grade_preset():
    warm = plan_editorial_shot(beat(mood="warm human story"))
    cold = plan_editorial_shot(beat(mood="cold mysterious space"))
    assert warm["grade_preset"] == "warm_neutral"
    assert cold["grade_preset"] == "cool_neutral"


def test_unknown_beat_uses_safe_editorial_bridge():
    result = plan_editorial_shot(beat(show_type="unknown", kind="unknown", scene=""))
    assert result["archetype"] == "editorial_bridge"
    assert result["motion_preset"] == "restrained_title_reveal"
    assert "verify_visual_matches_narration" in result["review_flags"]


def test_narrative_role_cues_are_recorded_without_rewriting_text():
    hook = plan_editorial_shot({**beat(), "text": "What if the Moon had no atmosphere?"})
    contrast = plan_editorial_shot({**beat(), "text": "But the surface tells another story."})
    explanation = plan_editorial_shot({**beat(), "text": "This happens because gravity shapes the debris."})
    assert hook["story_role"] == "hook"
    assert contrast["story_role"] == "contrast"
    assert explanation["story_role"] == "explanation"
