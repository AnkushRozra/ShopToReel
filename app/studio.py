"""Calls into the user's deployed Modal app (modal_app.py): GPU image/video generation, the AI brain, model
installs, public media upload, billing. The Modal account comes from the token saved in Setup (or, if none is saved,
the Modal CLI login on this PC)."""
import json
import os
import random
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import modal

from . import catalog
from .config import MEDIA_VOLUME, MODAL_APP, ROOT
from .db import get_setting

STARTUP_S = 25           # rough container start + model load per call, for the local cost estimate
MODELS_VOLUME = "product-video-models"
PROGRESS_DICT = "auto-insta-progress"

_client_lock = threading.Lock()
_client_cache: dict = {}


# ---------------------------------------------------------------- account

def credentials() -> tuple[str, str]:
    return get_setting("modal_token_id", "").strip(), get_setting("modal_token_secret", "").strip()


def client():
    """A Modal client for the saved token, or None to use this PC's Modal CLI login."""
    tid, sec = credentials()
    if not (tid and sec):
        return None
    with _client_lock:
        if _client_cache.get("key") != (tid, sec):
            _client_cache.update(key=(tid, sec), client=modal.Client.from_credentials(tid, sec))
        return _client_cache["client"]


def _cli_env() -> dict:
    env = {**os.environ, "PYTHONUTF8": "1"}
    tid, sec = credentials()
    if tid and sec:
        env.update(MODAL_TOKEN_ID=tid, MODAL_TOKEN_SECRET=sec)
    return env


def _modal_cli(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    exe = Path(sys.executable).with_name("modal.exe" if os.name == "nt" else "modal")
    return subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=timeout, cwd=ROOT, env=_cli_env())


def test_token(token_id: str, token_secret: str) -> str:
    """Checks a token by listing apps with it; returns the workspace's apps count message or raises."""
    exe = Path(sys.executable).with_name("modal.exe" if os.name == "nt" else "modal")
    env = {**os.environ, "PYTHONUTF8": "1", "MODAL_TOKEN_ID": token_id.strip(), "MODAL_TOKEN_SECRET": token_secret.strip()}
    r = subprocess.run([str(exe), "app", "list", "--json"], capture_output=True, text=True, timeout=60, cwd=ROOT, env=env)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "Modal rejected the token")
    try:
        apps = json.loads(r.stdout)
    except ValueError:
        apps = []
    return f"Token works ({len(apps)} app(s) in the workspace)"


# ---------------------------------------------------------------- generation

def _cls(name: str, gpu: str | None = None):
    c = modal.Cls.from_name(MODAL_APP, name, client=client())
    return c.with_options(gpu=gpu) if gpu else c


def _studio(role: str):
    gpu = catalog.selected_gpu(role)
    return _cls("Studio", gpu)(), gpu


def seed() -> int:
    return random.randint(0, 2**31 - 1)


def _payload(p: Path) -> tuple[bytes, str]:
    return p.read_bytes(), p.suffix.lower()


def _usd(seconds: float, gpu: str) -> float:
    return (seconds + STARTUP_S) * catalog.usd_per_s(gpu)


def images(photos: list[Path], prompt: str, w: int, h: int, seeds: list[int]) -> list[dict]:
    """One image per seed with the selected image model, in parallel. Returns [{seed, data, seconds, usd}]."""
    s, gpu = _studio("image")
    sp = catalog.spec("image")
    payload = [_payload(p) for p in photos[:3]]
    calls = [(sd, s.image.spawn(payload, prompt, w // 16 * 16, h // 16 * 16, sd, sp)) for sd in seeds]
    out = []
    for sd, call in calls:
        r = call.get()
        out.append({"seed": sd, "data": r["data"], "seconds": r["seconds"], "usd": _usd(r["seconds"], gpu)})
    return out


def images_per_prompt(photos: list[Path], prompts: list[str], w: int, h: int) -> list[dict]:
    """One image per prompt (same reference photos), in parallel. Returns [{seed, data, seconds, usd}]."""
    s, gpu = _studio("image")
    sp = catalog.spec("image")
    payload = [_payload(p) for p in photos[:3]]
    calls = [(sd, s.image.spawn(payload, pr, w // 16 * 16, h // 16 * 16, sd, sp)) for pr in prompts for sd in [seed()]]
    return [{"seed": sd, **(r := c.get()), "usd": _usd(r["seconds"], gpu)} for sd, c in calls]


def videos(shots: list[tuple[Path, str, int]], res: str = "720", frames: int = 81,
           quality: str = "standard") -> list[dict]:
    """One clip per (start image, prompt, seed) with the selected video model, in parallel.
    Returns [{data, seconds, usd}]. quality="high" returns finished 1080x1920 clips (upscaled + RIFE on the GPU)."""
    s, gpu = _studio("video")
    sp = catalog.spec("video")
    calls = [s.video.spawn(_payload(img), prompt, res, frames, sd, quality, sp) for img, prompt, sd in shots]
    out = []
    for call in calls:
        r = call.get()
        out.append({"data": r["data"], "seconds": r["seconds"], "usd": _usd(r["seconds"], gpu)})
    return out


def brain_chat(system: str, text: str, images: list[bytes], schema: dict | None, max_tokens: int = 2048,
               temperature: float = 0.4) -> dict:
    """One call to the selected AI brain. Returns {text, seconds, tokens, usd}."""
    mid = catalog.selected("brain")
    m = catalog.MODELS[mid]
    gpu = catalog.selected_gpu("brain")
    b = _cls("Brain", gpu)(model=m["spec"]["path"], max_len=m["spec"]["max_len"])
    r = b.chat.remote(system, text, list(images), schema, max_tokens, temperature)
    return {**r, "usd": r["seconds"] * catalog.usd_per_s(gpu), "model": mid}


# ---------------------------------------------------------------- models on the user's Modal

def _models_vol():
    return modal.Volume.from_name(MODELS_VOLUME, create_if_missing=True, client=client())


def volume_files() -> dict[str, int]:
    """Every file in the models volume: {path: bytes}."""
    out: dict[str, int] = {}
    for e in _models_vol().listdir("/", recursive=True):
        if e.type == modal.volume.FileEntryType.FILE:
            out[e.path.lstrip("/")] = e.size
    return out


def _model_bytes(mid: str, files: dict[str, int]) -> tuple[int, int]:
    """(bytes present, file entries complete count) for a catalog model."""
    have, complete = 0, 0
    for f in catalog.MODELS[mid]["files"]:
        key = catalog.file_key(f)
        if f[1]:
            if key in files:
                have += files[key]
                complete += 1
        else:
            sub = {p: s for p, s in files.items() if p.startswith(key + "/")}
            have += sum(sub.values())
            complete += int(f"{key}/config.json" in files)
    return have, complete


def _progress_dict():
    return modal.Dict.from_name(PROGRESS_DICT, create_if_missing=True, client=client())


def models_state() -> dict:
    """Catalog models with their install state on the user's Modal, plus storage totals."""
    files = volume_files()
    try:
        prog = dict(_progress_dict().items())
    except Exception:
        prog = {}
    models = []
    for mid, m in catalog.MODELS.items():
        have, complete = _model_bytes(mid, files)
        n = len(m["files"])
        state = "installed" if complete == n else ("partial" if have else "missing")
        p = prog.get(f"install-{mid}")
        if p and p.get("state") == "running" and time.time() - p.get("started", 0) < 6 * 3600:
            state = "installing"
        models.append({"id": mid, **{k: v for k, v in m.items() if k not in ("files", "spec")},
                       "state": state, "have_gb": round(have / 1e9, 2), "progress": p,
                       "gpus": catalog.gpus_for(mid), "selected": catalog.selected(m["role"]) == mid})
    known = set()
    for m in catalog.MODELS.values():
        for f in m["files"]:
            known.add(catalog.file_key(f))
    other = sum(s for p, s in files.items()
                if not any(p == k or p.startswith(k + "/") for k in known) and not p.startswith("_incoming/"))
    return {"models": models, "total_gb": round(sum(files.values()) / 1e9, 2), "other_gb": round(other / 1e9, 2),
            "selected": {r: catalog.selected(r) for r in catalog.ROLES},
            "gpu": {r: catalog.selected_gpu(r) for r in catalog.ROLES}}


def install_model(mid: str) -> str:
    """Starts downloading a catalog model into the user's volume (runs on Modal; this returns right away)."""
    m = catalog.MODELS[mid]
    fn = modal.Function.from_name(MODAL_APP, "download", client=client())
    job = f"install-{mid}"
    _progress_dict()[job] = {"state": "running", "file": 0, "of": len(m["files"]), "name": "starting",
                             "done": 0, "total": int(m["gb"] * 1e9), "error": "", "started": time.time()}
    call = fn.spawn(job, [list(f) for f in m["files"]], int(m["gb"] * 1e9))
    return call.object_id


def remove_model(mid: str) -> list[str]:
    """Deletes a model's files from the volume, keeping files another installed model also uses.
    Returns the removed paths."""
    files = volume_files()
    keep = set()
    for oid, om in catalog.MODELS.items():
        if oid == mid:
            continue
        if _model_bytes(oid, files)[1] == len(om["files"]):
            keep |= {catalog.file_key(f) for f in om["files"]}
    vol = _models_vol()
    removed = []
    for f in catalog.MODELS[mid]["files"]:
        key = catalog.file_key(f)
        if key in keep:
            continue
        exists = key in files if f[1] else any(p.startswith(key + "/") for p in files)
        if exists:
            vol.remove_file(f"/{key}", recursive=not f[1])
            removed.append(key)
    return removed


# ---- public media (Instagram's API downloads posts from a public URL) ----

def web_url() -> str:
    return modal.Function.from_name(MODAL_APP, "web", client=client()).get_web_url().rstrip("/")


def upload_public(local: Path) -> tuple[str, str]:
    """Uploads a file under a random name; returns (public URL, name). Remove it with remove_public(name)."""
    name = f"{uuid.uuid4().hex}{local.suffix.lower()}"
    vol = modal.Volume.from_name(MEDIA_VOLUME, create_if_missing=True, client=client())
    with vol.batch_upload() as b:
        b.put_file(str(local), f"/{name}")
    return f"{web_url()}/m/{name}", name


def remove_public(name: str) -> None:
    try:
        modal.Volume.from_name(MEDIA_VOLUME, client=client()).remove_file(f"/{name}")
    except Exception:
        pass


# ---- setup page ----

def status() -> dict:
    info = {"token": False, "token_source": "", "workspace": "", "deployed": False, "web_url": "", "error": ""}
    tid, _ = credentials()
    if tid:
        info.update(token=True, token_source="saved in ShopToReel")
    else:
        try:
            info["token"] = bool(modal.config.config.get("token_id"))
            info["token_source"] = "this PC's Modal login" if info["token"] else ""
        except Exception as e:
            info["error"] = str(e)
    try:
        info["web_url"] = web_url()
        info["workspace"] = info["web_url"].split("//", 1)[1].split("--", 1)[0]
        modal.Cls.from_name(MODAL_APP, "Studio", client=client()).hydrate()
        modal.Cls.from_name(MODAL_APP, "Brain", client=client()).hydrate()
        info["deployed"] = True
    except Exception as e:
        info["error"] = info["error"] or f"App not deployed (or needs a redeploy): {str(e)[:200]}"
    return info


def billing() -> dict:
    """Modal's own numbers for this month (metered cost, credits applied, billed)."""
    r = _modal_cli("billing", "summary", "--json")
    if r.returncode != 0:
        return {"error": (r.stderr or r.stdout).strip()[-400:]}
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": r.stdout[-400:]}


def deploy() -> str:
    r = _modal_cli("deploy", "modal_app.py", timeout=1800)
    out = (r.stdout + r.stderr)[-3000:]
    if r.returncode != 0:
        raise RuntimeError(out)
    return out
