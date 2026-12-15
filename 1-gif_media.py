"""
Animated GIF / MP4 / WebM handling: sample frames across the WHOLE clip.

A long GIF used to reach the vision model as its first frame only, so she
answered from the opening moment. Here ffprobe gives the real duration and
frame rate, and ffmpeg grabs frames spread evenly from start to end (8 by
default), so a 30-second clip is covered instead of its first half second.

Everything is bounded: file size, frame count, and a hard timeout per call.
ffmpeg/ffprobe are checked once; if they are missing this says so clearly in
the log and the caller falls back to the old still-image behaviour.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile

log = logging.getLogger("kristy.gif")

MAX_FRAMES = 8                       # frames sampled from one clip
MAX_BYTES = 20 * 1024 * 1024         # biggest clip we will even look at
PROBE_TIMEOUT = 10                   # seconds
EXTRACT_TIMEOUT = 25                 # seconds for the whole sampling job
FRAME_WIDTH = 640                    # downscale: plenty for vision, cheap to send

_checked = {}


def reset():
    """Forget the binary check (tests)."""
    _checked.clear()


def _bin(name):
    return shutil.which(name)


def available():
    """(ok, reason). Checked once; a missing binary is logged clearly, once."""
    if "ok" in _checked:
        return _checked["ok"], _checked.get("reason", "")
    ffmpeg, ffprobe = _bin("ffmpeg"), _bin("ffprobe")
    if not ffmpeg or not ffprobe:
        reason = "ffmpeg/ffprobe not found on PATH"
        log.warning("Animated media: %s - GIF and clip frames will be skipped", reason)
        _checked.update(ok=False, reason=reason)
        return False, reason
    _checked.update(ok=True, reason="")
    return True, ""


def _fps(value):
    try:
        num, _, den = str(value).partition("/")
        num, den = float(num), float(den or 1)
        return round(num / den, 2) if den else 0.0
    except (TypeError, ValueError):
        return 0.0


def probe(path):
    """{'duration': float, 'fps': float, 'frames': int, 'width': int, 'height': int} or None."""
    ok, _reason = available()
    if not ok:
        return None
    try:
        out = subprocess.run(
            [_bin("ffprobe"), "-v", "error", "-select_streams", "v:0",
             "-show_entries", "format=duration:stream=avg_frame_rate,nb_frames,width,height",
             "-of", "json", str(path)],
            capture_output=True, timeout=PROBE_TIMEOUT)
        data = json.loads(out.stdout.decode("utf-8", "replace") or "{}")
    except Exception as e:
        log.info("ffprobe failed: %s", e)
        return None
    streams = data.get("streams") or [{}]
    stream = streams[0] or {}
    duration = 0.0
    for source in (data.get("format") or {}, stream):
        try:
            duration = float(source.get("duration") or 0)
        except (TypeError, ValueError):
            duration = 0.0
        if duration > 0:
            break
    try:
        frames = int(stream.get("nb_frames") or 0)
    except (TypeError, ValueError):
        frames = 0
    meta = {
        "duration": round(duration, 2),
        "fps": _fps(stream.get("avg_frame_rate")),
        "frames": frames,
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
    }
    return meta


def sample_times(duration, count=MAX_FRAMES):
    """Times spread evenly across the clip: middle of each of `count` slices."""
    count = max(1, min(int(count or MAX_FRAMES), MAX_FRAMES))
    try:
        duration = float(duration or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        return [0.0]
    return [round(duration * (index + 0.5) / count, 3) for index in range(count)]


def describe(meta, sampled):
    """One prompt line about the clip, or '' when nothing is known."""
    if not meta:
        return ""
    bits = ["animated"]
    if meta.get("duration"):
        bits.append(f"{meta['duration']}s")
    if meta.get("fps"):
        bits.append(f"~{meta['fps']} fps")
    if meta.get("width") and meta.get("height"):
        bits.append(f"{meta['width']}x{meta['height']}")
    return (f"This is an animated clip ({', '.join(bits)}). The {sampled} images are frames "
            "sampled evenly from the beginning to the end of it, in order - judge the whole "
            "clip from all of them, not just the first one.")


def frames(data, count=MAX_FRAMES, timeout=EXTRACT_TIMEOUT):
    """(meta, [jpeg bytes]) for frames sampled evenly across the clip.

    On any failure the pair is ({}, []) - never raises.
    """
    ok, _reason = available()
    if not ok:
        return {}, []
    if not data or len(data) > MAX_BYTES:
        log.info("Animated media skipped: %d bytes (cap %d)", len(data or b""), MAX_BYTES)
        return {}, []
    workdir = tempfile.mkdtemp(prefix="kristy-gif-")
    source = os.path.join(workdir, "clip.bin")
    try:
        with open(source, "wb") as handle:
            handle.write(data)
        meta = probe(source)
        if not meta or not meta.get("duration"):
            return {}, []
        out = []
        for index, stamp in enumerate(sample_times(meta["duration"], count)):
            target = os.path.join(workdir, f"frame{index:02d}.jpg")
            try:
                subprocess.run(
                    [_bin("ffmpeg"), "-nostdin", "-v", "error", "-ss", str(stamp),
                     "-i", source, "-frames:v", "1",
                     "-vf", f"scale='min({FRAME_WIDTH},iw)':-2", "-y", target],
                    capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                log.info("ffmpeg timed out sampling frame %s", index)
                continue
            try:
                if os.path.getsize(target) > 0:
                    with open(target, "rb") as handle:
                        out.append(handle.read())
            except OSError:
                continue
            if len(out) >= MAX_FRAMES:
                break
        return (meta, out) if out else ({}, [])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
