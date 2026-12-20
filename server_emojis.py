"""
Server custom emoji awareness.

Kristy can see the custom emojis of the server she is talking in: a compact,
capped list goes into her prompt so she knows they exist and can prefer them,
and her replies are checked on the way out so a made-up ``<:name:id>`` never
shows up as a broken ":name:" on Discord.

A custom emoji's NAME is not its meaning: ``kekw`` or ``catjam`` say nothing
about what they convey, and treating every one of them as laughter is exactly
the mistake Fazal reported (2026-12-20). So each emoji also has a meaning,
kept in a plain hand-editable file, ``memory/emoji_meanings.json``::

    {
      "laugh": "laughing / finds it funny",
      "bonk": "bonk / light teasing"
    }

The file is git-ignored (like facts.json), re-read on every reply, and can be
filled in two ways: by hand in Termux, or with the owner-only commands
``!emoji <name> = <meaning>`` and ``!emojis`` (which lists every emoji of the
server with its meaning or none). It is created on the first run and seeded
only where the emoji's own name states its meaning plainly; everything else is
left empty on purpose, because a wrong meaning is worse than none.

An emoji with no meaning in the file is shown to Kristy as "no meaning saved
yet", with the rule that she uses it only when its own name makes the meaning
obvious, never as laughter.

Reading a guild's emoji list is a cached attribute in discord.py, so refreshing
is cheap and never blocks a reply. If the list cannot be read (no permission, a
DM, an API error), everything falls back to plain emojis and one line is logged.
"""

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("kristy.emojis")

MAX_IN_PROMPT = 40        # never more than this many emoji in one prompt
MAX_PROMPT_CHARS = 900    # ... and never more than this much text
PROMPT_HARD_CAP = MAX_PROMPT_CHARS + 380   # absolute ceiling, tails included
GENERAL_SLOTS = 8         # how many "general" ones ride along even without a match
CACHE_TTL = 600           # a refresh older than this is treated as stale

MAX_MEANING_CHARS = 120   # one short meaning per emoji
MAX_MEANINGS = 500        # hard cap on stored entries
MAX_UNKNOWN_NAMES = 180   # chars of "no meaning saved yet" names in one prompt
MAX_LIST_CHARS = 1700     # one !emojis reply before it is split

MEMORY_DIR = Path(os.getenv("MEMORY_DIR") or (Path(__file__).resolve().parent / "memory"))
MEANINGS_PATH = MEMORY_DIR / "emoji_meanings.json"

_HELP_KEY = "_help"
_HELP_LINE = ("emoji name -> meaning. Edit by hand or with !emoji name = meaning. "
              "An emoji with no entry here is treated as unknown: Kristy uses it only when "
              "its name makes the meaning obvious, and never assumes it means laughter. "
              "Keys starting with _ are ignored.")

_TOKEN_RE = re.compile(r"<a?:([A-Za-z0-9_]{1,32}):(\d{1,25})>")
_WORD_RE = re.compile(r"[a-z0-9']+")

_lock = threading.Lock()
_catalog = {}      # guild_id -> {"items": [(name, id, animated)], "at": ts, "ok": bool}
_warned = set()

_mean_lock = threading.Lock()
_mean_cache = {}   # last good copy of the meanings file
_mean_sig = None   # (mtime_ns, size) of the file version that produced _mean_cache
_mean_bad_sig = None
_seeded_once = False


# --- emoji catalogue --------------------------------------------------------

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
        ensure_seeded(items)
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


# --- meanings file ----------------------------------------------------------

# Only names whose own words state the meaning plainly are seeded. Anything
# ambiguous (skull, dead, cat, blob, 100, kek, pepe, catjam ...) is left empty
# on purpose: a wrong meaning is worse than none, and Fazal fills those himself.
SEED_WORDS = {
    "laugh": "laughing / finds it funny",
    "laughing": "laughing / finds it funny",
    "lmao": "laughing / finds it funny",
    "lol": "laughing / finds it funny",
    "hehe": "laughing / finds it funny",
    "kek": "laughing / finds it funny",
    "giggle": "laughing / finds it funny",
    "cry": "crying / sad",
    "crying": "crying / sad",
    "sad": "sad",
    "sob": "crying / sad",
    "tears": "crying / sad",
    "angry": "angry",
    "anger": "angry",
    "rage": "angry",
    "mad": "angry",
    "heart": "love / affection",
    "love": "love / affection",
    "hug": "hug / comfort",
    "hugs": "hug / comfort",
    "fire": "hype / fire",
    "clap": "applause / well done",
    "claps": "applause / well done",
    "wave": "wave / greeting",
    "hello": "wave / greeting",
    "hi": "wave / greeting",
    "dance": "dancing / celebration",
    "dancing": "dancing / celebration",
    "party": "celebration",
    "celebrate": "celebration",
    "hype": "hype / excited",
    "pog": "hype / impressed",
    "poggers": "hype / impressed",
    "sleep": "sleepy",
    "sleepy": "sleepy",
    "zzz": "sleepy",
    "think": "thinking",
    "thinking": "thinking",
    "hmm": "thinking",
    "pray": "please / thanks",
    "praying": "please / thanks",
    "thanks": "thanks",
    "shy": "shy / flustered",
    "blush": "shy / flustered",
    "smile": "smiling",
    "smiling": "smiling",
    "smug": "smug / proud",
    "sweat": "nervous / awkward",
    "nervous": "nervous / awkward",
    "thumbsup": "approval / yes",
    "thumbsdown": "disapproval / no",
    "ok": "okay / approval",
    "okay": "okay / approval",
    "star": "starry / impressed",
    "stars": "starry / impressed",
    "sparkle": "sparkles / impressed",
    "sparkles": "sparkles / impressed",
    "stare": "staring / suspicious",
    "sus": "suspicious",
    "bonk": "bonk / light teasing",
}

# Whole-name matches for compounds the token split cannot see.
SEED_EXACT = {
    "omegalul": "laughing hard",
    "kekw": "laughing",
    "lul": "laughing",
    "lulw": "laughing",
    "pogchamp": "hype / impressed",
    "poggers": "hype / impressed",
}


def _norm(name):
    return str(name or "").strip().strip(":").strip().lower()[:32]


def _name_tokens(name):
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(name or ""))
    return [t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t]


def obvious_meaning(name):
    """The meaning an emoji's own name states plainly, else None.

    Two different meanings in one name ("laugh_cry") is not obvious: that is
    left for the owner to fill in.
    """
    found = {}
    for tok in _name_tokens(name):
        meaning = SEED_WORDS.get(tok)
        if meaning:
            found[meaning] = tok
    if len(found) == 1:
        return next(iter(found))
    if len(found) > 1:
        return None
    return SEED_EXACT.get(_norm(name))


def _signature(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def load_meanings(path=None):
    """{lowercase name: meaning}. Fail-open: a broken edit keeps the last good copy."""
    global _mean_cache, _mean_sig, _mean_bad_sig
    path = Path(path or MEANINGS_PATH)
    sig = _signature(path)
    with _mean_lock:
        if sig is not None and sig == _mean_sig:
            return dict(_mean_cache)
        if sig is None:
            _mean_sig = None
            _mean_cache = {}
            return {}
        if sig == _mean_bad_sig:
            return dict(_mean_cache)
    items = {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
        for key, value in raw.items():
            if str(key).startswith("_"):
                continue
            name = _norm(key)
            if not name or not isinstance(value, str):
                continue
            meaning = " ".join(value.split())[:MAX_MEANING_CHARS].strip()
            if meaning:
                items[name] = meaning
            if len(items) >= MAX_MEANINGS:
                break
    except Exception as e:
        log.warning("emoji meanings: %s is not readable (%s); keeping the last good copy",
                    path, e)
        with _mean_lock:
            _mean_bad_sig = sig
            return dict(_mean_cache)
    with _mean_lock:
        _mean_sig = sig
        _mean_bad_sig = None
        _mean_cache = items
    return dict(items)


def save_meanings(items, path=None):
    """Write the map atomically, keeping the _help line for hand editing."""
    path = Path(path or MEANINGS_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {_HELP_KEY: _HELP_LINE}
    for name in sorted(items):
        payload[name] = items[name]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    global _mean_sig, _mean_cache, _mean_bad_sig
    with _mean_lock:
        _mean_sig = _signature(path)
        _mean_cache = dict(items)
        _mean_bad_sig = None


def ensure_seeded(items, path=None):
    """Create the file on the first run, filling only the obvious names."""
    global _seeded_once
    path = Path(path or MEANINGS_PATH)
    if _seeded_once or path.exists():
        _seeded_once = True
        return load_meanings(path)
    seeded = {}
    for name, _eid, _animated in items or []:
        meaning = obvious_meaning(name)
        if meaning:
            seeded[_norm(name)] = meaning
    try:
        save_meanings(seeded, path)
        log.info("emoji meanings: created %s with %d obvious meanings (rest left for the owner)",
                 path, len(seeded))
    except OSError as e:
        log.warning("emoji meanings: could not create %s (%s)", path, e)
        return {}
    _seeded_once = True
    return seeded


def set_meaning(name, meaning, path=None):
    """Add, update or (empty meaning) remove one entry. Returns (status, name)."""
    key = _norm(name)
    if not key:
        return "invalid", ""
    items = load_meanings(path)
    clean = " ".join((meaning or "").split())[:MAX_MEANING_CHARS].strip()
    if not clean:
        if key not in items:
            return "missing", key
        items.pop(key)
        save_meanings(items, path)
        return "removed", key
    if key not in items and len(items) >= MAX_MEANINGS:
        return "full", key
    status = "updated" if key in items else "added"
    items[key] = clean
    save_meanings(items, path)
    return status, key


# --- prompt -----------------------------------------------------------------

def prompt_block(guild_id, message_text=""):
    """Compact prompt text with this server's emojis and the meanings we know ('' when none)."""
    items, available = catalog(guild_id)
    if not available or not items:
        return ""
    meanings = load_meanings()
    words = set(_WORD_RE.findall((message_text or "").lower()))
    scored = []
    for index, (name, eid, animated) in enumerate(items):
        meaning = meanings.get(_norm(name), "")
        overlap = len(words & set(_WORD_RE.findall(name.lower().replace("_", " "))))
        scored.append((overlap, 1 if meaning else 0, -index, name, eid, animated, meaning))
    scored.sort(reverse=True)
    chosen, have = [], set()
    for overlap, _known, _neg, name, eid, animated, meaning in scored:
        if overlap <= 0 or len(chosen) >= MAX_IN_PROMPT - GENERAL_SLOTS:
            break
        chosen.append((name, eid, animated, meaning))
        have.add(eid)
    for _o, _k, _n, name, eid, animated, meaning in scored:   # known meanings first, then the rest
        if len(chosen) >= MAX_IN_PROMPT or len(chosen) >= len(items):
            break
        if eid in have:
            continue
        chosen.append((name, eid, animated, meaning))
        have.add(eid)

    head = ("Custom emojis of this server (use the exact token shown; these are this "
            "server's own, not standard emojis):")
    tail = ("A name is not a meaning: use an emoji only when its meaning is written above, "
            "or when its own name makes the meaning obvious, and never assume one means "
            "laughter. Prefer one of these over a standard emoji when it fits the mood. One "
            "or two in a reply at most, never a wall of them, and never invent an emoji that "
            "is not here.")
    rest = len(items) - len(chosen)
    rest_line = f"(aur {rest} custom emojis hain is server me)" if rest > 0 else ""
    budget = PROMPT_HARD_CAP - len(head) - len(tail) - len(rest_line) - 8
    lines, used = [], 0
    for name, eid, animated, meaning in chosen:
        line = f"- {name} = {token(name, eid, animated)}"
        line += f" - {meaning}" if meaning else " - meaning not set"
        if used + len(line) + 1 > budget:
            break
        lines.append(line)
        used += len(line) + 1
    parts = [head, *lines]
    if rest_line:
        parts.append(rest_line)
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


# --- Discord commands -------------------------------------------------------

_EMOJI_CMD_RE = re.compile(r"^!emoji\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
_USAGE = ("Aise likho: `!emoji name = meaning` (jaise `!emoji kekw = laughing hard`). "
          "Meaning khaali chhod do to hata jayega: `!emoji kekw =`. Poori list: `!emojis`")


def parse_command(content):
    """("emojis"|"emoji", payload) for an owner command, else None."""
    text = (content or "").strip()
    if not text.startswith("!"):
        return None
    low = text.casefold()
    if low in ("!emojis", "!emoji list"):
        return ("emojis", "")
    m = _EMOJI_CMD_RE.match(text)
    if m:
        return ("emoji", m.group(1).strip())
    return None


def handle_command(name, payload="", guild_id=None, path=None):
    """Run one parsed command and return the reply text (no AI call)."""
    if name == "emojis":
        return _list_reply(guild_id, path)
    if name == "emoji":
        return _set_reply(payload, guild_id, path)
    return "Samajh nahi aaya. `!emojis` se list dekho, `!emoji name = meaning` se meaning save karo."


def _list_reply(guild_id, path=None):
    items, available = catalog(guild_id)
    if guild_id is None:
        return "Ye command kisi server channel me chalao, DM me server ke emojis nahi dikh sakte."
    if not available:
        return ("Is server ka emoji list abhi padh nahi payi (permission ya API issue). "
                "Thodi der baad dobara try karo.")
    if not items:
        return "Is server me abhi koi custom emoji nahi hai."
    ensure_seeded(items, path)
    meanings = load_meanings(path)
    lines, used, shown = [], 0, 0
    for name, _eid, _animated in items:
        meaning = meanings.get(_norm(name), "")
        line = f"- {name}: {meaning}" if meaning else f"- {name}: (meaning nahi set)"
        if used + len(line) + 1 > MAX_LIST_CHARS:
            break
        lines.append(line)
        used += len(line) + 1
        shown += 1
    head = (f"Is server ke {len(items)} custom emojis. Meaning set karne ke liye: "
            "`!emoji name = meaning`")
    text = head + "\n" + "\n".join(lines)
    if shown < len(items):
        text += f"\n... aur {len(items) - shown} emojis hain."
    return text


def _set_reply(payload, guild_id, path=None):
    text = (payload or "").strip()
    if not text:
        return _USAGE
    if "=" not in text:
        return _USAGE
    name, meaning = text.split("=", 1)
    key = _norm(name)
    if not key:
        return _USAGE
    items, available = catalog(guild_id)
    note = ""
    if available and items:
        names = {_norm(n) for n, _e, _a in items}
        if key not in names:
            close = [n for n in names if key in n or n in key][:5]
            hint = f" Shayad in me se ek: {', '.join(sorted(close))}." if close else ""
            return (f"Is server me `{key}` naam ka koi emoji nahi mila.{hint} "
                    "Poori list: `!emojis`")
    else:
        note = " (server ka emoji list abhi nahi mila, isliye naam check nahi kar payi)"
    status, stored_key = set_meaning(key, meaning, path)
    if status == "added":
        return f"Set \U0001f4dd {stored_key} = {load_meanings(path).get(stored_key, '')}{note}"
    if status == "updated":
        return f"Update \U0001f4dd {stored_key} = {load_meanings(path).get(stored_key, '')}{note}"
    if status == "removed":
        return f"Hata diya \U0001f5d1\ufe0f {stored_key} (ab iska meaning nahi hai){note}"
    if status == "missing":
        return f"`{stored_key}` ka koi meaning save nahi tha, kuch hataya nahi.{note}"
    if status == "full":
        return f"Meanings full hain ({MAX_MEANINGS}). Pehle kuch `!emoji name =` se hatao."
    return _USAGE
