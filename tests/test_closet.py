"""One closet at a time: the demo until you add your own, and always labelled."""

import pytest

import app
import vision
import wardrobe
from utils.data_loader import get_demo_closet

DEMO = len(get_demo_closet()["items"])

TEE = {"name": "Navy tee", "category": "tops", "colors": ["navy"], "style_tags": []}


@pytest.fixture
def own(monkeypatch, photo, wardrobe_dir):
    """A closet folder with one piece in it."""
    monkeypatch.setattr(vision, "ask_json", lambda parts, temperature: {"items": [TEE]})
    wardrobe.add_photo(photo, wardrobe_dir)
    return wardrobe_dir


def _view(folder, use_demo):
    banner, add, switch, closet_html, _ = app.closet_view(folder, use_demo)
    return banner, add, switch, closet_html


def test_new_visitors_start_on_the_demo_closet(wardrobe_dir):
    banner, add, switch, _ = _view(wardrobe_dir, False)
    assert "demo closet" in banner and f"{DEMO} sample pieces" in banner
    assert add["value"] == "Add my clothes" and switch["visible"] is False
    assert app.current_closet(wardrobe_dir) == (get_demo_closet(), True)


def test_adding_clothes_switches_to_your_closet(own):
    banner, add, switch, closet_html = _view(own, False)
    assert "Styling with your clothes" in banner and "1 piece from your photos" in banner
    assert add["value"] == "Add more clothes" and switch == {"__type__": "update", "visible": True, "value": "Use the demo closet"}
    assert "Navy tee" in closet_html and "1 piece in your closet" in closet_html


def test_switching_goes_back_and_forth(own):
    use_demo, banner, *_ = app.on_switch(own, False)
    assert use_demo is True and "Styling with the demo closet" in banner and "has 1 piece" in banner
    use_demo, banner, *_ = app.on_switch(own, use_demo)
    assert use_demo is False and "Styling with your clothes" in banner


def test_switch_does_nothing_without_your_own_clothes(wardrobe_dir):
    use_demo, banner, *_ = app.on_switch(wardrobe_dir, False)
    assert use_demo is False and f"{DEMO} sample pieces" in banner


def test_results_say_which_closet_they_used(own, monkeypatch):
    import stylist
    reply = {"outfits": [], "missing": "Shoes to go with it"}  # a one-piece closet can't make a whole outfit
    monkeypatch.setattr(stylist, "ask_json", lambda parts, temperature=0.7: reply)
    assert "Made from your closet (1 piece)" in app.on_occasion("brunch", 3, own)
    assert f"Made from the demo closet ({DEMO} pieces)" in app.on_occasion("brunch", 3, own, True)


def test_add_my_clothes_opens_the_closet_tab():
    assert app.go_to_closet().selected == app.CLOSET_TAB
