from types import SimpleNamespace

import pytest

import agent
import app
import cards
import stylist
import tools
from llm import LLMError
from utils.data_loader import get_example_wardrobe

WARDROBE = get_example_wardrobe()


@pytest.fixture
def replies(monkeypatch):
    """Set the model's reply; returns the list of requests sent to it."""
    sent = []

    def _set(reply):
        def fake(parts, **kwargs):
            sent.append({"parts": parts, **kwargs})
            return reply
        monkeypatch.setattr(stylist, "ask_json", fake)
        return sent
    return _set


def names(items):
    return [item["name"] for item in items]


def test_occasion_uses_only_owned_items(replies):
    sent = replies({
        "outfits": [
            {"title": "Easy", "items": [3, "1", 3, 99, 0, None], "why": "Works."},
            {"title": "Only one real piece", "items": [2, 42]},
            "junk",
        ],
        "missing": None,
    })
    result = stylist.outfits_for_occasion(WARDROBE, "brunch")

    assert [o["title"] for o in result["outfits"]] == ["Easy"]
    assert names(result["outfits"][0]["items"]) == [
        "White graphic tee", "Dark wash slim jeans",
    ]
    check, styling = sent  # first: is it an occasion? then the outfits
    assert check["temperature"] == 0 and "brunch" in check["parts"][0] and "Aviator" not in check["parts"][0]
    prompt = styling["parts"][0]
    assert "brunch" in prompt and "10. Aviator sunglasses" in prompt


def test_occasion_needs_clothes_and_an_occasion(replies):
    sent = replies({})
    with pytest.raises(ValueError, match="empty"):
        stylist.outfits_for_occasion({"items": []}, "brunch")
    with pytest.raises(ValueError, match="occasion"):
        stylist.outfits_for_occasion(WARDROBE, "  ")
    assert sent == []
    with pytest.raises(LLMError):
        stylist.outfits_for_occasion(WARDROBE, "brunch")


def test_nothing_suitable_still_says_what_is_missing(replies):
    replies({"outfits": [], "missing": "A suit & tie"})
    html = cards.occasion_html(stylist.outfits_for_occasion(WARDROBE, "black tie"))
    assert "Nothing in this closet" in html and "A suit &amp; tie" in html


def test_errors_are_shown_in_the_page():
    with pytest.raises(app.gr.Error, match="occasion"):
        app.on_occasion("   ", 3)


def test_chat_can_plan_for_an_occasion(replies):
    replies({"outfits": [{"title": "Easy", "items": [1, 3], "why": "Works."}], "missing": "A blazer"})
    out = agent._execute_tool("outfits_for_occasion", {"occasion": "brunch"}, {"wardrobe": WARDROBE})
    assert "White graphic tee" in out and "A blazer" in out


def test_new_item_photo_is_sent_and_matched(replies, photo):
    sent = replies({
        "name": "Burgundy loafers", "verdict": "Great", "reason": "Goes with your neutrals.",
        "outfits": [{"title": "Smart", "items": [2], "why": "Warm tones."}], "similar": [8, 77],
    })
    html = app.on_check_item(photo, "the shoes", 3)

    prompt, image = sent[0]["parts"]
    assert "the shoes" in prompt and image.size == (400, 200)
    for text in ("Pairs well", "Burgundy loafers", "Beige chinos", "already has something similar", "Brown suede chukkas"):
        assert text in html


def test_new_item_can_be_described_in_chat(replies):
    sent = replies({"name": "Loafers", "verdict": "poor", "reason": "Too formal."})
    out = agent._execute_tool("check_new_item", {"description": "loafers"}, {"wardrobe": WARDROBE})
    assert out == "Loafers: poor match. Too formal."
    assert len(sent[0]["parts"]) == 1


def test_new_item_needs_input_and_a_clear_verdict(replies):
    replies({"verdict": "maybe"})
    with pytest.raises(ValueError, match="photo"):
        stylist.check_new_item(WARDROBE)
    with pytest.raises(LLMError):
        stylist.check_new_item(WARDROBE, description="loafers")


def test_creativity_changes_prompt_and_temperature(replies):
    outfits = [{"title": "A", "items": [1, 3], "why": ""}]
    sent = replies({"outfits": outfits, "verdict": "okay"})
    app.on_occasion("brunch", 1)
    app.on_occasion("brunch", 5)
    app.on_check_item(None, "loafers", 5)

    _, safe, _, bold, check = sent  # each occasion is checked first, always at temperature 0
    assert safe["temperature"] < bold["temperature"] == check["temperature"]
    assert stylist.CREATIVITY[1][1] in safe["parts"][0]
    assert stylist.CREATIVITY[5][1] in bold["parts"][0]
    assert stylist.CREATIVITY[5][1] in check["parts"][0]


def test_creativity_reaches_the_chat_tools(monkeypatch):
    asked = {}

    def fake_model(temperature):
        def generate(prompt):
            asked.update(temperature=temperature, prompt=prompt)
            return SimpleNamespace(text="ok")
        return SimpleNamespace(generate_content=generate)

    monkeypatch.setattr(tools, "get_model", fake_model)
    listing = {"title": "Tee", "description": "", "category": "tops", "colors": [], "style_tags": []}
    state = {"wardrobe": WARDROBE, "creativity": 5, "last_search_results": [listing]}
    assert "ok" in agent._execute_tool("suggest_outfit", {"item_index": 0}, state)
    assert asked["temperature"] == stylist.CREATIVITY[5][0]
    assert stylist.CREATIVITY[5][1] in asked["prompt"]


def test_inspiration_photo_is_matched_piece_by_piece(replies, photo):
    sent = replies({
        "summary": "Clean and casual.", "tip": "Cuff the jeans.",
        "pieces": [
            {"wanted": "White tee", "match": 3, "closeness": "Close", "note": "Nearly the same."},
            {"wanted": "Red scarf", "match": None, "closeness": "close", "note": ""},
            {"wanted": "Vest", "match": 3, "closeness": "similar", "note": "Reused"},
            {"wanted": "Jeans", "match": 1, "closeness": "??", "note": ""},
            {"match": 4},
        ],
    })
    result = stylist.match_inspiration(WARDROBE, "photo", 5)
    assert sent[0]["temperature"] == stylist.CREATIVITY[5][0]
    assert [(p["wanted"], p["match"] and p["match"]["id"], p["closeness"]) for p in result["pieces"]] == [
        ("White tee", "w_003", "close"), ("Red scarf", None, ""), ("Vest", None, ""), ("Jeans", "w_001", "similar"),
    ]
    html = app.on_match_look(photo, 3)
    assert "Close match" in html and "Not in this closet" in html and "Reused" not in html


def test_inspiration_needs_a_photo_with_an_outfit(replies, photo):
    replies({"pieces": []})
    with pytest.raises(app.gr.Error, match="photo of the look"):
        app.on_match_look(None, 3)
    with pytest.raises(app.gr.Error, match="No outfit"):
        app.on_match_look(photo, 3)
