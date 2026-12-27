"""The AI brain. By default it is an open vision-language model running on the user's own Modal GPU (see
catalog.py for the models); Gemini (a free key from aistudio.google.com) is an optional alternative.

Everything else in the app goes through ask(); nothing calls a provider directly. Every answer that the app parses
is requested with a JSON schema (the Modal brain enforces it), so plans and checks always have the expected fields.
"""
import base64
import io
import json
from pathlib import Path

import httpx
from PIL import Image

from . import db
from .db import get_setting

GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM = ("You are the creative director and quality checker of a small Indian Instagram shop page. You look at "
          "product photos carefully and describe only what you actually see. You always answer in the requested format.")


def provider() -> str:
    """"modal" (the brain on the user's Modal GPU) or "gemini"."""
    p = get_setting("ai_provider", "modal")
    return "gemini" if p == "gemini" and get_setting("gemini_key") else "modal"


def enabled() -> bool:
    """The brain is always on: the Modal brain needs no key. A failed call falls back to templates."""
    return True


def _jpeg(p: Path | bytes, max_side: int) -> bytes:
    im = Image.open(io.BytesIO(p) if isinstance(p, bytes) else p).convert("RGB")
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def ask(prompt: str, images: list = (), schema: dict | None = None, as_json: bool = True, system: str = SYSTEM,
        max_side: int = 1024, max_tokens: int = 2048, temperature: float = 0.4, item_id: str | None = None):
    """One question to the brain, with optional images (paths or bytes). Returns parsed JSON (or text).
    The GPU cost is added to item_id when given."""
    imgs = [_jpeg(p, max_side) for p in images]
    for attempt in range(2):          # one retry if the answer comes back cut off or malformed
        if provider() == "gemini":
            text = _gemini(system, prompt, imgs, schema, as_json, temperature)
        else:
            from . import studio
            r = studio.brain_chat(system, prompt, imgs, schema if as_json else None, max_tokens, temperature)
            if item_id:
                db.add_cost(item_id, r["usd"])
            text = r["text"]
        if not as_json:
            return text.strip()
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[1] if "\n" in text else text
        try:
            return json.loads(text)
        except ValueError:
            if attempt:
                raise
            temperature = min(temperature, 0.2)


def _gemini(system: str, prompt: str, imgs: list[bytes], schema: dict | None, as_json: bool, temperature: float) -> str:
    key, model = get_setting("gemini_key"), get_setting("gemini_model", "gemini-flash-latest")
    parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}} for b in imgs]
    parts.append({"text": prompt})
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"parts": parts}],
            "generationConfig": {"temperature": temperature}}
    if as_json:
        body["generationConfig"]["responseMimeType"] = "application/json"
        if schema:
            body["generationConfig"]["responseJsonSchema"] = schema
    r = httpx.post(GEMINI_API.format(model=model), headers={"x-goog-api-key": key}, json=body, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:300]}")
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])


def test() -> str:
    r = ask("Reply with the JSON {\"ok\": true}.", schema={"type": "object", "properties": {"ok": {"type": "boolean"}},
                                                           "required": ["ok"]}, max_tokens=20)
    return "ok" if r.get("ok") else str(r)


# ---------------------------------------------------------------- product analysis

CATEGORIES = ["skincare", "haircare", "makeup", "fragrance", "jewellery", "watch", "apparel", "footwear", "bag",
              "accessory", "furniture", "decor", "lighting", "kitchen", "dining", "bedding", "bath", "storage",
              "electronics", "toy", "stationery", "fitness", "pet", "plant", "pooja", "other"]
HUMAN = ["none", "hands", "face", "lips", "eyes", "hair", "neck", "ears", "wrist", "fingers", "full body", "feet", "lap"]

ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "what_it_is": {"type": "string", "description": "short plain noun phrase of at most 10 words, e.g. 'gold geometric metal tea-light holder'"},
        "material_colour": {"type": "string"},
        "scale": {"type": "string", "enum": ["tiny", "handheld", "tabletop", "floor", "wall", "wearable", "large furniture"]},
        "size_hint": {"type": "string", "description": "rough real size, e.g. '30 cm tall'"},
        "usage": {"type": "string", "description": "how a person actually uses it, one short sentence"},
        "human": {"type": "string", "enum": HUMAN, "description": "which part of a person should appear with it, 'none' if no person is needed"},
        "where_it_belongs": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4},
        "key_features": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 5},
        "best_shots": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4,
                       "description": "the most convincing ways to show it in a photo or short video"},
        "avoid": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
        "audience": {"type": "string"},
        "best_photo_index": {"type": "integer", "description": "0-based index of the clearest, cleanest product photo"},
        "photo_has_text_or_watermark": {"type": "boolean"},
    },
    "required": ["category", "what_it_is", "material_colour", "scale", "size_hint", "usage", "human",
                 "where_it_belongs", "key_features", "best_shots", "avoid", "audience", "best_photo_index",
                 "photo_has_text_or_watermark"],
}


def analyze_product(name: str, price, photos: list[Path], item_id: str | None = None) -> dict:
    res = ask(
        f"Product title from the shop: {name!r} (price: {price if price is not None else 'unknown'}).\n"
        f"There are {len(photos)} photo(s) of it attached, in order (index 0 first). Shop titles are often stuffed "
        "with keywords, so trust the photos over the title. Analyse the product for making realistic Instagram posts "
        "and reels: what exactly it is, how big it really is, how people use it, whether a person (and which body "
        "part) should appear with it, where it naturally belongs in an Indian home or lifestyle, and the shots that "
        "would sell it best. Keep every field short (what_it_is at most 10 words). 'avoid' = things a picture of it must not do (e.g. 'do not show it opened', 'no person "
        "needed'). Pick the photo with the plainest background and no text as best_photo_index.",
        photos[:4], ANALYSIS_SCHEMA, max_side=896, max_tokens=900, temperature=0.2, item_id=item_id)
    res["best_photo_index"] = max(0, min(len(photos) - 1, int(res.get("best_photo_index") or 0)))
    return res


# ---------------------------------------------------------------- checks and helpers

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "product_visible": {"type": "boolean"},
        "product_matches": {"type": "boolean", "description": "same shape, colour, pattern and proportions as the reference"},
        "product_issue": {"type": "string"},
        "extra_copies": {"type": "boolean", "description": "the product, or a near copy of it, appears more than once"},
        "text_or_watermark": {"type": "boolean", "description": "any readable text, logo or watermark added in the scene"},
        "unexpected_people": {"type": "boolean"},
        "anatomy_problem": {"type": "boolean", "description": "extra or melted fingers, broken hands, distorted face"},
        "looks_fake": {"type": "boolean", "description": "obviously CGI, plastic or impossible physics (floating objects)"},
        "verdict": {"type": "string", "enum": ["ok", "redo"]},
        "reason": {"type": "string"},
    },
    "required": ["product_visible", "product_matches", "product_issue", "extra_copies", "text_or_watermark",
                 "unexpected_people", "anatomy_problem", "looks_fake", "verdict", "reason"],
}


def review_frame(frame: Path, product_photos: list[Path], what: str, people_expected: bool,
                 item_id: str | None = None) -> dict:
    """Checks a generated image against the product photo(s) before money is spent on animating it."""
    refs = len(product_photos)
    res = ask(
        f"The LAST image is a generated photo for an Instagram post. The first {refs} image(s) are the real product "
        f"photo(s) of: {what}.\nCheck the generated photo strictly: is the product there and does it match the "
        f"reference (shape, colour, pattern, proportions; small lighting differences are fine)? Any extra copies, "
        f"readable text, logos or watermarks, broken hands or faces, or obviously fake physics? Look closely at the "
        f"corners and edges for small watermark text or ID numbers copied from a product photo (e.g. 's-26397'); "
        f"text printed on the product itself or on a book cover is fine. "
        f"People are {'expected' if people_expected else 'NOT expected'} in this shot. "
        "verdict = 'redo' only for problems a viewer would notice; otherwise 'ok'.",
        [*product_photos, frame], REVIEW_SCHEMA, max_side=1024, max_tokens=400, temperature=0.0, item_id=item_id)
    return res


EDGE_SCHEMA = {"type": "object", "properties": {"text_seen": {"type": "string"}, "watermark": {"type": "boolean"}},
               "required": ["text_seen", "watermark"]}


def edge_text(image: Path, item_id: str | None = None) -> dict:
    """Image models sometimes copy a tiny watermark or ID from a product photo into a corner, too small for the
    general check. This looks at the top and bottom strips at full resolution."""
    im = Image.open(image).convert("RGB")
    w, h = im.size
    t = max(48, int(h * 0.09))
    out = Image.new("RGB", (w, t * 2 + 12), "white")
    out.paste(im.crop((0, 0, w, t)), (0, 0))
    out.paste(im.crop((0, h - t, w, h)), (0, t + 12))
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return ask("These are the top and bottom edge strips of a generated product photo. Write any letters or numbers "
               "you can read in text_seen. watermark = true if there is a watermark, ID number, username or website "
               "text (not text printed on a product or a book).",
               [buf.getvalue()], EDGE_SCHEMA, max_side=1600, max_tokens=120, temperature=0.0, item_id=item_id)


def locate(scene: Path, names: list[str], item_id: str | None = None) -> list[list[float] | None]:
    """Bounding box per product in the scene, normalized [x0, y0, x1, y1] (0-1), or None if not found.
    One fixed key per product (p1, p2, ...) so a box can't be matched to the wrong product."""
    gem = provider() == "gemini"
    key = "box_2d" if gem else "bbox_2d"
    order = "[ymin, xmin, ymax, xmax]" if gem else "[x1, y1, x2, y2]"
    box = {"type": "object", "properties": {
        "found": {"type": "boolean"},
        key: {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}},
        "required": ["found", key]}
    keys = [f"p{i + 1}" for i in range(len(names))]
    schema = {"type": "object", "properties": {k: {**box, "description": n} for k, n in zip(keys, names)},
              "required": keys}
    lines = "\n".join(f"{k}: {n}" for k, n in zip(keys, names))
    res = ask(f"Find each of these products in the image. For each key, give {key} as {order} of THAT product, "
              f"with coordinates normalized to 0-1000, and found=false if it is not visible.\n{lines}",
              [scene], schema, max_side=1024, max_tokens=700, temperature=0.0, item_id=item_id)
    boxes: list[list[float] | None] = [None] * len(names)
    for i, k in enumerate(keys):
        r = res.get(k) if isinstance(res, dict) else None
        try:
            if not r or not r.get("found", True):
                continue
            a, b, c, d = (float(v) / 1000 for v in r[key])
            x0, y0, x1, y1 = (b, a, d, c) if gem else (a, b, c, d)
            if x1 > x0 and y1 > y0:
                boxes[i] = [x0, y0, x1, y1]
        except (KeyError, TypeError, ValueError):
            continue
    return boxes


def caption(kind: str, products: list[dict], title: str, hashtags: str, extra: str = "",
            item_id: str | None = None) -> str:
    lines = "\n".join(
        f"- {p.get('short_name') or p['name']}: Rs {p['price']}"
        + (f" ({p['analysis'].get('what_it_is')}; features: {', '.join(p['analysis'].get('key_features', [])[:3])})"
           if p.get("analysis") else "")
        for p in products)
    return ask(
        f"Write an Instagram caption for a {kind} titled '{title}' showing these products:\n{lines}\n{extra}\n"
        "Style: warm, short, Indian shopping-finds page, mention one real benefit per product. Hook line with 1-2 "
        "emoji, then each product on its own line with a number and ₹ price, then a call to action (comment 'LINK' "
        f"or check the link in bio), then these hashtags on the last line: {hashtags}. Plain text only, no markdown.",
        as_json=False, max_tokens=500, temperature=0.7, item_id=item_id)
