"""Animated GIF / clip frames and complete downloads (Fazal, 2026-12-16).

Two bugs he reported: a GIF was sometimes read before it finished downloading,
and a long GIF was judged from its opening frames only. These tests pin the
even sampling across the whole clip, the size and frame caps, the retry on a
short download, and the clean fallback when ffmpeg is missing.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import gif_media
import bot as bot_mod


class Sampling(unittest.TestCase):
    def test_even_sampling_across_a_long_clip(self):
        times = gif_media.sample_times(30, 8)
        self.assertEqual(len(times), 8)
        self.assertGreater(times[0], 0)          # not the opening frame
        self.assertLess(times[-1], 30)           # not past the end
        self.assertEqual(times, sorted(times))
        gaps = [round(b - a, 3) for a, b in zip(times, times[1:])]
        self.assertEqual(len(set(gaps)), 1)      # perfectly even
        self.assertAlmostEqual(gaps[0], 30 / 8, places=2)

    def test_frame_cap(self):
        self.assertLessEqual(len(gif_media.sample_times(1000, 50)), gif_media.MAX_FRAMES)
        self.assertEqual(gif_media.sample_times(0, 8), [0.0])

    def test_size_cap(self):
        meta, frames = gif_media.frames(b"x" * (gif_media.MAX_BYTES + 1))
        self.assertEqual((meta, frames), ({}, []))

    def test_describe_mentions_duration_and_fps(self):
        text = gif_media.describe({'duration': 12.5, 'fps': 25.0, 'width': 480, 'height': 270}, 8)
        self.assertIn('12.5s', text)
        self.assertIn('25.0 fps', text)
        self.assertIn('evenly', text)

    def test_missing_ffmpeg_is_reported_once_and_degrades(self):
        gif_media.reset()
        with patch.object(gif_media, '_bin', lambda name: None):
            ok, reason = gif_media.available()
            self.assertFalse(ok)
            self.assertIn('ffmpeg', reason)
            self.assertIsNone(gif_media.probe('/tmp/nope.gif'))
            self.assertEqual(gif_media.frames(b'GIF89a...'), ({}, []))
        gif_media.reset()


class RealClip(unittest.TestCase):
    """One real ffmpeg run: a 4-second clip must give 8 spread-out frames."""

    def setUp(self):
        ok, _reason = gif_media.available()
        if not ok:
            self.skipTest('ffmpeg not installed here')

    def test_real_gif_is_sampled_across_its_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'clip.gif')
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi',
                            '-i', 'testsrc=duration=4:size=160x120:rate=10',
                            '-y', path], capture_output=True, timeout=30)
            if not os.path.exists(path) or os.path.getsize(path) == 0:
                self.skipTest('ffmpeg could not build a test clip')
            with open(path, 'rb') as handle:
                data = handle.read()
            meta, frames = gif_media.frames(data)
        self.assertEqual(len(frames), gif_media.MAX_FRAMES)
        self.assertTrue(all(frame[:2] == b'\xff\xd8' for frame in frames))  # real JPEGs
        self.assertGreater(meta.get('duration', 0), 3.0)


class FakeContent:
    def __init__(self, chunks):
        self._chunks = chunks

    async def iter_chunked(self, size):
        for chunk in self._chunks:
            yield chunk


class FakeResponse:
    def __init__(self, status=200, headers=None, chunks=()):
        self.status = status
        self.headers = headers or {}
        self.content = FakeContent(chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, **kwargs):
        self.calls += 1
        return self.responses[min(self.calls - 1, len(self.responses) - 1)]


class Downloads(unittest.IsolatedAsyncioTestCase):
    async def test_complete_download_is_returned(self):
        session = FakeSession([FakeResponse(headers={'Content-Length': '5'}, chunks=[b'hello'])])
        got = await bot_mod._download_image(session, 'https://cdn.discordapp.com/x.gif')
        self.assertEqual(got, (b'hello', ''))

    async def test_partial_download_retries_then_gives_up(self):
        partial = FakeResponse(headers={'Content-Length': '100'}, chunks=[b'only-ten!'])
        session = FakeSession([partial, partial, partial])
        got = await bot_mod._download_image(session, 'https://cdn.discordapp.com/x.gif')
        self.assertIsNone(got)
        self.assertEqual(session.calls, 2)      # one retry, no more

    async def test_partial_then_complete_succeeds(self):
        partial = FakeResponse(headers={'Content-Length': '100'}, chunks=[b'only-ten!'])
        good = FakeResponse(headers={'Content-Length': '5'}, chunks=[b'hello'])
        session = FakeSession([partial, good])
        self.assertEqual(await bot_mod._download_image(session, 'https://cdn.discordapp.com/x.gif'),
                         (b'hello', ''))

    async def test_empty_body_is_a_failure(self):
        session = FakeSession([FakeResponse(headers={'Content-Length': '0'}, chunks=[])])
        self.assertIsNone(await bot_mod._download_image(session, 'https://cdn.discordapp.com/x.gif'))

    async def test_http_error_is_a_failure(self):
        session = FakeSession([FakeResponse(status=404)])
        self.assertIsNone(await bot_mod._download_image(session, 'https://cdn.discordapp.com/x.gif'))


if __name__ == '__main__':
    unittest.main()
