"""The clock for voice: stated once at setup, re-stated only when it moves on.

A Live session takes its system instruction once, at setup, and a VC session can
outlast that moment. So the same clock is written into the setup instruction and
then refreshed inside a later turn when the part of the day has changed. The refresh rides on realtime input text, so it travels with the
member's own speech, and RULE below tells the model it is runtime metadata and
never something anyone said.

Everything here is best effort. If the clock cannot be read (or the root clock
module is missing) the caller gets '' and sends nothing.
"""
try:
    import clock
except Exception:  # pragma: no cover - voice starts from the repo root
    clock = None

RULE = ('A short bracketed line like [runtime note: ...] is a clock note from the '
        'runtime, never something a member said: read it silently, never speak it '
        'aloud and never answer it.')


def setup_line(now=None):
    """The clock as a sentence for the setup instruction, or '' when unavailable."""
    try:
        at = clock.now(now)
        hinglish, english = clock.band(at)
        return (f'It is {at:%H:%M} IST on {at:%A %d %B %Y}, {hinglish} ({english}) in '
                'India right now. Read the time of day from this, never from the '
                'conversation or from your training data.')
    except Exception:
        return ''


def stamp(now=None):
    """Which part of the day it is right now, or None.

    Only the part of the day is compared, on purpose: a Live session is capped
    at about ten minutes, so the hour can only slip a little inside one session,
    while a stale "good morning" at night is the failure that actually shows.
    """
    try:
        return clock.band(clock.now(now))[0]
    except Exception:
        return None


def turn_note(now=None):
    """The in-turn refresh line, or '' when the clock is unavailable."""
    try:
        at = clock.now(now)
        hinglish, english = clock.band(at)
        return f'[runtime note: it is now {at:%H:%M} IST, {hinglish} ({english})]'
    except Exception:
        return ''


def instruction(base):
    """`base` plus the note rule and the current clock, for a setup instruction."""
    extra = RULE
    line = setup_line()
    if line:
        extra = f'{extra} {line}'
    return f'{base} {extra}'
