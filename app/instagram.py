"""Instagram API with Instagram Login (Business or Creator account): connect, publish a post or reel, scheduling.

Publishing = create a media container from a public URL (the file is uploaded to the Modal media endpoint for a
few minutes), wait until Instagram has processed it, publish it, then delete the public copy.
Instagram's API has no scheduling of its own, so scheduled items are published by this app's scheduler at that time
(the app has to be running then)."""
import secrets
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx

from . import db, studio
from .config import MEDIA, PORT

GRAPH = "https://graph.instagram.com"          # Instagram User tokens (IGAA...)
FB_GRAPH = "https://graph.facebook.com"        # Facebook tokens (EAA...) for an Instagram account linked to a Page
SCOPES = "instagram_business_basic,instagram_business_content_publish"
IG_FIELDS = "username,name,profile_picture_url,followers_count,media_count"


def version() -> str:
    return db.get_setting("ig_api_version", "v23.0")


def token() -> str:
    return db.get_setting("ig_token")


def is_facebook() -> bool:
    return db.get_setting("ig_host") == "facebook"


def _base() -> str:
    return FB_GRAPH if is_facebook() else GRAPH


def _get(path: str, **params) -> dict:
    r = httpx.get(f"{_base()}/{version()}/{path}", params={**params, "access_token": token()}, timeout=30)
    return _check(r)


def _post(path: str, **data) -> dict:
    r = httpx.post(f"{_base()}/{version()}/{path}", data={**data, "access_token": token()}, timeout=60)
    return _check(r)


def clean_token(t: str) -> str:
    """Copying from the dashboard sometimes brings quotes, spaces, line breaks or a 'Bearer ' prefix."""
    t = "".join(t.split()).strip("\"'")
    return t[6:] if t.lower().startswith("bearer") else t


def _check(r: httpx.Response) -> dict:
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError(f"Instagram {r.status_code}: {r.text[:300]}")
    if r.status_code != 200 or "error" in j:
        err = j.get("error", {}) if isinstance(j, dict) else {}
        raise RuntimeError(f"Instagram: {err.get('message') or r.text[:300]}")
    return j


# ---- connect ----

def account() -> dict:
    """The connected account, from Instagram (raises if the token is missing or invalid)."""
    if not token():
        raise RuntimeError("Not connected")
    if is_facebook():
        try:
            me = _get(db.get_setting("ig_user_id"), fields=IG_FIELDS)
        except RuntimeError:     # some unified-login tokens may only read the basic fields
            me = _get(db.get_setting("ig_user_id"), fields="id,username")
        return {**me, "account_type": db.get_setting("ig_link", "via Facebook")}
    return _get("me", fields="user_id,account_type," + IG_FIELDS)


def _find_linked_instagram() -> dict:
    """Facebook-style token: find the Instagram professional account it can publish to.
    1. Unified login (new Meta apps, business-portfolio system-user token): /me/assigned_instagram_accounts
    2. Classic Facebook login: the Instagram account linked to one of the user's Facebook Pages."""
    errors = []
    try:
        accts = _get("me/assigned_instagram_accounts", fields="id,username").get("data", [])
        if accts:
            return {**accts[0], "link": "Unified login"}
        errors.append("no Instagram account is assigned to this token's business portfolio")
    except RuntimeError as e:
        errors.append(f"assigned accounts: {e}")
    try:
        pages = _get("me/accounts", fields=f"name,instagram_business_account{{id,{IG_FIELDS}}}").get("data", [])
        for p in pages:
            ig = p.get("instagram_business_account")
            if ig:
                return {**ig, "link": f"via Page {p.get('name', '')}"}
        errors.append("no Facebook Page with a linked Instagram account")
    except RuntimeError as e:
        errors.append(f"pages: {e}")
    raise RuntimeError("This Facebook-type token can't see an Instagram account (" + "; ".join(errors) + "). "
                       "In the Meta dashboard, check that your Instagram account is added under Generate access "
                       "tokens and that the token was generated for it.")


def save_token(access_token: str, expires_in: int | None = None) -> dict:
    t = clean_token(access_token)
    if not t:
        raise RuntimeError("The token is empty")
    db.set_settings({"ig_token": t, "ig_host": "instagram" if t.startswith("IG") else "facebook",
                     "ig_token_saved": datetime.utcnow().isoformat(),
                     "ig_token_expires": (datetime.utcnow() + timedelta(seconds=expires_in)).isoformat()
                     if expires_in else ""})
    try:
        if is_facebook():
            me = _find_linked_instagram()
            db.set_settings({"ig_user_id": me["id"], "ig_username": me.get("username", ""), "ig_link": me["link"]})
            return account()
        me = account()
    except RuntimeError as e:
        if "parse" in str(e).lower():
            raise RuntimeError(f"{e}. The token looks incomplete or isn't an Instagram/Facebook token "
                               f"(it starts with '{t[:4]}…', {len(t)} characters; a full token is 150-250). "
                               "Use the Copy button next to the generated token and paste it again.") from e
        raise
    db.set_settings({"ig_user_id": me.get("user_id") or me.get("id"), "ig_username": me.get("username", "")})
    return me


def refresh() -> dict:
    """Long-lived tokens last 60 days; refreshing (allowed once it is 24 h old) gives another 60."""
    if is_facebook():
        raise RuntimeError("Facebook tokens can't be refreshed here; generate a new one when it expires")
    r = httpx.get(f"{GRAPH}/refresh_access_token", params={"grant_type": "ig_refresh_token", "access_token": token()},
                  timeout=30)
    j = _check(r)
    return save_token(j["access_token"], j.get("expires_in"))


def disconnect() -> None:
    db.set_settings({"ig_token": "", "ig_user_id": "", "ig_username": "", "ig_token_expires": "", "ig_token_saved": "",
                     "ig_host": "", "ig_link": ""})


def redirect_uri() -> str:
    return f"{studio.web_url()}/ig/callback"


def login_url() -> str:
    """Unified login (configuration ID set): Facebook Login for Business dialog. Otherwise Instagram business login."""
    app_id = db.get_setting("ig_app_id")
    if not app_id or not db.get_setting("ig_app_secret"):
        raise RuntimeError("Add your app ID and secret first")
    state = f"{secrets.token_urlsafe(16)}.{PORT}"
    db.set_settings({"ig_oauth_state": state})
    if db.get_setting("ig_config_id"):
        return "https://www.facebook.com/dialog/oauth?" + urlencode({
            "client_id": app_id, "config_id": db.get_setting("ig_config_id"), "redirect_uri": redirect_uri(),
            "response_type": "code", "override_default_response_type": "true", "state": state})
    return "https://www.instagram.com/oauth/authorize?" + urlencode({
        "client_id": app_id, "redirect_uri": redirect_uri(), "response_type": "code", "scope": SCOPES,
        "state": state, "enable_fb_login": "0", "force_authentication": "1"})


def finish_login(code: str, state: str) -> dict:
    if not state or state != db.get_setting("ig_oauth_state"):
        raise RuntimeError("Login state did not match; start again from the Setup page")
    db.set_settings({"ig_oauth_state": ""})
    app_id, secret = db.get_setting("ig_app_id"), db.get_setting("ig_app_secret")
    code = code.split("#")[0]
    if db.get_setting("ig_config_id"):
        r = httpx.get(f"{FB_GRAPH}/{version()}/oauth/access_token", params={
            "client_id": app_id, "client_secret": secret, "redirect_uri": redirect_uri(), "code": code}, timeout=30)
        j = _check(r)
        return save_token(j["access_token"], j.get("expires_in"))
    r = httpx.post("https://api.instagram.com/oauth/access_token", data={
        "client_id": app_id, "client_secret": secret, "grant_type": "authorization_code",
        "redirect_uri": redirect_uri(), "code": code}, timeout=30)
    short = _check(r)
    r = httpx.get(f"{GRAPH}/access_token", params={"grant_type": "ig_exchange_token", "client_secret": secret,
                                                   "access_token": short["access_token"]}, timeout=30)
    long = _check(r)
    return save_token(long["access_token"], long.get("expires_in"))


# ---- publish ----

def _wait_ready(container: str, timeout_s: int = 600) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        st = _get(container, fields="status_code,status")
        code = st.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the media: {st.get('status', code)}")
        time.sleep(5)
    raise RuntimeError("Instagram took too long to process the media")


def publish(item_id: str) -> None:
    item = db.get_item(item_id)
    if item is None or item.status != "ready":
        return
    user = db.get_setting("ig_user_id")
    if not token() or not user:
        db.update_item(item_id, ig_status="failed", ig_error="Instagram is not connected (Setup page)")
        return
    db.update_item(item_id, ig_status="publishing", ig_error="")
    name = ""
    try:
        url, name = studio.upload_public(MEDIA / item.media)
        common = {"caption": item.caption[:2200]}
        if db.get_setting("ig_ai_label", "0") == "1":
            common["is_ai_generated"] = "true"
        if item.kind == "post":
            c = _post(f"{user}/media", image_url=url, **common)
        else:
            c = _post(f"{user}/media", media_type="REELS", video_url=url, share_to_feed="true", **common)
        _wait_ready(c["id"])
        m = _post(f"{user}/media_publish", creation_id=c["id"])
        link = ""
        try:
            link = _get(m["id"], fields="permalink").get("permalink", "")
        except Exception:
            pass
        db.update_item(item_id, ig_status="posted", ig_media_id=m["id"], ig_permalink=link, ig_scheduled_at=None)
    except Exception as e:
        db.update_item(item_id, ig_status="failed", ig_error=str(e)[:1000])
    finally:
        if name:
            studio.remove_public(name)


def scheduler_loop(stop: threading.Event) -> None:
    """Publishes scheduled items when their time comes; also refreshes the token when it is 30+ days old."""
    while not stop.wait(30):
        try:
            due = [i for i in db.list_items() if i.ig_status == "scheduled" and i.ig_scheduled_at
                   and i.ig_scheduled_at <= db.now()]
            for i in due:
                publish(i.id)
            saved = db.get_setting("ig_token_saved")
            if token() and not is_facebook() and saved and datetime.utcnow() - datetime.fromisoformat(saved) > timedelta(days=30):
                refresh()
        except Exception:
            pass
