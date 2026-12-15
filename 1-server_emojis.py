"""
Server custom emoji awareness.

Kristy can see the custom emojis of the server she is talking in: a compact,
capped list goes into her prompt so she knows they exist and can prefer them,
and her replies are checked on the way out so a made-up ``<:name:id>`` never
shows up as a broken ":name:" on Discord.

Reading a guild's emoji list is a cached attribute in discord.py, so refreshing
is cheap and never blocks a reply. If the list cannot be read (no permission, a
DM, an API error), everything falls back to plain emojis and one line is logged.
"""

import logging
import re
import threading
import time

log = logging.getLogger("kristy.emojis")

MAX_IN_PROMPT = 40        # never more than this many emoji in one prompt
MAX_PROMPT_CHARS = 900    # ... and never more than this much text
GENERAL_SLOTS = 8         # how many "general" ones ride along even without a match
CACHE_TTL = 600           # a refresh older than this is treated as stale

_TOKEN_RE = re.compile(r"<a?:([A-Za-z0-9_]{1,32}):(\d{1,25})>")
_WORD_RE = re.compile(r"[a-z0-9']+")

_lock = threading.Lock()
_catalog = {}      # guild_id -> {"items": [(name, id, animated)], "at": ts, "ok": bool}
_warned = set()


def parse_emojis(emojis):
    """[(name, id, animated)] from discord Emoji objects or plain dicts.

    Anything without a usable name/id is skipped instead of raising.
    """
    out = []
    for emoji in emojis or []:
        try:
            if isinstance(emoji, dict):
                name = emoji.get("name")
                eid = emoji.get("id")
                animated = bool(emoji.get("animated"))
            else:
                name = getattr(emoji, "name", None)
                eid = getattr(emoji, "id", None)
                animated = bool(getattr(emoji, "animated", False))
            if not name or eid is None:
                continue
            eid = int(eid)
            out.append((str(name)[:32], eid, animated))
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def store(guild_id, items, now=None):
    """Cache one guild's emoji list."""
    if guild_id is None:
        return
    with _lock:
        _catalog[int(guild_id)] = {"items": list(items), "at": now or time.time(), "ok": True}


def mark_unavailable(guild_id, reason=""):
    """Remember that this guild's emojis cannot be read; log it once."""
    if guild_id is None:
        return
    gid = int(guild_id)
    with _lock:
        entry = _catalog.get(gid) or {"items": [], "at": 0, "ok": False}
        entry["ok"] = False
        _catalog[gid] = entry
    if gid not in _warned:
        _warned.add(gid)
        log.info("custom emojis unavailable in guild %s (%s); using standard emojis",
                 gid, reason or "no access")


async def refresh(guild):
    """Read one guild's emoji list (cheap; discord.py caches it). Never raises."""
    gid = getattr(guild, "id", None)
    try:
        items = parse_emojis(getattr(guild, "emojis", None))
        store(gid, items)
        return items
    except Exception as e:
        mark_unavailable(gid, type(e).__name__)
        return []


async def refresh_all(guilds):
    for guild in list(guilds or []):
        await refresh(guild)


def catalog(guild_id):
    """(items, available) for one guild; ([], False) when unknown or unreadable."""
    if guild_id is None:
        return [], False
    with _lock:
        entry = _catalog.get(int(guild_id))
    if not entry:
        return [], False
    return list(entry["items"]), bool(entry.get("ok"))


def token(name, emoji_id, animated=False):
    return f"<{'a' if animated else ''}:{name}:{emoji_id}>"


def prompt_block(guild_id, message_text=""):
    """Compact prompt text with this server's emojis ('' when there are none)."""
    items, available = catalog(guild_id)
    if not available or not items:
        return ""
    words = set(_WORD_RE.findall((message_text or "").lower()))
    scored = []
    for index, (name, eid, animated) in enumerate(items):
        overlap = len(words & set(_WORD_RE.findall(name.lower().replace("_", " "))))
        scored.append((overlap, -index, name, eid, animated))
    scored.sort(reverse=True)
    chosen, have = [], set()
    for overlap, _neg, name, eid, animated in scored:
        if overlap <= 0 or len(chosen) >= MAX_IN_PROMPT - GENERAL_SLOTS:
            break
        chosen.append((name, eid, animated))
        have.add(eid)
    for name, eid, animated in items:           # a handful of general ones
        if len(chosen) >= MAX_IN_PROMPT or len(chosen) >= len(items):
            break
        if eid in have:
            continue
        chosen.append((name, eid, animated))
        have.add(eid)
        if len(have) >= len(scored):
            break
    lines, used = [], 0
    for name, eid, animated in chosen:
        line = f"- {name} = {token(name, eid, animated)}"
        if used + len(line) + 1 > MAX_PROMPT_CHARS:
            break
        lines.append(line)
        used += len(line) + 1
    if not lines:
        return ""
    rest = len(items) - len(lines)
    head = ("Custom emojis of this server (use the exact token shown; these are this "
            "server's own, not standard emojis):")
    tail = ("Prefer one of these over a standard emoji when it fits the mood. One or two in a "
            "reply at most, never a wall of them, and never invent an emoji that is not here.")
    parts = [head, *lines]
    if rest > 0:
        parts.append(f"(aur {rest} custom emojis hain is server me)")
    parts.append(tail)
    return "\n".join(parts)


def sanitize(text, guild_id):
    """Strip custom-emoji tokens whose id is not a real emoji in this guild.

    Unknown guild / unreadable list -> the text is left alone (we cannot tell a
    real emoji from a made-up one, and stripping would eat the real ones).
    """
    if not text:
        return text
    items, available = catalog(guild_id)
    if not available:
        return text
    ids = {eid for _name, eid, _animated in items}
    cleaned = _TOKEN_RE.sub(lambda m: m.group(0) if int(m.group(2)) in ids else "", text)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()
