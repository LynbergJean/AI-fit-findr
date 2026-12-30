"""Each visitor's wardrobe is private: its own folder, deleted when they leave."""

import os
import time

import pytest

import app
import vision
import wardrobe
from utils.data_loader import get_demo_closet

TEE = {"name": "Navy tee", "category": "tops", "colors": ["navy"], "style_tags": []}


@pytest.fixture
def folders():
    """Private folders made during a test, cleaned up after it."""
    made = []

    def _new():
        made.append(wardrobe.new_private_folder())
        return made[-1]

    yield _new
    for folder in made:
        wardrobe.delete_private_folder(folder)


@pytest.fixture(autouse=True)
def sees_a_tee(monkeypatch):
    monkeypatch.setattr(vision, "ask_json", lambda parts, temperature: {"items": [TEE]})


def test_each_visitor_gets_their_own_folder(folders):
    first, second = app.on_load()[0], app.on_load()[0]
    try:
        assert first != second and wardrobe.is_private(first) and wardrobe.is_private(second)
    finally:
        wardrobe.delete_private_folder(first)
        wardrobe.delete_private_folder(second)


def test_one_visitors_clothes_never_reach_another(folders, photo):
    mine, theirs = folders(), folders()
    wardrobe.add_photo(photo, mine)
    assert len(app.current_closet(mine)[0]["items"]) == 1
    assert app.own_closet(theirs)["items"] == [] and app.current_closet(theirs)[1] is True
    assert "Navy tee" not in app.closet_view(theirs, False)[3]


def test_leaving_deletes_the_folder_and_photos(photo):
    folder = wardrobe.new_private_folder()
    wardrobe.add_photo(photo, folder)
    wardrobe.delete_private_folder(folder)
    assert not os.path.exists(folder)


def test_a_shared_folder_is_never_deleted(wardrobe_dir):
    os.makedirs(wardrobe_dir)
    wardrobe.delete_private_folder(wardrobe_dir)
    assert os.path.isdir(wardrobe_dir)


def test_shared_folder_setting_keeps_one_wardrobe(monkeypatch, wardrobe_dir):
    monkeypatch.setenv("FITFINDR_WARDROBE_DIR", wardrobe_dir)
    assert app.on_load()[0] == wardrobe_dir


def test_abandoned_folders_are_swept(folders):
    old, fresh = folders(), folders()
    three_days_ago = time.time() - 3 * 86400
    os.utime(old, (three_days_ago, three_days_ago))
    assert wardrobe.sweep_private_folders() >= 1
    assert not os.path.exists(old) and os.path.exists(fresh)


def test_example_wardrobe_uses_catalog_photos():
    html = app.closet_view(None, False)[3]
    assert "Until you add your own" in html and html.count('<img src="gradio_api/file=') == len(get_demo_closet()["items"])
