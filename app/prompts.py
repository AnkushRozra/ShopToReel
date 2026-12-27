"""Prompt templates and the rule-based fallbacks used when no Gemini key is set."""
import re

NO_TEXT = "No text, no labels, no price tags, no logos, no watermark."

# key -> label, default post title, scene description, spots (wall spots first, then surface spots)
THEMES = {
    "living": ("Living room", "Living Room Decor",
               "a warm, cozy, aesthetic Indian living room: plain beige wall, wooden sideboard with rattan cane doors, "
               "sheer cream curtain, areca palm, brown leather bean bag with knit throw, round marble coffee table with a "
               "lit candle, jute rug, golden-hour sunlight"),
    "bedroom": ("Bedroom", "Bedroom Makeover",
                "a calm, aesthetic Indian bedroom: plain warm-white wall, wooden bed with linen bedding and cushions, "
                "rattan bedside table, soft lamp glow, sheer curtain, potted plant, morning sunlight"),
    "pooja": ("Pooja room / mandir", "Pooja Room Finds",
              "a serene Indian pooja room: carved wooden mandir shelf against a plain cream wall, brass diyas, marigold "
              "garlands, rangoli on the floor, soft warm lamp light"),
    "kitchen": ("Kitchen", "Kitchen Finds",
                "a bright, modern Indian kitchen: white tiled backsplash, wooden open shelves, light countertop, "
                "brass and steel accents, a small herb plant, soft daylight from a window"),
    "dining": ("Dining", "Dining Table Styling",
               "an elegant Indian dining area: solid wood dining table with a linen runner, cane chairs, pendant lamp, "
               "plain beige wall, soft evening light"),
    "balcony": ("Balcony", "Balcony Makeover",
                "a cozy Indian apartment balcony: plants in terracotta pots, a small cane chair, string lights, "
                "plain textured wall, warm sunset light"),
    "kids": ("Kids room", "Kids Room Finds",
             "a cheerful kids room: pastel wall, small wooden shelf, play rug, soft toys, bright daylight"),
    "office": ("Work desk", "Desk Setup Finds",
               "a minimal home work desk: wooden desk against a plain light wall, laptop, desk lamp, small plant, "
               "soft daylight"),
    "flatlay": ("Fashion / flat-lay", "Style Finds",
                "a top-down styled flat-lay on cream linen fabric with soft natural shadows, a few dried flowers and "
                "neutral props, even soft daylight"),
}

WALL_WORDS = ("wall", "clock", "frame", "painting", "art", "mirror", "hanging", "poster", "shelf", "sconce",
              "tapestry", "toran", "plate", "mural", "sticker", "decal", "hook")
WALL_SPOTS = [("hung on the wall, upper left", (0.22, 0.34)), ("hung on the wall, upper center", (0.52, 0.30)),
              ("hung on the wall, upper right", (0.82, 0.32))]
SURFACE_SPOTS = [("on the sideboard / table, right side", (0.70, 0.60)), ("on the coffee table, lower center", (0.48, 0.76)),
                 ("on the floor or a low stool, lower left", (0.20, 0.74)), ("on a side table, middle left", (0.24, 0.55)),
                 ("on a shelf, middle right", (0.80, 0.48))]
FLATLAY_SPOTS = [("top left", (0.28, 0.30)), ("top right", (0.72, 0.30)), ("middle", (0.50, 0.53)),
                 ("bottom left", (0.28, 0.76)), ("bottom right", (0.72, 0.76)), ("middle left", (0.22, 0.53))]

GRID_NAMES = {1: ["image"], 2: ["left", "right"], 3: ["left", "middle", "right"],
              4: ["top-left", "top-right", "bottom-left", "bottom-right"],
              5: ["top-left", "top-right", "middle-left", "middle-right", "bottom-left"],
              6: ["top-left", "top-right", "middle-left", "middle-right", "bottom-left", "bottom-right"]}

DROP = re.compile(r"\b(for|with|and|of|the|a|an|in|on|to|home|decor|decoration|decorative|premium|stylish|beautiful|"
                  r"new|latest|trendy|attractive|elegant|pack|pcs|set|combo|piece|pieces|living|room|gift|gifting)\b", re.I)


def short_name(name: str) -> str:
    """'Railway Wall Clock For Home Decor' -> 'Railway Wall Clock'. Two lines if long."""
    base = re.split(r"[|(\[,\-–:]", name)[0]
    words = [w for w in re.sub(r"\s+", " ", base).strip().split(" ") if w]
    kept = [w for w in words if not DROP.fullmatch(w) and not w.isdigit() and w.lower() != "handmade"] or words
    text = " ".join(kept[:4]).title()
    if len(text) > 20 and " " in text:
        ws = text.split(" ")
        cut = max(1, len(ws) // 2)
        text = " ".join(ws[:cut]) + "\n" + " ".join(ws[cut:])
    return text


def placements(products: list[dict], theme: str) -> list[tuple[str, tuple[float, float]]]:
    """Rule-based spot per product: wall items on the wall, others on surfaces."""
    if theme == "flatlay":
        return FLATLAY_SPOTS[:len(products)]
    walls, surfaces, out = list(WALL_SPOTS), list(SURFACE_SPOTS), []
    for p in products:
        is_wall = any(w in p["name"].lower() for w in WALL_WORDS)
        pool = walls if (is_wall and walls) else (surfaces or walls)
        out.append(pool.pop(0))
    return out


def post_prompt(products: list[dict], theme: str, places: list[str], notes: str) -> str:
    _, _, scene = THEMES.get(theme, THEMES["living"])
    n = len(products)
    names = [p["short_name"].replace("\n", " ") for p in products]
    if n <= 3:
        refs = " ".join(f"Image {i + 1} shows the {nm}." for i, nm in enumerate(names))
    else:
        cells = GRID_NAMES[n]
        refs = f"Image 1 is a grid of {n} product photos: " + "; ".join(
            f"{cells[i]}: the {nm}" for i, nm in enumerate(names)) + "."
    items = "; ".join(f"the {nm} {pl}" for nm, pl in zip(names, places))
    view = "top-down flat-lay photograph" if theme == "flatlay" else "interior photograph, eye-level wide shot"
    return (f"Photorealistic {view} of {scene}, vertical 4:5 Instagram composition. {refs} "
            f"Place every product in the scene, each one exactly identical to its reference photo (same shape, colours, "
            f"material, pattern and proportions), at a realistic size: {items}. Each product appears exactly once and "
            f"is clearly visible. {notes.strip()} Keep a plain empty area at the very top for a title. Magazine-quality "
            f"styling, soft natural shadows, sharp focus. {NO_TEXT}")


def caption_fallback(title: str, products: list[dict], hashtags: str) -> str:
    lines = "\n".join(f"{i + 1}. {(p.get('short_name') or p['name']).replace(chr(10), ' ')} – ₹{_price(p['price'])}"
                      for i, p in enumerate(products))
    return (f"{title} under budget ✨🏡\n\n{lines}\n\nComment \"LINK\" and we'll send it to you 💌\n"
            f"Save this post for later 📌\n\n{hashtags}")


def _price(v) -> str:
    return "" if v is None else f"{v:,.0f}"


# ---- reels: each type is a list of shots; each shot = a first-frame prompt (Qwen, from the product photo)
# and a motion prompt (Wan, 5 s). {p} = product name, {s} = setting.
REEL_TYPES = {
    "unboxing": ("Unboxing", "a wooden table in an ordinary Indian home", [
        {"frame": "Close-up of a pair of hands opening a plain kraft cardboard box on {s}; inside the box, in white "
                  "tissue paper, is the {p} from image 1, exactly identical to image 1.",
         "motion": "The hands fold back the tissue paper and lift the {p} out of the box toward the camera.",
         "people": True},
        {"frame": "Close-up of two hands holding the {p} from image 1, exactly identical to image 1, showing it to "
                  "the camera above the open box on {s}.",
         "motion": "The hands turn the {p} to show its details and finish.", "people": True},
        {"frame": "The {p} from image 1, exactly identical to image 1, placed where it belongs in an ordinary, "
                  "lived-in Indian home.",
         "motion": "The phone camera moves a little closer to the {p}.", "people": False},
    ]),
    "placing": ("Placing it in the home", "an ordinary, lived-in Indian living room", [
        {"frame": "A hand holding the {p} from image 1, exactly identical to image 1, just above its spot in {s}, "
                  "about to place it.",
         "motion": "The hand places the {p} in its spot, adjusts it slightly and moves out of frame.", "people": True},
        {"frame": "Closer view of the {p} from image 1, exactly identical to image 1, in its spot in {s}, "
                  "seen from a slightly different angle.",
         "motion": "The phone camera moves slowly sideways around the {p}.", "people": False},
    ]),
    "using": ("Using it", "an ordinary Indian home", [
        {"frame": "A young Indian woman using the {p} from image 1, exactly identical to image 1, in {s}, "
                  "candid, mid-action.",
         "motion": "She uses the {p} naturally with one simple continuous action.", "people": True},
        {"frame": "Close-up of the {p} from image 1, exactly identical to image 1, in use in {s}.",
         "motion": "The phone camera moves a little closer to the {p} in use.", "people": True},
    ]),
    "wearing": ("Wearing it", "a bedroom with a plain wall and a mirror", [
        {"frame": "A young Indian woman wearing the {p} from image 1, exactly identical to image 1, in {s}, "
                  "full view of the {p}.",
         "motion": "She turns and poses naturally to show the {p}; the fabric moves naturally.", "people": True},
        {"frame": "Close-up of the {p} from image 1, exactly identical to image 1, worn by the same woman, "
                  "showing its details.",
         "motion": "She moves slightly; the phone camera moves closer to the details of the {p}.", "people": True},
    ]),
    "showcase": ("Product showcase", "a plain table by a window", [
        {"frame": "The {p} from image 1, exactly identical to image 1, standing on {s}.",
         "motion": "The phone camera moves slowly around the {p}.", "people": False},
        {"frame": "The {p} from image 1, exactly identical to image 1, in an ordinary, lived-in Indian home.",
         "motion": "The phone camera moves a little closer to the {p}.", "people": False},
    ]),
}

# How the reel looks. "real" = shot on a phone in a real home (the default); "studio" = polished ad.
LOOKS = {
    "real": ("Candid photo taken on a smartphone in real, lived-in everyday surroundings with ordinary objects "
             "and a little clutter, natural daylight, neutral white balance, true-to-life colours, natural textures and "
             "small imperfections, realistic proportions, not staged, not a 3D render. Vertical 9:16.",
             "Filmed handheld on a phone at real-time speed: slight natural camera shake, natural motion blur, "
             "realistic physics, ordinary room light. Not slow motion, not cinematic."),
    "studio": ("Polished commercial product photo, clean styled set, soft even studio light, vertical 9:16.",
               "Smooth, steady camera, slow and premium commercial look, soft light."),
}
EMPTY_ROOM = "The room is empty and still; only the camera moves."

# The same looks for 4:5 feed posts
POST_LOOKS = {
    "real": ("Candid, realistic smartphone photo, natural daylight, neutral white balance, true-to-life colours, "
             "natural textures and small imperfections, realistic proportions and scale, not a 3D render."),
    "studio": "Magazine-quality styling, soft natural shadows, sharp focus.",
}

# When the AI brain can't be reached: which reel type suits a product category
CATEGORY_REEL = {"skincare": "using", "haircare": "using", "makeup": "using", "fragrance": "using",
                 "jewellery": "wearing", "watch": "wearing", "apparel": "wearing", "footwear": "wearing",
                 "bag": "wearing", "accessory": "wearing", "furniture": "placing", "decor": "placing",
                 "lighting": "placing", "bedding": "placing", "storage": "placing", "plant": "placing",
                 "pooja": "placing", "kitchen": "using", "dining": "placing", "bath": "using"}


def style_shot(frame: str, motion: str, look: str, people: bool) -> dict:
    """Adds the look, the no-text rule and the people rule to a shot (template or Gemini-written)."""
    f_look, m_look = LOOKS.get(look, LOOKS["real"])
    return {"frame": f"{_end(frame)} {f_look} {NO_TEXT}",
            "motion": f"{_end(motion)} {m_look}" + ("" if people else f" {EMPTY_ROOM}"), "people": people}


def _end(text: str) -> str:
    """A sentence ends with punctuation before the next part is added."""
    t = text.strip()
    return t if t[-1:] in ".!?" else t + "."


def reel_shots(reel_type: str, product_name: str, setting: str) -> list[dict]:
    """The reel type's shots for this product, without look (style_shot adds it)."""
    _, default_setting, shots = REEL_TYPES[reel_type]
    s = setting.strip() or default_setting
    return [{"frame": sh["frame"].format(p=product_name, s=s), "motion": sh["motion"].format(p=product_name, s=s),
             "people": sh["people"]} for sh in shots]
