"""HTML templates -> images (headless Edge via Playwright, reading local files only), tag layout, FFmpeg helpers."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from .config import FFMPEG, POST_H, POST_W, TEMPLATES

# Playwright starts the browser as a subprocess from its own event loop; on Windows only the Proactor loop can do
# that, and uvicorn switches the default to the Selector loop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def render_html(template: str, data: dict, out: Path, w: int, h: int, transparent: bool = False,
                jpeg: bool = False) -> dict:
    """Renders templates/<template> with window.DATA = data; returns window.TAGS (tag boxes) if the page sets it."""
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True, args=["--allow-file-access-from-files"])
        try:
            pg = b.new_page(viewport={"width": w, "height": h})
            pg.add_init_script("window.DATA = " + json.dumps(data, ensure_ascii=False) + ";")
            pg.goto((TEMPLATES / template).as_uri())
            pg.wait_for_function("window.RENDERED === true", timeout=45000)
            tags = pg.evaluate("window.TAGS || []")
            out.parent.mkdir(parents=True, exist_ok=True)
            if jpeg:
                pg.screenshot(path=str(out), type="jpeg", quality=93, clip={"x": 0, "y": 0, "width": w, "height": h})
            else:
                pg.screenshot(path=str(out), omit_background=transparent, clip={"x": 0, "y": 0, "width": w, "height": h})
            return {"tags": tags}
        finally:
            b.close()


# ---- price-tag placement ----

HEADER_BOTTOM = 175          # pill + title ribbon
MARGIN = 14


def _tag_size(name: str, has_price: bool) -> tuple[float, float]:
    lines = name.split("\n")
    w = max(len(l) for l in lines) * 10.2 + 34
    h = len(lines) * 20.5 + 18 + (44 if has_price else 0)
    return min(max(w, 120 if has_price else 80), 230), h


def _overlap(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return max(0, min(ax1, bx1) - max(ax0, bx0)) * max(0, min(ay1, by1) - max(ay0, by0))


def layout(names: list[str], prices: list[str], boxes: list[list[float]], w: int = POST_W, h: int = POST_H) -> list[dict]:
    """Picks a spot for each tag next to its product (boxes normalized 0-1) so tags stay inside the frame, below the
    header and off the products and each other. Returns template products [{name, price, tag, to, bend}]."""
    px = [[b[0] * w, b[1] * h, b[2] * w, b[3] * h] for b in boxes]
    placed, out = [], []
    for i, (name, price, (x0, y0, x1, y1)) in enumerate(zip(names, prices, px)):
        tw, th = _tag_size(name, bool(price))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        gap = 70
        cands = {
            "left": (x0 - gap - tw / 2, cy), "right": (x1 + gap + tw / 2, cy),
            "above": (cx, y0 - gap - th / 2), "below": (cx, y1 + gap + th / 2),
            "upleft": (x0 - gap * .7 - tw / 2, y0 - gap * .4), "upright": (x1 + gap * .7 + tw / 2, y0 - gap * .4),
            "downleft": (x0 - gap * .7 - tw / 2, y1 + gap * .4), "downright": (x1 + gap * .7 + tw / 2, y1 + gap * .4),
        }
        best = None
        for side, (tx, ty) in cands.items():
            rect = [tx - tw / 2, ty - th / 2, tx + tw / 2, ty + th / 2]
            score = 0.0
            # outside the frame or under the header
            score += max(0, MARGIN - rect[0]) * 400 + max(0, rect[2] - (w - MARGIN)) * 400
            score += max(0, (HEADER_BOTTOM + 8) - rect[1]) * 400 + max(0, rect[3] - (h - MARGIN)) * 400
            # covering products (own product counts more) or other tags
            for j, b in enumerate(px):
                score += _overlap(rect, b) * (3.0 if j == i else 1.5)
            for r in placed:
                score += _overlap(rect, [r[0] - 10, r[1] - 10, r[2] + 10, r[3] + 10]) * 6
            score += {"left": 0, "right": 0, "above": 30, "below": 60}.get(side, 15) * 40
            if best is None or score < best[0]:
                best = (score, side, tx, ty, rect)
        _, side, tx, ty, rect = best
        placed.append(rect)
        # arrow tip: toward the product centre, stopping a little inside the box edge facing the tag
        ax = min(max(tx, x0 + (x1 - x0) * .25), x1 - (x1 - x0) * .25)
        ay = min(max(ty, y0 + (y1 - y0) * .25), y1 - (y1 - y0) * .25)
        bend = 32 if (tx < cx) == (ty < cy) else -32
        out.append({"name": name, "price": price, "tag": [round(tx), round(ty)], "to": [round(ax), round(ay)],
                    "bend": bend})
    return out


def spot_boxes(spots: list[tuple[float, float]], size: float = 0.16) -> list[list[float]]:
    """Fallback product boxes around the spots the prompt asked for (no vision model)."""
    return [[x - size / 2, y - size * .55, x + size / 2, y + size * .55] for x, y in spots]


# ---- images and video ----

def product_sheet(photos: list[Path], out: Path, tile: int = 512, gap: int = 24) -> Path:
    """Grid of 4-6 product photos (2 columns) on white, for Qwen's 3-image limit."""
    rows = (len(photos) + 1) // 2
    sheet = Image.new("RGB", (2 * tile + 3 * gap, rows * tile + (rows + 1) * gap), "white")
    for i, p in enumerate(photos):
        im = Image.open(p).convert("RGB")
        im.thumbnail((tile, tile))
        r, c = divmod(i, 2)
        x = gap + c * (tile + gap) + (tile - im.width) // 2
        y = gap + r * (tile + gap) + (tile - im.height) // 2
        sheet.paste(im, (x, y))
    sheet.save(out)
    return out


def jpeg_thumb(src: Path, out: Path, width: int = 480) -> Path:
    im = Image.open(src).convert("RGB")
    im.thumbnail((width, width * 2))
    im.save(out, quality=85)
    return out


def ffmpeg(*args: str) -> None:
    r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg: " + r.stderr[-1500:])


def probe(clip: Path) -> tuple[float, float]:
    """(duration in seconds, frames per second) of a video."""
    exe = str(Path(FFMPEG).with_name("ffprobe" + Path(FFMPEG).suffix))
    r = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,nb_frames",
                        "-show_entries", "format=duration", "-of", "json", str(clip)], capture_output=True, text=True)
    info = json.loads(r.stdout or "{}")
    num, _, den = info["streams"][0]["r_frame_rate"].partition("/")
    fps = float(num) / float(den or 1)
    frames = info["streams"][0].get("nb_frames")
    dur = int(frames) / fps if frames else float(info["format"]["duration"])
    return dur, fps


def edit_reel(clips: list[Path], clip_s: float, hook_png: Path | None, card_png: Path, out: Path,
              hook_s: float = 2.8, card_from: float = 1.2, src_fps: float = 16, real: bool = False) -> float:
    """Joins the clips with 0.5 s crossfades, smooths low frame rates to 32 fps, scales to 1080x1920, overlays the
    hook (start) and the price card, adds a silent audio track. Returns the duration in seconds.
    Clips at 30 fps or more (High quality: already upscaled + RIFE on the GPU) get no CPU interpolation."""
    fps = round(src_fps)
    smooth = fps < 30
    out_fps = 32 if smooth else fps
    xf = 0.5
    args: list[str] = []
    for c in clips:
        args += ["-i", str(c)]
    n = len(clips)
    extra = 0
    if hook_png:
        args += ["-loop", "1", "-i", str(hook_png)]
        extra += 1
    args += ["-loop", "1", "-i", str(card_png)]
    args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    hook_i, card_i, audio_i = n, n + extra, n + extra + 1
    f = [f"[{i}:v]fps={fps},settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v{i}]" for i in range(n)]
    last = "v0"
    for i in range(1, n):
        f.append(f"[{last}][v{i}]xfade=transition=fade:duration={xf}:offset={i * (clip_s - xf):.3f}[x{i}]")
        last = f"x{i}"
    total = n * clip_s - (n - 1) * xf
    smoothing = "minterpolate=fps=32:mi_mode=mci:mc_mode=aobmc:vsbmc=1," if smooth else ""
    # real: a phone-camera finish - slightly calmer colour and fine moving grain, which breaks the waxy AI smoothness
    finish = ",eq=saturation=0.92:contrast=1.03:gamma=0.98,noise=c0s=7:c1s=3:c2s=3:allf=t" if real else ""
    f.append(f"[{last}]{smoothing}scale=1080:1920:flags=lanczos{finish}[base]")
    cur = "base"
    if hook_png:
        f.append(f"[{hook_i}:v]format=rgba,fade=t=out:st={hook_s - 0.4}:d=0.4:alpha=1[hk]")
        f.append(f"[{cur}][hk]overlay=0:0:enable='lt(t,{hook_s})':shortest=1[h1]")
        cur = "h1"
    f.append(f"[{card_i}:v]format=rgba,fade=t=in:st={card_from}:d=0.4:alpha=1[cd]")
    f.append(f"[{cur}][cd]overlay=0:0:enable='gte(t,{card_from})':shortest=1,format=yuv420p[outv]")
    args += ["-filter_complex", ";".join(f), "-map", "[outv]", "-map", f"{audio_i}:a", "-t", f"{total:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(out_fps), "-c:a", "aac", "-b:a", "128k",
             "-movflags", "+faststart", str(out)]
    ffmpeg(*args)
    return total
