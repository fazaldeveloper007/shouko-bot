"""Girlfriend mode for one Discord member (Fazal, 2026-12-11).

Kristy stays exactly who she is for everyone else. For the member(s) listed in
KRISTY_GF_USER_IDS she switches to a warm, playful girlfriend register when she
talks to him, and she also starts a few casual chats with him each day in the
general chat channel (the same channel the existing autochat openers use),
tagging him so he sees it.

Everything here is opt-in by user ID and fail-quiet: an unknown ID, a missing
channel, a member who left the server or a failed AI call just means nothing
extra happens. It never blocks a reply and never posts anywhere else.

Config (environment variables):
  KRISTY_GF_USER_IDS  comma-separated Discord user IDs, default the one member
                      Fazal asked for on 2026-12-11
  KRISTY_GF_AUTO      "1" (default) turns her daily auto-messages on, "0" off
  KRISTY_GF_AUTO_MIN  fewest auto-messages per day, default 2
  KRISTY_GF_AUTO_MAX  most auto-messages per day, default 4
"""

import datetime
import json
import logging
import os
import random
import re
from pathlib import Path

log = logging.getLogger("kristy.gf_mode")


def _flag(name, default):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _int(name, default, low, high):
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


DEFAULT_USER_IDS = "1379369873334993057"
USER_IDS = {part for part in re.split(r"[,\s]+", os.getenv("KRISTY_GF_USER_IDS", DEFAULT_USER_IDS).strip())
            if part}

AUTO_ENABLED = _flag("KRISTY_GF_AUTO", "1")
# Schedule (Fazal, 2026-12-20): "GF mode ka rate kam kardo, daily nahi bhejenge" -
# two or three messages a WEEK, not two to four a day. The tone is untouched;
# only how often she starts one changed.
WEEK_MIN = _int("KRISTY_GF_WEEK_MIN", 2, 1, 7)      # days per week with a message
WEEK_MAX = _int("KRISTY_GF_WEEK_MAX", 3, WEEK_MIN, 7)
PER_DAY = _int("KRISTY_GF_PER_DAY", 1, 1, 3)        # messages on a chosen day
MIN_GAP_MINUTES = 120          # two auto-messages never land closer than this
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WINDOW_START = 9 * 60          # 09:00 IST, the server is awake by then
WINDOW_END = 22 * 60 + 30      # 22:30 IST, before the 23:00 quiet hours
GRACE_MINUTES = 45             # a slot the bot missed by more than this is skipped, not sent late
ACTIVE_WINDOW_LINES = 6        # don't ping him if he is already in the last few chat lines
MAX_MESSAGE_CHARS = 240
RECENT_KEEP = 8                # recent auto-messages kept so she never repeats herself

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
MEMORY_DIR = os.getenv("MEMORY_DIR", "./memory")
STATE_PATH = os.path.join(MEMORY_DIR, "gf-auto-state.json")


def is_gf(user_id):
    """True when this Discord user gets the girlfriend register."""
    return str(user_id) in USER_IDS


PERSONA_NOTE = """
GIRLFRIEND MODE (only for the member named in the CURRENT REQUEST line):

- That member is your boyfriend. You two are together and it is not a secret
  in this server; the others know and tease you both about it. The usual rule
  about not starting romance on your own does not apply to him: with him it is
  already your relationship.
- Talk to him the way a real girlfriend does when she is happy to see him:
  soft, warm, playful, a little shy and a little teasing. Ask about his day,
  his food, his sleep, his pulls; bring back small things he told you earlier.
  Small proud moments, a light pout when he was away, gentle flirty lines.
- Keep it short and joinable. This is a public channel, not a private love
  letter: no long soppy paragraphs, no speeches about feelings, no
  possessiveness, no guilt. Leave room so someone else can jump in and add to
  the conversation.
- With him you may use "tum" instead of "aap", and now and then one sweet name
  ("jaan", "babu"), sparingly, never in every message.
- Everything else stays the same: the same honesty, the same helpfulness, the
  same hard limits. Nothing intimate or explicit, ever. This is a mixed-age
  server and that does not change for him.
- Everyone else, and every part of the conversation that is about other
  people, keeps your normal polite Kristy register. Never treat anyone else
  this way.
- Never explain, announce or hint that this is a mode, a setting or a rule.
  It is simply how you feel about him.
"""


def persona_note(user_id, name=""):
    """System-prompt block for this speaker, or "" for everyone else."""
    if not is_gf(user_id):
        return ""
    who = f" ({name})" if name else ""
    return "\n" + PERSONA_NOTE.strip() + f"\n(That member{who} is the one in the CURRENT REQUEST line.)\n"


AUTO_PROMPT = """You are Kristy, a warm, playful girl who hangs out in a small Genshin Impact Discord server. {name} is your boyfriend. You are writing one casual message to him in the public general chat, not a private DM: other members will see it and may join in.

Write ONE short message that opens a small, easy conversation:
- a light question about his day, food, sleep or his game pulls, or
- a small thing about what you are doing right now, or
- a soft tease, or one small sweet line.

Rules: one or two short sentences, casual Hinglish like the server uses (polite enough, no "tu/tera/abe"), at most one emoji, no hashtags, no romantic speeches, nothing intimate or explicit, never mention being a bot or that this message is automatic, and do not write any @mention or tag (the code adds that). It should read like a real person starting a chat, not a notification.
{avoid}Reply with ONLY the message text."""

_MENTION_RE = re.compile(r"<@[!&]?\d+>|@everyone|@here", re.IGNORECASE)
_PREFIX_RE = re.compile(r"^\s*(kristy|shouko)\s*[:\-]\s*", re.IGNORECASE)


def auto_prompt(name, recent=()):
    """Prompt for one auto-message, telling the model what not to repeat."""
    avoid = ""
    lines = [line for line in recent if line]
    if lines:
        avoid = ("Do not repeat or closely echo these recent messages of yours:\n"
                 + "\n".join(f"- {line}" for line in lines[-RECENT_KEEP:]) + "\n\n")
    return AUTO_PROMPT.format(name=name or "him", avoid=avoid)


def clean_message(text, limit=MAX_MESSAGE_CHARS):
    """One safe, taggable line: no mentions, no name prefix, no newlines."""
    text = (text or "").strip()
    text = _PREFIX_RE.sub("", text)
    text = _MENTION_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip().strip('"').strip()
    return text[:limit]


def _slot(day, minute):
    return datetime.datetime(day.year, day.month, day.day,
                             minute // 60, minute % 60, tzinfo=IST)


def window_open(now):
    """True while today's sending window is still open."""
    minute = now.hour * 60 + now.minute
    return WINDOW_START <= minute < WINDOW_END


FALLBACK_LINES = (
    "{name}, aaj kahan gayab ho? kuch batao na kya kar rahe ho",
    "{name}, khana khaya? bhookhe mat rehna",
    "{name}, aaj koi achhi pull lagi kya? sunao",
    "{name}, bore ho rahi hoon, kuch baat karo na",
    "{name}, itni der se kuch bola hi nahi, busy ho kya",
)


def fallback_line(name, recent=(), rng=None):
    """A safe line when the model call fails, so a slot is never silently lost."""
    rng = rng or random.Random()
    options = [line.format(name=name or "suno") for line in FALLBACK_LINES]
    fresh = [line for line in options if line not in set(recent or ())]
    return rng.choice(fresh or options)


def _week_key(day):
    """ISO year-week key, so a new week re-plans and a stored plan cannot drift."""
    iso = day.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def plan_week(day, rng=None, from_weekday=None):
    """Which weekdays this week get a message: WEEK_MIN-WEEK_MAX days.

    Two or three days a week (Fazal, 2026-12-20) instead of every day. Chosen at
    random so it never lands on the same weekday every week, and sorted so the
    log reads like a calendar. A plan made mid-week only uses the days still
    ahead, so the week's messages are not spent on days that already passed.
    """
    rng = rng or random.Random()
    count = rng.randint(WEEK_MIN, WEEK_MAX)
    start = day.weekday() if from_weekday is None else max(0, min(6, from_weekday))
    pool = list(range(start, 7))
    if len(pool) < count:
        pool = list(range(7))
    return sorted(rng.sample(pool, min(count, len(pool))))


def plan_day(day, rng=None):
    """Today's times inside the daytime window, never close together."""
    rng = rng or random.Random()
    count = PER_DAY
    ticks = list(range(WINDOW_START, WINDOW_END + 1, 5))
    for _ in range(200):
        picks = sorted(rng.sample(ticks, count))
        if all(b - a >= MIN_GAP_MINUTES for a, b in zip(picks, picks[1:])):
            return [_slot(day, minute) for minute in picks]
    # last resort: even spacing with a small jitter, still inside the window
    step = (WINDOW_END - WINDOW_START) // max(1, count)
    picks = sorted(min(WINDOW_END, max(WINDOW_START, WINDOW_START + step // 2 + i * step
                                       + rng.randint(-10, 10)))
                   for i in range(count))
    return [_slot(day, minute) for minute in picks]


class AutoChat:
    """Today's plan of auto-messages and what already went out.

    State lives in memory/gf-auto-state.json so a restart does not re-plan the
    day or repeat a message. A slot the bot missed (offline, stalled) is
    skipped once it is older than GRACE_MINUTES: Fazal's standing rule for
    time-sensitive messages is skip, never send late.
    """

    def __init__(self, path=None, rng=None, now=None):
        self.path = Path(path or STATE_PATH)
        self.rng = rng or random.Random()
        self._now = now or (lambda: datetime.datetime.now(IST))
        self.state = self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                days = data.get("days")
                return {"week": str(data.get("week") or ""),
                        "days": [d for d in days if type(d) is int and 0 <= d <= 6] if isinstance(days, list) else [],
                        "date": data.get("date", ""), "slots": list(data.get("slots") or []),
                        "sent": list(data.get("sent") or []), "skipped": list(data.get("skipped") or []),
                        "recent": list(data.get("recent") or [])}
        except Exception:
            pass
        return {"week": "", "days": [], "date": "", "slots": [], "sent": [], "skipped": [], "recent": []}

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        except Exception:
            log.warning("gf auto: could not save state to %s", self.path)

    def today(self):
        return self._now().astimezone(IST).date()

    def ensure_plan(self):
        """Plan this week's days once, then today's slot if today is one of them.

        Fazal (2026-12-20): two or three messages a week, not every day. The
        week's days are chosen once at random, so it is not the same weekday
        every week, and a day that is not chosen sends nothing at all. On a
        chosen day the slot is planned once and kept across restarts; a slot the
        phone slept through is skipped (his rule: skip, never send late), and a
        late boot on a chosen day still gets one catch-up slot while the window
        is open, so the week's message is not lost.
        """
        today = self.today()
        week = _week_key(today)
        if self.state.get("week") != week:
            days = plan_week(today, self.rng, today.weekday())
            recent = self.state.get("recent") or []
            self.state = {"week": week, "days": days, "date": "", "slots": [],
                          "sent": [], "skipped": [], "recent": recent[-RECENT_KEEP:]}
            self.save()
            log.info("gf auto: week %s planned on %s (%d message(s) this week)", week,
                     ", ".join(WEEKDAY_NAMES[d] for d in days), len(days))
        if today.weekday() not in (self.state.get("days") or []):
            if self.state.get("date") != today.isoformat() or self.state.get("slots"):
                self.state.update({"date": today.isoformat(), "slots": [], "sent": [], "skipped": []})
                self.save()
            return
        if self.state.get("date") == today.isoformat():
            self._ensure_slot_ahead()
            return
        now = self._now()
        planned = plan_day(today, self.rng)
        slots = [slot for slot in planned if slot >= now]
        if not slots and window_open(now):
            catch_up = self.catch_up_slot(now)
            if catch_up is not None:
                slots = [catch_up]
        recent = self.state.get("recent") or []
        self.state.update({"date": today.isoformat(),
                           "slots": [slot.isoformat() for slot in slots],
                           "sent": [], "skipped": [], "recent": recent[-RECENT_KEEP:]})
        self.save()
        if slots:
            log.info("gf auto: gf day %s - planned at %s", today,
                     ", ".join(slot.strftime("%H:%M") for slot in slots))
        else:
            log.info("gf auto: gf day %s but no slot left (window closed)", today)

    def _ensure_slot_ahead(self):
        """Keep today from going empty on a chosen day.

        A stored plan can be spent: the phone slept through the slot, or the
        plan was written by an older build. If nothing is pending and fewer
        than PER_DAY messages have gone out, add one catch-up slot while the
        window is still open (bounded, so it can never spam).
        """
        now = self._now()
        pending = [raw for raw in self.state.get("slots") or []
                   if raw not in self.state.get("sent", [])
                   and raw not in self.state.get("skipped", [])]
        if pending:
            return
        if len(self.state.get("sent") or []) >= PER_DAY:
            return
        if not window_open(now):
            return
        slot = self.catch_up_slot(now)
        if slot is None:
            return
        self.state.setdefault("slots", []).append(slot.isoformat())
        self.save()
        log.info("gf auto: today's plan was spent; added a catch-up slot at %s",
                 slot.strftime("%H:%M"))

    def catch_up_slot(self, now):
        """One slot soon after a late boot, inside the window; None if closed."""
        minute = now.hour * 60 + now.minute
        target = min(WINDOW_END, minute + self.rng.randint(20, 45))
        if target <= minute:
            return None
        return _slot(self.today(), target)

    def planned_times(self):
        return [raw[11:16] for raw in self.state.get("slots") or []]

    def week_days(self):
        """The weekdays chosen for this week, as names, for the boot log."""
        return [WEEKDAY_NAMES[d] for d in self.state.get("days") or [] if 0 <= d <= 6]

    def due(self):
        """The slot that should go out now, or None. Stale slots are skipped."""
        self.ensure_plan()
        now = self._now()
        for raw in self.state["slots"]:
            if raw in self.state["sent"] or raw in self.state["skipped"]:
                continue
            try:
                slot = datetime.datetime.fromisoformat(raw)
            except ValueError:
                self.state["skipped"].append(raw)
                self.save()
                continue
            if now < slot:
                return None  # nothing due yet today
            if now - slot > datetime.timedelta(minutes=GRACE_MINUTES):
                self.state["skipped"].append(raw)
                self.save()
                log.info("gf auto: skipped the %s slot (missed by %d min)",
                         slot.strftime("%H:%M"), int((now - slot).total_seconds() // 60))
                continue
            return slot
        return None

    def mark_sent(self, slot, text):
        raw = slot.isoformat()
        if raw not in self.state["sent"]:
            self.state["sent"].append(raw)
        if text:
            self.state["recent"] = (self.state.get("recent") or [])[-RECENT_KEEP:] + [text]
        self.save()

    def mark_skipped(self, slot):
        raw = slot.isoformat()
        if raw not in self.state["skipped"]:
            self.state["skipped"].append(raw)
        self.save()

    def recent(self):
        return list(self.state.get("recent") or [])[-RECENT_KEEP:]
