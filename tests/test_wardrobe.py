import json
import os
from types import SimpleNamespace

import pytest
from PIL import Image

import app
import cards
import llm
import vision
import wardrobe

SHIRT = {
    "name": "Navy tee", "category": "Tops", "colors": ["navy"], "style_tags": ["basics"],
    "notes": "", "box_2d": [0, 0, 1000, 480],
}
SHOES = {"name": "White sneakers", "category": "footwear?", "colors": "white, grey", "box_2d": "bad"}


@pytest.fixture
def sees(monkeypatch):
    def _set(*items):
        monkeypatch.setattr(vision, "ask_json", lambda parts, temperature: {"items": list(items)})
    return _set


def test_photo_with_two_pieces_is_saved(sees, photo, wardrobe_dir):
    sees(SHIRT, SHOES, {"name": None}, "junk")
    added = wardrobe.add_photo(photo)

    assert wardrobe.load_wardrobe()["items"] == added
    tee, shoes = added
    assert (tee["category"], tee["notes"]) == ("tops", None)
    assert (shoes["category"], shoes["colors"]) == ("accessories", ["white", "grey"])
    assert "box_2d" not in tee
    # The tee is cropped to its box; the shoes keep the full photo.
    assert Image.open(wardrobe.photo_path(tee)).size == (200, 200)
    assert Image.open(wardrobe.photo_path(shoes)).size == (400, 200)


def test_unusable_photos_are_rejected(sees, photo, tmp_path):
    sees()
    with pytest.raises(vision.PhotoError, match="no clothes"):
        wardrobe.add_photo(photo)
    not_a_photo = tmp_path / "notes.jpg"
    not_a_photo.write_text("hello")
    with pytest.raises(vision.PhotoError, match="couldn't be read"):
        wardrobe.add_photo(str(not_a_photo))
    assert wardrobe.load_wardrobe() == {"items": []}


def test_edit_and_remove(sees, photo):
    sees(SHIRT)
    item = wardrobe.add_photo(photo)[0]
    path = wardrobe.photo_path(item)

    wardrobe.update_item(item["id"], "Black tee", "tops", "black, ", "minimal, fitted")
    saved = wardrobe.load_wardrobe()["items"][0]
    assert (saved["name"], saved["colors"], saved["style_tags"]) == ("Black tee", ["black"], ["minimal", "fitted"])
    with pytest.raises(ValueError):
        wardrobe.update_item(item["id"], " ", "tops", "", "")

    wardrobe.remove_item(item["id"])
    assert wardrobe.load_wardrobe()["items"] == []
    assert not os.path.exists(path)


def test_phone_photo_is_turned_upright(tmp_path):
    path = tmp_path / "sideways.jpg"
    exif = Image.Exif()
    exif[274] = 6  # rotate 90 degrees
    Image.new("RGB", (400, 200)).save(path, exif=exif)
    assert vision.open_photo(str(path)).size == (200, 400)


def test_one_bad_photo_does_not_lose_the_others(sees, photo, tmp_path):
    sees(SHIRT)
    bad = tmp_path / "bad.jpg"
    bad.write_text("x")
    _, status, choice, _, _ = app.on_add_photos([str(bad), photo], app.EXAMPLE_WARDROBE)
    assert "Navy tee" in status and "bad.jpg" in status
    assert choice == app.MY_WARDROBE
    assert len(wardrobe.load_wardrobe()["items"]) == 1


def test_chat_follows_the_wardrobe_choice(monkeypatch):
    seen = []

    def fake_agent(user_message, conversation_history, state):
        seen.append(len(state["wardrobe"]["items"]))
        return "ok", conversation_history, state

    monkeypatch.setattr(app, "run_agent", fake_agent)
    _, _, state, _ = app.respond("hi", [], app.EXAMPLE_WARDROBE, 3, {})
    app.respond("hi", [], app.MY_WARDROBE, 3, state)
    assert seen == [10, 0]


def test_cards_escape_item_names():
    html = cards.item_card({"name": "<script>x</script>", "category": "tops", "colors": []})
    assert "<script>" not in html


@pytest.mark.parametrize("reply", ["not json", "[1]", ""])
def test_unusable_replies_give_a_readable_error(monkeypatch, reply):
    model = SimpleNamespace(generate_content=lambda parts: SimpleNamespace(text=reply))
    monkeypatch.setattr(llm, "get_model", lambda **kwargs: model)
    with pytest.raises(llm.LLMError):
        llm.ask_json(["hi"])


def test_schema_file_is_valid():
    path = os.path.join(os.path.dirname(app.__file__), "data", "wardrobe_schema.json")
    with open(path, encoding="utf-8") as f:
        assert "photo" in json.load(f)["schema"]["items"][0]
