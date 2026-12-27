"""Kristy's clock: the one place that answers "what time is it".

She runs on a spare Android phone in Termux, whose own timezone setting is
not something the bot controls, and the model has no clock of its own. So
every prompt that needs the current moment reads it here, always in IST
(Asia/Kolkata, UTC+05:30, no DST) from a fixed offset: Termux Python ships
without IANA tzdata, so ZoneInfo("Asia/Kolkata") can fail there.
"""
import datetime

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30), "IST")


def now(when=None):
    """`when` in IST. None reads the real clock; a naive datetime is read as IST."""
    if when is None:
        return datetime.datetime.now(IST)
    if when.tzinfo is None:
        return when.replace(tzinfo=IST)
    return when.astimezone(IST)


def band(when=None):
    """The part of the day as ("hinglish", "english"), e.g. ("shaam", "evening").

    Bands follow how Fazal and his server talk about the day:
    04:00-11:59 subah, 12:00-16:59 dopahar, 17:00-20:59 shaam, else raat."""
    hour = now(when).hour
    if 4 <= hour < 12:
        return "subah", "morning"
    if 12 <= hour < 17:
        return "dopahar", "afternoon"
    if 17 <= hour < 21:
        return "shaam", "evening"
    return "raat", "night"


def prompt_line(when=None):
    """One line for the system prompt, so she reads the hour instead of guessing."""
    at = now(when)
    hinglish, english = band(at)
    return (f"CURRENT TIME: {at:%H:%M} IST, {at:%A %d %B %Y}. "
            f"It is {hinglish} ({english}) in India right now. This clock is the "
            "real one for the people you talk to: read the time of day from it, "
            "never from the chat history, your training data, or the wording of "
            "the last message. If someone greets you for another part of the day, "
            "answer their greeting as they said it instead of correcting them.")
