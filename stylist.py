"""
stylist.py

Styling ideas built only from clothes the user owns.

Wardrobe items are numbered in each prompt and the model answers with those
numbers, so every suggestion can be checked against the real wardrobe.
"""

from PIL import Image

from llm import LLMError, ask_json

VERDICTS = ("great", "okay", "poor")

OUTFIT_JSON = '{"title": "short name for the look", "items": [item numbers], "why": "one or two short sentences"}'


def _numbered(items: list[dict]) -> str:
    lines = []
    for number, item in enumerate(items, start=1):
        details = [item["category"], "colors: " + ", ".join(item.get("colors") or ["unknown"])]
        if item.get("style_tags"):
            details.append("style: " + ", ".join(item["style_tags"]))
        if item.get("notes"):
            details.append(item["notes"])
        lines.append(f"{number}. {item['name']} ({'; '.join(details)})")
    return "\n".join(lines)


def _pick(items: list[dict], numbers) -> list[dict]:
    """Turn the model's item numbers into items, dropping repeats and numbers that don't exist."""
    picked = []
    for number in numbers if isinstance(numbers, list) else []:
        try:
            index = int(number) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(items) and items[index] not in picked:
            picked.append(items[index])
    return picked


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _outfits(items: list[dict], raw, min_items: int) -> list[dict]:
    outfits = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        picked = _pick(items, entry.get("items"))
        if len(picked) >= min_items:
            outfits.append({
                "title": _text(entry.get("title")) or f"Outfit {len(outfits) + 1}",
                "items": picked,
                "why": _text(entry.get("why")),
            })
    return outfits


def _owned_items(wardrobe: dict) -> list[dict]:
    items = wardrobe.get("items") or []
    if not items:
        raise ValueError("Your wardrobe is empty. Add some photos in the My wardrobe tab first.")
    return items


def outfits_for_occasion(wardrobe: dict, occasion: str) -> dict:
    """
    Up to three outfits for an occasion, using only owned clothes.

    Returns {"outfits": [{"title", "items", "why"}], "missing": str}, where
    "missing" names a gap in the wardrobe for this occasion, or is empty.
    """
    items = _owned_items(wardrobe)
    if not occasion.strip():
        raise ValueError("Say what the occasion is.")

    reply = ask_json([f"""You are a personal stylist. Put together up to 3 different outfits for this occasion:
{occasion.strip()}

Use only clothes from this wardrobe:
{_numbered(items)}

Return JSON in exactly this shape:
{{"outfits": [{OUTFIT_JSON}], "missing": "..."}}

Rules:
- Each outfit must be wearable as a whole: a top and bottom (or a dress or jumpsuit), plus shoes if there are any.
- Respect the dress code, weather and setting the occasion implies.
- Give fewer outfits rather than unsuitable ones.
- "missing" is one short sentence on what the wardrobe lacks for this occasion, or "" if nothing."""])

    result = {
        "outfits": _outfits(items, reply.get("outfits"), min_items=2),
        "missing": _text(reply.get("missing")),
    }
    if not result["outfits"] and not result["missing"]:
        raise LLMError("No outfit came back for that. Try describing the occasion differently.")
    return result


def check_new_item(wardrobe: dict, photo: Image.Image | None = None, description: str = "") -> dict:
    """
    Judge how well an item the user might buy goes with what they own.

    Returns {"name", "verdict", "reason", "outfits", "similar"}. "verdict" is one
    of VERDICTS, each outfit lists the owned clothes to wear with the new item,
    and "similar" lists owned items that already do the same job.
    """
    items = _owned_items(wardrobe)
    description = description.strip()
    if photo is None and not description:
        raise ValueError("Add a photo of the item, or describe it.")

    if photo is not None:
        new_item = "The new item is in the attached photo."
        if description:
            new_item += f" The user says about it: {description}"
        else:
            new_item += " If the photo shows several pieces, judge the most prominent one."
    else:
        new_item = f"The new item: {description}"

    prompt = f"""You are an honest personal stylist. The user is thinking of buying something and wants to know if it goes with the clothes they own.
{new_item}

Their wardrobe:
{_numbered(items)}

Return JSON in exactly this shape:
{{"name": "short description of the new item", "verdict": "great, okay or poor", "reason": "one or two short sentences", "outfits": [{OUTFIT_JSON}], "similar": [item numbers]}}

Rules:
- "great" means it makes several good outfits with this wardrobe, "okay" means one or two, "poor" means it is hard to wear with these clothes.
- Don't talk the user into buying it. Judge only how it works with this wardrobe.
- "outfits" has up to 3 looks. "items" lists only the wardrobe numbers to wear with the new item.
- "similar" lists wardrobe items so close to the new item that buying it adds little. Use [] if none."""

    reply = ask_json([prompt] if photo is None else [prompt, photo])
    verdict = _text(reply.get("verdict")).lower()
    if verdict not in VERDICTS:
        raise LLMError("Gemini didn't return a usable answer. Please try again.")
    return {
        "name": _text(reply.get("name")) or description or "This item",
        "verdict": verdict,
        "reason": _text(reply.get("reason")),
        "outfits": _outfits(items, reply.get("outfits"), min_items=1),
        "similar": _pick(items, reply.get("similar")),
    }
