"""
scripts/build_catalog.py

Builds the demo catalog in data/listings.json from real product photos.

Source: the Fashion Product Images dataset (Param Aggarwal, Kaggle; photos from
the Myntra catalog), read from the Marqo/KAGL copy on Hugging Face, which is
listed as MIT. Only the photos we use are downloaded, through the Hugging Face
dataset API, and each is saved as a small JPEG in data/catalog/.

Each photo is described once by Gemini (title, colors, style tags, a short
listing description). Price, size, condition and platform are made up, since
the dataset has none: this is demo data for a secondhand shop, not real listings.

Every step is cached, so running it again only does what's missing:
    python scripts/build_catalog.py            # pick, download, tag, write
    python scripts/build_catalog.py --no-tag   # skip Gemini (titles from the dataset)

Needs GEMINI_API_KEY for tagging. Set CATALOG_MODEL to choose the model
(default gemini-3.5-flash-lite).
"""

import argparse
import io
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CATALOG_DIR = os.path.join(ROOT, "data", "catalog")
SOURCE_PATH = os.path.join(CATALOG_DIR, "source.json")
TAGS_PATH = os.path.join(CATALOG_DIR, "tags.json")
LISTINGS_PATH = os.path.join(ROOT, "data", "listings.json")

DATASET = "Marqo/KAGL"
API = "https://datasets-server.huggingface.co/filter"
SEED = 20261229
PHOTO_SIZE = (384, 512)  # 3:4, enough for 2x screens at card size

# dataset type -> (our category, how many)
QUOTAS = {
    "Tshirts": ("tops", 30), "Shirts": ("tops", 25), "Tops": ("tops", 25),
    "Sweatshirts": ("tops", 15), "Dresses": ("tops", 20),
    "Jeans": ("bottoms", 30), "Trousers": ("bottoms", 20), "Shorts": ("bottoms", 15),
    "Skirts": ("bottoms", 15), "Track Pants": ("bottoms", 5),
    "Jackets": ("outerwear", 35), "Sweaters": ("outerwear", 25), "Blazers": ("outerwear", 10),
    "Casual Shoes": ("shoes", 25), "Sports Shoes": ("shoes", 10), "Formal Shoes": ("shoes", 8),
    "Heels": ("shoes", 12), "Flats": ("shoes", 8), "Sandals": ("shoes", 7),
    "Handbags": ("accessories", 15), "Backpacks": ("accessories", 10), "Belts": ("accessories", 8),
    "Caps": ("accessories", 8), "Sunglasses": ("accessories", 8), "Wallets": ("accessories", 6),
    "Scarves": ("accessories", 5),
}
ADULT = {"Men", "Women", "Unisex"}

STYLE_VOCAB = [
    "vintage", "90s", "y2k", "retro", "streetwear", "grunge", "minimal", "classic", "preppy",
    "workwear", "athletic", "sporty", "boho", "cottagecore", "romantic", "feminine", "edgy",
    "formal", "business casual", "casual", "cozy", "layering", "earth tones", "statement",
    "denim", "summer", "menswear", "womenswear", "oversized", "everyday",
]


# ── Step 1: pick items ────────────────────────────────────────────────────────

def _api(params: dict, tries: int = 8) -> dict:
    """Call the Hugging Face dataset API, waiting out 'index is loading' replies."""
    url = API + "?" + urllib.parse.urlencode({"dataset": DATASET, "config": "default", "split": "data", **params})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=90) as response:
                data = json.load(response)
        except Exception as e:  # network hiccup
            data = {"error": str(e)}
        if "rows" in data:
            return data
        wait = 10 * (attempt + 1)
        print(f"  waiting {wait}s: {str(data.get('error'))[:70]}")
        time.sleep(wait)
    raise RuntimeError(f"Dataset API kept failing for {params}")


def pick_items() -> list[dict]:
    """Choose a spread of adult clothing per type, with photo links. Cached in source.json."""
    if os.path.exists(SOURCE_PATH):
        with open(SOURCE_PATH) as f:
            return json.load(f)
    rng = random.Random(SEED)
    chosen = []
    for kind, (category, quota) in QUOTAS.items():
        where = f"\"category3\"='{kind}'"
        total = _api({"where": where, "length": 1})["num_rows_total"]
        pool = []
        # three pages from different places, so one brand's run of products doesn't dominate
        for offset in sorted({rng.randrange(max(total - 100, 1)) for _ in range(3)}):
            for row in _api({"where": where, "offset": offset, "length": 100})["rows"]:
                r = row["row"]
                if r.get("gender") in ADULT and r.get("image", {}).get("src") and r.get("baseColour"):
                    pool.append({
                        "item_id": r["item_ID"], "type": kind, "category": category,
                        "gender": r["gender"], "base_colour": r["baseColour"], "usage": r.get("usage"),
                        "season": r.get("season"), "name": r.get("text"), "photo_url": r["image"]["src"],
                    })
        unique = list({p["item_id"]: p for p in pool}.values())
        picked = rng.sample(unique, min(quota, len(unique)))
        print(f"{kind}: {len(picked)} of {total}")
        chosen += picked
    os.makedirs(CATALOG_DIR, exist_ok=True)
    with open(SOURCE_PATH, "w") as f:
        json.dump(chosen, f, indent=1)
    return chosen


# ── Step 2: download photos ───────────────────────────────────────────────────

def photo_file(item_id) -> str:
    return os.path.join(CATALOG_DIR, f"{item_id}.jpg")


def download(item: dict) -> bool:
    path = photo_file(item["item_id"])
    if os.path.exists(path):
        return True
    if not item.get("photo_url"):
        print(f"  no link for {item['item_id']}: delete data/catalog/source.json to pick again")
        return False
    try:
        with urllib.request.urlopen(item["photo_url"], timeout=60) as response:
            photo = Image.open(io.BytesIO(response.read())).convert("RGB")
    except Exception as e:  # links expire; delete source.json to pick again with fresh ones
        print(f"  couldn't download {item['item_id']}: {e}")
        return False
    photo.thumbnail(PHOTO_SIZE)
    canvas = Image.new("RGB", PHOTO_SIZE, (255, 255, 255))  # pad to 3:4 on white, like the originals
    canvas.paste(photo, ((PHOTO_SIZE[0] - photo.width) // 2, (PHOTO_SIZE[1] - photo.height) // 2))
    canvas.save(path, "JPEG", quality=80, optimize=True, progressive=True)
    return True


# ── Step 3: describe each photo with Gemini ──────────────────────────────────

TAG_PROMPT = """You are writing a listing for a secondhand clothing shop. The photo shows one product.

Catalog details: {name}. Type: {type}. Main color: {colour}. Made for: {gender}. Usage: {usage}.
Condition to describe: {condition}.

Return JSON in exactly this shape:
{{"title": "...", "brand": "...", "colors": ["..."], "style_tags": ["..."], "description": "..."}}

Rules:
- title: how a reseller would name it, under 60 characters. Start with the brand if there is one, then the piece, then " — " and the color or a key detail. Example: "Roadster Denim Trucker Jacket — Light Wash".
- brand: the brand from the catalog details, or "" if none.
- colors: 1 to 3 plain color names for what you see, most dominant first (e.g. navy, white, olive, burgundy, heather grey).
- style_tags: 3 to 5 tags chosen only from this list: {vocab}.
- description: two short sentences in a reseller's voice. Describe what is visible (cut, fabric, pattern, details) and the condition. Don't invent flaws, measurements or materials you can't see."""

CONDITION_TEXT = {
    "excellent": "excellent, barely worn",
    "good": "good, light signs of wear",
    "fair": "fair, visible wear such as fading",
}


def describe(item: dict, condition: str) -> dict:
    from llm import ask_json  # imported here so --no-tag runs without a key

    photo = Image.open(photo_file(item["item_id"]))
    prompt = TAG_PROMPT.format(
        name=item["name"], type=item["type"], colour=item["base_colour"], gender=item["gender"],
        usage=item.get("usage") or "Casual", condition=CONDITION_TEXT[condition], vocab=", ".join(STYLE_VOCAB),
    )
    reply = ask_json([prompt, photo], temperature=0.4)
    tags = [t for t in reply.get("style_tags") or [] if t in STYLE_VOCAB][:5]
    colors = [str(c).strip().lower() for c in reply.get("colors") or [] if str(c).strip()][:3]
    title = str(reply.get("title") or "").strip()
    if not title or not reply.get("description"):
        raise ValueError("incomplete reply")
    return {
        "title": title[:80], "brand": str(reply.get("brand") or "").strip() or None,
        "colors": colors or [item["base_colour"].lower()], "style_tags": tags or ["casual"],
        "description": str(reply["description"]).strip(),
    }


def tag_all(items: list[dict], conditions: dict) -> dict:
    tags = {}
    if os.path.exists(TAGS_PATH):
        with open(TAGS_PATH) as f:
            tags = json.load(f)
    todo = [i for i in items if str(i["item_id"]) not in tags and os.path.exists(photo_file(i["item_id"]))]
    print(f"Describing {len(todo)} photos with {os.environ.get('GEMINI_MODEL')}…")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(describe, i, conditions[i["item_id"]]): i for i in todo}
        for n, future in enumerate(as_completed(futures), 1):
            item = futures[future]
            try:
                tags[str(item["item_id"])] = future.result()
            except Exception as e:
                print(f"  skipped {item['item_id']}: {e}")
            if n % 25 == 0:
                print(f"  {n}/{len(todo)}")
                with open(TAGS_PATH, "w") as f:
                    json.dump(tags, f, indent=1)
    with open(TAGS_PATH, "w") as f:
        json.dump(tags, f, indent=1)
    return tags


# ── Made-up shop details ──────────────────────────────────────────────────────

PRICE_RANGE = {"tops": (10, 34), "bottoms": (14, 42), "outerwear": (24, 78), "shoes": (18, 64), "accessories": (8, 36)}
CONDITION_FACTOR = {"excellent": 1.15, "good": 1.0, "fair": 0.7}


def shop_details(item: dict) -> dict:
    """Price, size, condition and platform. Invented, but steady: the same item always gets the same."""
    rng = random.Random(f"{SEED}-{item['item_id']}")
    condition = rng.choices(["excellent", "good", "fair"], weights=[5, 4, 1])[0]
    low, high = PRICE_RANGE[item["category"]]
    if item["type"] == "Dresses":
        low, high = 18, 48
    price = max(6, round(rng.uniform(low, high) * CONDITION_FACTOR[condition]))
    women = item["gender"] == "Women"
    kind = item["type"]
    if item["category"] == "shoes":
        size = f"US {rng.choice([6, 6.5, 7, 7.5, 8, 8.5, 9, 10] if women else [8, 8.5, 9, 9.5, 10, 10.5, 11, 12])}".replace(".0", "")
    elif kind in ("Jeans", "Trousers"):
        size = f"W{rng.choice([25, 26, 27, 28, 29, 30] if women else [28, 30, 31, 32, 33, 34, 36])} L{rng.choice([30, 32])}"
    elif item["category"] == "accessories":
        size = rng.choice(["S", "M", "L"]) if kind == "Belts" else "One Size"
    else:
        size = rng.choice(["XS", "S", "M", "L", "XL"] if women else ["S", "M", "L", "XL", "XXL"])
    platform = rng.choices(["depop", "poshmark", "thredUp"], weights=[4, 3, 3])[0]
    return {"condition": condition, "price": float(price), "size": size, "platform": platform}


# ── Write listings.json ───────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--no-tag", action="store_true", help="don't call Gemini; use the dataset's own names")
    args = parser.parse_args()

    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
    os.environ["GEMINI_MODEL"] = os.environ.get("CATALOG_MODEL", "gemini-3.5-flash-lite")

    items = pick_items()
    print(f"{len(items)} items picked. Downloading photos…")
    with ThreadPoolExecutor(max_workers=8) as pool:
        ok = list(pool.map(download, items))
    items = [i for i, good in zip(items, ok) if good]
    print(f"{len(items)} photos ready")
    # The photo links are signed and expire within hours: don't keep them
    with open(SOURCE_PATH, "w") as f:
        json.dump([{k: v for k, v in i.items() if k != "photo_url"} for i in items], f, indent=1)

    details = {i["item_id"]: shop_details(i) for i in items}
    if args.no_tag:
        tags = {}
        if os.path.exists(TAGS_PATH):  # still use descriptions made earlier
            with open(TAGS_PATH) as f:
                tags = json.load(f)
    else:
        tags = tag_all(items, {k: v["condition"] for k, v in details.items()})

    # Photos used by the example wardrobe stay out of the shop: you'd be offered your own clothes
    with open(os.path.join(ROOT, "data", "wardrobe_schema.json")) as f:
        in_wardrobe = {i.get("image") for i in json.load(f)["example_wardrobe"]["items"]}

    listings = []
    for item in items:
        if f"catalog/{item['item_id']}.jpg" in in_wardrobe:
            continue
        tag = tags.get(str(item["item_id"]))
        if tag is None and not args.no_tag:
            continue  # untagged: leave it out rather than show a bare dataset name
        tag = tag or {
            "title": item["name"], "brand": None, "colors": [item["base_colour"].lower()],
            "style_tags": ["casual"], "description": item["name"] + ".",
        }
        style_tags = tag["style_tags"]
        if item["type"] == "Dresses" and "dress" not in tag["title"].lower():
            tag["title"] += " (dress)"
        listings.append({
            "id": f"fp_{item['item_id']}",
            "title": tag["title"],
            "description": tag["description"],
            "category": item["category"],
            "style_tags": style_tags,
            "size": details[item["item_id"]]["size"],
            "condition": details[item["item_id"]]["condition"],
            "price": details[item["item_id"]]["price"],
            "colors": tag["colors"],
            "brand": tag["brand"],
            "platform": details[item["item_id"]]["platform"],
            "image": f"catalog/{item['item_id']}.jpg",
            "source_id": item["item_id"],
        })
    listings.sort(key=lambda l: l["id"])
    with open(LISTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(listings, f, indent=2, ensure_ascii=False)
    print(f"Wrote {len(listings)} listings to {os.path.relpath(LISTINGS_PATH, ROOT)}")


if __name__ == "__main__":
    main()
