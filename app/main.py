"""Local web app: http://127.0.0.1:8000  (start with start.ps1)."""
import secrets
import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, catalog, db, instagram, pipelines, scrape, studio
from .config import EDGE, FFMPEG, MEDIA, PORT, USD_INR, WEB, MODAL_FREE_USD
from .prompts import REEL_TYPES, THEMES, short_name

jobs = ThreadPoolExecutor(max_workers=2)
stop = threading.Event()


def run_job(item_id: str, fn) -> None:
    db.update_item(item_id, status="running", error="")
    try:
        fn(item_id)
    except Exception as e:
        traceback.print_exc()
        msg = str(e) or type(e).__name__
        db.update_item(item_id, status="failed", error=msg[:2000])
        db.log(item_id, f"Failed: {msg}")


@asynccontextmanager
async def lifespan(_):
    for i in db.list_items():          # jobs cut off by a restart
        if i.status in ("running", "queued"):
            db.update_item(i.id, status="failed", error="The app was restarted while this was running; use Retry")
        if i.ig_status == "publishing":
            db.update_item(i.id, ig_status="failed", ig_error="The app was restarted while publishing")
    t = threading.Thread(target=instagram.scheduler_loop, args=(stop,), daemon=True)
    t.start()
    yield
    stop.set()


app = FastAPI(title="ShopToReel", lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """There is no login: refuse requests other websites make through the user's browser (DNS rebinding, cross-site)."""
    host = request.headers.get("host") or ""
    origin = request.headers.get("origin")
    if host.split(":")[0] not in ("127.0.0.1", "localhost") or (origin and origin != f"http://{host}"):
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    return await call_next(request)


def capture_key() -> str:
    """Secret inside the bookmark, so a website can't add products (and spend GPU credit) by linking to /capture."""
    key = db.get_setting("capture_key")
    if not key:
        key = secrets.token_urlsafe(16)
        db.set_settings({"capture_key": key})
    return key


app.mount("/media", StaticFiles(directory=MEDIA), name="media")
app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


# ------------------------------------------------------------------ products

class LinksIn(BaseModel):
    links: list[str]


@app.get("/api/products")
def products():
    return [db.product_dict(p) for p in db.list_products()]


@app.post("/api/products/links")
def add_links(body: LinksIn):
    """Tries to read each link directly. Shops that block scripts come back as 'blocked': open them and use the bookmark."""
    out = []
    for url in [u.strip() for u in body.links if u.strip()][:10]:
        try:
            d = scrape.read_product(url)
            p = db.save_product(url=d["url"], name=d["name"], price=d["price"], site=d["site"],
                                image_urls=d["images"], images=[], short_name=short_name(d["name"]))
            jobs.submit(pipelines.analyze_job, p.id)
            out.append({"url": url, "ok": True, "product": db.product_dict(p)})
        except scrape.Blocked as e:
            out.append({"url": url, "ok": False, "blocked": True,
                        "message": f"{e} does not let apps read its pages. Open the link and click the "
                                   f"“Send to ShopToReel” bookmark."})
        except Exception as e:
            out.append({"url": url, "ok": False, "message": str(e)})
    return out


class CaptureIn(BaseModel):
    url: str
    name: str
    price: str = ""
    images: list[str] = []
    key: str = ""


@app.post("/api/products/capture")
def capture(body: CaptureIn):
    """Called by the capture page that the browser bookmark opens."""
    if not secrets.compare_digest(body.key.encode(), capture_key().encode()):
        raise HTTPException(403, "This bookmark is out of date. Drag it from the Products page again.")
    try:
        d = scrape.make_product(body.url, body.name, body.price, body.images)
    except ValueError as e:
        raise HTTPException(400, str(e))
    p = db.save_product(url=d["url"], name=d["name"], price=d["price"], site=d["site"], image_urls=d["images"],
                        images=[], short_name=short_name(d["name"]))
    try:
        pipelines.ensure_images(p.id)
    except Exception as e:
        raise HTTPException(502, f"Saved, but the images could not be downloaded: {e}")
    jobs.submit(pipelines.analyze_job, p.id)
    return db.product_dict(db.get_product(p.id))


@app.get("/capture", response_class=HTMLResponse)
def capture_page():
    return FileResponse(WEB / "capture.html")


@app.post("/api/products/manual")
def add_manual(name: str = Form(...), price: str = Form(""), url: str = Form(""), photo: UploadFile = File(...)):
    p = db.save_product(url=url.strip(), name=name.strip(), price=scrape._to_price(price), site="manual",
                        image_urls=[], images=[], short_name=short_name(name))
    folder = MEDIA / "products" / p.id
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / ("upload" + Path(photo.filename or "x.jpg").suffix.lower())
    raw.write_bytes(photo.file.read())
    png = folder / "0.png"
    from .render import ffmpeg
    ffmpeg("-i", str(raw), "-frames:v", "1", str(png))
    raw.unlink(missing_ok=True)
    db.update_product(p.id, images=[pipelines.rel(png)])
    jobs.submit(pipelines.analyze_job, p.id)
    return db.product_dict(db.get_product(p.id))


class ProductPatch(BaseModel):
    short_name: str | None = None
    price: float | None = None
    hero: int | None = None
    analysis: dict | None = None


@app.patch("/api/products/{pid}")
def patch_product(pid: str, body: ProductPatch):
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "analysis" in fields:
        fields["analysis_status"] = "edited"
    if "short_name" in fields:
        fields["short_name"] = fields["short_name"].replace("\\n", "\n")
    db.update_product(pid, **fields)
    p = db.get_product(pid)
    if p is None:
        raise HTTPException(404)
    if not p.images:
        try:
            pipelines.ensure_images(pid)
        except Exception:
            pass
    return db.product_dict(db.get_product(pid))


@app.post("/api/products/{pid}/images")
def fetch_images(pid: str):
    pipelines.ensure_images(pid)
    return db.product_dict(db.get_product(pid))


@app.post("/api/products/{pid}/analyze")
def analyze_product(pid: str):
    """Runs the AI analysis again (in the background)."""
    if db.get_product(pid) is None:
        raise HTTPException(404)
    db.update_product(pid, analysis_status="running")
    jobs.submit(lambda: pipelines.ensure_analysis(pid, force=True))
    return db.product_dict(db.get_product(pid))


@app.delete("/api/products/{pid}")
def del_product(pid: str):
    if db.get_product(pid) is None:      # also keeps ids like ".." away from rmtree
        raise HTTPException(404)
    db.delete_product(pid)
    shutil.rmtree(MEDIA / "products" / pid, ignore_errors=True)
    return {"ok": True}


# ------------------------------------------------------------------ posts & reels

class PostIn(BaseModel):
    product_ids: list[str]
    theme: str = "auto"
    title: str = ""
    notes: str = ""
    candidates: int = 2
    look: str = "real"
    plan: dict | None = None        # a plan reviewed / edited in the UI; None = the AI plans during the job


def _check_post(body: PostIn) -> None:
    if not 1 <= len(body.product_ids) <= 6:
        raise HTTPException(400, "Pick 1 to 6 products")
    if body.theme != "auto" and body.theme not in THEMES:
        raise HTTPException(400, "Unknown scene")


@app.post("/api/plan/post")
def plan_post(body: PostIn):
    """The AI's plan for a post, for review before anything is generated (no GPU image work)."""
    _check_post(body)
    out_dir = MEDIA / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    products, refs = pipelines.post_inputs(body.model_dump(), out_dir)
    from . import planner
    return planner.plan_post(products, refs, body.theme, body.notes, body.look, body.title)


@app.post("/api/posts")
def create_post(body: PostIn):
    _check_post(body)
    req = body.model_dump(exclude={"plan"})
    item = db.new_item("post", body.title or (body.plan or {}).get("title") or "New post", req)
    if body.plan:
        db.update_item(item.id, plan=body.plan)
    jobs.submit(run_job, item.id, pipelines.run_post)
    return db.item_dict(item)


class ReelIn(BaseModel):
    product_id: str
    reel_type: str = "auto"
    setting: str = ""
    notes: str = ""
    plan: dict | None = None
    hook: str = ""
    card_sub: str = ""
    res: str = "720"
    quality: str = "standard"
    look: str = "real"


def _check_reel(body: ReelIn) -> None:
    if (body.reel_type != "auto" and body.reel_type not in REEL_TYPES) or body.res not in ("480", "720") \
            or body.quality not in ("standard", "high") or body.look not in ("real", "studio"):
        raise HTTPException(400, "Unknown reel type, resolution or quality")


@app.post("/api/plan/reel")
def plan_reel(body: ReelIn):
    """The AI's shot plan for a reel, for review before anything is generated."""
    _check_reel(body)
    return pipelines.reel_plan(body.model_dump())


@app.post("/api/reels")
def create_reel(body: ReelIn):
    _check_reel(body)
    title = (body.plan or {}).get("title") or (REEL_TYPES[body.reel_type][0] if body.reel_type in REEL_TYPES else "Reel")
    item = db.new_item("reel", title, body.model_dump(exclude={"plan"}))
    if body.plan:
        from .prompts import style_shot
        for sh in body.plan.get("shots") or []:     # the UI edits the plain text; the look is added here
            if sh.get("scene") and sh.get("action"):
                sh.update(style_shot(sh["scene"], sh["action"], body.look, bool(sh.get("people"))))
        db.update_item(item.id, plan=body.plan)
    jobs.submit(run_job, item.id, pipelines.run_reel)
    return db.item_dict(item)


@app.get("/api/items")
def items(kind: str | None = None):
    return [db.item_dict(i) for i in db.list_items(kind)]


@app.get("/api/items/{item_id}")
def item(item_id: str):
    i = db.get_item(item_id)
    if i is None:
        raise HTTPException(404)
    return db.item_dict(i, full=True)


class ItemPatch(BaseModel):
    caption: str | None = None
    title: str | None = None
    media: str | None = None              # choose another post option
    products: list[dict] | None = None    # edited tag names / prices
    point: dict | None = None             # {"i": product index, "x": 0-1, "y": 0-1}: where that product really is


@app.patch("/api/items/{item_id}")
def patch_item(item_id: str, body: ItemPatch):
    i = db.get_item(item_id)
    if i is None:
        raise HTTPException(404)
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "point" in fields:
        pt = fields.pop("point")
        k, x, y = int(pt["i"]), min(max(float(pt["x"]), 0), 1), min(max(float(pt["y"]), 0), 1)
        cands = [dict(c) for c in i.candidates]
        for c in cands:
            if c.get("final") == i.media and 0 <= k < len(c["boxes"]):
                c["boxes"] = [list(b) for b in c["boxes"]]
                c["boxes"][k] = [x - 0.07, y - 0.06, x + 0.07, y + 0.06]
        fields["candidates"] = cands
    if "media" in fields and fields["media"] not in [c.get("final") for c in i.candidates]:
        raise HTTPException(400, "Not one of this post's options")
    if "products" in fields:
        merged = []
        for old, new in zip(i.products, fields["products"]):
            merged.append({**old, "short_name": str(new.get("short_name", old["short_name"])).replace("\\n", "\n"),
                           "price": new.get("price", old["price"])})
        fields["products"] = merged
    db.update_item(item_id, **fields)
    if i.kind == "post" and i.status == "ready" and ({"title", "products", "media", "candidates"} & fields.keys()):
        pipelines.rerender_post(item_id)
    return db.item_dict(db.get_item(item_id), full=True)


@app.post("/api/items/{item_id}/retry")
def retry(item_id: str):
    i = db.get_item(item_id)
    if i is None or i.status not in ("failed",):
        raise HTTPException(400, "Only failed items can be retried")
    db.update_item(item_id, status="queued", progress=0, error="", step="Waiting to start")
    jobs.submit(run_job, item_id, pipelines.run_post if i.kind == "post" else pipelines.run_reel)
    return db.item_dict(db.get_item(item_id))


@app.delete("/api/items/{item_id}")
def delete(item_id: str):
    i = db.get_item(item_id)
    if i is None:
        raise HTTPException(404)
    if i.status == "running":
        raise HTTPException(400, "Wait until it finishes")
    db.delete_item(item_id)
    shutil.rmtree(MEDIA / "items" / item_id, ignore_errors=True)
    return {"ok": True}


class PublishIn(BaseModel):
    when: str | None = None    # ISO time with timezone; empty = now


@app.post("/api/items/{item_id}/publish")
def publish(item_id: str, body: PublishIn):
    i = db.get_item(item_id)
    if i is None or i.status != "ready":
        raise HTTPException(400, "Not ready yet")
    if i.ig_status in ("publishing", "posted"):
        raise HTTPException(400, f"Already {i.ig_status}")
    if not instagram.token():
        raise HTTPException(400, "Connect Instagram on the Setup page first")
    if body.when:
        when = datetime.fromisoformat(body.when.replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise HTTPException(400, "Time needs a timezone")
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
        if when <= db.now():
            raise HTTPException(400, "Pick a time in the future")
        db.update_item(item_id, ig_status="scheduled", ig_scheduled_at=when, ig_error="")
    else:
        db.update_item(item_id, ig_status="publishing", ig_error="")
        jobs.submit(instagram.publish, item_id)
    return db.item_dict(db.get_item(item_id))


@app.post("/api/items/{item_id}/unschedule")
def unschedule(item_id: str):
    db.update_item(item_id, ig_status="", ig_scheduled_at=None)
    return db.item_dict(db.get_item(item_id))


# ------------------------------------------------------------------ setup

@app.get("/api/options")
def options():
    return {"themes": {"auto": "Auto (AI picks)", **{k: v[0] for k, v in THEMES.items()}},
            "reel_types": {"auto": {"label": "Auto", "setting": "the AI picks the best way to show it", "shots": 2},
                           **{k: {"label": v[0], "setting": v[1], "shots": len(v[2])} for k, v in REEL_TYPES.items()}},
            "bookmarklet": scrape.bookmarklet(PORT, capture_key()), "inr": USD_INR, "ai_provider": ai.provider(),
            "models": {r: catalog.MODELS[catalog.selected(r)]["name"] for r in catalog.ROLES},
            "gpus": {r: catalog.selected_gpu(r) for r in catalog.ROLES}}


SETTING_KEYS = ["gemini_key", "gemini_model", "ai_provider", "modal_token_id", "modal_token_secret", "brand_pill", "brand_badge", "brand_color1", "brand_color2", "hashtags",
                "ig_app_id", "ig_app_secret", "ig_config_id", "ig_api_version", "ig_ai_label"]
SECRET_KEYS = {"gemini_key", "ig_app_secret", "modal_token_secret"}


@app.get("/api/setup")
def setup():
    s = {k: db.get_setting(k) for k in SETTING_KEYS}
    for k in SECRET_KEYS:
        s[k] = ("•••• " + s[k][-4:]) if s[k] else ""
    items_ = db.list_items()
    month = db.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    local_usd = sum(i.cost_usd or 0 for i in items_ if i.created_at >= month)
    return {"settings": s, "local_month_usd": local_usd, "free_usd": MODAL_FREE_USD, "inr": USD_INR,
            "counts": {"posts": sum(i.kind == "post" for i in items_), "reels": sum(i.kind == "reel" for i in items_)},
            "tools": {"ffmpeg": FFMPEG, "edge": EDGE},
            "ig": {"connected": bool(instagram.token()), "username": db.get_setting("ig_username"),
                   "expires": db.get_setting("ig_token_expires")}}


@app.post("/api/settings")
def save_settings(values: dict):
    clean = {k: str(v).strip() for k, v in values.items() if k in SETTING_KEYS and not str(v).startswith("•••• ")}
    db.set_settings(clean)
    return {"ok": True}


@app.get("/api/modal/status")
def modal_status():
    return studio.status()


@app.get("/api/modal/billing")
def modal_billing():
    return studio.billing()


@app.post("/api/modal/deploy")
def modal_deploy():
    try:
        return {"ok": True, "log": studio.deploy()}
    except Exception as e:
        return {"ok": False, "log": str(e)}


class TokenIn(BaseModel):
    token_id: str
    token_secret: str


@app.post("/api/modal/token")
def modal_token(body: TokenIn):
    """Checks a Modal token and saves it: from then on the app uses this account (not the PC's Modal login)."""
    try:
        msg = studio.test_token(body.token_id, body.token_secret)
    except Exception as e:
        raise HTTPException(400, f"Modal didn't accept this token: {e}")
    db.set_settings({"modal_token_id": body.token_id.strip(), "modal_token_secret": body.token_secret.strip()})
    return {"ok": True, "message": msg}


@app.post("/api/modal/token/clear")
def modal_token_clear():
    db.set_settings({"modal_token_id": "", "modal_token_secret": ""})
    return {"ok": True}


# ------------------------------------------------------------------ models

@app.get("/api/models")
def models():
    """The catalog with what is installed on the user's Modal, the selections, GPUs and plan facts."""
    try:
        state = studio.models_state()
        err = ""
    except Exception as e:
        state, err = {"models": [], "total_gb": 0, "other_gb": 0, "selected": {}, "gpu": {}}, str(e)[:300]
    busy = {r: catalog.selected(r) for r in catalog.ROLES} if any(
        i.status in ("running", "queued") for i in db.list_items()) else {}
    return {**state, "error": err, "roles": catalog.ROLES, "addons": catalog.ADDONS, "plan_facts": catalog.PLAN_FACTS,
            "gpu_table": {g: {"vram": v, "usd_hr": round(p * 3600, 2)} for g, (v, p) in catalog.GPUS.items()},
            "busy": busy, "inr": USD_INR}


@app.post("/api/models/{mid}/install")
def model_install(mid: str):
    if mid not in catalog.MODELS:
        raise HTTPException(404)
    try:
        return {"ok": True, "call": studio.install_model(mid)}
    except Exception as e:
        raise HTTPException(502, f"Could not start the download on Modal (is the app deployed?): {e}")


@app.delete("/api/models/{mid}")
def model_remove(mid: str):
    if mid not in catalog.MODELS:
        raise HTTPException(404)
    role = catalog.MODELS[mid]["role"]
    if catalog.selected(role) == mid and any(i.status in ("running", "queued") for i in db.list_items()):
        raise HTTPException(409, "A post or reel is being made with this model right now; try again when it's done")
    return {"ok": True, "removed": studio.remove_model(mid)}


class SelectIn(BaseModel):
    role: str
    model: str | None = None
    gpu: str | None = None


@app.post("/api/models/select")
def model_select(body: SelectIn):
    if body.role not in catalog.ROLES:
        raise HTTPException(400, "Unknown role")
    vals = {}
    if body.model:
        if catalog.MODELS.get(body.model, {}).get("role") != body.role:
            raise HTTPException(400, "That model can't do this job")
        vals[f"model_{body.role}"] = body.model
        vals[f"gpu_{body.role}"] = ""          # back to the model's recommended GPU
    if body.gpu:
        mid = body.model or catalog.selected(body.role)
        if body.gpu not in catalog.gpus_for(mid):
            raise HTTPException(400, f"{body.gpu} doesn't have enough memory for {catalog.MODELS[mid]['name']}")
        vals[f"gpu_{body.role}"] = body.gpu
    db.set_settings(vals)
    return {"ok": True, "selected": catalog.selected(body.role), "gpu": catalog.selected_gpu(body.role)}


@app.post("/api/gemini/test")
def gemini_test():
    try:
        return {"ok": True, "reply": ai.test()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/brain/test")
def brain_test():
    """One small call to the selected AI brain (the first call of a session starts the GPU: about 1-2 min)."""
    try:
        return {"ok": True, "reply": ai.test(), "provider": ai.provider()}
    except Exception as e:
        return {"ok": False, "error": str(e)[:600]}


_last_warm = [0.0]


@app.post("/api/brain/warm")
def brain_warm():
    """Starts the Modal brain's GPU in the background when a form opens, so the plan is quicker (no-op for Gemini
    and at most once every 2 minutes)."""
    import time
    if ai.provider() != "modal" or time.time() - _last_warm[0] < 120:
        return {"ok": True, "started": False}
    _last_warm[0] = time.time()
    # own thread: a 2-3 min cold start must not hold a job slot
    threading.Thread(target=lambda: studio.brain_chat("", "Say ok.", [], None, 4, 0.0), daemon=True).start()
    return {"ok": True, "started": True}


@app.get("/api/ig/account")
def ig_account():
    try:
        return {"ok": True, "account": instagram.account()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/ig/redirect-uri")
def ig_redirect_uri():
    try:
        return {"uri": instagram.redirect_uri()}
    except Exception as e:
        return {"uri": "", "error": str(e)}


@app.get("/api/ig/login")
def ig_login():
    try:
        return RedirectResponse(instagram.login_url())
    except Exception as e:
        return HTMLResponse(f"<p>{e}</p><p><a href='/#setup'>Back to Setup</a></p>", status_code=400)


@app.get("/api/ig/callback")
def ig_callback(code: str = "", state: str = "", error_description: str = ""):
    if not code:
        return RedirectResponse("/#setup?ig=" + (error_description or "cancelled"))
    try:
        me = instagram.finish_login(code, state)
        return RedirectResponse(f"/#setup?ig=connected:{me.get('username', '')}")
    except Exception as e:
        return RedirectResponse("/#setup?ig=" + str(e)[:200])


class TokenIn(BaseModel):
    token: str


@app.post("/api/ig/token")
def ig_token(body: TokenIn):
    try:
        return {"ok": True, "account": instagram.save_token(body.token)}
    except Exception as e:
        instagram.disconnect()
        return {"ok": False, "error": str(e)}


@app.post("/api/ig/refresh")
def ig_refresh():
    try:
        return {"ok": True, "account": instagram.refresh()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/ig/disconnect")
def ig_disconnect():
    instagram.disconnect()
    return {"ok": True}
