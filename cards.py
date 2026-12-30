"""
cards.py

HTML for the results: clothing tiles, listing cards with price tags, outfit
boards and the empty states. Styles live in assets/fitfindr.css (ff-* classes).

Photos are embedded as small thumbnails, so the wardrobe folder never has to be
served over the web. A piece without a photo gets a fabric swatch in its own
colors, with an outline of its kind of garment.
"""

import base64
import io
import os
import re
from functools import lru_cache
from html import escape
from urllib.parse import quote

from PIL import Image

from utils.data_loader import get_demo_closet


THUMB_SIDE = 400

# Every color name in the listings and example wardrobe, plus common extras.
COLOR_HEX = {
    "beige": "#D8C8A8", "black": "#1E1F24", "blue": "#3D6DB5", "blush": "#E8B4B0",
    "brown": "#7A5236", "burgundy": "#6E1F33", "burnt orange": "#C4572A", "camel": "#B8875A",
    "champagne": "#E9D9B6", "charcoal": "#3C3F46", "chocolate": "#4E3022", "cognac": "#9A4E25",
    "cream": "#F1E8D2", "dark blue": "#22355E", "dark brown": "#4A3123", "dark green": "#1F4733",
    "dusty blue": "#7D97B4", "dusty pink": "#D4A1A3", "dusty rose": "#C98C8F", "ecru": "#E7DFC6",
    "emerald": "#1F7A55", "faded black": "#3A3B40", "faded blue": "#8FA8C8", "faded red": "#B5524C",
    "forest green": "#2D4F35", "gold": "#C9A646", "green": "#3F7D4E", "grey": "#9096A0",
    "gray": "#9096A0", "heather grey": "#A9ADB4", "indigo": "#2E3A6E", "ivory": "#F4EEDC",
    "khaki": "#BFAF85", "lavender": "#B7A7D6", "light blue": "#A9C6E6", "medium blue": "#4F78B0",
    "metallic": "#B8BCC4", "mint": "#B4DEC8", "mustard": "#C99A2E", "natural": "#E6DCC4",
    "navy": "#1F2A4F", "nude": "#D9B59B", "oatmeal": "#D9CDB5", "off-white": "#F2EFE6",
    "olive": "#6B6B3A", "orange": "#E07B2E", "oxblood": "#5A1A1F", "pearl": "#EDEAE2",
    "pink": "#E69AB4", "plaid": "#8C2F2F", "purple": "#6C4A9A", "red": "#C2332E",
    "rust": "#A4472A", "saddle": "#8B5A2B", "sage": "#9CAF94", "sand": "#D6C29A",
    "silver": "#C3C6CC", "stone": "#B5AE9F", "stonewash": "#9BB0C9", "tan": "#C8A57A",
    "teal": "#2F7F80", "tortoiseshell": "#6B4325", "washed black": "#45464C",
    "washed grey": "#A3A6AC", "white": "#F7F7F5", "wine": "#6A1E33", "yellow": "#E8C547",
    "denim": "#4A6A9B", "light wash": "#9BB4D2", "dark wash": "#26375E", "maroon": "#6A1E2A",
    "coral": "#E8775F", "lilac": "#C3AEDB", "taupe": "#9A8B7C", "multicolor": "#9096A0",
    "multi": "#9096A0", "navy blue": "#1F2A4F", "mint green": "#A8D8BE", "dark grey": "#4B4F57",
    "magenta": "#C2337A", "maroon red": "#7A1F2A", "light grey": "#C9CCD2", "off white": "#F2EFE6",
}
FALLBACK_HEX = "#B3B8C4"

GARMENT_PATHS = {
    "tops": '<path d="M17 8 12 10 5 17l5 5 4-3v21h20V19l4 3 5-5-7-7-5-2c-2 3-12 3-14 0Z"/>',
    "bottoms": '<path d="M14 6h20l2 36h-9l-3-24-3 24h-9Z"/>',
    "outerwear": '<path d="M18 7 11 10 6 40h6l2-18v20h8l2-26 2 26h8V22l2 18h6l-5-30-7-3-6 9Z"/>',
    "shoes": '<path d="M5 33v-9l9-2 6 5 12 1c8 1 11 3 11 7v3H5Z"/><path d="M5 33h38"/>',
    "accessories": '<path d="M9 18h30l2 23H7Z"/><path d="M17 18v-4c0-6 14-6 14 0v4"/>',
}

VERDICT = {
    "great": ("Pairs well with this closet", "ff-verdict--great", '<path d="m5 12 4 4 10-10"/>'),
    "okay": ("Pairs with some of this closet", "ff-verdict--okay", '<path d="M5 12h14"/>'),
    "poor": ("Hard to pair with this closet", "ff-verdict--poor", '<path d="m6 6 12 12M18 6 6 18"/>'),
}
VERDICT_TEXT = {key: text for key, (text, _, _) in VERDICT.items()}

CLOSENESS_TEXT = {"close": "Close match", "similar": "Similar", "stand-in": "Stand-in"}


# ── Building blocks ───────────────────────────────────────────────────────────

def _hex(color: str) -> str:
    name = color.strip().lower()
    if name in COLOR_HEX:
        return COLOR_HEX[name]
    if re.fullmatch(r"#[0-9a-f]{6}", name):
        return name
    for word in reversed(name.replace("-", " ").split()):  # "dusty teal" -> teal
        if word in COLOR_HEX:
            return COLOR_HEX[word]
    return FALLBACK_HEX


def _is_light(hex_color: str) -> bool:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    channel = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * channel[0] + 0.7152 * channel[1] + 0.0722 * channel[2] > 0.45


def _color_words(colors: list[str]) -> str:
    colors = [c for c in colors if c]
    if not colors:
        return ""
    if len(colors) == 1:
        return colors[0]
    return ", ".join(colors[:-1]) + " and " + colors[-1]


def swatch(colors: list[str], category: str, extra: str = "") -> str:
    """A fabric swatch in the piece's own colors, with an outline of the garment."""
    hexes = [_hex(c) for c in (colors or [])][:3] or [FALLBACK_HEX]
    step = 100 / len(hexes)
    bands = ", ".join(f"{h} {i * step:.0f}% {(i + 1) * step:.0f}%" for i, h in enumerate(hexes))
    tone = "ff-swatch--light" if _is_light(hexes[0]) else "ff-swatch--dark"
    plaid = " ff-swatch--plaid" if any(c.strip().lower() == "plaid" for c in colors or []) else ""
    label = escape(_color_words(colors) or category)
    icon = GARMENT_PATHS.get(category, GARMENT_PATHS["accessories"])
    return (
        f'<div class="ff-swatch {tone}{plaid}" role="img" aria-label="{label}" '
        f'style="background:linear-gradient(to bottom, {bands});">'
        f'<svg class="ff-garment" viewBox="0 0 48 48" aria-hidden="true">{icon}</svg>{extra}</div>'
    )


@lru_cache(maxsize=512)
def _thumbnail(path: str, _modified: float) -> str:
    with Image.open(path) as photo:
        return photo_data_uri(photo)


def photo_data_uri(photo: Image.Image) -> str:
    """A small JPEG of a photo, as a data URI the page can show directly."""
    icc_profile = photo.info.get("icc_profile")
    picture = photo.convert("RGB")
    picture.thumbnail((THUMB_SIDE, THUMB_SIDE))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=82, icc_profile=icc_profile)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


CATALOG_DIR = os.path.join(DATA_DIR, "catalog")


def _listing_photo(listing: dict) -> str | None:
    """
    The URL of a catalog photo. The app serves the catalog folder as files
    (see allowed_paths in app.py), so the page loads each photo once and
    only when it's shown, however many there are.
    """
    if not listing.get("image"):
        return None
    path = os.path.normpath(os.path.join(DATA_DIR, listing["image"]))
    if not path.startswith(CATALOG_DIR + os.sep) or not os.path.exists(path):
        return None
    return "gradio_api/file=" + quote(path)


def _picture(item: dict) -> str:
    """The piece's own photo, else its catalog photo, else a swatch of its colors."""
    path = item.get("photo_path")
    if path and os.path.exists(path):
        source = _thumbnail(path, os.path.getmtime(path))
        return (
            f'<div class="ff-photo"><img src="{source}" alt="{escape(item["name"])}" '
            'width="320" height="400" loading="lazy" decoding="async"></div>'
        )
    catalog = _listing_photo(item)
    if catalog:
        return (
            f'<div class="ff-photo ff-photo--product"><img src="{catalog}" alt="{escape(item["name"])}" '
            'width="384" height="512" loading="lazy" decoding="async"></div>'
        )
    return swatch(item.get("colors") or [], item.get("category", ""))


def item_card(item: dict) -> str:
    """One piece of clothing someone owns."""
    colors = escape(_color_words(item.get("colors") or []))
    return (
        f'<figure class="ff-tile">{_picture(item)}'
        f'<figcaption><span class="ff-tile-name">{escape(item["name"])}</span>'
        f'<span class="ff-tile-meta">{colors}</span></figcaption></figure>'
    )


def item_grid(items: list[dict]) -> str:
    return f'<div class="ff-grid">{"".join(item_card(i) for i in items)}</div>'


def empty_state(title: str, body: str, kind: str = "") -> str:
    """What to do next, shown before there are any results."""
    return (
        f'<div class="ff-empty {kind}"><p class="ff-empty-title">{escape(title)}</p>'
        f'<p class="ff-empty-body">{escape(body)}</p></div>'
    )


def _gap_tile(text: str) -> str:
    """A dashed outline where a piece is missing."""
    return f'<div class="ff-tile ff-tile--gap"><div class="ff-gap-shape"></div><span class="ff-tile-name">{escape(text)}</span></div>'


# ── Listings (search results) ─────────────────────────────────────────────────

def _price(value) -> str:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return ""
    return f"${amount:.0f}" if amount == int(amount) else f"${amount:.2f}"


PLATFORM_NAMES = {"depop": "Depop", "thredup": "thredUP", "poshmark": "Poshmark"}


def listing_card(listing: dict) -> str:
    """A secondhand listing: its photo (or a swatch), with the price on a hang tag."""
    price = _price(listing.get("price"))
    tag = f'<span class="ff-tag"><span class="ff-tag-hole" aria-hidden="true"></span>{price}</span>' if price else ""
    photo = _listing_photo(listing)
    if photo:
        media = (
            f'<div class="ff-listing-media"><div class="ff-photo ff-photo--product">'
            f'<img src="{photo}" alt="{escape(listing.get("title", ""))}" width="384" height="512" decoding="async">'
            f"</div>{tag}</div>"
        )
    else:
        media = swatch(listing.get("colors") or [], listing.get("category", ""), tag)
    platform = PLATFORM_NAMES.get(str(listing.get("platform", "")).lower(), listing.get("platform", ""))
    condition = listing.get("condition")
    where = escape(platform + (f", {condition} condition" if condition else ""))
    brand = f'<span class="ff-listing-brand">{escape(listing["brand"])}</span>' if listing.get("brand") else ""
    return (
        f'<article class="ff-listing">{media}'
        f'<div class="ff-listing-body">{brand}<h3 class="ff-listing-title">{escape(listing.get("title", ""))}</h3>'
        f'<p class="ff-listing-meta">Size {escape(str(listing.get("size", "")))}</p>'
        f'<p class="ff-listing-meta">{where}</p></div></article>'
    )


def finds_html(results: list[dict] | None) -> str:
    """The latest search results, beside the chat."""
    if not results:
        return empty_state(
            "Your finds show up here",
            "Ask for something in the chat, like “a vintage denim jacket under $50”, and the matching listings appear in this column.",
        )
    count = len(results)
    return (
        f'<div class="ff-finds"><h2 class="ff-section-title">{count} find{"s" if count != 1 else ""}</h2>'
        f'<div class="ff-finds-list">{"".join(listing_card(r) for r in results)}</div></div>'
    )


# ── Wardrobe ──────────────────────────────────────────────────────────────────

CATEGORY_ORDER = ["tops", "bottoms", "outerwear", "shoes", "accessories"]


def _shelves(items: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["category"], []).append(item)
    order = sorted(groups, key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99)
    return "".join(
        f'<section class="ff-shelf"><h3 class="ff-shelf-title">{escape(category.capitalize())}'
        f'<span class="ff-count">{len(groups[category])}</span></h3>{item_grid(groups[category])}</section>'
        for category in order
    )


def wardrobe_html(wardrobe: dict, example: dict | None = None) -> str:
    """Someone's own closet, grouped by category. While it's empty, preview the demo closet."""
    items = wardrobe["items"]
    if not items:
        html = empty_state(
            "Your closet is empty",
            "Add photos of your clothes on the left. One photo can show several pieces, and each one gets its own card here. "
            "Only you can see them.",
        )
        if example and example.get("items"):
            html += (
                '<div class="ff-wardrobe ff-wardrobe--example">'
                '<h2 class="ff-section-title">Until you add your own, FitFindr styles with this demo closet</h2>'
                f'{_shelves(example["items"])}</div>'
            )
        return html
    total = len(items)
    return (
        f'<div class="ff-wardrobe"><h2 class="ff-section-title">{total} piece{"s" if total != 1 else ""} in your closet</h2>'
        f"{_shelves(items)}</div>"
    )


def _pieces(count: int) -> str:
    return f"{count} piece{'s' if count != 1 else ''}"


def closet_banner(own_count: int, is_demo: bool) -> str:
    """Whose clothes FitFindr is styling with right now."""
    demo_count = len(get_demo_closet()["items"])
    if not is_demo:
        badge, title = '<span class="ff-closet-badge ff-closet-badge--yours">Your closet</span>', "Styling with your clothes"
        body = f"{_pieces(own_count)} from your photos. Only you can see them."
    elif own_count:
        badge, title = '<span class="ff-closet-badge">Demo closet</span>', "Styling with the demo closet"
        body = f"Your own closet has {_pieces(own_count)}. Switch back whenever you like."
    else:
        badge, title = '<span class="ff-closet-badge">Demo closet</span>', "You’re trying FitFindr with a demo closet"
        body = (
            f"{demo_count} sample pieces from the shop, so every feature works right away. "
            "Add photos of your own clothes to style with them instead."
        )
    return (
        f'<div class="ff-closet" aria-live="polite">{badge}'
        f'<div><p class="ff-closet-title">{title}</p><p class="ff-closet-body">{body}</p></div></div>'
    )


def source_note(is_demo: bool, count: int) -> str:
    """A line on each result saying which closet it was made from."""
    where = "the demo closet" if is_demo else "your closet"
    return f'<p class="ff-source">Made from {where} ({_pieces(count)})</p>'


# ── Outfits ───────────────────────────────────────────────────────────────────

def outfit_board(outfit: dict, lead: str = "") -> str:
    """One look: its name, why it works, and the pieces in it."""
    why = f'<p class="ff-board-why">{escape(outfit["why"])}</p>' if outfit.get("why") else ""
    tiles = lead + "".join(item_card(i) for i in outfit["items"])
    return (
        f'<section class="ff-board"><h3 class="ff-board-title">{escape(outfit["title"])}</h3>{why}'
        f'<div class="ff-grid">{tiles}</div></section>'
    )


def outfits_html(outfits: list[dict], lead: str = "") -> str:
    return "".join(outfit_board(outfit, lead) for outfit in outfits)


def occasion_html(result: dict) -> str:
    """Outfits for an occasion, and what the wardrobe is missing for it."""
    boards = outfits_html(result["outfits"])
    html = boards or (
        '<div class="ff-note"><p class="ff-note-title">Nothing in this closet suits that occasion</p>'
        "<p>Describe the occasion more loosely, or try the other closet.</p></div>"
    )
    if result["missing"]:
        html += (
            f'<section class="ff-board ff-board--gap"><div class="ff-gap-row">{_gap_tile("Missing")}'
            f'<div><h3 class="ff-board-title">Missing from this closet</h3>'
            f'<p class="ff-board-why">{escape(result["missing"])}</p></div></div></section>'
        )
    return f'<div class="ff-results"><h2 class="ff-sr-only">Outfit ideas</h2>{html}</div>'


def _new_item_tile(name: str, photo_uri: str | None) -> str:
    if photo_uri:
        picture = f'<div class="ff-photo"><img src="{photo_uri}" alt="{escape(name)}" width="320" height="400"></div>'
    else:
        picture = '<div class="ff-new-shape" aria-hidden="true"></div>'
    return (
        f'<figure class="ff-tile ff-tile--new">{picture}<span class="ff-new-badge">New</span>'
        f'<figcaption><span class="ff-tile-name">{escape(name)}</span>'
        '<span class="ff-tile-meta">The piece you’re checking</span></figcaption></figure>'
    )


def new_item_html(result: dict, photo_uri: str | None = None) -> str:
    """Whether a new item goes with the wardrobe, and how to wear it."""
    text, modifier, icon = VERDICT[result["verdict"]]
    html = (
        f'<section class="ff-verdict {modifier}" aria-live="polite"><h2 class="ff-sr-only">Verdict</h2>'
        f'<p class="ff-verdict-label"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>{text}</p>'
        f'<p class="ff-verdict-item">{escape(result["name"])}</p>'
        f'<p class="ff-verdict-reason">{escape(result["reason"])}</p></section>'
    )
    if result["similar"]:
        html += (
            '<section class="ff-board ff-board--warn"><h3 class="ff-board-title">This closet already has something similar</h3>'
            '<p class="ff-board-why">Buying this adds less than it seems: these pieces already do the same job.</p>'
            f'{item_grid(result["similar"])}</section>'
        )
    if result["outfits"]:
        lead = _new_item_tile(result["name"], photo_uri)
        html += f'<h2 class="ff-section-title">Wear it with</h2>{outfits_html(result["outfits"], lead)}'
    return f'<div class="ff-results">{html}</div>'


def inspiration_html(result: dict) -> str:
    """Each piece of an inspiration photo next to the owned item that stands in for it."""
    rows = []
    for piece in result["pieces"]:
        if piece["match"]:
            tile = item_card(piece["match"])
            label = CLOSENESS_TEXT[piece["closeness"]]
            badge = f'<span class="ff-match ff-match--{piece["closeness"]}">{label}</span>'
        else:
            tile = _gap_tile("Nothing like it")
            badge = '<span class="ff-match ff-match--none">Not in this closet</span>'
        note = f'<p class="ff-board-why">{escape(piece["note"])}</p>' if piece["note"] else ""
        rows.append(
            f'<li class="ff-piece"><div class="ff-piece-tile">{tile}</div>'
            f'<div class="ff-piece-text"><p class="ff-piece-wanted">{escape(piece["wanted"])}</p>{badge}{note}</div></li>'
        )
    summary = f'<p class="ff-lede">{escape(result["summary"])}</p>' if result["summary"] else ""
    tip = (
        f'<div class="ff-note"><p class="ff-note-title">Styling tip</p><p>{escape(result["tip"])}</p></div>'
        if result["tip"] else ""
    )
    return f'<div class="ff-results"><h2 class="ff-sr-only">Matches from this closet</h2>{summary}<ul class="ff-pieces">{"".join(rows)}</ul>{tip}</div>'


# ── Page header and footer ────────────────────────────────────────────────────

HERO_PICKS = ["fp_22181", "fp_10728", "fp_14577", "fp_15505", "fp_16094"]


def hero_html(listings: list[dict]) -> str:
    """The masthead: what FitFindr does, beside a fan of real listings on hang tags."""
    by_id = {l["id"]: l for l in listings}
    fan = []
    for n, listing_id in enumerate(lid for lid in HERO_PICKS if lid in by_id):
        listing = by_id[listing_id]
        photo = _listing_photo(listing)
        if not photo:
            continue
        price = _price(listing.get("price"))
        fan.append(
            f'<li class="ff-fan-card" style="--i:{n}">'
            f'<img src="{photo}" alt="" width="384" height="512">'
            f'<span class="ff-tag"><span class="ff-tag-hole" aria-hidden="true"></span>{price}</span></li>'
        )
    count = len(listings)
    return f"""
<header class="ff-hero">
  <div class="ff-hero-top">
    <p class="ff-label">FitFindr</p>
    <p class="ff-demo-note">Demo shop: real photos, made-up prices</p>
  </div>
  <div class="ff-hero-body">
    <div class="ff-hero-text">
      <h1 class="ff-headline">Secondhand finds, styled with your own wardrobe.</h1>
      <p class="ff-hero-sub">Search {count} secondhand listings, then see what to wear them with, using clothes you already own.</p>
    </div>
    <ul class="ff-fan" aria-hidden="true">{"".join(fan)}</ul>
  </div>
</header>
"""


FOOTER = """
<footer class="ff-footer">
  <p>Product photos from the <a href="https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-dataset" target="_blank" rel="noopener">Fashion Product Images dataset</a> (Myntra catalog). Prices, sizes and sellers are made up for this demo.</p>
  <p>Photos you upload stay in your browser session and are deleted when you leave. They're sent to Google Gemini to be described.</p>
  <p><a href="https://github.com/LynbergJean/AI-fit-findr" target="_blank" rel="noopener">Source on GitHub</a></p>
</footer>
"""
