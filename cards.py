"""
cards.py

HTML picture cards for wardrobe items. Photos are embedded in the page as small
thumbnails, so the wardrobe folder never has to be served over the web.
"""

import base64
import io
import os
from functools import lru_cache
from html import escape

from PIL import Image

from wardrobe import photo_path

THUMB_SIDE = 320

_GRID = "display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:12px;"
_CARD = (
    "border:1px solid var(--border-color-primary);border-radius:10px;overflow:hidden;"
    "background:var(--background-fill-primary);"
)
_PICTURE = "display:block;width:100%;height:150px;object-fit:cover;"
_NO_PICTURE = (
    "display:flex;align-items:center;justify-content:center;height:150px;"
    "background:var(--background-fill-secondary);color:var(--body-text-color-subdued);"
)


@lru_cache(maxsize=512)
def _thumbnail(path: str, _modified: float) -> str:
    with Image.open(path) as photo:
        icc_profile = photo.info.get("icc_profile")
        photo.thumbnail((THUMB_SIDE, THUMB_SIDE))
        buffer = io.BytesIO()
        photo.save(buffer, format="JPEG", quality=80, icc_profile=icc_profile)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def item_card(item: dict) -> str:
    path = photo_path(item)
    if path:
        source = _thumbnail(path, os.path.getmtime(path))
        picture = f'<img src="{source}" alt="{escape(item["name"])}" style="{_PICTURE}">'
    else:
        picture = f'<div style="{_NO_PICTURE}">{escape(item["category"])}</div>'
    colors = escape(", ".join(item.get("colors") or []))
    return (
        f'<div style="{_CARD}">{picture}<div style="padding:8px 10px;">'
        f'<div style="font-weight:600;line-height:1.3;">{escape(item["name"])}</div>'
        f'<div style="font-size:0.85em;color:var(--body-text-color-subdued);">{colors}</div>'
        "</div></div>"
    )


def item_grid(items: list[dict]) -> str:
    return f'<div style="{_GRID}">{"".join(item_card(i) for i in items)}</div>'


def wardrobe_html(wardrobe: dict) -> str:
    """The whole wardrobe, grouped by category."""
    items = wardrobe["items"]
    if not items:
        return "<p>Your wardrobe is empty. Add some photos to get started.</p>"
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["category"], []).append(item)
    return "".join(
        f'<h3 style="margin:16px 0 8px;">{escape(category.title())} ({len(group)})</h3>{item_grid(group)}'
        for category, group in sorted(groups.items())
    )


def outfits_html(outfits: list[dict]) -> str:
    return "".join(
        f'<h3 style="margin:18px 0 4px;">{escape(outfit["title"])}</h3>'
        f'<p style="margin:0 0 10px;">{escape(outfit["why"])}</p>{item_grid(outfit["items"])}'
        for outfit in outfits
    )


def occasion_html(result: dict) -> str:
    """Outfits for an occasion, and what the wardrobe is missing for it."""
    html = outfits_html(result["outfits"]) or "<p>Nothing in this wardrobe suits that occasion.</p>"
    if result["missing"]:
        html += f'<p style="margin-top:18px;"><strong>Missing:</strong> {escape(result["missing"])}</p>'
    return html


VERDICT_TEXT = {
    "great": "Pairs well with your wardrobe",
    "okay": "Pairs with some of your wardrobe",
    "poor": "Hard to pair with your wardrobe",
}


def new_item_html(result: dict) -> str:
    """Whether a new item goes with the wardrobe, and how to wear it."""
    html = (
        f'<h2 style="margin:12px 0 4px;">{VERDICT_TEXT[result["verdict"]]}</h2>'
        f'<p><strong>{escape(result["name"])}.</strong> {escape(result["reason"])}</p>'
    )
    if result["similar"]:
        html += f'<h3 style="margin:18px 0 8px;">You already own something similar</h3>{item_grid(result["similar"])}'
    if result["outfits"]:
        html += '<h2 style="margin:24px 0 0;">Wear it with</h2>' + outfits_html(result["outfits"])
    return html


CLOSENESS_TEXT = {"close": "Close match", "similar": "Similar", "stand-in": "Stand-in"}


def inspiration_html(result: dict) -> str:
    """Each piece of an inspiration photo next to the owned item that stands in for it."""
    html = f'<p style="margin:12px 0;">{escape(result["summary"])}</p>'
    for piece in result["pieces"]:
        if piece["match"]:
            card, label = item_card(piece["match"]), CLOSENESS_TEXT[piece["closeness"]]
        else:
            card, label = f'<div style="{_CARD}{_NO_PICTURE}">Nothing like it</div>', "Not in your wardrobe"
        html += (
            '<div style="display:flex;gap:16px;align-items:center;margin-bottom:12px;">'
            f'<div style="flex:0 0 150px;">{card}</div>'
            f'<div><div style="font-weight:600;">{escape(piece["wanted"])}</div>'
            f"<div>{label}</div>"
            f'<div style="color:var(--body-text-color-subdued);">{escape(piece["note"])}</div></div></div>'
        )
    if result["tip"]:
        html += f'<p><strong>Tip:</strong> {escape(result["tip"])}</p>'
    return html
