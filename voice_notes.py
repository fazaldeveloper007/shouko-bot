"""
Discord voice messages, understood like typed messages.

A voice message arrives as an audio attachment (ogg/opus on Discord, with a
duration) and no text at all, so without this module the brain only saw
"[file: voice-message.ogg]". Fazal's ask (2026-12-20): people send a voice
note and Kristy answers in text.

The audio goes to the same Gemini free-tier key the brain already uses, which
takes audio input natively; there is no paid speech service and no local model
(the hosting phone cannot run Whisper). The transcript then joins the normal
message text, so the speaker, the reply context, mentions, actions and memory
all behave exactly as they do for a typed line. The reply stays text: nothing
here ever sends audio back.

Rules this module keeps:

- transcribed once per attachment, then cached in memory by attachment id, so
  a reply to the same voice note never costs a second API call;
- a long, empty or failed voice note never turns into invented words: the
  caller gets a status and ``system_note()`` tells the model plainly that the
  audio did not come through;
- fail-open: any problem leaves the message as it was (text plus markers).

Pure standard library plus the injected ``download`` and ``generate``
callables, so it is testable without discord.py or a network.
"""

import base64
import logging
import re
import threading
import time

log = logging.getLogger("kristy.voice")

VOICE_MIMES = {
    "audio/ogg", "audio/opus", "audio/mpeg", "audio/mp3", "audio/mp4",
    "audio/wav", "audio/x-wav", "audio/webm", "audio/aac", "audio/flac",
    "audio/aiff", "audio/x-aiff",
}
VOICE_NAME_RE = re.compile(r"^voice[-_ ]?message", re.IGNORECASE)

MAX_SECONDS = 600                 # Discord's own voice-message ceiling is 10 minutes
MAX_BYTES = 8 * 1024 * 1024       # keep one request well inside Gemini's inline limit
MAX_NOTES = 2                     # a message rarely carries more than one
MAX_TRANSCRIPT_CHARS = 4000       # one spoken message, not a podcast transcript

TRANSCRIBE_PROMPT = (
    "Transcribe this voice message exactly as spoken, word for word, in the same language "
    "and script the person used (Hinglish stays Hinglish, Hindi stays Hindi). Keep names, "
    "numbers, times and game terms exactly. Do not translate, summarise, comment, add "
    "speaker labels, quotes or formatting. If there is no clear speech at all (silence, "
    "noise, music only), reply with exactly: [no speech]"
)
NO_SPEECH_MARK = "[no speech]"

_cache = {}          # attachment key -> (text, status, detail)
_cache_lock = threading.Lock()
_MAX_CACHE = 200


def _norm_mime(mime):
    return (mime or "").split(";")[0].strip().lower()


def is_voice_note(attachment):
    """True for a Discord voice message.

    Discord always names the file ``voice-message.ogg`` (``.mp4`` on some
    clients) and declares it audio, so the name is the reliable signal: a
    member's uploaded song or sound clip must not be transcribed as speech.
    A bare ogg/opus attachment with no name is treated as one too.
    """
    if attachment is None:
        return False
    mime = _norm_mime(getattr(attachment, "content_type", ""))
    filename = (getattr(attachment, "filename", "") or "").strip()
    named = bool(VOICE_NAME_RE.match(filename))
    if named and (mime in VOICE_MIMES or mime.startswith("audio/") or not mime):
        return True
    if not filename and mime in ("audio/ogg", "audio/opus"):
        return True
    return False


def voice_attachments(message):
    return [att for att in (getattr(message, "attachments", None) or [])
            if is_voice_note(att)]


def has_voice_note(message):
    return bool(voice_attachments(message))


def duration_of(attachment):
    """Seconds of audio when Discord gives it, else None."""
    for attr in ("duration", "duration_secs"):
        value = getattr(attachment, attr, None)
        try:
            if value is not None:
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


def format_duration(seconds):
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "?"
    minutes, secs = divmod(max(0, total), 60)
    if minutes and secs:
        return f"{minutes}m {secs}s"
    if minutes:
        return f"{minutes}m"
    return f"{secs}s"


def _cache_key(attachment):
    eid = getattr(attachment, "id", None)
    if eid:
        return f"id:{eid}"
    url = getattr(attachment, "url", None)
    return f"url:{url}" if url else ""


def cached_transcript(message):
    """The transcript already fetched for this message's voice note(s), or ''."""
    texts = []
    for att in voice_attachments(message)[:MAX_NOTES]:
        entry = _cache.get(_cache_key(att))
        if entry and entry[1] == "ok" and entry[0]:
            texts.append(entry[0])
    return " ".join(texts)


def _remember(key, text, status, detail=""):
    if not key:
        return
    with _cache_lock:
        if len(_cache) >= _MAX_CACHE:
            _cache.clear()
        _cache[key] = (text, status, detail)


def _clean(text):
    text = (text or "").strip()
    if not text:
        return ""
    text = text.strip().strip('"').strip()
    text = re.sub(r"^(transcript|transcription)\s*[:\-]\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()[:MAX_TRANSCRIPT_CHARS]


def _reply_text(data):
    """Text of the first non-thought part of a generateContent response."""
    try:
        candidate = (data or {}).get("candidates", [{}])[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts
                       if isinstance(p, dict) and not p.get("thought")).strip()
    except (AttributeError, IndexError, TypeError):
        return ""


def _audio_mime(header_mime, attachment):
    mime = _norm_mime(header_mime)
    if mime in VOICE_MIMES:
        return mime
    mime = _norm_mime(getattr(attachment, "content_type", ""))
    if mime in VOICE_MIMES:
        return mime
    filename = (getattr(attachment, "filename", "") or "").lower()
    if filename.endswith((".mp4", ".m4a")):
        return "audio/mp4"
    if filename.endswith(".wav"):
        return "audio/wav"
    if filename.endswith(".mp3"):
        return "audio/mpeg"
    return "audio/ogg"          # Discord voice messages are ogg/opus


async def transcribe(attachment, download, generate):
    """(text, status, detail) for one voice attachment.

    status: ok | no_speech | too_long | too_big | failed
    ``download(url)`` returns (bytes, mime) or None; ``generate(payload)``
    returns the parsed Gemini response.
    """
    key = _cache_key(attachment)
    if key:
        with _cache_lock:
            entry = _cache.get(key)
        if entry:
            return entry

    seconds = duration_of(attachment)
    if seconds is not None and seconds > MAX_SECONDS:
        result = ("", "too_long", format_duration(seconds))
        _remember(key, *result)
        return result
    size = getattr(attachment, "size", 0) or 0
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 0
    if size and size > MAX_BYTES:
        result = ("", "too_big", "")
        _remember(key, *result)
        return result
    url = getattr(attachment, "url", None)
    if not url:
        return ("", "failed", "")

    try:
        got = await download(url)
    except Exception as e:
        log.warning("Voice note download failed: %s", e)
        got = None
    if not got:
        result = ("", "failed", "")
        _remember(key, *result)
        return result
    data, header_mime = got
    if not data:
        result = ("", "failed", "")
        _remember(key, *result)
        return result
    if len(data) > MAX_BYTES:
        result = ("", "too_big", "")
        _remember(key, *result)
        return result

    payload = {
        "contents": [{
            "role": "user",
            "parts": [
                {"text": TRANSCRIBE_PROMPT},
                {"inline_data": {"mime_type": _audio_mime(header_mime, attachment),
                                 "data": base64.b64encode(data).decode("ascii")}},
            ],
        }],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 2048},
    }
    started = time.monotonic()
    try:
        data_out = await generate(payload)
    except Exception as e:
        log.warning("Voice note transcription call failed: %s", e)
        return ("", "failed", "")          # not cached: a retry may work later
    text = _clean(_reply_text(data_out))
    if not text:
        log.warning("Voice note transcription returned nothing (%.1fs)", time.monotonic() - started)
        result = ("", "failed", "")
    elif "no speech" in text.lower():
        result = ("", "no_speech", "")
    else:
        result = (text, "ok", "")
    log.info("Voice note transcribed: %d chars, status=%s (%.1fs)",
             len(result[0]), result[1], time.monotonic() - started)
    _remember(key, *result)
    return result


async def attach_note(message, content, download, generate):
    """Fold the message's voice note(s) into its text.

    Returns (content, state). ``state`` is None when the message carries no
    voice note, else {"status": ..., "detail": ...}. A voice note with no
    caption becomes plain text, so addressing, mentions and actions treat it
    exactly like something typed; a caption keeps its text and carries the
    transcript beside it.
    """
    attachments = voice_attachments(message)
    if not attachments:
        return content, None
    base = (content or "").strip()
    transcripts, failure = [], None
    for attachment in attachments[:MAX_NOTES]:
        text, status, detail = await transcribe(attachment, download, generate)
        if status == "ok" and text:
            transcripts.append(text)
        elif failure is None:
            failure = (status, detail)
    if transcripts:
        joined = " ".join(transcripts)
        content = f"{base} [voice note transcript: {joined}]" if base else joined
        return content, {"status": "ok", "detail": ""}
    status, detail = failure or ("failed", "")
    return (f"{base} [voice note]".strip()), {"status": status, "detail": detail}


def system_note(state):
    """A system line telling the model what it did not hear ('' when it heard it)."""
    if not state:
        return ""
    status = state.get("status")
    if status == "too_long":
        length = state.get("detail") or f"over {format_duration(MAX_SECONDS)}"
        return ("SYSTEM NOTE: the voice note in this message was too long to listen to "
                f"({length}), so you do not know what it said. Say plainly that it was too "
                "long for you and ask them to send a shorter one or type it. Never guess or "
                "invent what it said.")
    if status == "no_speech":
        return ("SYSTEM NOTE: the voice note in this message has no clear speech in it "
                "(silence, noise or music only), so you heard no words. Say plainly that you "
                "could not make out anything and ask them to type it or send it again.")
    if status in ("failed", "too_big"):
        return ("SYSTEM NOTE: the voice note in this message could not be heard or "
                "transcribed, so you do not know what was said. Tell them plainly that the "
                "voice note did not come through and ask them to send it again or type it. "
                "Never guess or invent what it said.")
    return ""
