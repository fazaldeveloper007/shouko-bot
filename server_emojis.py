"""
Server custom emoji awareness.

Kristy can see the custom emojis of the server she is talking in: a compact,
capped list goes into her prompt so she knows they exist and can prefer them,
and her replies are checked on the way out so a made-up ``<:name:id>`` never
shows up as a broken ":name:" on Discord.

A custom emoji's NAME is not its meaning. Fazal's server names every emoji
``emoji_2``, ``emoji_3`` ... ``emoji_47`` (2026-12-20), so the name carries
nothing at all and treating them all as laughter was the only thing left. Two
things give her the meaning instead:

1. A meaning map, kept in a plain hand-editable file,
   ``memory/emoji_meanings.json``::

       {
         "_help": "...",
         "_seeded": ["laugh", "1438772090130923584:emoji_9"],
         "laugh": "laughing / finds it funny",
         "1438772090130923584:emoji_9": "gun: mazaak ki dhamki, kisi ko chidhane ke liye"
       }

   A key is either a bare emoji name (that meaning everywhere) or
   ``<guild id>:<name>`` (that meaning only in that server, which is what a
   generic name like ``emoji_9`` needs). The file is git-ignored like
   facts.json, re-read on every reply, and filled three ways: seeded from the
   obvious names and from SERVER_SEEDS below, by hand in Termux, or with the
   owner-only commands ``!emoji <name> = <meaning>`` and ``!emojis``.
   ``_seeded`` remembers what was seeded so a meaning the owner deletes never
   comes back on the next restart.

2. Eyes, for everything still blank. When a message uses a custom emoji with no
   meaning, ``image_parts()`` fetches that emoji's picture from Discord's CDN
   (cached per emoji id) and hands it to Gemini alongside the message, so she
   can read it in context instead of guessing. Only the emojis actually used in
   that message, at most MAX_EMOJI_IMAGES, and any failure falls back quietly to
   the name-only list.

Reading a guild's emoji list is a cached attribute in discord.py, so refreshing
is cheap and never blocks a reply. If the list cannot be read (no permission, a
DM, an API error), everything falls back to plain emojis and one line is logged.
"""

import base64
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
PROMPT_HARD_CAP = MAX_PROMPT_CHARS + 900   # absolute ceiling, tails included
GENERAL_SLOTS = 8         # how many "general" ones ride along even without a match
CACHE_TTL = 600           # a refresh older than this is treated as stale

MAX_MEANING_CHARS = 120   # one short meaning per emoji
MAX_MEANINGS = 500        # hard cap on stored entries
MAX_SEEDED = 800          # hard cap on the _seeded memory
MAX_LIST_CHARS = 1700     # one !emojis reply before it is split

MAX_EMOJI_IMAGES = 3      # pictures of unknown emojis sent with one reply
MAX_LABEL_BATCH = max(1, min(25, int(os.getenv("EMOJI_LABEL_BATCH") or 10)))
LABEL_PROMPT = (
    "This picture is a Discord custom emoji from a Genshin Impact server: a small "
    "character face, usually a Genshin Impact or anime character.\n"
    "Answer with exactly two short lines and nothing else.\n"
    "Line 1: the character's name, only if you are sure who it is. If you are not "
    "sure, or it is not a recognisable character, write exactly: unknown\n"
    "Line 2: a short neutral description of the expression and the kind of moment it "
    "fits, at most 12 words, Hinglish allowed (example: serious/deadpan, jab koi "
    "bakwas baat kare).\n"
    "Never guess a character you are not sure about, and never describe it as laughter "
    "unless the face is clearly laughing."
)
MAX_IMAGE_CACHE = 300     # emoji pictures kept in memory (one fetch each)
EMOJI_IMAGE_URL = "https://cdn.discordapp.com/emojis/{eid}.png"
MAX_EMOJI_BYTES = 512 * 1024

MEMORY_DIR = Path(os.getenv("MEMORY_DIR") or (Path(__file__).resolve().parent / "memory"))
MEANINGS_PATH = MEMORY_DIR / "emoji_meanings.json"

_HELP_KEY = "_help"
_SEEDED_KEY = "_seeded"
_AUTO_KEY = "_auto"
_UNKNOWN_KEY = "_unknown"
_HELP_LINE = ("emoji name -> meaning. A key is a bare emoji name (that meaning everywhere) "
              "or <guild id>:<name> for one server only. Edit by hand or with "
              "!emoji name = meaning. An emoji with no entry here is treated as unknown: "
              "Kristy uses it only when its name makes the meaning obvious, and never "
              "assumes it means laughter. _seeded remembers what was seeded already, _auto "
              "lists the entries !emojilabel wrote (rewrite one with !emoji and it becomes "
              "yours), _unknown lists the ones it could not identify. Keys starting with _ "
              "are never used as meanings.")

_TOKEN_PATTERN = r"<a?:([A-Za-z0-9_]{1,32}):(\d{1,25})>"
_BARE_TOKEN_PATTERN = r"<([A-Za-z0-9_]{1,32}):(\d{1,25})>"
# A bare Discord shortcode, ":emoji_44:" - no angle brackets, no id. The model
# writes this form too (Fazal saw it at the end of a reply, 2026-12-31), and
# Discord prints it as plain text. Only a name that really is one of this
# server's emojis is rebuilt, so ordinary text between two colons is kept.
_SHORTCODE_PATTERN = r":([A-Za-z0-9_]{1,32}):"

_TOKEN_RE = re.compile(_TOKEN_PATTERN)
_BARE_TOKEN_RE = re.compile(_BARE_TOKEN_PATTERN)
_SHORTCODE_RE = re.compile(_SHORTCODE_PATTERN)
# All three shapes in one pass, well-formed first: a token is consumed whole, so
# the ":name:" inside "<:name:id>" is never seen as a shortcode of its own.
_ANY_TOKEN_RE = re.compile(
    f"({_TOKEN_PATTERN})|({_BARE_TOKEN_PATTERN})|({_SHORTCODE_PATTERN})")
# Markdown code, left exactly as written: an emoji shown as an example inside
# `inline code` or a ``` fence must not be rewritten into a live token.
_CODE_RE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
_WORD_RE = re.compile(r"[a-z0-9']+")

_lock = threading.Lock()
_catalog = {}      # guild_id -> {"items": [(name, id, animated)], "at": ts, "ok": bool}
_warned = set()

_mean_lock = threading.Lock()
_mean_cache = {}   # last good copy: {"items": {...}, "seeded": [...]}
_mean_sig = None   # (mtime_ns, size) of the file version that produced _mean_cache
_mean_bad_sig = None

_image_lock = threading.Lock()
_image_cache = {}  # emoji id -> (bytes, mime) or None
_image_failed = set()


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
        ensure_seeded(items, guild_id=gid)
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


# --- meanings ---------------------------------------------------------------

# Only names whose own words state the meaning plainly are seeded. Anything
# ambiguous (skull, dead, cat, blob, 100, pepe, catjam ...) is left empty on
# purpose: a wrong meaning is worse than none.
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

# Fazal's own server (Gaming Impact): every emoji is named emoji_2 ... emoji_47,
# so the name says nothing and the picture is all there is. These were read off
# his screenshots on 2026-12-20 and only where the picture is unmistakable: the
# Pepe variants, the cat pictures, the gun, the heart and the troll face. The
# Genshin and anime character emotes are deliberately NOT here - a wrong name is
# worse than none, and image_parts() lets her look at those when they are used.
SERVER_SEEDS = {
    1438772090130923584: {
        "emoji_2": "sad cat face: confusion/udaasi, jab baat samajh na aaye",
        "emoji_3": "pepe crying: dukh/sympathy, jab koi buri khabar de",
        "emoji_5": "cute white kitten: aww/pyaar, jab kuch cute ho",
        "emoji_6": "pepe thumbs up: approval, jab kisi ki baat sahi lage",
        "emoji_7": "pepe side-eye: shaak/not impressed, jab kuch bakwas lage",
        "emoji_8": "pepe wide eyes: shock/surprise, jab kuch unexpected ho",
        "emoji_9": "gun: mazaak ki dhamki, kisi ko chidhane ke liye",
        "emoji_10": "dil hug karti ladki: pyaar/affection, lagav dikhane ke liye",
        "emoji_24": "pepe bored: bore/annoyed, boring baat pe",
        "emoji_26": "troll face: mazaak mein chidhana/troll karna",
        "emoji_29": "pepe annoyed: chidh/irritation, jab baat pasand na aaye",
        "emoji_43": "pepe thumbs up: approval, kisi ka kaam sahi lage to",
        "emoji_44": "pepe hands on head: oof/stress, kuch gadbad ho jaye to",
    },
}


def _norm(name):
    return str(name or "").strip().strip(":").strip().lower()[:32]


def _norm_key(key):
    """'emoji_9' -> 'emoji_9'; '1438772090130923584:emoji_9' keeps its scope."""
    text = str(key or "").strip()
    if ":" in text:
        gid, name = text.split(":", 1)
        gid = gid.strip()
        if gid.isdigit():
            return f"{int(gid)}:{_norm(name)}"
    return _norm(text)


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


def _read_file(path):
    """{"items", "seeded", "auto", "unknown"} from the JSON file. Raises on bad data."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("not a JSON object")
    items, seeded, auto, unknown = {}, [], [], []
    for key, value in raw.items():
        text_key = str(key)
        if text_key in (_SEEDED_KEY, _AUTO_KEY, _UNKNOWN_KEY):
            cleaned = [_norm_key(v) for v in value if str(v).strip()][:MAX_SEEDED] \
                if isinstance(value, list) else []
            if text_key == _SEEDED_KEY:
                seeded = cleaned
            elif text_key == _AUTO_KEY:
                auto = cleaned
            else:
                unknown = cleaned
            continue
        if text_key.startswith("_"):
            continue
        name = _norm_key(text_key)
        if not name or not isinstance(value, str):
            continue
        meaning = " ".join(value.split())[:MAX_MEANING_CHARS].strip()
        if meaning:
            items[name] = meaning
        if len(items) >= MAX_MEANINGS:
            break
    return {"items": items, "seeded": seeded, "auto": auto, "unknown": unknown}


def _empty_state():
    return {"items": {}, "seeded": [], "auto": [], "unknown": []}


def _copy_state(state):
    return {"items": dict(state.get("items") or {}),
            "seeded": list(state.get("seeded") or []),
            "auto": list(state.get("auto") or []),
            "unknown": list(state.get("unknown") or [])}


def _load_state(path=None):
    """{"items", "seeded", "auto", "unknown"}. Fail-open: a broken edit keeps the last good copy."""
    global _mean_cache, _mean_sig, _mean_bad_sig
    path = Path(path or MEANINGS_PATH)
    sig = _signature(path)
    with _mean_lock:
        if sig is not None and sig == _mean_sig:
            return _copy_state(_mean_cache)
        if sig is None:
            _mean_sig = None
            _mean_cache = _empty_state()
            return _copy_state(_mean_cache)
        if sig == _mean_bad_sig:
            return _copy_state(_mean_cache)
    try:
        state = _read_file(path)
    except Exception as e:
        log.warning("emoji meanings: %s is not readable (%s); keeping the last good copy",
                    path, e)
        with _mean_lock:
            _mean_bad_sig = sig
            return _copy_state(_mean_cache)
    with _mean_lock:
        _mean_sig = sig
        _mean_bad_sig = None
        _mean_cache = _copy_state(state)
    return _copy_state(state)


def load_meanings(path=None):
    """Every stored entry, scoped keys included."""
    return _load_state(path)["items"]


def load_seeded(path=None):
    """Keys that were seeded already, so a deleted seed never comes back."""
    return _load_state(path)["seeded"]


def load_auto(path=None):
    """Keys !emojilabel wrote, so they can be told apart from the owner's own."""
    return _load_state(path)["auto"]


def meanings_for(guild_id, path=None):
    """{name: meaning} as it applies in one guild: scoped entries win over global."""
    items = load_meanings(path)
    out = {key: value for key, value in items.items() if ":" not in key}
    if guild_id is not None:
        prefix = f"{int(guild_id)}:"
        for key, value in items.items():
            if key.startswith(prefix):
                out[key[len(prefix):]] = value
    return out


def save_meanings(items, path=None, seeded=None, auto=None, unknown=None):
    """Write the map atomically, keeping the _help line and the bookkeeping lists."""
    path = Path(path or MEANINGS_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    if seeded is None or auto is None or unknown is None:
        current = _load_state(path)
        if seeded is None:
            seeded = current["seeded"]
        if auto is None:
            auto = current["auto"]
        if unknown is None:
            unknown = current["unknown"]
    auto = sorted({key for key in auto if key in items})
    unknown = sorted({key for key in unknown if key not in items})
    payload = {_HELP_KEY: _HELP_LINE,
               _SEEDED_KEY: sorted(set(seeded)),
               _AUTO_KEY: auto,
               _UNKNOWN_KEY: unknown}
    for name in sorted(items):
        payload[name] = items[name]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    global _mean_sig, _mean_cache, _mean_bad_sig
    with _mean_lock:
        _mean_sig = _signature(path)
        _mean_cache = {"items": dict(items), "seeded": sorted(set(seeded)),
                       "auto": auto, "unknown": unknown}
        _mean_bad_sig = None


def ensure_seeded(items, path=None, guild_id=None):
    """Create the file, and add any seed it is missing. Returns what was added.

    A seed that is already in the file - or was seeded before and then deleted
    by the owner - is never written again.
    """
    path = Path(path or MEANINGS_PATH)
    state = _load_state(path)
    existing = state["items"]
    seeded = set(state["seeded"])
    added = {}
    for name, _eid, _animated in items or []:
        key = _norm(name)
        meaning = obvious_meaning(name)
        if not meaning or key in existing or key in seeded:
            continue
        added[key] = meaning
        seeded.add(key)
    if guild_id is not None:
        for name, meaning in (SERVER_SEEDS.get(int(guild_id)) or {}).items():
            key = f"{int(guild_id)}:{_norm(name)}"
            if key in existing or key in seeded:
                continue
            added[key] = meaning
            seeded.add(key)
    if added or not path.exists():
        merged = dict(existing)
        merged.update(added)
        try:
            save_meanings(merged, path, seeded=seeded,
                          auto=state["auto"], unknown=state["unknown"])
        except OSError as e:
            log.warning("emoji meanings: could not write %s (%s)", path, e)
            return {}
        if added:
            log.info("emoji meanings: seeded %d entries into %s", len(added), path)
    return added


def set_meaning(name, meaning, path=None, guild_id=None):
    """Add, update or (empty meaning) remove one entry. Returns (status, key)."""
    key = _norm(name)
    if not key:
        return "invalid", ""
    if guild_id is not None:
        key = f"{int(guild_id)}:{key}"
    items = load_meanings(path)
    clean = " ".join((meaning or "").split())[:MAX_MEANING_CHARS].strip()
    if not clean:
        target = key
        if target not in items:
            bare = key.split(":", 1)[-1]
            target = bare if bare in items else ""
        if not target:
            return "missing", key
        items.pop(target)
        state = _load_state(path)
        auto = [k for k in state["auto"] if k != target]
        unknown = [k for k in state["unknown"] if k != target]
        save_meanings(items, path, seeded=state["seeded"], auto=auto, unknown=unknown)
        return "removed", target
    if key not in items and len(items) >= MAX_MEANINGS:
        return "full", key
    status = "updated" if key in items else "added"
    items[key] = clean
    state = _load_state(path)
    auto = [k for k in state["auto"] if k != key]      # his own words now, not the model's
    unknown = [k for k in state["unknown"] if k != key]
    save_meanings(items, path, seeded=state["seeded"], auto=auto, unknown=unknown)
    return status, key


# --- prompt -----------------------------------------------------------------

def prompt_block(guild_id, message_text=""):
    """Compact prompt text with this server's emojis and the meanings we know ('' when none)."""
    items, available = catalog(guild_id)
    if not available or not items:
        return ""
    meanings = meanings_for(guild_id)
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
    """Make every custom-emoji shape in this text one Discord will actually show.

    Three shapes reach here and only one of them renders:

    * ``<:name:id>`` / ``<a:name:id>`` - the real token. Kept when its id is one
      of this guild's emojis, dropped when it is not, exactly as before.
    * ``<name:id>`` - the same token with the type colon missing. Rebuilt from
      the catalogue (name and animated flag both come from there) when the id
      is real, dropped when it is not.
    * ``:name:`` - a bare Discord shortcode with no id at all. Rebuilt by name
      when ``name`` is one of this guild's emojis. When it is not, the text is
      left alone: a bare ``:something:`` can be ordinary writing and must not
      be eaten.

    Markdown code is never touched - not the tokens in it, not the spacing - so
    an emoji shown as an example stays an example.

    Unknown guild / unreadable list -> the text is left alone (we cannot tell a
    real emoji from a made-up one, and stripping would eat the real ones).
    """
    if not text:
        return text
    items, available = catalog(guild_id)
    if not available:
        return text
    known = {eid: (name, animated) for name, eid, animated in items}
    by_name = {}
    for name, eid, animated in items:
        by_name.setdefault(_norm(name), (name, eid, animated))

    def _fix(match):
        if match.group(1) is not None:                 # <:name:id> / <a:name:id>
            return match.group(0) if int(match.group(3)) in known else ""
        if match.group(4) is not None:                 # <name:id>, no type colon
            eid = int(match.group(6))
            got = known.get(eid)
            return token(got[0], eid, got[1]) if got else ""
        got = by_name.get(_norm(match.group(8)))       # :name:, no id
        if got is None:
            return match.group(0)                      # ordinary text: keep it
        return token(got[0], got[1], got[2])

    segments, last = [], 0
    for code in _CODE_RE.finditer(text):
        segments.append((False, text[last:code.start()]))
        segments.append((True, code.group(0)))
        last = code.end()
    segments.append((False, text[last:]))
    cleaned = "".join(
        part if is_code else re.sub(r"[ \t]{2,}", " ", _ANY_TOKEN_RE.sub(_fix, part))
        for is_code, part in segments)
    return cleaned.strip()


# --- eyes for the unknown ones ----------------------------------------------

def unknown_used(message_text, guild_id, limit=MAX_EMOJI_IMAGES):
    """[(name, id)] for the custom emojis used in this text that have no meaning."""
    meanings = meanings_for(guild_id)
    out, seen = [], set()
    for match in _TOKEN_RE.finditer(message_text or ""):
        name = match.group(1)
        eid = int(match.group(2))
        if eid in seen:
            continue
        seen.add(eid)
        if meanings.get(_norm(name)):
            continue                      # already knows this one
        out.append((name, eid))
        if len(out) >= max(0, int(limit)):
            break
    return out


async def _emoji_image(eid, download):
    """(bytes, mime) for one emoji picture, fetched once per id."""
    with _image_lock:
        if eid in _image_cache:
            return _image_cache[eid]
        if eid in _image_failed:
            return None
    result = None
    try:
        got = await download(EMOJI_IMAGE_URL.format(eid=eid))
    except Exception as e:
        log.info("emoji picture fetch failed for %s: %s", eid, e)
        got = None
    if got:
        data, mime = got
        mime = (mime or "").split(";")[0].strip().lower()
        if data and len(data) <= MAX_EMOJI_BYTES and mime.startswith("image/") and mime != "image/gif":
            result = (data, mime)
    with _image_lock:
        if len(_image_cache) >= MAX_IMAGE_CACHE:
            _image_cache.clear()
        if result is None and len(_image_failed) >= MAX_IMAGE_CACHE:
            _image_failed.clear()
        _image_cache[eid] = result
        if result is None:
            _image_failed.add(eid)
    return result


async def image_parts(message_text, guild_id, download, limit=MAX_EMOJI_IMAGES):
    """Gemini parts (a short header plus the pictures) for unknown emojis used here.

    Empty list whenever there is nothing unknown, nothing could be fetched, or
    anything at all goes wrong: the caller then keeps the name-only behaviour.
    """
    try:
        used = unknown_used(message_text, guild_id, limit)
    except Exception:
        return []
    if not used:
        return []
    parts, shown = [], []
    for name, eid in used:
        got = await _emoji_image(eid, download)
        if not got:
            continue
        data, mime = got
        shown.append(name)
        parts.append({"inline_data": {"mime_type": mime,
                                      "data": base64.b64encode(data).decode("ascii")}})
    if not parts:
        return []
    header = ("The member used these custom emojis whose meaning is not saved anywhere. The "
              "pictures follow in this order: " + ", ".join(shown) + ". Look at what each one "
              "shows and read it in the context of their message. Do not assume any of them "
              "means laughter.")
    return [{"text": header}, *parts]


# --- one-time auto-labelling of the blanks --------------------------------

def _reply_text(data):
    """Text of the first non-thought part of a generateContent response."""
    try:
        candidate = (data or {}).get("candidates", [{}])[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts
                       if isinstance(p, dict) and not p.get("thought")).strip()
    except (AttributeError, IndexError, TypeError):
        return ""


def label_lines(text):
    """(character, meaning) from the model's two lines; ("", "") when it is unsure."""
    lines = [line.strip(" -*\u2022\t") for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return "", ""
    first = lines[0]
    low = first.casefold()
    if ("unknown" in low or "not sure" in low or "can't tell" in low
            or "cannot tell" in low or "pata nahi" in low):
        return "", ""
    name = re.sub(r"^(character|name|answer)\s*[:\-]\s*", "", first, flags=re.IGNORECASE)
    name = " ".join(name.strip(" .\"'").split())
    if not name or len(name) < 2 or len(name.split()) > 5:
        return "", ""            # a sentence, not a character name: treat as unsure
    name = name[:40]
    meaning = ""
    if len(lines) > 1:
        meaning = re.sub(r"^(meaning|mood|expression)\s*[:\-]\s*", "", lines[1],
                         flags=re.IGNORECASE)
        meaning = " ".join(meaning.split())[:MAX_MEANING_CHARS - len(name) - 2]
    return name, meaning


async def label_unknown(guild_id, items, download, generate, limit=None, retry=False, path=None):
    """Ask the model what each unlabelled emoji shows, a few per run.

    One API call per emoji, so a run stays inside the free quota; the ones it
    cannot identify stay blank and are remembered as tried, so the next run
    does not spend quota on them again unless the owner asks for a retry.
    """
    limit = max(1, min(25, int(limit or MAX_LABEL_BATCH)))
    state = _load_state(path)
    items_now = dict(state["items"])
    auto = set(state["auto"])
    unknown = set() if retry else set(state["unknown"])
    meanings = meanings_for(guild_id, path)
    todo = []
    for name, eid, _animated in items or []:
        key = _norm(name)
        if not key or meanings.get(key):
            continue
        scoped = f"{int(guild_id)}:{key}"
        if scoped in unknown:
            continue
        todo.append((key, eid))
        if len(todo) >= limit:
            break
    report = {"batch": len(todo), "labelled": [], "unknown": [], "failed": [],
              "left": 0, "retry": bool(retry)}
    for key, eid in todo:
        got = await _emoji_image(eid, download)
        if not got:
            report["failed"].append(key)
            continue
        data, mime = got
        payload = {
            "contents": [{
                "role": "user",
                "parts": [
                    {"text": LABEL_PROMPT},
                    {"inline_data": {"mime_type": mime,
                                     "data": base64.b64encode(data).decode("ascii")}},
                ],
            }],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 200},
        }
        try:
            data_out = await generate(payload)
        except Exception as e:
            log.warning("emoji label call failed for %s: %s", key, e)
            report["failed"].append(key)
            continue
        character, meaning = label_lines(_reply_text(data_out))
        scoped = f"{int(guild_id)}:{key}"
        if not character:
            report["unknown"].append(key)
            unknown.add(scoped)
            continue
        value = (f"{character}: {meaning}" if meaning else character)[:MAX_MEANING_CHARS]
        items_now[scoped] = value
        auto.add(scoped)
        unknown.discard(scoped)
        report["labelled"].append((key, value))
    if report["labelled"] or report["unknown"]:
        save_meanings(items_now, path, seeded=state["seeded"], auto=auto, unknown=unknown)
    after = meanings_for(guild_id, path)
    report["left"] = sum(1 for name, _e, _a in items or [] if not after.get(_norm(name)))
    return report


def format_label_report(report):
    """The reply text for one !emojilabel run: what it wrote, what it did not."""
    report = report or {}
    if not report.get("batch"):
        return ("Koi emoji label karne ko bacha nahi hai. `!emojis` se dekh lo. "
                "(Jo identify nahi ho paye unhe dobara try karne ke liye: `!emojilabel retry`)")
    parts = []
    labelled = report.get("labelled") or []
    if labelled:
        lines = [f"- {key} = {value}" for key, value in labelled[:12]]
        parts.append(f"{len(labelled)} emoji label kiye:\n" + "\n".join(lines))
    else:
        parts.append("Is batch me koi emoji identify nahi hua.")
    if report.get("unknown"):
        parts.append(f"{len(report['unknown'])} identify nahi ho paye, khaali chhode: "
                     + ", ".join(report["unknown"][:12]))
    if report.get("failed"):
        parts.append(f"{len(report['failed'])} ki picture nahi mili, dobara try hoga: "
                     + ", ".join(report["failed"][:12]))
    if report.get("left"):
        parts.append(f"Abhi {report['left']} emoji bache hain. Dobara `!emojilabel` chalao.")
    else:
        parts.append("Sab cover ho gaya. `!emojis` se check kar lo.")
    parts.append("Auto-written entries file me `_auto` ke neeche hain; kisi ko badalna ho to "
                 "`!emoji name = meaning`, wahi entry tumhari ho jayegi.")
    return "\n".join(parts)


# --- Discord commands -------------------------------------------------------

_EMOJI_CMD_RE = re.compile(r"^!emoji\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
_USAGE = ("Aise likho: `!emoji name = meaning` (jaise `!emoji emoji_9 = gun / dhamki`). "
          "Meaning khaali chhod do to hata jayega: `!emoji emoji_9 =`. Poori list: `!emojis`")


def parse_command(content):
    """("emojis"|"emoji", payload) for an owner command, else None."""
    text = (content or "").strip()
    if not text.startswith("!"):
        return None
    low = text.casefold()
    if low in ("!emojis", "!emoji list"):
        return ("emojis", "")
    if low.startswith("!emojilabel"):
        return ("emojilabel", text[len("!emojilabel"):].strip())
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
    if name == "emojilabel":
        # bot.py runs this one itself (it needs the model and the CDN)
        return ("Ye command bot ke andar chalti hai. Agar ye message dikhe to "
                "`!emojilabel` dobara try karo.")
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
    ensure_seeded(items, path, guild_id)
    meanings = meanings_for(guild_id, path)
    auto = set(load_auto(path))
    lines, used, shown = [], 0, 0
    for name, _eid, _animated in items:
        meaning = meanings.get(_norm(name), "")
        if meaning:
            mark = " (auto)" if f"{int(guild_id)}:{_norm(name)}" in auto else ""
            line = f"- {name}: {meaning}{mark}"
        else:
            line = f"- {name}: (meaning nahi set)"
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
    elif guild_id is not None:
        note = " (server ka emoji list abhi nahi mila, isliye naam check nahi kar payi)"
    status, stored_key = set_meaning(key, meaning, path, guild_id)
    shown = stored_key.split(":", 1)[-1]
    if status in ("added", "updated"):
        verb = "Set" if status == "added" else "Update"
        value = load_meanings(path).get(stored_key, "")
        return f"{verb} \U0001f4dd {shown} = {value}{note}"
    if status == "removed":
        return f"Hata diya \U0001f5d1\ufe0f {shown} (ab iska meaning nahi hai){note}"
    if status == "missing":
        return f"`{shown}` ka koi meaning save nahi tha, kuch hataya nahi.{note}"
    if status == "full":
        return f"Meanings full hain ({MAX_MEANINGS}). Pehle kuch `!emoji name =` se hatao."
    return _USAGE
