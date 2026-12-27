"""The AI creative planner: turns product analyses + the user's choices into a scene or shot plan and the final
image / video prompts. One structured call per job: the schema makes the brain decide the concept first (how this
product is best shown, with or without a person, where), then write prompts that follow the prompt guide.

The app then adds the look (Real / Polished), the no-text rule and the empty-room rule itself, and checks that every
image prompt locks the product to its reference photo. If the brain can't be reached, the rule-based templates in
prompts.py are used and the plan says so.
"""
import re
from pathlib import Path

from . import ai
from .prompts import (_end, CATEGORY_REEL, GRID_NAMES, LOOKS, NO_TEXT, POST_LOOKS, REEL_TYPES, THEMES, placements,
                      post_prompt, reel_shots, style_shot)

PROMPT_GUIDE = """How to write the prompts (they go to an image-editing model and an image-to-video model):
- Image prompts: describe one concrete, believable photo. Refer to a product ONLY as "the <what it is> from image N,
  exactly identical to image N" so the model copies it faithfully. Give it its real size relative to hands, furniture
  or the body. Say where it is and what is around it. Say who is in the frame and what they are doing, or that it
  stands on its own.
- Show the product the way it is really used: skincare/makeup = a close-up of hands or a face applying it, or a
  bathroom/dressing-table shelf; jewellery/watches = worn on the right body part with a close framing; apparel/
  footwear/bags = worn or carried by a person; furniture/decor/lighting = placed in the room and spot where it
  belongs; kitchen items = in use on a kitchen counter. Follow the analysis ('human', 'where_it_belongs', 'avoid').
- If a person appears in more than one shot, describe the SAME person in the same words every time (age, hair,
  clothing), so they stay consistent. Indian people unless the product says otherwise.
- Do NOT describe lighting, colour grading, camera brand or mood: the app adds the visual style itself.
- Do NOT ask for text, labels, logos or packaging graphics.
- Video (motion) prompts: 5 seconds, ONE simple continuous action, described plainly in 2-3 sentences: what moves,
  how, and how the camera moves (still, slow push-in, slight handheld pan). The product keeps its exact shape.
  Nothing new appears. If nobody is in the shot, describe only the product and the camera.
- The product photo may also show unrelated things (lab gloves, a hand, props, a studio background, packaging):
  ignore them. Only the product itself matters; build a fresh, believable scene around it.

Two examples of well-written shots (for other products; write your own for this one):
FRAME: Close-up of a young Indian woman's hand holding the amber glass serum bottle from image 1, exactly identical
to image 1, squeezing the dropper so a drop falls onto the fingertips of her other hand, above a white bathroom sink
with a toothbrush cup and a folded towel in the background.
MOTION: She squeezes the dropper bulb and one clear drop of serum falls onto her fingertips, then she gently rubs her
fingertips together. The camera stays close and nearly still, with a little natural handheld shake.
FRAME: The brass table lamp from image 1, exactly identical to image 1, about 40 cm tall, standing on a wooden bedside
table next to an unmade bed, with a phone charger and a glass of water beside it.
MOTION: The lamp stays still while the camera slowly moves in from the bed towards it over five seconds, showing the
details of its base. Nobody is in the room.
"""

WEARABLE = {"jewellery", "watch", "apparel", "footwear", "bag", "accessory"}
STORIES = ["unboxing", "placing", "using", "applying", "wearing", "showcase", "demo"]

REEL_SCHEMA = {
    "type": "object",
    "properties": {
        "concept": {"type": "string", "description": "one sentence: why this is the most convincing way to show this product"},
        "story": {"type": "string", "enum": STORIES},
        "title": {"type": "string", "description": "2-4 word reel title, e.g. 'Applying it'"},
        "setting": {"type": "string", "description": "the concrete place where it all happens"},
        "person": {"type": "string", "description": "the one person who appears (age, hair, clothing), or '' if nobody"},
        "hook": {"type": "string", "description": "opening on-screen text: at most 8 words, catchy, may include one emoji"},
        "shots": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
            "type": "object",
            "properties": {
                "purpose": {"type": "string"},
                "framing": {"type": "string", "enum": ["extreme close-up", "close-up", "medium", "wide"]},
                "people": {"type": "boolean", "description": "true if any person, hand or body part is in this shot"},
                "frame": {"type": "string", "description": "image prompt for the first frame: 2-4 concrete sentences (product, where, size, who and what they do, surroundings)"},
                "motion": {"type": "string", "description": "video prompt: 2-3 plain sentences, at least 25 words: the one action that happens over 5 seconds, what moves and how, and the camera movement"},
            },
            "required": ["purpose", "framing", "people", "frame", "motion"]}},
    },
    "required": ["concept", "story", "title", "setting", "person", "hook", "shots"],
}

POST_SCHEMA = {
    "type": "object",
    "properties": {
        "concept": {"type": "string", "description": "one sentence: the idea of the photo and why it suits these products"},
        "split_advice": {"type": "string", "description": "'' if the products work together in one photo; otherwise which products should be a separate post and why"},
        "title": {"type": "string", "description": "2-4 word post title, e.g. 'Living Room Decor' or 'Skincare Shelf'"},
        "view": {"type": "string", "enum": ["eye-level interior", "close-up tabletop", "top-down flat-lay", "lifestyle with a person"]},
        "person": {"type": "string", "description": "the person in the photo (age, hair, clothing), or '' if nobody"},
        "scene": {"type": "string", "description": "the setting and its furniture/surfaces/props, 1-3 sentences, no lighting or style words"},
        "placements": {"type": "array", "items": {"type": "string"},
                       "description": "exactly one entry per product, in order; each entry is about that ONE product only: where it is / how it is worn or held, with a position in the frame (e.g. 'on the wooden sideboard, right side')"},
        "short_names": {"type": "array", "items": {"type": "string"},
                        "description": "per product, in order: a 2-4 word display name, max 22 characters"},
    },
    "required": ["concept", "split_advice", "title", "view", "person", "scene", "placements", "short_names"],
}


def _analysis_text(p: dict) -> str:
    a = p.get("analysis") or {}
    if not a:
        return f"{p['name']} (no analysis available)"
    return (f"{a.get('what_it_is')} | category: {a.get('category')} | {a.get('material_colour')} | scale: "
            f"{a.get('scale')} ({a.get('size_hint')}) | used: {a.get('usage')} | person: {a.get('human')} | belongs: "
            f"{', '.join(a.get('where_it_belongs', []))} | best shots: {'; '.join(a.get('best_shots', []))} | avoid: "
            f"{'; '.join(a.get('avoid', [])) or '-'}")


def _think_then_fill(prompt: str, images: list, schema: dict, item_id: str | None) -> dict:
    """Small models write much better plans as free text than inside a JSON grammar: step 1 writes the plan, step 2
    copies it into the schema word for word."""
    draft = ai.ask(prompt + "\n\nWrite the complete plan now as plain text, one labelled line per field "
                   "(and per shot: FRAMING, PEOPLE yes/no, FRAME, MOTION).", images, as_json=False,
                   max_tokens=1500, temperature=0.6, item_id=item_id)
    return ai.ask("Copy this plan into the JSON format. Keep the wording of every prompt exactly as written; do not "
                  "shorten or summarise anything. Fields missing from the plan: fill them sensibly.\n\nPLAN:\n" + draft,
                  [], schema, max_tokens=2000, temperature=0.0, item_id=item_id)


def _split_placements(places: list, n: int) -> list[str]:
    """Small models sometimes put the whole placement paragraph into every entry: give each product the
    sentence(s) about its own image."""
    places = [str(x).strip() for x in places if str(x).strip()]
    joined = " ".join(dict.fromkeys(places))
    if n > 1 and (len(set(places)) < min(n, len(places)) or any(len(re.findall(r"\bimage \d", x, re.I)) > 1 for x in places)):
        sents = re.split(r"(?<=[.!?])\s+", joined)
        out = []
        for k in range(n):
            mine = [x for x in sents if re.search(rf"\bimage {k + 1}\b", x, re.I)]
            if mine:
                out.append(" ".join(mine))
        if len(out) == n:
            return out
    return places[:n]


def _clean_person(v: str) -> str:
    return "" if (v or "").strip().lower() in ("", "none", "nobody", "no one", "n/a", "-") else v.strip()


def _lock(text: str, what: str, n: int = 1) -> str:
    """Makes sure an image prompt ties the product to its reference photo."""
    if f"image {n}" in text.lower():
        return text
    return f"The {what} from image {n}, exactly identical to image {n}. {text}"


# ---------------------------------------------------------------- reels

def plan_reel(product: dict, photo: Path, reel_type: str, setting: str, look: str, notes: str = "",
              item_id: str | None = None) -> dict:
    """-> {source, concept, story, title, setting, person, hook, shots: [{purpose, framing, people, frame, motion}]}
    with finished prompts (look and rules added)."""
    a = product.get("analysis") or {}
    what = (a.get("what_it_is") or product["short_name"].replace("\n", " ")).strip().rstrip(".")
    what = what[:1].lower() + what[1:]
    try:
        if reel_type and reel_type != "auto":
            label, default_setting, shots = REEL_TYPES[reel_type]
            wish = (f"The user chose the reel type '{label}' ({len(shots)} shots). Follow it, adapted to this product. "
                    f"Template shots for this type:\n" + "\n".join(f"- {s['frame']} / {s['motion']}" for s in shots))
        else:
            wish = ("Choose the reel type yourself: the way this exact product is most convincingly shown in a 10-second "
                    "phone video (2 shots, or 3 only if unboxing or a before/after story really needs it).")
        human = a.get("human", "none")
        if human and human != "none":
            wish += (f"\nThe analysis says a person should appear with it ({human}): at least one shot MUST show it "
                     f"being {'worn' if a.get('category') in WEARABLE else 'used'} by that person, in close framing.")
        plan = _think_then_fill(
            f"Plan a short vertical Instagram reel for this product (photo attached as image 1).\n"
            f"Product: {product['name']}\nAI analysis: {_analysis_text(product)}\n\n{wish}\n"
            f"Setting wished by the user: {setting or 'choose the most natural one'}\n"
            f"Extra notes from the user: {notes or '-'}\n"
            f"Look: {'real phone video in an ordinary home' if look == 'real' else 'polished studio ad'}\n\n"
            f"{PROMPT_GUIDE}\nIn every shot's frame prompt, the product is 'the {what} from image 1, exactly identical "
            "to image 1'. Shot 2 and later continue in the same place with the same person.\n"
            "Fields: CONCEPT (one sentence: why this is the most convincing way to show it), STORY (one of: "
            f"{', '.join(STORIES)}), TITLE (2-4 words), HOOK (on-screen opening text, at most 8 words), SETTING, PERSON "
            "(age, hair, clothing, or 'nobody'), then each SHOT.",
            [photo], REEL_SCHEMA, item_id)
        plan["person"] = _clean_person(plan.get("person", ""))
        plan["hook"] = " ".join((plan.get("hook") or "").split()[:9])
        shots = []
        for sh in plan["shots"][:3]:
            # the image model sees each frame prompt alone: give it the place and the person every time
            frame = _lock(sh["frame"], what).strip()
            frame = frame if frame[-1:] in ".!?" else frame + "."
            if plan.get("setting") and plan["setting"].lower()[:25] not in frame.lower():
                frame += f" Setting: {plan['setting'].rstrip('.')}."
            if sh.get("people") and plan.get("person"):
                frame += f" The person: {plan['person'].rstrip('.')}."
            styled = style_shot(frame, sh["motion"], look, bool(sh["people"]))
            shots.append({**sh, **styled, "scene": frame, "action": sh["motion"]})
        plan["shots"] = shots
        plan["source"] = "ai"
        return plan
    except Exception as e:
        kind = reel_type if reel_type in REEL_TYPES else CATEGORY_REEL.get(a.get("category", ""), "showcase")
        base = reel_shots(kind, what, setting)
        return {"source": f"template (AI brain unavailable: {str(e)[:160]})", "concept": "", "story": kind,
                "title": REEL_TYPES[kind][0], "setting": setting or REEL_TYPES[kind][1], "person": "", "hook": "",
                "shots": [{"purpose": "", "framing": "", "scene": b["frame"], "action": b["motion"],
                           **style_shot(b["frame"], b["motion"], look, b["people"])} for b in base]}


# ---------------------------------------------------------------- posts

def _refs_sentence(names: list[str]) -> str:
    n = len(names)
    if n <= 3:
        return " ".join(f"Image {i + 1} shows the {nm}." for i, nm in enumerate(names))
    cells = GRID_NAMES[n]
    return f"Image 1 is a grid of {n} product photos: " + "; ".join(
        f"{cells[i]}: the {nm}" for i, nm in enumerate(names)) + "."


def plan_post(products: list[dict], photos: list[Path], theme: str, notes: str, look: str, title: str = "",
              item_id: str | None = None) -> dict:
    """-> {source, concept, split_advice, title, view, person, scene, placements, short_names, prompt}."""
    n = len(products)
    whats = [(p.get("analysis") or {}).get("what_it_is") or p["short_name"].replace("\n", " ") for p in products]
    try:
        lines = "\n".join(f"{i + 1}. {p['name']} (₹{p['price']}) — {_analysis_text(p)}" for i, p in enumerate(products))
        if theme and theme != "auto":
            label, _, scene = THEMES[theme]
            wish = f"The user chose the scene '{label}': {scene}. Use it."
        else:
            wish = ("Choose the scene yourself: the one believable photo where all these products naturally belong "
                    "together. If one needs a person (e.g. jewellery worn), a lifestyle photo with a person is fine.")
        plan = _think_then_fill(
            f"Plan one 4:5 Instagram feed photo showing these {n} product(s) (photos attached in the same order):\n"
            f"{lines}\n\n{wish}\nExtra notes from the user: {notes or '-'}\n"
            f"{PROMPT_GUIDE}\nLayout rules: every product appears exactly once and is clearly visible, products are "
            "spread across the frame (a price tag will point at each one), and the top 15% of the frame stays plain "
            "for a title. If some products don't belong in the same photo, still place them as well as possible "
            "and explain in SPLIT ADVICE.\nFields: CONCEPT, SPLIT ADVICE (empty if they belong together), TITLE "
            "(2-4 words), VIEW (eye-level interior / close-up tabletop / top-down flat-lay / lifestyle with a person), "
            "PERSON (or 'nobody'), SCENE (setting and surfaces, no lighting words), then per product: PLACEMENT and "
            "SHORT NAME (2-4 words, max 22 characters).",
            photos[:4], POST_SCHEMA, item_id)
        places = _split_placements(plan.get("placements") or [], n)
        if len(places) < n:
            places += [pl for pl, _ in placements(products, "living")][len(places):n]
        names = (plan.get("short_names") or [])[:n]
        view = {"top-down flat-lay": "top-down flat-lay photograph", "close-up tabletop": "close-up tabletop photograph",
                "lifestyle with a person": "lifestyle photograph"}.get(plan.get("view"), "interior photograph, eye-level")
        plan["person"] = _clean_person(plan.get("person", ""))
        person = f" {plan['person']} is in the photo." if plan.get("person") else ""
        # a placement may already be a full sentence naming its image ("The lamp from image 2 ... sits on ..."):
        # use it as written; a bare position ("on the side table") gets the product's name in front
        items = " ".join(_end(pl) if re.search(r"\bimage \d", pl, re.I) else _end(f"The {w} {pl}")
                         for w, pl in zip(whats, places))
        plan["prompt"] = (
            f"Photorealistic {view}, vertical 4:5 Instagram composition. {_refs_sentence(whats)} "
            f"{plan['scene'].strip()}{person} Place every product in the scene, each one exactly identical to its "
            f"reference photo (same shape, colours, material, pattern and proportions), at its real size. {items} "
            f"Each product appears exactly once and is clearly visible. {_end(notes) if notes.strip() else ''} Keep a plain empty area at "
            f"the very top for a title. {POST_LOOKS.get(look, POST_LOOKS['real'])} {NO_TEXT}")
        plan["placements"], plan["short_names"] = places, names
        sa = (plan.get("split_advice") or "").strip()
        if re.match(r"(none|no\b|n/a|-|nothing|not needed)", sa, re.I) or re.search(r"belong together|work (well )?together", sa, re.I):
            plan["split_advice"] = ""
        if title:
            plan["title"] = title
        if not (plan.get("title") or "").strip():
            plan["title"] = THEMES[theme][1] if theme in THEMES else "Today's Finds"
        plan["source"] = "ai"
        return plan
    except Exception as e:
        th = theme if theme in THEMES else "living"
        places = [pl for pl, _ in placements(products, th)]
        return {"source": f"template (AI brain unavailable: {str(e)[:160]})", "concept": "", "split_advice": "",
                "title": title or THEMES[th][1], "view": "", "person": "", "scene": THEMES[th][2],
                "placements": places, "short_names": [], "prompt": post_prompt(products, th, places, notes)}
