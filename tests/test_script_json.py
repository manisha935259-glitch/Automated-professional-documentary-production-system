import json

import pytest

from app.script_json import parse_documentary_json


def sample():
    return {
        "title": "Hubble documentary",
        "roadmap": [],
        "terms": [],
        "verify": [],
        "sources": [],
        "target_sec": 180,
        "beats": [
            {
                "id": "one", "chapter": "Hook",
                "text": "Raat ke aasman mein ek sawaal chhupa hai.",
                "show": {"type": "footage", "scene": "Night sky", "data": {}},
                "visual": {"keywords": ["night sky"], "must": [], "avoid": []},
            },
            {
                "id": "two", "chapter": "Context",
                "text": "Hubble ne is sawaal ko samajhne mein madad ki.",
                "show": {"type": "diagram", "scene": "Telescope", "data": {}},
                "visual": {"keywords": ["Hubble"], "must": [], "avoid": []},
            },
        ],
    }


def test_imports_canonical_json_and_preserves_beat_text_exactly():
    raw = json.dumps(sample(), ensure_ascii=False, indent=2)
    parsed = parse_documentary_json(raw)
    assert parsed.title == "Hubble documentary"
    assert parsed.target_seconds == 180
    assert parsed.narration == (
        "Raat ke aasman mein ek sawaal chhupa hai.\n\n"
        "Hubble ne is sawaal ko samajhne mein madad ki."
    )
    assert parsed.beats[0]["text"] == sample()["beats"][0]["text"]


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d.pop("beats"), "beats"),
    (lambda d: d.update(target_sec=0), "target_sec"),
    (lambda d: d.update(beats=[]), "beats"),
    (lambda d: d["beats"][0].update(text="  "), "text"),
    (lambda d: d["beats"][1].update(id="one"), "duplicate"),
    (lambda d: d["beats"][0].pop("visual"), "visual"),
])
def test_rejects_invalid_script(mutate, message):
    data = sample()
    mutate(data)
    with pytest.raises(ValueError, match=message):
        parse_documentary_json(json.dumps(data))


def test_rejects_non_json_and_duplicate_keys():
    with pytest.raises(ValueError, match="Valid JSON"):
        parse_documentary_json("This is a narration, not JSON")
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        parse_documentary_json('{"title":"A","title":"B"}')


def test_rejects_non_object_root():
    with pytest.raises(ValueError, match="top-level"):
        parse_documentary_json("[]")
