"""Paths, tools and constants. Everything the app writes lives in ./data (database, media, browser profile)."""
import glob
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MEDIA = DATA / "media"
TEMPLATES = ROOT / "templates"
WEB = ROOT / "web"
MEDIA.mkdir(parents=True, exist_ok=True)

# SQLite by default; set DATABASE_URL=postgresql+psycopg://user:pass@localhost/autoinsta to use Postgres instead
DB_URL = os.environ.get("DATABASE_URL", f"sqlite:///{(DATA / 'app.db').as_posix()}")
PORT = int(os.environ.get("PORT", "8000"))

MODAL_APP = "auto-insta"
MEDIA_VOLUME = "auto-insta-media"
GPU_USD_PER_S = 1.95 / 3600      # Modal L40S list price; the Setup page shows Modal's real bill
USD_INR = 88
MODAL_FREE_USD = 30

POST_W, POST_H = 1080, 1350      # Instagram 4:5 feed post
GEN_W, GEN_H = 1072, 1344        # model size (multiples of 16), scaled to the post size when rendering
REEL_W, REEL_H = 1080, 1920


def _find(name: str, patterns: list[str]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for pat in patterns:
        hits = sorted(glob.glob(os.path.expandvars(pat)))
        if hits:
            return hits[-1]
    return ""


FFMPEG = _find("ffmpeg", [r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe"])
EDGE = _find("msedge", [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"])
