"""
vision.py

Reads clothing photos: opens them safely, and asks Gemini which pieces of
clothing they show.
"""

from PIL import Image, ImageOps

from llm import ask_json

CATEGORIES = ("tops", "bottoms", "outerwear", "shoes", "accessories")
MAX_PHOTO_SIDE = 1280

IDENTIFY_PROMPT = """Identify the clothing, shoes and accessories in this photo.

Return JSON in exactly this shape:
{"items": [{
  "name": "short description of the piece, e.g. 'Wide-leg khaki trousers'",
  "category": "one of: tops, bottoms, outerwear, shoes, accessories",
  "colors": ["main colors"],
  "style_tags": ["2-4 style words, e.g. minimal, streetwear, formal"],
  "notes": "one short sentence on fit, fabric or pattern",
  "box_2d": [ymin, xmin, ymax, xmax]
}]}

Rules:
- One entry per distinct piece. A pair of shoes is one entry.
- Put dresses and jumpsuits under "tops" and say "dress" or "jumpsuit" in the name.
- box_2d is the bounding box of the piece, with coordinates from 0 to 1000.
- Only list pieces you can clearly see. If there are none, return {"items": []}.
- Describe only the clothes, never the person wearing them."""


class PhotoError(Exception):
    """A photo can't be used. The message is safe to show to a user."""


def open_photo(path: str) -> Image.Image:
    """Open a photo upright, in RGB, and no larger than the model needs."""
    try:
        with Image.open(path) as raw:
            icc_profile = raw.info.get("icc_profile") if raw.mode == "RGB" else None
            photo = ImageOps.exif_transpose(raw).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise PhotoError("this file couldn't be read. Use a JPG, PNG or WebP photo.") from e
    photo.thumbnail((MAX_PHOTO_SIDE, MAX_PHOTO_SIDE))
    photo.info = {"icc_profile": icc_profile} if icc_profile else {}
    return photo


def crop_to_box(photo: Image.Image, box) -> Image.Image:
    """Crop to a 0-1000 [ymin, xmin, ymax, xmax] box, or keep the whole photo if it is unusable."""
    try:
        ymin, xmin, ymax, xmax = (min(max(float(v), 0), 1000) for v in box)
    except (TypeError, ValueError):
        return photo
    if ymax - ymin < 30 or xmax - xmin < 30:
        return photo

    margin = 20
    width, height = photo.size
    cropped = photo.crop((
        int(max(xmin - margin, 0) / 1000 * width),
        int(max(ymin - margin, 0) / 1000 * height),
        int(min(xmax + margin, 1000) / 1000 * width),
        int(min(ymax + margin, 1000) / 1000 * height),
    ))
    cropped.info = dict(photo.info)
    return cropped


def text_list(value) -> list[str]:
    """Clean a list of strings from the model (or a comma-separated string)."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if v is not None and str(v).strip()]


def identify_items(photo: Image.Image) -> list[dict]:
    """
    List the pieces of clothing in a photo.

    Returns wardrobe-style dicts (name, category, colors, style_tags, notes)
    plus `box_2d`, the model's bounding box for the piece.
    """
    found = ask_json([IDENTIFY_PROMPT, photo], temperature=0.2).get("items")

    items = []
    for raw in found if isinstance(found, list) else []:
        if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
            continue
        category = str(raw.get("category") or "").strip().lower()
        items.append({
            "name": str(raw["name"]).strip(),
            "category": category if category in CATEGORIES else "accessories",
            "colors": text_list(raw.get("colors")),
            "style_tags": text_list(raw.get("style_tags")),
            "notes": str(raw.get("notes") or "").strip() or None,
            "box_2d": raw.get("box_2d"),
        })
    return items
