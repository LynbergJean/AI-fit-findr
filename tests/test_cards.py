"""The result cards and the theme: what people see, built from real data."""

import json
import os

import pytest

import app
import cards
import theme

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def test_every_color_in_the_data_has_a_swatch_color():
    with open(os.path.join(DATA, "listings.json")) as f:
        names = {c.lower() for listing in json.load(f) for c in listing["colors"]}
    with open(os.path.join(DATA, "wardrobe_schema.json")) as f:
        names |= {c.lower() for item in json.load(f)["example_wardrobe"]["items"] for c in item["colors"]}
    assert not [n for n in names if cards._hex(n) == cards.FALLBACK_HEX]


@pytest.mark.parametrize("name, expected", [
    ("Black", "#1E1F24"), ("dusty teal", cards.COLOR_HEX["teal"]), ("#a1b2c3", "#a1b2c3"), ("chartreuse-ish", cards.FALLBACK_HEX),
])
def test_color_names_map_to_hex(name, expected):
    assert cards._hex(name) == expected


def test_swatch_describes_its_colors_and_garment():
    html = cards.swatch(["black", "white"], "shoes")
    assert 'aria-label="black and white"' in html and "ff-swatch--dark" in html
    assert cards.GARMENT_PATHS["shoes"] in html


def test_light_fabric_gets_a_dark_outline():
    assert "ff-swatch--light" in cards.swatch(["cream"], "tops")


def test_listing_card_shows_price_tag_and_escapes_text():
    html = cards.listing_card({
        "title": "<b>Tee</b>", "price": 24.0, "size": "M", "platform": "thredUp",
        "condition": "good", "colors": ["white"], "category": "tops", "brand": None,
    })
    assert "$24" in html and "ff-tag" in html and "thredUP, good condition" in html
    assert "<b>" not in html


def test_listing_price_keeps_cents_when_there_are_any():
    assert cards._price(19.5) == "$19.50" and cards._price("abc") == ""


def test_finds_column_has_an_empty_state_and_a_count():
    assert "Your finds show up here" in cards.finds_html([])
    html = cards.finds_html([{"title": "A", "price": 5, "size": "S", "platform": "depop", "colors": [], "category": "tops"}])
    assert "1 find<" in html


def test_empty_wardrobe_shows_the_example_one():
    example = {"items": [{"id": "w_1", "name": "Black jeans", "category": "bottoms", "colors": ["black"]}]}
    html = cards.wardrobe_html({"items": []}, example)
    assert "Your wardrobe is empty" in html and "Black jeans" in html
    assert "Black jeans" not in cards.wardrobe_html({"items": []})


def test_wardrobe_shelves_follow_clothing_order():
    items = [
        {"id": "1", "name": "Belt", "category": "accessories", "colors": []},
        {"id": "2", "name": "Tee", "category": "tops", "colors": []},
    ]
    html = cards.wardrobe_html({"items": items})
    assert html.index("Tops") < html.index("Accessories") and "2 pieces" in html


def test_new_item_leads_each_outfit_with_its_photo():
    result = {
        "name": "Loafers", "verdict": "okay", "reason": "Fine.", "similar": [],
        "outfits": [{"title": "Look", "why": "", "items": [{"id": "w", "name": "Jeans", "category": "bottoms", "colors": []}]}],
    }
    html = cards.new_item_html(result, "data:image/jpeg;base64,xyz")
    assert "Pairs with some" in html and "data:image/jpeg;base64,xyz" in html
    assert html.index("Loafers") < html.index("Jeans")


def test_results_keep_the_heading_order():
    html = cards.occasion_html({"outfits": [], "missing": ""})
    assert '<h2 class="ff-sr-only">' in html


def test_theme_and_styles_load():
    kwargs = theme.launch_kwargs()
    assert set(kwargs) == {"theme", "css", "head", "footer_links"} and kwargs["footer_links"] == []
    assert ".ff-tag" in kwargs["css"] and "Archivo" in kwargs["head"]


def test_interface_builds():
    assert app.build_interface() is not None
