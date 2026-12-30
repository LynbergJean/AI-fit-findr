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
    assert '<img src="gradio_api/file=' in html and "ff-swatch" not in html and "ff-tag" in html
    # Served from the catalog folder, which is the only folder the app shares
    assert cards.CATALOG_DIR in cards._listing_photo(LISTINGS[0]).replace("%20", " ")


def test_photo_paths_stay_inside_the_data_folder():
    assert cards._listing_photo({"image": "../../README.md"}) is None
    assert cards._listing_photo({"image": "catalog/missing.jpg"}) is None
    assert cards._listing_photo({"image": "wardrobe_schema.json"}) is None  # in data/, but not the catalog


def test_old_listings_are_removed_from_the_index():
    import importlib.util
    import types

    # conftest swaps in a stub for embeddings; load the real file for this one test
    spec = importlib.util.spec_from_file_location("real_embeddings", os.path.join(os.path.dirname(cards.DATA_DIR), "embeddings.py"))
    embeddings = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(embeddings)

    class Item:  # Pinecone 11 lists IDs as objects; older versions as plain strings
        def __init__(self, id):
            self.id = id

    deleted = []
    index = types.SimpleNamespace(
        list=lambda: iter([[Item("fp_1"), Item("lst_001")], ["lst_002", "fp_2"]]),
        delete=lambda ids: deleted.extend(ids),
    )
    embeddings._remove_stale(index, {"fp_1", "fp_2"})
    assert deleted == ["lst_001", "lst_002"]
