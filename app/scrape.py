"""Product pages -> name, price and image URLs, and images saved as PNG.

Two ways in, both ending in the same product record:
1. read_product(url): a plain HTTP request, for shops that serve their pages to scripts.
2. from_capture(...): data sent by the "Send to ShopToReel" bookmark from a page open in the user's own browser.
   Shops with bot protection (Meesho answers scripts with 403 / an Akamai challenge) go this way; the app does not
   try to get around a site's bot protection.
Product data comes from the page's JSON-LD (schema.org Product), with Open Graph meta tags as the fallback.
"""
import html as htmllib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .config import FFMPEG

UA = "Mozilla/5.0 (compatible; ShopToReel/1.0; personal product poster)"


class Blocked(Exception):
    """The shop refused an automated request; use the browser bookmark instead."""


def _json_ld(page: str) -> list:
    found = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        raw = m.group(1).strip()
        for text in (raw, htmllib.unescape(raw)):
            try:
                found.append(json.loads(text))
                break
            except ValueError:
                continue
    return found


def _find_product(obj):
    if isinstance(obj, list):
        for o in obj:
            r = _find_product(o)
            if r:
                return r
    elif isinstance(obj, dict):
        t = obj.get("@type")
        if t == "Product" or (isinstance(t, list) and "Product" in t):
            return obj
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in obj:
                r = _find_product(obj[key])
                if r:
                    return r
    return None


def _meta(page: str, prop: str) -> str:
    m = re.search(rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]*content=["\']([^"\']*)', page, re.I) or \
        re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(prop)}["\']', page, re.I)
    return htmllib.unescape(m.group(1)).strip() if m else ""


def _to_price(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(re.sub(r"[^\d.]", "", str(v)) or "x")
    except ValueError:
        return None


def _offer_price(offers) -> float | None:
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        return None
    for k in ("price", "lowPrice", "highPrice"):
        p = _to_price(offers.get(k))
        if p is not None:
            return p
    return None


def better_image(url: str) -> str:
    """Asks Meesho's image server for a 1024 px version (its default is 512)."""
    if "images.meesho.com" in url:
        return url.split("?")[0] + "?width=1024"
    return url


def make_product(url: str, name: str, price, images: list[str], description: str = "") -> dict:
    seen, uniq = set(), []
    for u in images:
        if isinstance(u, str) and u.startswith("http"):
            u = better_image(htmllib.unescape(u))
            if u not in seen:
                seen.add(u)
                uniq.append(u)
    name = re.sub(r"\s+", " ", htmllib.unescape(name or "")).strip()
    if not name or not uniq:
        raise ValueError("The page has no product name or image")
    return {"url": url, "name": name, "price": _to_price(price), "images": uniq[:6],
            "description": htmllib.unescape(description or "")[:500],
            "site": urlparse(url).netloc.replace("www.", "")}


def parse_page(page: str, url: str) -> dict | None:
    product = None
    for ld in _json_ld(page):
        product = _find_product(ld)
        if product:
            break
    name, price, images, desc = "", None, [], ""
    if product:
        name = product.get("name") or ""
        desc = product.get("description") or ""
        img = product.get("image") or []
        for i in (img if isinstance(img, list) else [img]):
            images.append(i.get("url") if isinstance(i, dict) else i)
        price = _offer_price(product.get("offers"))
    name = name or _meta(page, "og:title")
    if not images and _meta(page, "og:image"):
        images = [_meta(page, "og:image")]
    if price is None:
        price = _to_price(_meta(page, "product:price:amount") or _meta(page, "og:price:amount"))
    try:
        return make_product(url, name, price, images, desc)
    except ValueError:
        return None


def read_product(url: str) -> dict:
    """Plain request. Raises Blocked when the shop refuses scripts, ValueError when the page has no product data."""
    try:
        r = httpx.get(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                                    "Accept-Language": "en-IN,en;q=0.9"}, follow_redirects=True, timeout=20)
    except httpx.HTTPError as e:
        raise ValueError(f"Could not open the link: {e}") from e
    if r.status_code in (401, 403, 429, 503) or "akamai" in r.text[:5000].lower():
        raise Blocked(urlparse(url).netloc)
    if r.status_code != 200:
        raise ValueError(f"The shop answered {r.status_code}")
    data = parse_page(r.text, str(r.url))
    if data is None:
        raise Blocked(urlparse(url).netloc)   # often a script-rendered page; the bookmark reads it after it loads
    return data


def download_image(url: str, dest: Path) -> Path:
    """Downloads an image (AVIF, WebP, JPEG...) and saves it as PNG via FFmpeg."""
    r = httpx.get(url, headers={"User-Agent": UA}, follow_redirects=True, timeout=60)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = dest.with_suffix(".src")
    raw.write_bytes(r.content)
    try:
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(raw), "-frames:v", "1", str(dest)], check=True)
    finally:
        raw.unlink(missing_ok=True)
    return dest


def bookmarklet(port: int, key: str) -> str:
    """The "Send to ShopToReel" bookmark: reads the product from the open page and opens the local app's capture page."""
    js = (
        "(()=>{let p=null;const f=o=>{if(!o||p)return;if(Array.isArray(o))return o.forEach(f);if(typeof o!=='object')return;"
        "const t=o['@type'];if(t==='Product'||(Array.isArray(t)&&t.includes('Product'))){p=o;return}"
        "['@graph','mainEntity'].forEach(k=>f(o[k]))};"
        "document.querySelectorAll('script[type=\"application/ld+json\"]').forEach(s=>{try{f(JSON.parse(s.textContent))}catch(e){}});"
        "const m=n=>(document.querySelector('meta[property=\"'+n+'\"],meta[name=\"'+n+'\"]')||{}).content||'';"
        "let imgs=[],name=m('og:title')||document.title,price='';"
        "if(p){name=p.name||name;let i=p.image||[];(Array.isArray(i)?i:[i]).forEach(x=>{x=typeof x==='string'?x:x&&x.url;if(x)imgs.push(x)});"
        "let o=Array.isArray(p.offers)?p.offers[0]:p.offers;if(o)price=o.price||o.lowPrice||''}"
        "if(!imgs.length&&m('og:image'))imgs.push(m('og:image'));"
        "const q=new URLSearchParams({url:location.href,name:name,price:String(price),images:JSON.stringify(imgs.slice(0,6)),"
        f"key:'{key}'}});"
        f"window.open('http://127.0.0.1:{port}/capture?'+q,'autoinsta','width=520,height=700')}})()"
    )
    return "javascript:" + js
