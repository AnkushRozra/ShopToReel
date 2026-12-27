"""The jobs: product analysis, post (1-6 products -> AI-planned scene with price tags) and reel (1 product ->
AI-planned 2-3 shot video). Every generated image is checked by the AI brain before it is used or animated."""
from pathlib import Path

from . import ai, db, planner, render, studio
from .config import GEN_H, GEN_W, MEDIA, POST_H, POST_W
from .prompts import caption_fallback, placements, short_name
from .scrape import download_image

MAX_REDOS = 1      # each failed image is made again at most once (about ₹2), before money goes into video


def rel(p: Path) -> str:
    return p.relative_to(MEDIA).as_posix()


def ensure_images(pid: str) -> db.Product:
    """Downloads a product's images the first time it is used."""
    p = db.get_product(pid)
    if p is None:
        raise RuntimeError(f"Product {pid} was deleted")
    if not p.images:
        folder = MEDIA / "products" / p.id
        paths = []
        for i, url in enumerate(p.image_urls[:4]):
            try:
                paths.append(rel(download_image(url, folder / f"{i}.png")))
            except Exception:
                continue
        if not paths:
            raise RuntimeError(f"Could not download any image of {p.name}")
        db.update_product(p.id, images=paths)
        p = db.get_product(pid)
    return p


def ensure_analysis(pid: str, item_id: str | None = None, force: bool = False) -> dict:
    """The AI brain's analysis of a product (made once, then reused; an edited analysis is never overwritten).
    Returns {} if the brain can't be reached."""
    p = ensure_images(pid)
    if p.analysis and not force and not (p.analysis_status or "").startswith("error"):
        return p.analysis
    if (p.analysis_status == "edited") and not force:
        return p.analysis
    db.update_product(pid, analysis_status="running")
    try:
        a = ai.analyze_product(p.name, p.price, [MEDIA / x for x in p.images], item_id=item_id)
        fields = {"analysis": a, "analysis_status": "done"}
        if p.hero == 0 and a.get("best_photo_index"):
            fields["hero"] = a["best_photo_index"]
        db.update_product(pid, **fields)
        return a
    except Exception as e:
        db.update_product(pid, analysis_status=f"error: {str(e) or type(e).__name__}"[:290])
        return p.analysis or {}


def product_info(p: db.Product) -> dict:
    return {"id": p.id, "name": p.name, "price": p.price, "url": p.url,
            "short_name": p.short_name or short_name(p.name), "analysis": p.analysis or {},
            "photo": p.images[min(p.hero, len(p.images) - 1)]}


def price_text(v) -> str:
    return "" if v is None else f"₹{v:,.0f}"


def hashtags() -> str:
    return db.get_setting("hashtags", "#shoppingfinds #budgetfinds #musthaves #reelsindia")


def brand() -> dict:
    return {"pill": db.get_setting("brand_pill", "Daily Finds"), "badge": db.get_setting("brand_badge", "D"),
            "color1": db.get_setting("brand_color1", "#8a1b6a"), "color2": db.get_setting("brand_color2", "#5b0f4a")}


def check(item_id: str, image: Path, refs: list[Path], what: str, people: bool, label: str) -> dict | None:
    """AI review of one generated image. Returns the review, or None if the brain couldn't check it."""
    try:
        r = ai.review_frame(image, refs, what, people, item_id=item_id)
    except Exception as e:
        db.log(item_id, f"{label}: AI check skipped ({str(e)[:120]})")
        return None
    try:
        e = ai.edge_text(image, item_id=item_id)
        if e.get("watermark"):
            r.update(text_or_watermark=True, verdict="redo",
                     reason=f"watermark/ID text near the edge: '{e.get('text_seen', '')[:40]}'. " + r.get("reason", ""))
    except Exception:
        pass
    flags = [k for k in ("extra_copies", "text_or_watermark", "unexpected_people", "anatomy_problem", "looks_fake")
             if r.get(k)]
    if not r.get("product_matches", True):
        flags.insert(0, "product changed")
    db.log(item_id, f"{label}: AI check {r['verdict']}" + (f" ({', '.join(flags)}; {r.get('reason', '')[:140]})"
                                                           if r["verdict"] == "redo" else ""))
    return r


# ---------------------------------------------------------------- products

def analyze_job(pid: str) -> None:
    """Background analysis right after a product is added."""
    try:
        ensure_analysis(pid)
    except Exception as e:
        db.update_product(pid, analysis_status=f"error: {str(e) or type(e).__name__}"[:290])


# ---------------------------------------------------------------- posts

def post_inputs(req: dict, out_dir: Path, item_id: str | None = None) -> tuple[list[dict], list[Path]]:
    products = []
    for pid in req["product_ids"]:
        ensure_analysis(pid, item_id)
        products.append(product_info(db.get_product(pid)))
    photos = [MEDIA / p["photo"] for p in products]
    refs = photos if len(photos) <= 3 else [render.product_sheet(photos, out_dir / "sheet.png")]
    return products, refs


def run_post(item_id: str) -> None:
    item = db.get_item(item_id)
    req = item.request
    out_dir = MEDIA / "items" / item_id
    out_dir.mkdir(parents=True, exist_ok=True)
    look = req.get("look") or "real"

    db.log(item_id, "Getting product images and the AI's product analysis", 5)
    products, refs = post_inputs(req, out_dir, item_id)

    plan = item.plan if (item.plan or {}).get("prompt") else None
    if plan:
        db.log(item_id, "Using the reviewed plan", 12)
    else:
        db.log(item_id, "Planning the scene with the AI brain", 12)
        plan = planner.plan_post(products, refs, req.get("theme") or "auto", req.get("notes", ""), look,
                                 req.get("title", ""), item_id=item_id)
    if plan["source"] != "ai":
        db.log(item_id, f"Plan: {plan['source']}")
    elif plan.get("concept"):
        db.log(item_id, f"Plan: {plan['concept']}")
    if plan.get("split_advice"):
        db.log(item_id, f"AI note: {plan['split_advice']}")
    for p, sn in zip(products, plan.get("short_names") or []):
        # names the user reviewed in the plan are used on this post's tags; AI names only fill in missing ones
        if sn and (plan.get("reviewed") or not db.get_product(p["id"]).short_name):
            p["short_name"] = sn.replace("\\n", "\n")
    title = plan.get("title") or "New Finds"
    db.update_item(item_id, title=title, products=products, plan=plan)
    prompt = plan["prompt"]

    n = max(1, min(3, int(req.get("candidates", 2))))
    done = sorted(out_dir.glob("scene_*.png"))[:n]       # a retry reuses scenes already paid for
    seeds = [int(f.stem.split("_")[1]) for f in done]
    if len(seeds) < n:
        new = [studio.seed() for _ in range(n - len(seeds))]
        db.log(item_id, f"Generating {len(new)} scene option(s) on the Modal GPU (about 1-2 min)", 20)
        results = studio.images(refs, prompt, GEN_W, GEN_H, new)
        for r in results:
            db.add_cost(item_id, r["usd"])
            (out_dir / f"scene_{r['seed']}.png").write_bytes(r["data"])
        # AI check of each new option; a failed one is made again once
        db.log(item_id, "Checking the options with the AI brain", 45)
        whats = "; ".join((p["analysis"] or {}).get("what_it_is") or p["name"] for p in products)
        people = bool(plan.get("person"))
        for r in results:
            path = out_dir / f"scene_{r['seed']}.png"
            rv = check(item_id, path, [MEDIA / p["photo"] for p in products][:3], whats, people, "Option")
            if rv and rv["verdict"] == "redo":
                (again,) = studio.images(refs, prompt, GEN_W, GEN_H, [studio.seed()])
                db.add_cost(item_id, again["usd"])
                path.unlink()
                (out_dir / f"scene_{again['seed']}.png").write_bytes(again["data"])
                db.log(item_id, "Made that option again")
        seeds = [int(f.stem.split("_")[1]) for f in sorted(out_dir.glob("scene_*.png"))][:n]
    else:
        db.log(item_id, "Reusing the scenes from the last run", 20)

    rule_spots = placements(products, req.get("theme") if req.get("theme") not in (None, "", "auto") else "living")
    candidates = []
    for k, sd in enumerate(seeds):
        scene_png = out_dir / f"scene_{sd}.png"
        db.log(item_id, f"Placing price tags on option {k + 1}", 60 + 30 * k // n)
        fallback = render.spot_boxes([s[1] for s in rule_spots])
        boxes = fallback
        try:
            found = ai.locate(scene_png, [(p["analysis"] or {}).get("what_it_is") or p["short_name"].replace("\n", " ")
                                          for p in products], item_id=item_id)
            boxes = [b or fb for b, fb in zip(found, fallback)]
            missing = sum(b is None for b in found)
            if missing:
                db.log(item_id, f"Option {k + 1}: {missing} product(s) not found by the AI, using planned spots "
                                f"(fix with the 📍 pin)")
        except Exception as e:
            db.log(item_id, f"AI locate skipped ({str(e)[:120]})")
        cand = {"seed": sd, "scene": rel(scene_png), "boxes": boxes, "prompt": prompt}
        cand["final"] = rel(render_post(item_id, cand, products, title))
        candidates.append(cand)

    db.log(item_id, "Writing the caption", 95)
    cap = make_caption("post", products, title, item_id=item_id)
    first = MEDIA / candidates[0]["final"]
    thumb = render.jpeg_thumb(first, out_dir / "thumb.jpg")
    db.update_item(item_id, candidates=candidates, media=candidates[0]["final"], thumb=rel(thumb), caption=cap,
                   status="ready", progress=100)
    db.log(item_id, "Done")


def render_post(item_id: str, cand: dict, products: list[dict], title: str) -> Path:
    out_dir = MEDIA / "items" / item_id
    tags = render.layout([p["short_name"] for p in products], [price_text(p["price"]) for p in products],
                         cand["boxes"])
    final = out_dir / f"post_{cand['seed']}.jpg"
    render.render_html("post.html", {"w": POST_W, "h": POST_H, "background": (MEDIA / cand["scene"]).as_uri(),
                                     "title": title, **brand(), "products": tags},
                       final, POST_W, POST_H, jpeg=True)
    return final


def rerender_post(item_id: str) -> None:
    """After editing names, prices or title in the UI: redraw every option's overlay (no GPU)."""
    item = db.get_item(item_id)
    cands = []
    for c in item.candidates:
        final = render_post(item_id, c, item.products, item.title)
        cands.append({**c, "final": rel(final)})
    chosen = next((c["final"] for c in cands if Path(c["final"]).name == Path(item.media).name), cands[0]["final"])
    thumb = render.jpeg_thumb(MEDIA / chosen, MEDIA / "items" / item_id / "thumb.jpg")
    db.update_item(item_id, candidates=cands, media=chosen, thumb=rel(thumb))


def make_caption(kind: str, products: list[dict], title: str, extra: str = "", item_id: str | None = None) -> str:
    try:
        return ai.caption(kind, products, title, hashtags(), extra, item_id=item_id)
    except Exception:
        return caption_fallback(title, products, hashtags())


# ---------------------------------------------------------------- reels

def same_room(frame_prompt: str, people: bool = True) -> str:
    """Prompt for shot 2+: image 1 is shot 1's frame (the place and person), image 2 the product photo."""
    p = frame_prompt.replace("image 1", "image 2")
    alone = ("" if people else " Remove every hand, arm and person from the scene: the product stands on its own "
             "in its spot.")
    return ("Keep exactly the same place, surroundings, person (if any), lighting, colour grading and photographic "
            f"style as image 1; only the camera framing and action change.{alone} {p}")


def reel_plan(req: dict, item_id: str | None = None) -> dict:
    p = ensure_images(req["product_id"])
    ensure_analysis(p.id, item_id)
    p = db.get_product(p.id)
    info = product_info(p)
    return planner.plan_reel(info, MEDIA / info["photo"], req.get("reel_type") or "auto", req.get("setting", ""),
                             req.get("look") or "real", req.get("notes", ""), item_id=item_id)


def run_reel(item_id: str) -> None:
    item = db.get_item(item_id)
    req = item.request
    out_dir = MEDIA / "items" / item_id
    out_dir.mkdir(parents=True, exist_ok=True)
    res = req.get("res") or "720"
    quality = req.get("quality") or "standard"
    look = req.get("look") or "real"

    db.log(item_id, "Getting product images and the AI's product analysis", 5)
    plan = item.plan if (item.plan or {}).get("shots") else None
    if plan:
        db.log(item_id, "Using the reviewed plan", 8)
    else:
        db.log(item_id, "Planning the reel with the AI brain", 8)
        plan = reel_plan(req, item_id)
    db.log(item_id, f"Plan: {plan['source'] if plan['source'] != 'ai' else plan.get('concept', '')}")
    p = db.get_product(req["product_id"])
    info = product_info(p)
    sname = info["short_name"].replace("\n", " ")
    what = (info["analysis"] or {}).get("what_it_is") or sname
    hero = MEDIA / info["photo"]
    db.update_item(item_id, products=[{k: v for k, v in info.items() if k != "photo"}], plan=plan,
                   title=f"{plan.get('title') or 'Reel'}: {sname}")
    shots = plan["shots"]

    w, h = (720, 1280) if res == "720" else (480, 832)
    frames = [out_dir / f"frame{k + 1}.png" for k in range(len(shots))]

    def make_frames(ks: list[int], first: bool) -> None:
        for attempt in range(MAX_REDOS + 1):
            if not ks:
                return
            if first:
                results = studio.images_per_prompt([hero], [shots[0]["frame"]], w, h)
            else:
                results = studio.images_per_prompt([frames[0], hero],
                                                   [same_room(shots[k]["frame"], shots[k]["people"]) for k in ks], w, h)
            bad = []
            for k, r in zip(ks, results):
                frames[k].write_bytes(r["data"])
                db.add_cost(item_id, r["usd"])
                rv = check(item_id, frames[k], [hero], what, bool(shots[k]["people"]), f"Frame {k + 1}")
                if rv and rv["verdict"] == "redo" and attempt < MAX_REDOS:
                    bad.append(k)
            if bad:
                db.log(item_id, f"Making frame(s) {', '.join(str(k + 1) for k in bad)} again")
            ks = bad

    # Shot 1 is made from the product photo; later shots from shot 1's frame (image 1) plus the product photo
    # (image 2), so every shot keeps the same place, person, light and colour.
    if not frames[0].exists():
        db.log(item_id, "Making the first opening frame on the Modal GPU", 12)
        make_frames([0], True)
    todo = [k for k, f in enumerate(frames) if not f.exists()]
    if todo:
        db.log(item_id, f"Making {len(todo)} more opening frame(s) in the same place", 22)
        make_frames(todo, False)
    db.update_item(item_id, candidates=[{"frame": rel(f), "motion": sh["motion"], "frame_prompt": sh["frame"],
                                         "people": sh["people"]} for f, sh in zip(frames, shots)])

    clips = [out_dir / f"clip{k + 1}.mp4" for k in range(len(shots))]
    todo = [k for k, c in enumerate(clips) if not c.exists()]
    if todo:
        extra = " with AI upscale + RIFE smoothing" if quality == "high" else ""
        db.log(item_id, f"Animating {len(todo)} clip(s) on the Modal GPU{extra} (3-9 min)", 35)
        vids = studio.videos([(frames[k], shots[k]["motion"], studio.seed()) for k in todo], res, quality=quality)
        for k, v in zip(todo, vids):
            clips[k].write_bytes(v["data"])
            db.add_cost(item_id, v["usd"])

    db.log(item_id, "Editing: crossfades, price card, finishing", 80)
    hook = (req.get("hook") or "").strip()
    hook_png = None
    if hook:
        hook_png = out_dir / "hook.png"
        render.render_html("reel.html", {"mode": "hook", "hook": hook}, hook_png, 1080, 1920, transparent=True)
    card_png = out_dir / "card.png"
    render.render_html("reel.html", {"mode": "card", "name": sname, "price": price_text(p.price),
                                     "sub": req.get("card_sub", "")}, card_png, 1080, 1920, transparent=True)
    reel = out_dir / "reel.mp4"
    dur, fps = render.probe(clips[0])
    render.edit_reel(clips, dur, hook_png, card_png, reel, src_fps=fps, real=look == "real")
    thumb = out_dir / "thumb.jpg"
    render.ffmpeg("-ss", "3", "-i", str(reel), "-frames:v", "1", "-vf", "scale=480:-2", str(thumb))

    db.log(item_id, "Writing the caption", 95)
    cap = make_caption("reel", [info], sname, f"Reel: {plan.get('title', '')}. {plan.get('concept', '')}",
                       item_id=item_id)
    db.update_item(item_id, media=rel(reel), thumb=rel(thumb), caption=cap, status="ready", progress=100)
    db.log(item_id, "Done")
