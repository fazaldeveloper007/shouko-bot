"""
Proactive announcements for Kristy: daily good-morning post, new redeem-code
alerts and limited-time event announcements for one Discord server.

Everything here is config-by-env with safe defaults for Fazal's server:

  ANNOUNCE_ENABLED        master switch, default 1 (set 0 to silence all)
  ANNOUNCE_DRY_RUN        1 = fetch + log what WOULD be posted, send nothing
  MORNING_CHANNEL_ID      default 1438772091116847246 (chat channel)
  MORNING_TIME            local time, default 09:00
  MORNING_TZ              IANA zone, default Asia/Kolkata
  CODES_CHANNEL_ID        default 1438772091116847247 (clips & highlights)
  EVENTS_CHANNEL_ID       default = CODES_CHANNEL_ID
  ANNOUNCE_CHECK_MINUTES  codes/events poll cadence, default 60
  BIRTHDAY_ENABLED        character birthday wishes, default 0 (OFF; set 1 only
                          after the owner approves the recurring wish wording)
  BIRTHDAY_CHANNEL_ID     default 1438772091116847247 (clips & highlights)
  BIRTHDAY_TIME           first post time, default 09:05 (after good-morning)
  BIRTHDAY_TZ             IANA zone, default = MORNING_TZ
  BIRTHDAY_PING           1 = prepend @everyone (default 0, quiet wish)
                          Window: owner approved any time midnight-to-noon, so
                          the wish goes out 09:05-12:00 local.
  BIRTHDAY_CATCHUP        default 1: if the bot was offline for that whole
                          window (Termux killed overnight is the usual reason),
                          the missed wish still goes out later the same day -
                          with the photo only, never text-only, once per
                          character. Set 0 for the old skip-the-day behaviour.
  OFFICIAL_UIDS           comma HoYoLAB uids treated as official, default 1015537
  ANNOUNCE_CODES_MODE     off (default) | strict | community
                            off:       codes feature disabled
                            strict:    post only with fresh-release evidence in an
                                       official HoYoLAB post body (rarely fires;
                                       HoYoverse barely posts codes on HoYoLAB)
                            community: also auto-post game8-listed codes whose
                                       Date Added is fresh, with a source footer

State lives in MEMORY_DIR (default ./memory, gitignored):
  announcements_state.json (+ .bak, .marker). Seen sets are append-only and
  never reset on parse failures. Corrupt established state disables posting
  loudly instead of re-seeding and re-pinging old codes.
"""

import os
import re
import io
import json
import shutil
import asyncio
import logging
import datetime

import aiohttp
import discord

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

# Termux Python ships without IANA tzdata, so ZoneInfo("Asia/Kolkata") fails
# there. Fixed-offset fallback for the zones we actually use; anything else
# falls back to system local time (logged once at startup, not per loop tick).
_TZ_FALLBACK_OFFSETS = {
    "asia/kolkata": datetime.timezone(datetime.timedelta(hours=5, minutes=30), "IST"),
}

from gifs import GIFS
from birthdays import BIRTHDAYS, BIRTHDAY_EMOJI, BIRTHDAY_LINES, BIRTHDAY_LOCAL_ART, BIRTHDAY_EXTRA
import random
import retrying

log = logging.getLogger("kristy.announce")

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

def _flag(name, default):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")

ANNOUNCE_ENABLED = _flag("ANNOUNCE_ENABLED", "1")
DRY_RUN = _flag("ANNOUNCE_DRY_RUN", "0")
MORNING_CHANNEL_ID = os.getenv("MORNING_CHANNEL_ID", "1438772091116847246").strip()
CODES_CHANNEL_ID = os.getenv("CODES_CHANNEL_ID", "1438772091116847247").strip()
EVENTS_CHANNEL_ID = os.getenv("EVENTS_CHANNEL_ID", CODES_CHANNEL_ID).strip()
MORNING_TIME = os.getenv("MORNING_TIME", "09:00").strip()
MORNING_TZ = os.getenv("MORNING_TZ", "Asia/Kolkata").strip()
CODES_MODE = os.getenv("ANNOUNCE_CODES_MODE", "community").strip().lower()
WELCOME_ENABLED = _flag("WELCOME_ENABLED", "1")
WELCOME_CHANNEL_ID = os.getenv("WELCOME_CHANNEL_ID", "1438772091116847246").strip()
BIRTHDAY_ENABLED = _flag("BIRTHDAY_ENABLED", "0")
BIRTHDAY_CHANNEL_ID = os.getenv("BIRTHDAY_CHANNEL_ID", "1438772091116847247").strip()
BIRTHDAY_TIME = os.getenv("BIRTHDAY_TIME", "09:05").strip()
BIRTHDAY_TZ = os.getenv("BIRTHDAY_TZ", MORNING_TZ).strip()
BIRTHDAY_PING = _flag("BIRTHDAY_PING", "0")
BIRTHDAY_CATCHUP = _flag("BIRTHDAY_CATCHUP", "1")  # late same-day catch-up for a wish missed because the bot was off
BIRTHDAY_CATCHUP_MAX_TRIES = 10       # photo tries before a catch-up is given up (never text-only)
BIRTHDAY_LAST_MINUTE = int(os.getenv("BIRTHDAY_LAST_MINUTE", str(12 * 60)))  # window ends at noon local (minutes after midnight)
BIRTHDAY_LATE = os.getenv("BIRTHDAY_LATE", "").strip()  # one-time catch-up, "YYYY-MM-DD:Name": photo REQUIRED, never text-only
BIRTHDAY_LATE_MAX_TRIES = 6
BIRTHDAY_EVE = _flag("BIRTHDAY_EVE", "0")  # 0 = same day (default); 1 = wish the evening before (also set BIRTHDAY_TIME=22:00 BIRTHDAY_LAST_MINUTE=1440)
BIRTHDAY_IMG_MAX_TRIES = 5            # failed image loads before the wish goes out as text only
BIRTHDAY_IMAGE_CAP = 9 * 1024 * 1024  # splash arts run ~2 MB
try:
    CHECK_MINUTES = max(15, int(os.getenv("ANNOUNCE_CHECK_MINUTES", "60")))
except ValueError:
    CHECK_MINUTES = 60
OFFICIAL_UIDS = {u.strip() for u in os.getenv("OFFICIAL_UIDS", "1015537").split(",") if u.strip()}

MEMORY_DIR = os.getenv("MEMORY_DIR", "./memory")
STATE_PATH = os.path.join(MEMORY_DIR, "announcements_state.json")
STATE_BAK = STATE_PATH + ".bak"
STATE_MARKER = STATE_PATH + ".marker"

GAME8_CODES_URL = "https://game8.co/games/Genshin-Impact/archives/304759"
# Default code source: community API (JSON, fast). game8 is opt-in only
# (ANNOUNCE_CODES_SOURCE=game8) and is never fetched otherwise.
CODES_API_URL = "https://hoyo-codes.seria.moe/codes"
CODES_SOURCE = os.getenv("ANNOUNCE_CODES_SOURCE", "api").strip().lower()
CODES_API_TIMEOUT = 10
REDEEM_URL = "https://genshin.hoyoverse.com/en/gift?code="
NEWS_LIST_URL = "https://bbs-api-os.hoyolab.com/community/post/wapi/getNewsList"
POST_FULL_URL = "https://bbs-api-os.hoyolab.com/community/post/wapi/getPostFull"
ARTICLE_URL = "https://www.hoyolab.com/article/"
IMG_HOST_ALLOWED = "upload-os-bbs.hoyolab.com"   # the PUBLIC image host; the other one 403s

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
HOYO_HEADERS = {"x-rpc-language": "en-us"}

# Morning post fires only inside this window after MORNING_TIME; if the bot is
# offline at MORNING_TIME the day's greeting is skipped (approved policy: no
# late catch-up pings).
MORNING_WINDOW_MINUTES = 10

# Codes: conservative fresh-release phrases for strict mode (ambiguous -> hold)
FRESH_PHRASES = (
    "new redemption code", "redemption code", "special program", "new code",
)
# Community mode: game8 "Date Added" within this many days counts as fresh
COMMUNITY_FRESH_DAYS = 2
# Sanity floor for the one-time baseline seed; fewer codes than this means the
# page layout changed and we treat the parse as failed (posting stays off).
SEED_MIN_CODES = 20

# Events: skip community chatter, only real events reach the channel
EVENT_EXCLUDE_WORDS = ("discussion room", "giveaway", "top-up", "commenting", "chance to win")
MIN_EVENT_IMAGE_BYTES = 20 * 1024   # smaller than this is an icon, not a banner
MAX_EVENT_IMAGE_BYTES = 15 * 1024 * 1024

_everyone_mentions = discord.AllowedMentions(everyone=True, users=False, roles=False)

# --------------------------------------------------------------------------
# State (append-only, fail-closed)
# --------------------------------------------------------------------------

_state = None
_state_broken = False   # corrupt established state -> never post

def _default_state():
    return {
        "seeded": False,
        "seen_codes": [],
        "expired_codes": [],
        "seen_posts": [],      # official news post_ids already fetched for code evidence
        "seen_events": [],     # type-2 post_ids already evaluated
        "held_codes": {},      # code -> {"first_seen": iso, "date_added": str|None}
        "morning_last": "",    # YYYY-MM-DD of last posted morning message
        "birthday_done": {},     # date -> [character names already posted]
        "birthday_img_fail": {}, # date -> {name: failed image fetches}
        "feeds_seeded": False,  # True once events/posts baseline is recorded
        "welcomed": {"date": "", "ids": []},  # same-day welcome dedupe (date = MORNING_TZ)
    }

def load_state():
    """Fail-closed: corrupt established state disables posting, no reseed."""
    global _state, _state_broken
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                _state = {**_default_state(), **json.load(f)}
            return
        except Exception:
            log.error("announcements: state file corrupt, trying backup")
            try:
                with open(STATE_BAK, encoding="utf-8") as f:
                    _state = {**_default_state(), **json.load(f)}
                log.info("announcements: recovered state from backup")
                return
            except Exception:
                _state = _default_state()
                _state_broken = True
                log.error("announcements: state AND backup corrupt; posting DISABLED (no reseed, no reposts)")
                return
    if os.path.exists(STATE_MARKER):
        # state existed before but the file is gone: do NOT start fresh
        _state = _default_state()
        _state_broken = True
        log.error("announcements: state file missing but marker exists; posting DISABLED (no reseed, no reposts)")
        return
    _state = _default_state()  # genuine first-ever run

def save_state():
    os.makedirs(MEMORY_DIR, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)
    try:
        shutil.copyfile(STATE_PATH, STATE_BAK)
        with open(STATE_MARKER, "w") as f:
            f.write("initialized\n")
    except Exception as e:
        log.warning("announcements: backup/marker write failed: %s", e)

# --------------------------------------------------------------------------
# Fetch helpers
# --------------------------------------------------------------------------

_session = None

async def http():
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(headers=UA, timeout=aiohttp.ClientTimeout(total=30))
    return _session

async def fetch_text(url, headers=None):
    s = await http()
    async with s.get(url, headers=headers or {}) as r:
        if r.status != 200:
            log.warning("announcements: GET %s -> %s", url, r.status)
            return None
        return await r.text()

async def fetch_json(url, params=None, headers=None):
    s = await http()
    async with s.get(url, params=params or {}, headers=headers or {}) as r:
        if r.status != 200:
            log.warning("announcements: GET %s -> %s", url, r.status)
            return None
        return await r.json(content_type=None)

async def fetch_bytes(url, cap):
    s = await http()
    async with s.get(url) as r:
        if r.status != 200:
            return None, None
        ctype = (r.headers.get("Content-Type") or "").lower()
        # StreamReader.read(n) returns whatever has arrived (up to n bytes), NOT the whole body: on a slow
        # or VPN link that gave 600 B..10 KB fragments of a 700 KB image. Read until EOF, bounded by cap.
        chunks, total = [], 0
        while True:
            chunk = await r.content.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > cap:
                return None, None
            chunks.append(chunk)
        return b"".join(chunks), ctype

def sniff_image(data):
    """Return 'png'/'jpg'/'gif'/'webp' when data starts with that format's
    magic bytes, else None. A 200 response can still be an HTML error or
    challenge page; posting those bytes as event.jpg leaves a wish with no
    visible photo, so the bytes must prove they are an image first."""
    if not data:
        return None
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    return None

def image_dimensions(data):
    """Return (width, height) for png/jpg/gif/webp data, else None."""
    fmt = sniff_image(data)
    try:
        if fmt == 'png' and len(data) >= 24:
            return (int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big'))
        if fmt == 'gif' and len(data) >= 10:
            return (int.from_bytes(data[6:8], 'little'), int.from_bytes(data[8:10], 'little'))
        if fmt == 'webp' and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b'VP8X':
                return (int.from_bytes(data[24:27], 'little') + 1,
                        int.from_bytes(data[27:30], 'little') + 1)
            if chunk == b'VP8 ':
                return (int.from_bytes(data[26:28], 'little') & 0x3fff,
                        int.from_bytes(data[28:30], 'little') & 0x3fff)
            if chunk == b'VP8L' and len(data) >= 25:
                b0, b1, b2, b3 = data[21], data[22], data[23], data[24]
                w = 1 + (((b1 & 0x3f) << 8) | b0)
                h = 1 + (((b3 & 0x0f) << 10) | (b2 << 2) | ((b1 & 0xc0) >> 6))
                return (w, h)
            return None
        if fmt == 'jpg':
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xff or data[i + 1] == 0xff:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xc0, 0xc1, 0xc2):
                    return (int.from_bytes(data[i + 7:i + 9], 'big'),
                            int.from_bytes(data[i + 5:i + 7], 'big'))
                if marker == 0x01 or 0xd0 <= marker <= 0xd9:
                    i += 2
                    continue
                size = int.from_bytes(data[i + 2:i + 4], 'big')
                if size < 2:
                    return None
                i += 2 + size
    except Exception:
        return None
    return None

def image_complete(data):
    """True when data carries its format's end marker (not a truncated body)."""
    fmt = sniff_image(data)
    if not data:
        return False
    if fmt == 'png':
        return data[-12:] == b'\x00\x00\x00\x00IEND\xaeB\x60\x82'
    if fmt == 'jpg':
        return data[-2:] == b'\xff\xd9'
    if fmt == 'gif':
        return data[-1:] == b';'
    if fmt == 'webp':
        return len(data) >= 12 and int.from_bytes(data[4:8], 'little') + 8 == len(data)
    return False

# Real splash/icon art is far above this on both axes; a placeholder or stub
# image is not.
MIN_ART_DIM = 128

def valid_image(data):
    """Full proof the bytes are a real, complete image: known format, sane
    dimensions, intact stream. Magic bytes alone can pass on a truncated or
    placeholder body, which Discord then renders as a blank image."""
    if not data:
        return False
    dims = image_dimensions(data)
    if not dims or dims[0] < MIN_ART_DIM or dims[1] < MIN_ART_DIM:
        return False
    return image_complete(data)

# --------------------------------------------------------------------------
# game8 codes page parsing
# --------------------------------------------------------------------------

REWARD_RE = re.compile(r"([A-Za-z][A-Za-z'’\- ]*?)</a>\s*x\s*([\d,]+)")
DATE_ADDED_RE = re.compile(r"Date Added</b>:\s*([\d/]+)")
CLIPBOARD_RE = re.compile(r'a-clipboard__textInput"[^>]*value="([^"]+)"')

def _rows(html):
    return re.findall(r"<tr>.*?</tr>", html, flags=re.S)

def parse_game8(html):
    """Return (active, expired) or None on structural failure.
    active: list of dicts {code, rewards, date_added, special}
    expired: list of code strings
    """
    exp_idx = html.find("Expired Genshin Impact Redeem Codes")
    if exp_idx < 0:
        return None
    active_html, expired_html = html[:exp_idx], html[exp_idx:]
    sp_idx = active_html.find("Special Program")
    sp_version = None
    if sp_idx >= 0:
        head = re.sub(r"<[^>]+>", " ", active_html[sp_idx:sp_idx + 300])
        vm = re.search(r"(\d+\.\d+)", head)
        sp_version = vm.group(1) if vm else None

    active = []
    for row in _rows(active_html):
        m = CLIPBOARD_RE.search(row)
        if not m:
            continue
        code = m.group(1).strip()
        rewards = [f"{name.strip()} x{n}" for name, n in REWARD_RE.findall(row)]
        d = DATE_ADDED_RE.search(row)
        pos = active_html.find(row)
        active.append({
            "code": code,
            "rewards": rewards,
            "date_added": d.group(1).strip() if d else None,
            "special": 0 <= sp_idx <= pos,
            "program": sp_version if 0 <= sp_idx <= pos else None,
        })

    expired = []
    for row in _rows(expired_html):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S)
        if not cells:
            continue
        text = re.sub(r"<[^>]+>", "", cells[0]).strip()
        if text and " " not in text and len(text) <= 30:
            expired.append(text)
    return active, expired

def _fmt_reward(reward):
    """'Primogem x60' -> ':gem: **60 Primogems**'; others -> '**Name xN**'."""
    m = re.match(r"(.+?)\s+x([\d,]+)$", reward)
    if not m:
        return f"**{reward}**"
    name, n = m.group(1).strip(), m.group(2)
    low = name.lower()
    if low.startswith("primogem"):
        return f":gem: **{n} Primogems**"
    if low == "mora":
        return f":moneybag: **{n} Mora**"
    return f"**{name} x{n}**"

def _reward_line(rewards):
    if not rewards:
        return ""
    return "\n> " + " + ".join(_fmt_reward(r) for r in rewards)

# --------------------------------------------------------------------------
# HoYoLAB helpers
# --------------------------------------------------------------------------

async def hoyo_list(feed_type):
    d = await fetch_json(NEWS_LIST_URL, params={"gids": 2, "type": feed_type, "page_size": 20},
                         headers=HOYO_HEADERS)
    if not d or d.get("retcode") != 0:
        return []
    return d.get("data", {}).get("list") or []

async def hoyo_post(post_id):
    d = await fetch_json(POST_FULL_URL, params={"post_id": post_id}, headers=HOYO_HEADERS)
    if not d or d.get("retcode") != 0:
        return None
    return d.get("data", {}).get("post", {}).get("post")

def post_texts_and_images(post):
    """Extract (text_inserts, image_urls) from structured_content."""
    raw = post.get("structured_content") or ""
    texts, images = [], []
    try:
        nodes = json.loads(raw)
    except Exception:
        nodes = []
    for node in nodes:
        ins = node.get("insert")
        if isinstance(ins, dict) and "image" in ins:
            images.append(ins["image"])
        elif isinstance(ins, str):
            t = ins.strip()
            if t:
                texts.append(t)
    if not images:
        # fallback: html body, but ONLY the public host (the other host 403s)
        for u in re.findall(r'<img src="([^"]+)"', post.get("content") or ""):
            if IMG_HOST_ALLOWED in u:
                images.append(u)
    return texts, images

def event_details(texts):
    """Pull (duration_line, summary) out of official post text inserts."""
    duration, summary = None, None
    for i, t in enumerate(texts):
        if "event duration" in t.lower():
            for j in range(i + 1, min(i + 4, len(texts))):
                cand = texts[j].strip("* \n")
                if re.search(r"\d{4}", cand):
                    duration = cand.replace("\n", " ").strip()
                    break
    for t in texts:
        clean = t.strip()
        if len(clean) >= 20 and "click to" not in clean.lower() and "event duration" not in clean.lower():
            summary = clean[:150].rstrip() + ("..." if len(clean) > 150 else "")
            break
    return duration, summary

# --------------------------------------------------------------------------
# Post builders (approved templates, verbatim)
# --------------------------------------------------------------------------

def render_normal_code(code, rewards):
    return (
        "# New Genshin Redeem Code\n"
        " @everyone\n\n"
        f":yellow_circle:  **[{code}](<{REDEEM_URL}{code}>)**\n"
        + _reward_line(rewards)
    ).rstrip()

def render_special_codes(items):
    parts = [
        "# ⚡ Genshin Special Program Codes ⚡",
        "@everyone",
        "",
        "━━━━━━━━━━━━━━━━━━",
        "",
    ]
    for it in items:
        parts.append(f":yellow_circle: **[{it['code']}](<{REDEEM_URL}{it['code']}>)**")
        rl = _reward_line(it.get("rewards"))
        if rl:
            parts.append(rl.lstrip("\n"))
        parts.append("")
    parts += [
        "━━━━━━━━━━━━━━━━━━",
        "⏳ Redeem soon! Check the source for the expiry deadline.",
    ]
    return "\n".join(parts)

COMMUNITY_FOOTER = "\n\n*- listed by community code list, redeem to confirm*"

def render_event(name, summary, duration, post_id):
    # Official subjects can run to full sentences; keep the post well under
    # Discord's 2000-char message limit.
    name = (name or "").strip()
    if len(name) > 180:
        name = name[:177].rstrip() + "..."
    parts = [
        "# 🎪 New Limited-Time Event!",
        "@everyone",
        "",
        f"**{name}**",
    ]
    if summary:
        parts.append(f"> {summary}")
    if duration:
        parts.append(f"> 📅 {duration}")
    parts += ["", f"🔗 Details: {ARTICLE_URL}{post_id}"]
    return "\n".join(parts)

MORNING_TEXT = "Good morning @everyone"

# --------------------------------------------------------------------------
# Sending
# --------------------------------------------------------------------------

async def _get_channel(channel_id, label):
    ch = client_ref.get_channel(int(channel_id))
    if ch is None:
        try:
            ch = await client_ref.fetch_channel(int(channel_id))
        except Exception as e:
            log.error("announcements: %s channel %s not found: %s", label, channel_id, e)
            return None
    return ch

# Discord's 2000-char limit is enforced server-side; the safest accounting is
# UTF-16 code units (what Discord's own clients count), and emoji cost 2 there.
# Field-level caps keep every template far below this; the clamp is a backstop
# that drops whole trailing lines instead of cutting a URL or mention in half.
MAX_POST_UNITS = 1900

def utf16_units(text):
    return len(text.encode("utf-16-le", errors="replace")) // 2

def clamp_post(text):
    if utf16_units(text) <= MAX_POST_UNITS:
        return text
    lines, total = [], 0
    for line in text.split("\n"):
        cost = utf16_units(line) + 1  # + the newline
        if total + cost > MAX_POST_UNITS:
            if not lines:
                # even the first line is oversized: hard-truncate it by
                # units, never splitting a surrogate pair mid-emoji
                kept, used = [], 0
                for ch in line:
                    cu = utf16_units(ch)
                    if used + cu > MAX_POST_UNITS - 4:
                        break
                    kept.append(ch)
                    used += cu
                return "".join(kept).rstrip() + " ..."
            break
        lines.append(line)
        total += cost
    return "\n".join(lines).rstrip() + "\n..."

async def _post(channel_id, text, label, image=None):
    if utf16_units(text) > MAX_POST_UNITS:
        log.warning("announcements: %s post was %d UTF-16 units, clamping", label, utf16_units(text))
        text = clamp_post(text)
    if DRY_RUN:
        log.info("announcements DRY-RUN would post to %s (%s):\n%s\nimage: %s",
                 channel_id, label, text, bool(image))
        return True
    ch = await _get_channel(channel_id, label)
    if ch is None:
        return False
    try:
        kwargs = {"allowed_mentions": _everyone_mentions}
        if image is not None:
            data, ext = image
            kwargs["file"] = discord.File(io.BytesIO(data), filename=f"event.{ext}")
        msg = await ch.send(text, **kwargs)
        if image is not None and not getattr(msg, 'attachments', None):
            # Discord kept the text but the photo never attached; a text-only
            # wish is exactly what must not stay up. Remove the broken post
            # and report failure so the caller retries on the next tick. If
            # the delete itself fails, treat the post as done instead: a
            # duplicate wish is worse than one missing photo.
            log.warning("announcements: %s posted without its image, deleting and retrying", label)
            try:
                await msg.delete()
            except Exception:
                log.exception("announcements: could not delete image-less %s post; not retrying", label)
                return True
            return False
        log.info("announcements: posted %s to %s", label, channel_id)
        return True
    except Exception as e:
        # The send may have completed server-side before the error (response
        # lost on the wire). Retrying on any ambiguous outcome could
        # double-post, so look for the message we may have created: keep a
        # landed post, delete one missing its photo (only a confirmed
        # deletion may retry), and treat everything else as posted - which
        # can at worst skip one announcement for the day.
        log.warning("announcements: %s send errored (%s); checking whether it landed", label, e)
        try:
            me_id = getattr(getattr(client_ref, 'user', None), 'id', None)
            if me_id is None:
                raise RuntimeError("bot identity unknown")
            cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=120)
            async for recent in ch.history(limit=5):
                if getattr(getattr(recent, 'author', None), 'id', None) != me_id:
                    continue
                if getattr(recent, 'content', '') != text:
                    continue
                created = getattr(recent, 'created_at', None)
                if created is None or created < cutoff:
                    continue
                # It did land. If its photo is missing, remove it so the
                # caller's retry posts a complete wish; otherwise keep it.
                if image is not None and not getattr(recent, 'attachments', None):
                    log.warning("announcements: %s landed without its image after send error; deleting and retrying", label)
                    try:
                        await recent.delete()
                    except Exception:
                        log.exception("announcements: could not delete image-less %s post; not retrying", label)
                        return True
                    return False
                log.info("announcements: %s send errored but the post landed; keeping it", label)
                return True
        except Exception:
            log.exception("announcements: could not verify whether %s posted after send error; not retrying", label)
            return True
        # No match in recent history does not prove absence: Discord may have
        # created the message without it being visible to us yet. The send
        # outcome stays ambiguous, so suppress the retry - the caller treats
        # the announcement as done and at worst one post is skipped today.
        log.warning("announcements: %s send outcome ambiguous after error; not retrying", label)
        return True

# --------------------------------------------------------------------------
# Morning loop
# --------------------------------------------------------------------------


_tz_cache = {}

def _resolve_tz(name=None):
    name = name or MORNING_TZ
    if name in _tz_cache:
        return _tz_cache[name]
    tz = None
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo(name)
        except Exception:
            tz = None
    if tz is None:
        fallback = _TZ_FALLBACK_OFFSETS.get(name.strip().lower())
        if fallback is not None:
            log.warning("announcements: no tzdata for %r, using fixed UTC offset %s",
                        name, fallback)
            tz = fallback
        else:
            log.warning("announcements: bad tz %r, using system local time", name)
    _tz_cache[name] = tz
    return tz

def _now_local(tz_name=None):
    tz = _resolve_tz(tz_name)
    if tz is None:
        return datetime.datetime.now()
    return datetime.datetime.now(tz)

async def morning_loop():
    await client_ref.wait_until_ready()
    hh, mm = 9, 0
    try:
        hh, mm = (int(x) for x in MORNING_TIME.split(":")[:2])
    except Exception:
        log.warning("announcements: bad MORNING_TIME %r, using 09:00", MORNING_TIME)
    while True:
        try:
            now = _now_local()
            today = now.strftime("%Y-%m-%d")
            minutes = now.hour * 60 + now.minute
            start = hh * 60 + mm
            in_window = start <= minutes < start + MORNING_WINDOW_MINUTES
            if in_window and _state.get("morning_last") != today and not _state_broken:
                gifs = GIFS.get("good_morning") or []
                gif = random.choice(gifs) if gifs else None
                text = MORNING_TEXT + ("\n" + gif if gif else "")
                if await _post(MORNING_CHANNEL_ID, text, "morning"):
                    if not DRY_RUN:
                        _state["morning_last"] = today
                        save_state()
        except Exception:
            log.exception("announcements: morning loop error")
        await asyncio.sleep(30)


# --------------------------------------------------------------------------
# Character birthday wishes (owner request 2026-11-20): Kristy wishes each
# Genshin character happy birthday with their official art, once per day,
# any time inside the owner-approved midnight-to-noon window.
# --------------------------------------------------------------------------

# Per-character content lives in birthdays.py (BIRTHDAY_EMOJI / BIRTHDAY_LINES /
# BIRTHDAY_LOCAL_ART). Format approved by the owner on 2026-11-20:
#   # HAPPY BIRTHDAY NAME <emoji>
#
#   "<one short iconic character line>"
# plus the character's art. No generated wishes, no generic templates.

def _birthday_text(name, emoji, line):
    head = f"# HAPPY BIRTHDAY {name.upper()}" + (f" {emoji}" if emoji else "")
    text = head + "\n\n" + f'"{line}"'
    if BIRTHDAY_EXTRA.get(name):
        text += "\n\n" + BIRTHDAY_EXTRA[name]
    if BIRTHDAY_PING:
        text = "@everyone\n" + text
    return text

async def _birthday_check(now):
    """Post any not-yet-posted wishes for today's characters. Loop calls this.

    Normal window: BIRTHDAY_TIME (09:05) up to BIRTHDAY_LAST_MINUTE (12:00).
    Catch-up: if the bot was offline through that whole window, the missed wish
    still goes out later the same day, photo only (never text-only), once per
    character. Set BIRTHDAY_CATCHUP=0 to skip the day instead.
    """
    minutes = now.hour * 60 + now.minute
    try:
        hh, mm = (int(x) for x in BIRTHDAY_TIME.split(":")[:2])
    except Exception:
        hh, mm = 9, 5
    if minutes < hh * 60 + mm:
        return
    late = minutes >= BIRTHDAY_LAST_MINUTE
    if late and not BIRTHDAY_CATCHUP:
        return
    if BIRTHDAY_EVE:
        # The wish goes out the evening before: look up tomorrow's characters.
        now = now + datetime.timedelta(days=1)
    todays = list(BIRTHDAYS.get((now.month, now.day), ()))
    if (now.month, now.day) == (2, 28):
        try:
            datetime.date(now.year, 2, 29)
        except ValueError:
            # Non-leap year: Feb 29 birthdays arrive on Feb 28, as in-game.
            todays += BIRTHDAYS.get((2, 29), ())
    if not todays:
        return
    today = now.strftime("%Y-%m-%d")
    done = _state["birthday_done"].setdefault(today, [])
    fails = _state["birthday_img_fail"].setdefault(today, {})
    repo_root = os.path.dirname(os.path.abspath(__file__))
    for name, url in todays:
        if name in done:
            continue
        line = BIRTHDAY_LINES.get(name)
        if not line:
            # Owner-approved format needs the character's line; without one,
            # skip (logged) rather than post a bare heading. Not retried:
            # waiting will not conjure a line, so mark done for today.
            log.warning("announcements: no curated birthday line for %s; skipping", name)
            done.append(name)
            save_state()
            continue
        # The photo is the point of the wish: never post without it, and never
        # post bytes that only claim to be an image (an error/challenge page or
        # a truncated/placeholder body renders as a blank image in Discord).
        # A failed or invalid load retries on the next tick inside the window;
        # if the window ends first, today's wish is skipped (logged), like the
        # morning post. Local art is preferred; a missing or invalid local file
        # falls back to the CDN instead of blocking the wish.
        local = BIRTHDAY_LOCAL_ART.get(name)
        data, ctype = (None, None)
        if local:
            try:
                with open(os.path.join(repo_root, local), 'rb') as fh:
                    data = fh.read()
                if not data:
                    raise OSError("empty file")
                ctype = 'image/jpeg' if local.lower().endswith(('.jpg', '.jpeg')) else 'image/png'
                if not valid_image(data):
                    log.warning("announcements: local birthday art for %s is not a "
                                "complete image (%s); falling back to CDN", name, local)
                    data, ctype = (None, None)
            except OSError:
                log.warning("announcements: birthday art file unreadable for %s (%s); "
                            "falling back to CDN", name, local)
                data = None
        if data is None:
            data, ctype = await fetch_bytes(url, BIRTHDAY_IMAGE_CAP)
            if data and not valid_image(data):
                log.warning("announcements: birthday art for %s failed image validation "
                            "(ctype=%r, %d bytes); treating as failed load",
                            name, ctype, len(data))
                data = None
        image = None
        if not data:
            fails[name] = fails.get(name, 0) + 1
            save_state()
            if late:
                # A catch-up carries the photo (the owner's rule for the late
                # Kaeya wish). If it never loads, today's wish is skipped.
                if fails[name] >= BIRTHDAY_CATCHUP_MAX_TRIES:
                    log.warning("announcements: catch-up art for %s never loaded; skipping today's late wish (never text-only)",
                                name)
                    done.append(name)
                    save_state()
                else:
                    log.warning("announcements: catch-up art load failed for %s (try %d of %d), will retry",
                                name, fails[name], BIRTHDAY_CATCHUP_MAX_TRIES)
                continue
            if fails[name] < BIRTHDAY_IMG_MAX_TRIES:
                log.warning("announcements: birthday image load failed for %s (try %d of %d), will retry",
                            name, fails[name], BIRTHDAY_IMG_MAX_TRIES)
                continue
            # Bounded: a bad image must never block the wish itself.
            log.warning("announcements: birthday image for %s failed %d times; posting the wish as text only",
                        name, fails[name])
        else:
            image = (data, sniff_image(data) or ("png" if "png" in (ctype or "") else "jpg"))
        text = _birthday_text(name, BIRTHDAY_EMOJI.get(name, ''), line)
        if await _post(BIRTHDAY_CHANNEL_ID, text, f"birthday {name}", image=image):
            if not DRY_RUN:
                if late:
                    log.info("announcements: birthday wish for %s posted late (missed the morning window)",
                             name)
                done.append(name)
                if len(_state["birthday_done"]) > 10:
                    for old in sorted(k for k in _state["birthday_done"] if k != today)[:-10]:
                        _state["birthday_done"].pop(old, None)
                        _state["birthday_img_fail"].pop(old, None)
                save_state()

async def _birthday_late_check(now):
    """One-time late wish (BIRTHDAY_LATE="YYYY-MM-DD:Name"). Posts the standard
    wish ONLY with a fully loaded, valid photo. If the photo cannot be loaded
    after a few tries it is skipped for good: never a text-only late post."""
    if not BIRTHDAY_LATE or ":" not in BIRTHDAY_LATE:
        return
    day, name = (x.strip() for x in BIRTHDAY_LATE.split(":", 1))
    done = _state["birthday_done"].setdefault(day, [])
    if name in done:
        return
    md = None
    try:
        d = datetime.date.fromisoformat(day)
        md = (d.month, d.day)
    except ValueError:
        return
    url = next((u for n, u in BIRTHDAYS.get(md, ()) if n == name), None)
    line = BIRTHDAY_LINES.get(name)
    if not url or not line:
        log.warning("announcements: late birthday %s/%s not in table; ignoring", day, name)
        return
    fails = _state["birthday_img_fail"].setdefault("late", {})
    data, ctype = await fetch_bytes(url, BIRTHDAY_IMAGE_CAP)
    if data and not valid_image(data):
        data = None
    if not data:
        fails[name] = fails.get(name, 0) + 1
        if fails[name] >= BIRTHDAY_LATE_MAX_TRIES:
            log.warning("announcements: late birthday photo for %s never loaded; skipping (no text-only)", name)
            done.append(name)
        save_state()
        return
    image = (data, sniff_image(data) or "png")
    text = _birthday_text(name, BIRTHDAY_EMOJI.get(name, ''), line)
    if await _post(BIRTHDAY_CHANNEL_ID, text, f"birthday {name} (late)", image=image):
        if not DRY_RUN:
            done.append(name)
            save_state()

async def birthday_loop():
    await client_ref.wait_until_ready()
    while True:
        try:
            if BIRTHDAY_ENABLED and not _state_broken:
                await _birthday_late_check(_now_local(BIRTHDAY_TZ))
                await _birthday_check(_now_local(BIRTHDAY_TZ))
        except Exception:
            log.exception("announcements: birthday loop error")
        await asyncio.sleep(30)

# --------------------------------------------------------------------------
# Codes + events loop
# --------------------------------------------------------------------------

def parse_codes_api(data):
    """hoyo-codes JSON -> (active, expired) in the same shape as parse_game8,
    or None on structural failure. The API has no 'date added', so freshness
    for these codes is baseline-relative (first seen after the silent seed)."""
    if not isinstance(data, dict) or not isinstance(data.get("codes"), list):
        return None
    active, expired = [], []
    for it in data["codes"]:
        if not isinstance(it, dict):
            continue
        code = str(it.get("code") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9]{6,30}", code):
            continue
        if str(it.get("status", "")).upper() != "OK":
            expired.append(code)
            continue
        rewards = []
        for part in str(it.get("rewards") or "").split(";"):
            m = re.match(r"\s*(.+?)\s*\*\s*([\d,]+)\s*$", part)
            if m:
                rewards.append(f"{m.group(1)} x{m.group(2)}")
        active.append({"code": code, "rewards": rewards, "date_added": None,
                       "special": False, "program": None})
    return active, expired

async def fetch_code_list():
    """(active, expired) from the configured source, or None on any failure."""
    if CODES_SOURCE == "game8":
        html = await fetch_text(GAME8_CODES_URL)
        return parse_game8(html) if html else None
    try:
        d = await fetch_json(CODES_API_URL, params={"game": "genshin"})
    except Exception as e:
        log.warning("announcements: codes API fetch failed: %s", e)
        return None
    return parse_codes_api(d)

def _codes_seed_floor():
    return SEED_MIN_CODES if CODES_SOURCE == "game8" else 3

def _source_label():
    return "game8 community page" if CODES_SOURCE == "game8" else "community code list"

def apply_forced_codes():
    """ANNOUNCE_FORCE_CODES=A,B: un-see these codes ONCE so the normal path can
    post them (fixes codes a source switch swallowed). Each code is forced at
    most once; nothing else changes. Returns the codes released."""
    want = [c.strip() for c in os.getenv("ANNOUNCE_FORCE_CODES", "").split(",") if c.strip()]
    done = set(_state.get("forced_codes_done") or [])
    todo = [c for c in want if c not in done and re.fullmatch(r"[A-Za-z0-9]{6,30}", c)]
    if not todo:
        return []
    _state["seen_codes"] = sorted(set(_state["seen_codes"]) - set(todo))
    _state["expired_codes"] = sorted(set(_state["expired_codes"]) - set(todo))
    _state["forced_codes_done"] = sorted(done | set(todo))
    save_state()
    log.info("announcements: released %d forced code(s) for posting", len(todo))
    return todo

async def migrate_codes_source():
    """Switching source must never repost old codes: silently mark everything
    the new source lists as seen, once."""
    if not _state.get("seeded") or _state.get("codes_source") == CODES_SOURCE:
        return
    parsed = await fetch_code_list()
    if not parsed or len(parsed[0]) + len(parsed[1]) < _codes_seed_floor():
        log.warning("announcements: codes source migration deferred (source unavailable)")
        return
    active, expired = parsed
    _state["seen_codes"] = sorted(set(_state["seen_codes"]) | {c["code"] for c in active})
    _state["expired_codes"] = sorted(set(_state["expired_codes"]) | set(expired))
    _state["codes_source"] = CODES_SOURCE
    save_state()
    log.info("announcements: codes source set to %s, %d codes marked seen silently", CODES_SOURCE, len(active))

def _parse_date_added(s, today):
    """game8 'M/D' -> date (this or last year, whichever is not future)."""
    m = re.match(r"(\d{1,2})/(\d{1,2})", s or "")
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    for year in (today.year, today.year - 1):
        try:
            cand = datetime.date(year, mo, d)
        except ValueError:
            continue
        if cand <= today:
            return cand
    return None

async def seed_baseline():
    """One-time silent seed: record every code game8 lists, post nothing."""
    parsed = await fetch_code_list()
    if not parsed:
        log.error("announcements: baseline fetch/parse failed; codes posting stays disabled")
        return False
    active, expired = parsed
    if len(active) + len(expired) < _codes_seed_floor():
        log.error("announcements: baseline seed too small (%d codes); refusing to trust it",
                  len(active) + len(expired))
        return False
    _state["seen_codes"] = sorted({c["code"] for c in active})
    _state["expired_codes"] = sorted(set(expired))
    await seed_feeds()
    _state["seeded"] = True
    _state["codes_source"] = CODES_SOURCE
    save_state()
    log.info("announcements: silent baseline seeded (%d active codes, %d expired, %d events, %d posts)",
             len(active), len(expired), len(_state["seen_events"]), len(_state["seen_posts"]))
    return True

async def seed_feeds():
    """Silently record everything currently in the announcement feeds as seen,
    so a bot that starts (or migrates) never backfills old posts. Idempotent."""
    if _state.get("feeds_seeded"):
        return
    seen_events = set(_state["seen_events"])
    seen_posts = set(_state["seen_posts"])
    for feed_type in (1, 2, 3):
        for item in await hoyo_list(feed_type):
            post = item.get("post", {})
            pid = str(post.get("post_id", ""))
            if not pid:
                continue
            if feed_type == 2:
                seen_events.add(pid)
            else:
                seen_posts.add(pid)
    _state["seen_events"] = sorted(seen_events)
    _state["seen_posts"] = sorted(seen_posts)
    _state["feeds_seeded"] = True
    save_state()
    log.info("announcements: feeds baseline recorded (%d events, %d posts), nothing posted",
             len(seen_events), len(seen_posts))

async def check_codes():
    if CODES_MODE == "off":
        return
    if _state.get("codes_source") != CODES_SOURCE:
        await migrate_codes_source()
        if _state.get("codes_source") != CODES_SOURCE:
            return
    parsed = await fetch_code_list()
    if not parsed:
        log.warning("announcements: codes source failed this cycle; skipping (state untouched)")
        return
    active, expired_now = parsed
    active_map = {c["code"]: c for c in active}

    seen = set(_state["seen_codes"])
    expired = set(_state["expired_codes"]) | set(expired_now)
    held = _state["held_codes"]

    # anything game8 now lists as expired can never be posted later
    for code in list(held):
        if code in expired_now or code not in active_map:
            del held[code]
            seen.add(code)
    _state["expired_codes"] = sorted(expired)

    today = _now_local().date()
    candidates = [c for c in active if c["code"] not in seen and c["code"] not in held]
    for c in candidates:
        held[c["code"]] = {"first_seen": today.isoformat(), "date_added": c["date_added"]}
        log.info("announcements: new code candidate held: %s", c["code"])

    if not held:
        _state["seen_codes"] = sorted(seen)
        save_state()
        return

    confirmed = []        # (item, via) ready to auto-post
    if CODES_MODE == "strict":
        bodies = await _official_post_bodies()
        for code in list(held):
            item = active_map.get(code)
            if not item:
                continue
            for body in bodies:
                if code in body and any(p in body.lower() for p in FRESH_PHRASES):
                    confirmed.append((item, "official"))
                    break
    elif CODES_MODE == "community":
        for code in list(held):
            item = active_map.get(code)
            if not item:
                continue
            if item.get("special"):
                # Program codes carry no Date Added. Auto-post only with BOTH a
                # parsed program version from the section heading AND
                # baseline-relative freshness (first seen right after the seed).
                # Anything ambiguous stays held, never auto-posts.
                first = datetime.date.fromisoformat(held[code]["first_seen"])
                if item.get("program") and (today - first).days <= COMMUNITY_FRESH_DAYS:
                    confirmed.append((item, "community"))
                continue
            added = _parse_date_added(item["date_added"], today)
            fresh = added is not None and (today - added).days <= COMMUNITY_FRESH_DAYS
            if item["date_added"] is None and CODES_SOURCE != "game8":
                # no date from this source: new since the silent baseline = fresh
                first = datetime.date.fromisoformat(held[code]["first_seen"])
                fresh = (today - first).days <= COMMUNITY_FRESH_DAYS
            if fresh:
                confirmed.append((item, "community"))
            else:
                first = datetime.date.fromisoformat(held[code]["first_seen"])
                if (today - first).days > COMMUNITY_FRESH_DAYS + 3:
                    # never confirmed while fresh: stop tracking, never post late
                    del held[code]
                    seen.add(code)
                    log.info("announcements: held code %s went stale unconfirmed; skipped", code)
    else:
        log.warning("announcements: unknown ANNOUNCE_CODES_MODE %r; treating as off", CODES_MODE)

    if confirmed:
        specials = [it for it, _ in confirmed if it.get("special")]
        normals = [it for it, _ in confirmed if not it.get("special")]
        via = confirmed[0][1]
        posted_any = False
        if len(specials) >= 2:
            text = render_special_codes(specials)
            if via == "community":
                text += COMMUNITY_FOOTER
            if await _post(CODES_CHANNEL_ID, text, f"special codes x{len(specials)}"):
                posted_any = True
                seen.update(it["code"] for it in specials)
                for it in specials:
                    held.pop(it["code"], None)
        else:
            normals += specials  # a lone special-program code posts in normal format
        for it in normals:
            text = render_normal_code(it["code"], it.get("rewards"))
            if via == "community":
                text += COMMUNITY_FOOTER
            if await _post(CODES_CHANNEL_ID, text, f"code {it['code']}"):
                posted_any = True
                seen.add(it["code"])
                held.pop(it["code"], None)
        if posted_any:
            log.info("announcements: posted %d confirmed code(s) via %s", len(confirmed), via)

    _state["seen_codes"] = sorted(seen)
    save_state()

_official_body_cache = {}

async def _official_post_bodies():
    """Bodies of unseen official posts (types 1+3), marking them seen."""
    bodies = []
    for feed_type in (1, 3):
        for item in await hoyo_list(feed_type):
            post = item.get("post", {})
            pid = str(post.get("post_id", ""))
            if not pid or str(post.get("uid")) not in OFFICIAL_UIDS:
                continue
            if pid in _state["seen_posts"]:
                continue
            full = await hoyo_post(pid)
            _state["seen_posts"].append(pid)
            if not full:
                continue
            texts, _ = post_texts_and_images(full)
            bodies.append("\n".join(texts) + "\n" + re.sub(r"<[^>]+>", " ", full.get("content") or ""))
    # cap the seen_posts list so state does not grow forever (keep newest 500)
    _state["seen_posts"] = _state["seen_posts"][-500:]
    return bodies

async def check_events():
    for item in await hoyo_list(2):
        post = item.get("post", {})
        pid = str(post.get("post_id", ""))
        if not pid or pid in _state["seen_events"]:
            continue
        _state["seen_events"].append(pid)
        if str(post.get("uid")) not in OFFICIAL_UIDS:
            continue
        title = (post.get("subject") or "").strip()
        low = title.lower()
        if any(w in low for w in EVENT_EXCLUDE_WORDS):
            continue
        full = await hoyo_post(pid)
        if not full:
            continue
        texts, images = post_texts_and_images(full)
        duration, summary = event_details(texts)
        if "event" not in low and not duration:
            continue
        image = None
        for url in images:
            if IMG_HOST_ALLOWED not in url:
                continue
            data, ctype = await fetch_bytes(url, MAX_EVENT_IMAGE_BYTES)
            if data and ctype.startswith("image/") and len(data) >= MIN_EVENT_IMAGE_BYTES:
                ext = "png" if "png" in ctype else ("webp" if "webp" in ctype else "jpg")
                image = (data, ext)
                break
        text = render_event(title, summary, duration, pid)
        await _post(EVENTS_CHANNEL_ID, text, f"event {pid}", image=image)
    _state["seen_events"] = _state["seen_events"][-500:]
    save_state()

async def watch_loop():
    await client_ref.wait_until_ready()
    await asyncio.sleep(20)  # let the bot settle after login
    if _state_broken:
        return
    if not _state.get("seeded"):
        await seed_baseline()   # silent: records current codes, posts nothing
    else:
        await seed_feeds()      # migration for pre-feeds-seed states: silent, no-op when already done
        await migrate_codes_source()
    apply_forced_codes()
    while True:
        try:
            await check_codes()
            await check_events()
        except Exception:
            log.exception("announcements: watch loop error")
        await asyncio.sleep(CHECK_MINUTES * 60)


# --------------------------------------------------------------------------
# New-member welcome (event-driven, needs the Server Members intent)
# --------------------------------------------------------------------------

# Exact wording approved by Fazal (2026-10-31). Server name and member
# mention are filled in automatically; only the joining member is pinged.
WELCOME_TEXT = "Welcome to **{server}**, {mention}! Make yourself at home, we're glad you're here 💙"

# Dynamic welcome line (Fazal 2026-11-21: use the API so every welcome is a
# different sweet one, not the same fixed intro). The prompt carries NO names
# or member/server data - the mention and server name are appended locally,
# never sent to the provider. Any failure falls back to the fixed line above.
_welcome_text_fn = None  # injected by start(): async (prompt) -> str

WELCOME_LINE_PROMPT = (
    "You are Kristy, a warm playful Genshin Impact player bot in a small "
    "Discord server. A new member just joined. Write ONE short sweet Hinglish "
    "welcome line for them: warm, playful, natural, different every time. "
    "Rules: no names, no mentions or tags, no personal facts, no questions "
    "about their life, max 15 words. Reply with ONLY the welcome line.")


def _unwrap_generated(text):
    """Accept plain prose; if the provider still wraps the line in JSON
    (plain or fenced), pull the text field out. Anything unrecognised
    returns None so the caller falls back to the fixed approved line."""
    t = (text or "").strip()
    if not t:
        return None
    if t[:1] in "{[\"`" or t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|```\s*$", "", t.strip(), flags=re.M).strip()
        try:
            data = json.loads(t)
        except Exception:
            return None
        if isinstance(data, str) and data.strip():
            return data.strip()
        if isinstance(data, dict):
            for key in ("message", "text", "line", "reply", "welcome"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return None
    return t


def _sanitize_welcome_line(text):
    """A generated line must never ping anyone: strip mention syntax."""
    text = re.sub(r"<@!?\d+>|<@&\d+>", "", text)
    return text.replace("@everyone", "everyone").replace("@here", "here").strip()


async def _welcome_line():
    """A fresh sweet line from the AI, or None on any failure (fallback used)."""
    if _welcome_text_fn is None:
        return None
    try:
        text = await asyncio.wait_for(_welcome_text_fn(WELCOME_LINE_PROMPT), 15)
    except Exception:
        log.exception("announcements: welcome line generation failed")
        return None
    text = _sanitize_welcome_line((_unwrap_generated(text) or "").strip().strip('"'))
    if not text or len(text) > 200:
        return None
    return text

def _member_mentions(member):
    """Ping ONLY the joining member - never everyone or roles."""
    return discord.AllowedMentions(users=[member], everyone=False, roles=False)

# Prefix of the approved welcome text, used to recognise welcomes the bot
# already posted when deduping the same-day catch-up against channel history.
WELCOME_MARKER = "Welcome to **"

# Serialises check+send+mark across the live join handler and the startup
# catch-up: without it a join during catch-up could pass the dedupe check in
# both paths before either marks, double-welcoming the member.
_welcome_lock = asyncio.Lock()

def _welcome_today():
    """Today's date string in the announcements timezone (default IST)."""
    return _now_local().strftime("%Y-%m-%d")

def _welcomed_today():
    """Member ids already welcomed today; resets when the local day rolls over."""
    entry = _state.get("welcomed") or {"date": "", "ids": []}
    if entry.get("date") != _welcome_today():
        return set()
    return set(entry.get("ids") or [])

def _mark_welcomed(user_id):
    """Persist a welcome so restarts never re-welcome the same member today."""
    today = _welcome_today()
    entry = _state.get("welcomed") or {"date": "", "ids": []}
    if entry.get("date") != today:
        entry = {"date": today, "ids": []}  # new day: older ids dropped, no retro welcomes
    if user_id not in entry["ids"]:
        entry["ids"].append(user_id)
    _state["welcomed"] = entry
    save_state()

async def _send_welcome(member, ch):
    """Send the approved welcome (live join and catch-up share this one path)."""
    gifs = GIFS.get("hello") or []
    gif = random.choice(gifs) if gifs else None
    # label the AI welcome-line call like the "welcomed X in Y" line it leads to
    _op_tok = retrying.set_op(
        f"welcome line for {retrying.clean_name(str(member))} in "
        f"{retrying.clean_name(member.guild.name)}")
    try:
        line = await _welcome_line()
    finally:
        retrying.reset_op(_op_tok)
    if line:
        # Constant local lead-in keeps WELCOME_MARKER stable across fixed and
        # AI wording, so the catch-up history scan recognises both; the varied
        # part is the identifier-free AI line.
        text = f"Welcome to **{member.guild.name}**, {member.mention}! {line}"
    else:
        text = WELCOME_TEXT.format(server=member.guild.name, mention=member.mention)
    if gif:
        text += "\n" + gif
    if DRY_RUN:
        log.info("announcements DRY-RUN would welcome %s in %s:\n%s", member, member.guild.name, text)
        return False
    try:
        await ch.send(text, allowed_mentions=_member_mentions(member))
        _mark_welcomed(member.id)
        log.info("announcements: welcomed %s in %s", member, member.guild.name)
        return True
    except Exception as e:
        log.exception("announcements: welcome failed: %s", e)
        return False

# Registered via client.event(): discord.py binds handlers by the function's
# __name__, so this must be named exactly on_member_join - any other name
# (e.g. _on_member_join) is stored under that name and join events never
# reach it, with no error anywhere.
async def on_member_join(member):
    if member.bot:
        return  # don't welcome other bots
    ch = await _get_channel(WELCOME_CHANNEL_ID, "welcome")
    if ch is None:
        return
    if ch.guild is not None and member.guild.id != ch.guild.id:
        # A join in another shared guild (e.g. the test server) must not post
        # into the configured welcome channel's server.
        log.info("announcements: skipping welcome for %s from other guild %s", member, member.guild.id)
        return
    async with _welcome_lock:
        if member.id in _welcomed_today():
            return  # already welcomed today (rejoin, or catch-up got them)
        await _send_welcome(member, ch)

async def _welcome_catchup():
    """Welcome members who joined TODAY (local day) while the bot was offline.

    Runs once at startup. Older days are never touched. Members already
    welcomed today are skipped twice over: the persisted same-day dedupe set,
    and a scan of this day's own welcome posts in the channel (covers welcomes
    sent before the dedupe record existed). If that history scan fails, the
    catch-up aborts rather than risk a duplicate welcome.
    """
    ch = await _get_channel(WELCOME_CHANNEL_ID, "welcome")
    if ch is None or ch.guild is None:
        log.error("announcements: welcome catch-up aborted, channel unresolved")
        return
    today = _welcome_today()
    now_local = _now_local()
    start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    after = start_local.astimezone(datetime.timezone.utc)
    already = set()
    try:
        async for msg in ch.history(limit=200, after=after):
            if client_ref is not None and msg.author == client_ref.user and \
                    msg.content.startswith(WELCOME_MARKER):
                already.update(u.id for u in msg.mentions)
    except Exception as e:
        log.error("announcements: welcome catch-up aborted, history scan failed: %s", e)
        return  # fail-safe: no catch-up beats a possible duplicate welcome
    skipped_state = _welcomed_today()
    sent = skipped = 0
    try:
        members = [m async for m in ch.guild.fetch_members(limit=None)]
    except Exception as e:
        log.error("announcements: welcome catch-up aborted, member list failed: %s", e)
        return
    for m in members:
        if m.bot or m.joined_at is None:
            continue
        if m.joined_at.astimezone(start_local.tzinfo).strftime("%Y-%m-%d") != today:
            continue  # joined on an earlier day: no retroactive welcomes
        if m.id in skipped_state or m.id in already:
            skipped += 1
            continue
        async with _welcome_lock:
            # Recheck inside the lock: a live join event may have welcomed and
            # marked this member while the catch-up was listing candidates.
            if m.id in _welcomed_today():
                skipped += 1
                continue
            if await _send_welcome(m, ch):
                sent += 1
        await asyncio.sleep(1)
    log.info("announcements: welcome catch-up done: %d sent, %d already welcomed today", sent, skipped)

# --------------------------------------------------------------------------
# Wiring
# --------------------------------------------------------------------------

client_ref = None
_tasks = []

_started = False

def start(client, welcome_text_fn=None):
    global client_ref, _started, _welcome_text_fn
    if _started:
        return  # on_ready can fire again after reconnects; never double-start
    _started = True
    client_ref = client
    _welcome_text_fn = welcome_text_fn
    load_state()
    if not ANNOUNCE_ENABLED:
        log.info("announcements: disabled via ANNOUNCE_ENABLED=0")
        return
    if DRY_RUN:
        log.info("announcements: DRY RUN - nothing will actually be posted")
    _tasks.append(asyncio.create_task(morning_loop()))
    _tasks.append(asyncio.create_task(watch_loop()))
    if BIRTHDAY_ENABLED:
        _tasks.append(asyncio.create_task(birthday_loop()))
    if WELCOME_ENABLED:
        # on_member_join needs intents.members=True in bot.py AND the
        # "Server Members Intent" toggle ON in the Discord developer portal.
        client.event(on_member_join)
        log.info("announcements: welcome listener registered -> %s", WELCOME_CHANNEL_ID)
        _tasks.append(asyncio.create_task(_welcome_catchup()))
    log.info("announcements: started (morning %s %s -> %s, codes mode=%s -> %s, events -> %s, birthdays %s %s -> %s)",
             MORNING_TIME, MORNING_TZ, MORNING_CHANNEL_ID, CODES_MODE, CODES_CHANNEL_ID,
             EVENTS_CHANNEL_ID, BIRTHDAY_TIME, BIRTHDAY_TZ, BIRTHDAY_CHANNEL_ID)

# --------------------------------------------------------------------------
# Standalone self-test: python announcements.py --selftest
# Fetches live sources and prints what it finds WITHOUT a Discord connection.
# --------------------------------------------------------------------------

async def _selftest():
    print(f"== codes fetch/parse (source={CODES_SOURCE}) ==")
    parsed = await fetch_code_list()
    if not parsed:
        print("FAIL: parse (layout changed?)")
        return
    active, expired = parsed
    print(f"active codes: {len(active)}, expired codes: {len(expired)}")
    for c in active:
        print(f"  {c['code']:<18} added={c['date_added'] or '?':<7} special={c['special']} rewards={c['rewards']}")
    print("\n== sample renders (no posting) ==")
    if active:
        print(render_normal_code(active[0]["code"], active[0]["rewards"]))
        print()
        print(render_special_codes(active[:3]))
    print("\n== events feed check ==")
    for item in await hoyo_list(2):
        post = item.get("post", {})
        pid = str(post.get("post_id", ""))
        if str(post.get("uid")) not in OFFICIAL_UIDS:
            continue
        title = (post.get("subject") or "").strip()
        low = title.lower()
        verdict = "SKIP(excluded)" if any(w in low for w in EVENT_EXCLUDE_WORDS) else ("ok" if "event" in low else "skip(no event kw)")
        print(f"  {pid} {verdict:<16} {title[:60]}")
    print("\n== event detail sample (first 'ok' post) ==")
    for item in await hoyo_list(2):
        post = item.get("post", {})
        if str(post.get("uid")) not in OFFICIAL_UIDS:
            continue
        title = (post.get("subject") or "").strip().lower()
        if "event" not in title or any(w in title for w in EVENT_EXCLUDE_WORDS):
            continue
        full = await hoyo_post(str(post["post_id"]))
        texts, images = post_texts_and_images(full)
        duration, summary = event_details(texts)
        print(render_event(post.get("subject"), summary, duration, post["post_id"]))
        pub = [u for u in images if IMG_HOST_ALLOWED in u]
        print("image:", pub[0] if pub else "(none on public host)")
        break
    if _session:
        await _session.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if os.environ.get("MEMORY_DIR") is None:
        MEMORY_DIR = "./memory"
    asyncio.run(_selftest())

