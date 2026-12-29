"""The demo catalog in data/listings.json, built by scripts/build_catalog.py."""

import os

import pytest

import cards
from utils.data_loader import load_listings
from vision import CATEGORIES

LISTINGS = load_listings()
FIELDS = {
    "id": str, "title": str, "description": str, "category": str, "style_tags": list, "size": str,
    "condition": str, "price": float, "colors": list, "platform": str,
}


def test_catalog_is_a_real_spread_of_clothes():
    assert len(LISTINGS) >= 300
    by_category = {c: sum(l["category"] == c for l in LISTINGS) for c in CATEGORIES}
    assert all(count >= 40 for count in by_category.values()), by_category


def test_ids_are_unique():
    ids = [l["id"] for l in LISTINGS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("listing", LISTINGS, ids=lambda l: l["id"])
def test_every_listing_is_complete(listing):
    for field, kind in FIELDS.items():
        assert isinstance(listing[field], kind), field
    assert listing["category"] in CATEGORIES
    assert listing["condition"] in ("excellent", "good", "fair")
    assert listing["platform"] in ("depop", "poshmark", "thredUp")
    assert 0 < listing["price"] < 200
    assert listing["title"].strip() and listing["colors"] and listing["style_tags"]
    assert os.path.exists(os.path.join(cards.DATA_DIR, listing["image"])), listing["image"]


def test_listing_card_shows_the_photo_instead_of_a_swatch():
    html = cards.listing_card(LISTINGS[0])
    assert '<img src="data:image/jpeg;base64,' in html and "ff-swatch" not in html and "ff-tag" in html


def test_photo_paths_stay_inside_the_data_folder():
    assert cards._listing_photo({"image": "../../README.md"}) is None
    assert cards._listing_photo({"image": "catalog/missing.jpg"}) is None
