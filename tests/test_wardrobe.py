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
from utils.data_loader import get_demo_closet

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
    added = wardrobe.add_photo(photo, wardrobe_dir)

    assert [{k: v for k, v in i.items() if k != "photo_path"} for i in wardrobe.load_wardrobe(wardrobe_dir)["items"]] == added
    tee, shoes = added
    assert (tee["category"], tee["notes"]) == ("tops", None)
    assert (shoes["category"], shoes["colors"]) == ("accessories", ["white", "grey"])
    assert "box_2d" not in tee
    # The tee is cropped to its box; the shoes keep the full photo.
    assert Image.open(wardrobe.photo_path(tee, wardrobe_dir)).size == (200, 200)
    assert Image.open(wardrobe.photo_path(shoes, wardrobe_dir)).size == (400, 200)


def test_unusable_photos_are_rejected(sees, photo, tmp_path, wardrobe_dir):
    sees()
    with pytest.raises(vision.PhotoError, match="no clothes"):
        wardrobe.add_photo(photo, wardrobe_dir)
    not_a_photo = tmp_path / "notes.jpg"
    not_a_photo.write_text("hello")
    with pytest.raises(vision.PhotoError, match="couldn't be read"):
        wardrobe.add_photo(str(not_a_photo), wardrobe_dir)
    assert wardrobe.load_wardrobe(wardrobe_dir) == {"items": []}


def test_edit_and_remove(sees, photo, wardrobe_dir):
    sees(SHIRT)
    item = wardrobe.add_photo(photo, wardrobe_dir)[0]
    path = wardrobe.photo_path(item, wardrobe_dir)

    wardrobe.update_item(wardrobe_dir, item["id"], "Black tee", "tops", "black, ", "minimal, fitted")
    saved = wardrobe.load_wardrobe(wardrobe_dir)["items"][0]
    assert (saved["name"], saved["colors"], saved["style_tags"]) == ("Black tee", ["black"], ["minimal", "fitted"])
    with pytest.raises(ValueError):
        wardrobe.update_item(wardrobe_dir, item["id"], " ", "tops", "", "")

    wardrobe.remove_item(wardrobe_dir, item["id"])
    assert wardrobe.load_wardrobe(wardrobe_dir)["items"] == []
    assert not os.path.exists(path)


def test_phone_photo_is_turned_upright(tmp_path):
    path = tmp_path / "sideways.jpg"
    exif = Image.Exif()
    exif[274] = 6  # rotate 90 degrees
    Image.new("RGB", (400, 200)).save(path, exif=exif)
    assert vision.open_photo(str(path)).size == (200, 400)


def test_one_bad_photo_does_not_lose_the_others(sees, photo, tmp_path, wardrobe_dir):
    sees(SHIRT)
    bad = tmp_path / "bad.jpg"
    bad.write_text("x")
    _, status, use_demo, banner, *_ = app.on_add_photos([str(bad), photo], wardrobe_dir)
    assert "Navy tee" in status and "bad.jpg" in status
    assert use_demo is False and "Styling with your clothes" in banner
    assert len(wardrobe.load_wardrobe(wardrobe_dir)["items"]) == 1


def test_chat_follows_the_closet_in_use(monkeypatch, sees, photo, wardrobe_dir):
    seen = []

    def fake_agent(user_message, conversation_history, state):
        seen.append(len(state["wardrobe"]["items"]))
        return "ok", conversation_history, state

    monkeypatch.setattr(app, "run_agent", fake_agent)
    _, _, state, _ = app.respond("hi", [], 3, {}, wardrobe_dir)  # nothing added yet: demo closet
    sees(SHIRT)
    wardrobe.add_photo(photo, wardrobe_dir)
    app.respond("hi", [], 3, state, wardrobe_dir)  # their own closet
    app.respond("hi", [], 3, state, wardrobe_dir, True)  # chose the demo
    demo = len(get_demo_closet()["items"])
    assert seen == [demo, 1, demo]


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
