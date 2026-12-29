"""
wardrobe.py

A person's own wardrobe, built from photos. Every function works on one folder,
holding wardrobe.json and a cropped picture of each piece.

The app gives each visitor a private folder that's deleted when they leave, so
nobody sees anyone else's clothes (see new_private_folder). To keep one
wardrobe between runs on your own computer, set FITFINDR_WARDROBE_DIR to a
folder; then everyone using that copy of the app shares it.
"""

import json
import os
import shutil
import tempfile
import threading
import time
import uuid

from vision import CATEGORIES, PhotoError, crop_to_box, identify_items, open_photo, text_list

_lock = threading.Lock()
_PRIVATE_PREFIX = "fitfindr-wardrobe-"
_PRIVATE_ROOT = os.path.join(tempfile.gettempdir(), "fitfindr")
PRIVATE_MAX_AGE = 24 * 60 * 60  # seconds before an abandoned private folder is swept


def shared_folder() -> str | None:
    """The folder set in FITFINDR_WARDROBE_DIR, if any: one wardrobe shared by everyone."""
    return os.environ.get("FITFINDR_WARDROBE_DIR") or None


def new_private_folder() -> str:
    """A fresh, empty folder for one visitor's wardrobe."""
    os.makedirs(_PRIVATE_ROOT, exist_ok=True)
    return tempfile.mkdtemp(prefix=_PRIVATE_PREFIX, dir=_PRIVATE_ROOT)


def is_private(folder: str | None) -> bool:
    return bool(folder) and os.path.dirname(os.path.abspath(folder)) == os.path.abspath(_PRIVATE_ROOT) \
        and os.path.basename(folder).startswith(_PRIVATE_PREFIX)


def delete_private_folder(folder: str | None) -> None:
    """Delete a visitor's folder and their photos. Never touches a shared folder."""
    if is_private(folder):
        shutil.rmtree(folder, ignore_errors=True)


def sweep_private_folders(max_age: float = PRIVATE_MAX_AGE) -> int:
    """Delete private folders left behind (for example by a crash). Returns how many."""
    if not os.path.isdir(_PRIVATE_ROOT):
        return 0
    cutoff, swept = time.time() - max_age, 0
    for name in os.listdir(_PRIVATE_ROOT):
        folder = os.path.join(_PRIVATE_ROOT, name)
        if name.startswith(_PRIVATE_PREFIX) and os.path.getmtime(folder) < cutoff:
            shutil.rmtree(folder, ignore_errors=True)
            swept += 1
    return swept


def photo_path(item: dict, folder: str) -> str | None:
    """Full path of an item's photo, or None if it has none."""
    if not item.get("photo"):
        return None
    path = os.path.join(folder, os.path.basename(item["photo"]))
    return path if os.path.exists(path) else None


def load_wardrobe(folder: str) -> dict:
    """
    The wardrobe in a folder, in the format described in data/wardrobe_schema.json.
    Each item that has a picture also gets "photo_path", its full path (not saved).
    """
    try:
        with open(os.path.join(folder, "wardrobe.json"), encoding="utf-8") as f:
            wardrobe = json.load(f)
    except FileNotFoundError:
        return {"items": []}
    for item in wardrobe["items"]:
        path = photo_path(item, folder)
        if path:
            item["photo_path"] = path
    return wardrobe


def _save(wardrobe: dict, folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "wardrobe.json")
    items = [{k: v for k, v in item.items() if k != "photo_path"} for item in wardrobe["items"]]
    # Write then swap, so a crash can't leave a half-written wardrobe.
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**wardrobe, "items": items}, f, indent=2, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def add_photo(path: str, folder: str) -> list[dict]:
    """Identify the clothes in a photo and save each one, with its own cropped picture."""
    photo = open_photo(path)
    found = identify_items(photo)
    if not found:
        raise PhotoError("no clothes were found. Try a clearer photo.")

    os.makedirs(folder, exist_ok=True)
    added = []
    for item in found:
        box = item.pop("box_2d", None)
        item_id = f"m_{uuid.uuid4().hex[:8]}"
        picture = crop_to_box(photo, box)
        picture.save(
            os.path.join(folder, f"{item_id}.jpg"), quality=88,
            icc_profile=picture.info.get("icc_profile"),
        )
        added.append({"id": item_id, **item, "photo": f"{item_id}.jpg"})

    with _lock:
        wardrobe = load_wardrobe(folder)
        wardrobe["items"].extend(added)
        _save(wardrobe, folder)
    return added


def update_item(folder: str, item_id: str, name: str, category: str, colors: str, style_tags: str) -> None:
    """Correct the details of a saved item. Colors and tags are comma-separated."""
    if not name.strip():
        raise ValueError("Give the item a name.")
    if category not in CATEGORIES:
        raise ValueError("Pick a category.")
    with _lock:
        wardrobe = load_wardrobe(folder)
        for item in wardrobe["items"]:
            if item["id"] == item_id:
                item.update(
                    name=name.strip(), category=category,
                    colors=text_list(colors), style_tags=text_list(style_tags),
                )
        _save(wardrobe, folder)


def remove_item(folder: str, item_id: str) -> None:
    """Delete an item and its photo."""
    with _lock:
        wardrobe = load_wardrobe(folder)
        removed = [i for i in wardrobe["items"] if i["id"] == item_id]
        if not removed:
            return
        wardrobe["items"] = [i for i in wardrobe["items"] if i["id"] != item_id]
        _save(wardrobe, folder)
        for item in removed:
            path = photo_path(item, folder)
            if path:
                os.remove(path)
