"""Voice messages understood as text (Fazal, 2026-12-20).

People send a voice note in the server and Kristy answers in text. The audio is
transcribed once through the same Gemini key, the transcript joins the message
text, and a voice note that cannot be heard is said plainly instead of being
guessed at. These tests pin that path without discord.py, a network or an API
key: the download and the model call are injected.
"""
import asyncio
import base64
import os
import unittest
from types import SimpleNamespace as S

os.environ.setdefault("DISCORD_TOKEN", "test")
os.environ.setdefault("GEMINI_API_KEY", "test")

import voice_notes as vn
import bot as bot_mod


def att(name="voice-message.ogg", mime="audio/ogg", eid=123456789012345678,
        seconds=12.5, size=40_000, url="https://cdn.discordapp.com/x/voice-message.ogg"):
    return S(id=eid, filename=name, content_type=mime, duration=seconds, size=size, url=url)


def message(*attachments, content=""):
    return S(attachments=list(attachments), content=content)


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def gemini_says(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


class Detecting(unittest.TestCase):
    def test_discord_voice_message(self):
        self.assertTrue(vn.is_voice_note(att()))
        self.assertTrue(vn.is_voice_note(att(name="voice-message-1.mp4", mime="audio/mp4")))

    def test_other_audio_and_files_are_not_voice_notes(self):
        self.assertFalse(vn.is_voice_note(att(name="song.mp3", mime="audio/mpeg")))
        self.assertFalse(vn.is_voice_note(att(name="clip.mp4", mime="video/mp4")))
        self.assertFalse(vn.is_voice_note(att(name="pic.png", mime="image/png")))
        self.assertFalse(vn.is_voice_note(None))

    def test_voice_attachments_filters_the_message(self):
        msg = message(att(eid=1), att(name="song.mp3", mime="audio/mpeg", eid=2))
        self.assertEqual([a.id for a in vn.voice_attachments(msg)], [1])
        self.assertTrue(vn.has_voice_note(msg))
        self.assertFalse(vn.has_voice_note(message()))


class Transcribing(unittest.TestCase):
    def setUp(self):
        vn._cache.clear()

    def test_transcribes_once_and_caches(self):
        calls = {"generate": 0, "download": 0}
        payloads = []

        async def download(url):
            calls["download"] += 1
            return b"OggS-fake-audio", "audio/ogg"

        async def generate(payload):
            calls["generate"] += 1
            payloads.append(payload)
            return gemini_says("  Kristy kal 5 baje yaad dilana  ")

        text, status, _detail = run(vn.transcribe(att(), download, generate))
        self.assertEqual(status, "ok")
        self.assertEqual(text, "Kristy kal 5 baje yaad dilana")
        parts = payloads[0]["contents"][0]["parts"]
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "audio/ogg")
        self.assertEqual(base64.b64decode(parts[1]["inline_data"]["data"]), b"OggS-fake-audio")

        # the same attachment again: no second download, no second API call
        again = run(vn.transcribe(att(), download, generate))
        self.assertEqual(again[0], text)
        self.assertEqual(calls, {"generate": 1, "download": 1})

    def test_no_speech_is_reported_not_invented(self):
        async def download(url):
            return b"OggS", "audio/ogg"

        async def generate(payload):
            return gemini_says("[no speech]")

        text, status, _ = run(vn.transcribe(att(), download, generate))
        self.assertEqual((text, status), ("", "no_speech"))
        self.assertIn("no clear speech", vn.system_note({"status": status}))

    def test_download_failure_is_reported_not_invented(self):
        async def download(url):
            return None

        async def generate(payload):
            raise AssertionError("must not call the model without audio")

        text, status, _ = run(vn.transcribe(att(), download, generate))
        self.assertEqual((text, status), ("", "failed"))
        note = vn.system_note({"status": status})
        self.assertIn("did not come through", note)
        self.assertIn("Never guess", note)

    def test_model_error_is_a_failure(self):
        async def download(url):
            return b"OggS", "audio/ogg"

        async def generate(payload):
            raise RuntimeError("503")

        self.assertEqual(run(vn.transcribe(att(), download, generate))[1], "failed")

    def test_empty_model_answer_is_a_failure(self):
        async def download(url):
            return b"OggS", "audio/ogg"

        async def generate(payload):
            return {"candidates": [{"content": {"parts": [{"text": "   "}]}}]}

        self.assertEqual(run(vn.transcribe(att(), download, generate))[1], "failed")

    def test_too_long_never_downloads(self):
        async def download(url):
            raise AssertionError("must not download an over-long note")

        async def generate(payload):
            raise AssertionError("must not call the model for an over-long note")

        text, status, detail = run(vn.transcribe(att(seconds=vn.MAX_SECONDS + 30), download, generate))
        self.assertEqual((text, status), ("", "too_long"))
        self.assertIn("10m", detail)
        note = vn.system_note({"status": status, "detail": detail})
        self.assertIn("too long", note)
        self.assertIn("Never guess", note)

    def test_too_big_never_downloads(self):
        async def download(url):
            raise AssertionError("must not download an oversized note")

        async def generate(payload):
            raise AssertionError("must not call the model for an oversized note")

        text, status, _ = run(vn.transcribe(att(size=vn.MAX_BYTES + 1), download, generate))
        self.assertEqual((text, status), ("", "too_big"))

    def test_a_huge_body_is_refused(self):
        async def download(url):
            return b"x" * (vn.MAX_BYTES + 1), "audio/ogg"

        async def generate(payload):
            raise AssertionError("must not call the model with an oversized body")

        self.assertEqual(run(vn.transcribe(att(size=0), download, generate))[1], "too_big")

    def test_header_mime_fixes_a_generic_content_type(self):
        seen = {}

        async def download(url):
            return b"OggS", "application/octet-stream"

        async def generate(payload):
            seen["mime"] = payload["contents"][0]["parts"][1]["inline_data"]["mime_type"]
            return gemini_says("haan bolo")

        run(vn.transcribe(att(), download, generate))
        self.assertEqual(seen["mime"], "audio/ogg")


class FoldingIntoTheMessage(unittest.TestCase):
    def setUp(self):
        vn._cache.clear()

    def _download(self):
        async def download(url):
            return b"OggS", "audio/ogg"
        return download

    def test_voice_only_becomes_plain_text(self):
        async def generate(payload):
            return gemini_says("kristy aaj kaunsi banner aayi hai")

        content, state = run(vn.attach_note(message(att()), "", self._download(), generate))
        self.assertEqual(content, "kristy aaj kaunsi banner aayi hai")
        self.assertEqual(state["status"], "ok")
        self.assertEqual(vn.system_note(state), "")

    def test_caption_and_voice_note_together(self):
        async def generate(payload):
            return gemini_says("ye build check karna")

        content, _state = run(vn.attach_note(
            message(att()), "screenshot dekho", self._download(), generate))
        self.assertEqual(content, "screenshot dekho [voice note transcript: ye build check karna]")

    def test_failure_keeps_the_marker_and_the_note(self):
        async def download(url):
            return None

        async def generate(payload):
            raise AssertionError("no model call")

        content, state = run(vn.attach_note(message(att()), "sun lo", download, generate))
        self.assertEqual(content, "sun lo [voice note]")
        self.assertEqual(state["status"], "failed")
        self.assertIn("did not come through", vn.system_note(state))

    def test_no_voice_note_means_no_state(self):
        content, state = run(vn.attach_note(message(), "hello", self._download(), None))
        self.assertEqual((content, state), ("hello", None))
        self.assertEqual(vn.system_note(None), "")

    def test_two_notes_are_joined(self):
        async def generate(payload):
            return gemini_says("pehla" if b"one" in base64.b64decode(
                payload["contents"][0]["parts"][1]["inline_data"]["data"]) else "doosra")

        async def download(url):
            return (b"one" if "1" in url else b"two"), "audio/ogg"

        msg = message(att(eid=1, url="https://cdn.discordapp.com/1.ogg"),
                      att(eid=2, url="https://cdn.discordapp.com/2.ogg"))
        content, state = run(vn.attach_note(msg, "", download, generate))
        self.assertEqual(content, "pehla doosra")
        self.assertEqual(state["status"], "ok")

    def test_cached_transcript_helps_a_reply(self):
        async def generate(payload):
            return gemini_says("mujhe neuvillette ka build batao")

        note = message(att(eid=99))
        run(vn.attach_note(note, "", self._download(), generate))
        self.assertEqual(vn.cached_transcript(note), "mujhe neuvillette ka build batao")
        self.assertEqual(vn.cached_transcript(message(att(eid=100))), "")


class BotWiring(unittest.TestCase):
    """The two places bot.py itself has to know about voice notes."""

    def setUp(self):
        vn._cache.clear()

    def test_media_marker_says_voice_note(self):
        msg = message(att(), att(name="shot.png", mime="image/png", eid=5))
        self.assertIn("[voice note]", bot_mod.describe_media(msg))
        self.assertIn("[image]", bot_mod.describe_media(msg))
        self.assertNotIn("voice-message.ogg", bot_mod.describe_media(msg))

    def test_a_replied_to_voice_note_carries_its_transcript(self):
        async def download(url):
            return b"OggS", "audio/ogg"

        async def generate(payload):
            return gemini_says("kal ka reminder laga do 9 baje")

        note = message(att(eid=77))
        run(vn.attach_note(note, "", download, generate))
        note.author = S(display_name="junaid", bot=False)
        _name, text = bot_mod.describe_message_note(note)
        self.assertIn("kal ka reminder laga do 9 baje", text)
        self.assertIn("[voice note transcript:", text)


if __name__ == "__main__":
    unittest.main()
