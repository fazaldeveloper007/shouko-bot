"""Chaos features: nickname pranks, polls (manual + debate instigator) and the
VC drop-in. Pure decision/validation logic lives here (testable); bot.py wires
the Discord calls.

Everything is OFF by default (env gates) and also stays inert when the Discord
permission it needs is missing:
  NICK_PRANKS=1  needs Manage Nicknames on the bot's role, role above targets
  POLLS=1        needs Send Polls in the channel; POLL_AUTO=1 adds the instigator
  VC_DROPIN=1    needs Connect + Speak, plus ffmpeg, PyNaCl and edge-tts
Nickname pranks are per-member opt-in, use only preset names, and always revert.
"""
import json
import os
import random
import re
import time

MEMORY_DIR = os.getenv("MEMORY_DIR", "./memory")


def _on(name):
    return os.getenv(name, "0").strip().lower() in ("1", "true", "yes", "on")


def nick_enabled():
    return _on("NICK_PRANKS")


def polls_enabled():
    return _on("POLLS")


def poll_auto_enabled():
    return _on("POLLS") and _on("POLL_AUTO")


def vc_enabled():
    return _on("VC_DROPIN")


NICK_REVERT_SECONDS = int(os.getenv("NICK_REVERT_SECONDS", "600"))
NICK_TARGET_COOLDOWN = 30 * 60
NICK_DAILY_CAP = 10
PRESET_NICKS = (
    "Qiqi Main #1", "50/50 Victim", "Certified L Taker", "Skill Issue",
    "Artifact Gambler", "Primogem Donator", "Lost The Debate", "Furina Fan Club",
)
NICK_STATE_PATH = os.path.join(MEMORY_DIR, "nick-pranks.json")

NICK_CMD_RE = re.compile(r"^\s*nick(?:name)?\s+(.*)$", re.I | re.S)
NICK_OPT_RE = re.compile(r"^(?:prank\s+)?(on|off|chalu|band)\s*[.!]*$", re.I)


def parse_nick_cmd(text):
    """'nick on|off' -> ('opt', bool). 'nick <@mention> [preset words]' -> ('prank', preset or None).
    None when it is not a nick command."""
    m = NICK_CMD_RE.match(text or "")
    if not m:
        return None
    rest = m.group(1).strip()
    o = NICK_OPT_RE.match(rest)
    if o:
        return "opt", o.group(1).lower() in ("on", "chalu")
    if re.match(r"^<@!?\d+>", rest):
        tail = re.sub(r"<@!?\d+>", "", rest).strip()
        return "prank", pick_preset(tail)
    return None


def pick_preset(tail, rng=random):
    """A preset whose words the caller named, else a random preset. Never free text."""
    low = (tail or "").strip().lower()
    if low:
        for p in PRESET_NICKS:
            if p.lower() in low or low in p.lower():
                return p
    return rng.choice(PRESET_NICKS)


def nick_block_reason(*, target_is_bot, target_is_owner, requester_is_target, opted_in, has_perm,
                      hierarchy_ok, cooldown_left, pending, daily_used):
    """None when a prank is allowed, else a short Hinglish reason. Ordered: safety first."""
    if target_is_bot or target_is_owner:
        return "Isko nahi chhed sakti."
    if not opted_in:
        return "Isne prank opt-in nahi kiya. Wo 'kristy nick on' bole tab."
    if not has_perm:
        return "Mujhe Manage Nicknames permission nahi mili."
    if not hierarchy_ok:
        return "Meri role iske role se upar nahi hai, nickname nahi badal sakti."
    if pending:
        return "Iska nickname abhi hi badla hua hai."
    if cooldown_left > 0:
        return "Itni jaldi dobara nahi, thoda ruk."
    if daily_used >= NICK_DAILY_CAP:
        return "Aaj ke pranks bahut ho gaye."
    return None


class NickStore:
    """Opt-ins, pending reverts (survive restarts) and rate limits, in one small JSON file."""

    def __init__(self, path=NICK_STATE_PATH, clock=time.time):
        self.path, self.clock = path, clock
        self.data = {"optin": [], "pending": {}, "last": {}, "day": "", "count": 0}
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.data["optin"] = [i for i in d.get("optin", []) if type(i) is int]
                if isinstance(d.get("pending"), dict):
                    self.data["pending"] = {k: v for k, v in d["pending"].items()
                                            if isinstance(v, dict) and isinstance(v.get("revert_at"), (int, float))}
                if isinstance(d.get("last"), dict):
                    self.data["last"] = {k: v for k, v in d["last"].items() if isinstance(v, (int, float))}
                self.data["day"] = d.get("day") if isinstance(d.get("day"), str) else ""
                self.data["count"] = d.get("count") if type(d.get("count")) is int else 0
        except (OSError, ValueError):
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def opted_in(self, uid):
        return uid in self.data["optin"]

    def set_opt(self, uid, on):
        s = set(self.data["optin"])
        (s.add if on else s.discard)(uid)
        self.data["optin"] = sorted(s)
        return self._save()

    def _today(self):
        return time.strftime("%Y-%m-%d", time.localtime(self.clock()))

    def daily_used(self):
        return self.data["count"] if self.data["day"] == self._today() else 0

    def cooldown_left(self, uid):
        return max(0.0, self.data["last"].get(str(uid), 0) + NICK_TARGET_COOLDOWN - self.clock())

    def is_pending(self, gid, uid):
        return f"{gid}:{uid}" in self.data["pending"]

    def start(self, gid, uid, original, new):
        if self.data["day"] != self._today():
            self.data["day"], self.data["count"] = self._today(), 0
        self.data["count"] += 1
        self.data["last"][str(uid)] = self.clock()
        self.data["pending"][f"{gid}:{uid}"] = {
            "orig": original, "new": new, "revert_at": self.clock() + NICK_REVERT_SECONDS}
        return self._save()

    def finish(self, gid, uid):
        self.data["pending"].pop(f"{gid}:{uid}", None)
        return self._save()

    def due(self):
        now = self.clock()
        return [(k, v) for k, v in self.data["pending"].items() if v["revert_at"] <= now]


# ---------------- polls ----------------

POLL_CMD_RE = re.compile(r"^\s*poll\s+(.+)$", re.I | re.S)
POLL_COOLDOWN = 30 * 60
POLL_AUTO_COOLDOWN = 2 * 3600
POLL_AUTO_DAILY = 3
POLL_HOURS = 1


def clean_poll_text(s, limit):
    s = re.sub(r"<[@#&!]+\d+>|@everyone|@here|https?://\S+|discord\.gg\S*", "", s or "", flags=re.I)
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:limit]


def parse_poll_cmd(text):
    """'poll Q | a | b [| c | d]' -> (question, [options]) or None. 2 to 4 options."""
    m = POLL_CMD_RE.match(text or "")
    if not m:
        return None
    return validate_poll(*_split_poll(m.group(1)))


def _split_poll(body):
    parts = [p for p in (x.strip() for x in body.split("|")) if p]
    return (parts[0] if parts else ""), parts[1:]


def validate_poll(question, options):
    q = clean_poll_text(question, 300)
    opts = []
    for o in options or []:
        c = clean_poll_text(o, 55)
        if c and c.lower() not in [x.lower() for x in opts]:
            opts.append(c)
    if not q or not 2 <= len(opts) <= 4:
        return None
    return q, opts


DEBATE_WORDS = ("nahi", "nhi", "galat", "wrong", "bakwas", "no way", "better", " vs ", "op ", "overrated",
                "bekar", "jhooth", "sach", "kaun", "who", "agree", "disagree", "tera", "tu hi", "bhai sun")


def looks_like_debate(recent, now=None, window=240):
    """recent: [(author_id, text, ts)], newest last. True when >= 2 humans traded >= 5 lines
    in the window with >= 3 disagreement-ish lines and no one speaker above 70% of them."""
    now = now if now is not None else time.time()
    lines = [(a, (t or "").lower(), ts) for a, t, ts in recent if now - ts <= window]
    if len(lines) < 5 or len({a for a, _, _ in lines}) < 2:
        return False
    top = max(sum(1 for a, _, _ in lines if a == x) for x in {a for a, _, _ in lines})
    if top / len(lines) > 0.7:
        return False
    hot = sum(1 for _, t, _ in lines if any(w in t for w in DEBATE_WORDS) or t.count("?") >= 1)
    return hot >= 3


class PollGate:
    def __init__(self, clock=time.time, rng=random.random, prob=0.5):
        self.clock, self.rng, self.prob = clock, rng, prob
        self.last_manual = {}
        self.last_auto = {}
        self.auto_times = []

    def manual_ok(self, uid):
        if self.clock() - self.last_manual.get(uid, 0) < POLL_COOLDOWN:
            return False
        self.last_manual[uid] = self.clock()
        return True

    def auto_ok(self, channel_id):
        now = self.clock()
        self.auto_times = [t for t in self.auto_times if now - t < 86400]
        if len(self.auto_times) >= POLL_AUTO_DAILY:
            return False
        if now - self.last_auto.get(channel_id, 0) < POLL_AUTO_COOLDOWN:
            return False
        if self.rng() > self.prob:
            self.last_auto[channel_id] = now - POLL_AUTO_COOLDOWN + 300  # retry in 5 min
            return False
        self.last_auto[channel_id] = now
        self.auto_times.append(now)
        return True


def poll_prompt(convo):
    return ("You are Kristy, a playful Discord bot. Two members are debating. Write a funny, harmless "
            "poll to stir the pot about the topic they discuss, never about a person's looks, family, "
            "religion or health, and no mentions. Reply with ONLY JSON: "
            "{\"question\": \"...\", \"options\": [\"...\", \"...\"]} with 2 or 3 short options.\n\n"
            "Chat:\n" + convo)


def parse_poll_json(raw):
    try:
        text = (raw or "").strip()
        m = re.search(r"\{.*\}", text, re.S)
        d = json.loads(m.group(0)) if m else None
        if not isinstance(d, dict) or not isinstance(d.get("options"), list):
            return None
        return validate_poll(d.get("question"), [o for o in d["options"] if isinstance(o, str)])
    except Exception:
        return None


# ---------------- VC drop-in ----------------

VC_CMD_RE = re.compile(r"^\s*(?:vc|voice)\s+(?:drop\s*-?\s*in|dropin|bol|roast|greet)\b", re.I)
VC_COOLDOWN = 300
VC_MAX_CHARS = 140
VC_VOICE = os.getenv("VC_TTS_VOICE", "hi-IN-SwaraNeural")


def vc_deps_missing():
    """Names of missing runtime pieces (empty list = ready)."""
    import importlib.util
    import shutil
    missing = []
    if importlib.util.find_spec("edge_tts") is None:
        missing.append("edge-tts")
    if importlib.util.find_spec("nacl") is None:
        missing.append("PyNaCl")
    if shutil.which("ffmpeg") is None:
        missing.append("ffmpeg")
    return missing


def vc_prompt(name):
    return ("You are Kristy, a polite, warm, lightly tsundere Discord girl. Say ONE short spoken sentence (max 18 words, "
            f"Hinglish, respectful 'aap' register) greeting or gently teasing a friend called {name} who is in voice chat. Playful, "
            "never about looks or family, no emojis, no mentions, no bite threats. Reply with ONLY the sentence.")


def clean_vc_line(s):
    s = re.sub(r"<[@#&!]+\d+>|@everyone|@here|https?://\S+", "", s or "", flags=re.I)
    s = re.sub(r"[\x00-\x1f\x7f*_`~|>]", " ", s)
    s = re.sub(r"[^\w\s.,!?'\u0900-\u097F-]", "", s)  # drop emoji and symbols: TTS reads them out
    return re.sub(r"\s+", " ", s).strip()[:VC_MAX_CHARS]
