"""
wardrobe.py

The user's own wardrobe, built from photos and saved on this computer in
data/my_wardrobe/ (kept out of git). The app has no accounts, so everyone who
uses the same running copy shares this one wardrobe.
"""

import json
import os
import threading
import uuid

from vision import CATEGORIES, PhotoError, crop_to_box, identify_items, open_photo, text_list

_DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "my_wardrobe")
_lock = threading.Lock()


def _dir() -> str:
    return os.environ.get("FITFINDR_WARDROBE_DIR") or _DEFAULT_DIR


def photo_path(item: dict) -> str | None:
    """Full path of an item's photo, or None if it has none."""
    if not item.get("photo"):
        return None
    path = os.path.join(_dir(), os.path.basename(item["photo"]))
    return path if os.path.exists(path) else None


def load_wardrobe() -> dict:
    """The saved wardrobe, in the format described in data/wardrobe_schema.json."""
    try:
        with open(os.path.join(_dir(), "wardrobe.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"items": []}


def _save(wardrobe: dict) -> None:
    path = os.path.join(_dir(), "wardrobe.json")
    # Write then swap, so a crash can't leave a half-written wardrobe.
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(wardrobe, f, indent=2, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def add_photo(path: str) -> list[dict]:
    """Identify the clothes in a photo and save each one, with its own cropped picture."""
    photo = open_photo(path)
    found = identify_items(photo)
    if not found:
        raise PhotoError("no clothes were found. Try a clearer photo.")

    os.makedirs(_dir(), exist_ok=True)
    added = []
    for item in found:
        box = item.pop("box_2d", None)
        item_id = f"m_{uuid.uuid4().hex[:8]}"
        picture = crop_to_box(photo, box)
        picture.save(
            os.path.join(_dir(), f"{item_id}.jpg"), quality=88,
            icc_profile=picture.info.get("icc_profile"),
        )
        added.append({"id": item_id, **item, "photo": f"{item_id}.jpg"})

    with _lock:
        wardrobe = load_wardrobe()
        wardrobe["items"].extend(added)
        _save(wardrobe)
    return added


def update_item(item_id: str, name: str, category: str, colors: str, style_tags: str) -> None:
    """Correct the details of a saved item. Colors and tags are comma-separated."""
    if not name.strip():
        raise ValueError("Give the item a name.")
    if category not in CATEGORIES:
        raise ValueError("Pick a category.")
    with _lock:
        wardrobe = load_wardrobe()
        for item in wardrobe["items"]:
            if item["id"] == item_id:
                item.update(
                    name=name.strip(), category=category,
                    colors=text_list(colors), style_tags=text_list(style_tags),
                )
        _save(wardrobe)


def remove_item(item_id: str) -> None:
    """Delete an item and its photo."""
    with _lock:
        wardrobe = load_wardrobe()
        removed = [i for i in wardrobe["items"] if i["id"] == item_id]
        if not removed:
            return
        wardrobe["items"] = [i for i in wardrobe["items"] if i["id"] != item_id]
        _save(wardrobe)
        for item in removed:
            path = photo_path(item)
            if path:
                os.remove(path)
