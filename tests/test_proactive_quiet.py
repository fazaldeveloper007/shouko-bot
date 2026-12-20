"""A quiet-server opener never lands in a live conversation.

Fazal, 2026-12-20: autochat still posted "server itna shant kyu hai" while people
were talking. The opener now asks Discord itself whether the channel has been
quiet, and stays silent when the newest human line is recent - or when the
history cannot be read at all.
"""
import asyncio
import datetime
import importlib.util
import os
import pathlib
import tempfile
import time
import unittest
import warnings
from unittest.mock import patch

ROOT = pathlib.Path(__file__).parents[1]


def load_bot():
    env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY',
           'MUSIC_ENABLED': '0', 'MUSIC_SYNC_COMMANDS': '0'}
    with tempfile.TemporaryDirectory() as tmp:
        env['MEMORY_DIR'] = tmp
        with patch.dict(os.environ, env), warnings.catch_warnings():
            warnings.filterwarnings('ignore', category=DeprecationWarning)
            spec = importlib.util.spec_from_file_location('offline_bot_quiet', ROOT / 'bot.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return module


class FakeMessage:
    def __init__(self, minutes_ago, bot=False):
        self.author = type('A', (), {'bot': bot})()
        self.webhook_id = None
        self.created_at = (datetime.datetime.now(datetime.timezone.utc)
                           - datetime.timedelta(minutes=minutes_ago))


class FakeChannel:
    def __init__(self, messages=None, fail=False, cid=999):
        self.id = cid
        self.name = 'general-chat'
        self._messages = messages or []
        self._fail = fail

    def history(self, limit=10):
        if self._fail:
            raise RuntimeError('cannot read history')
        messages = self._messages

        class _It:
            def __aiter__(self):
                return self

            async def __anext__(self):
                if not messages:
                    raise StopAsyncIteration
                return messages.pop(0)
        return _It()


class QuietOpenerTests(unittest.TestCase):
    def setUp(self):
        self.bot = load_bot()

    def run_quiet(self, channel, minutes=None):
        return asyncio.run(self.bot._channel_is_quiet(channel, minutes))

    def test_recent_human_line_holds_the_opener(self):
        self.assertFalse(self.run_quiet(FakeChannel([FakeMessage(5)])))

    def test_old_human_line_allows_the_opener(self):
        self.assertTrue(self.run_quiet(FakeChannel([FakeMessage(300)])))

    def test_bot_posts_do_not_count_as_conversation(self):
        self.assertTrue(self.run_quiet(FakeChannel([FakeMessage(1, bot=True)])))

    def test_unreadable_history_stays_silent(self):
        self.assertFalse(self.run_quiet(FakeChannel(fail=True)))

    def test_a_held_opener_resyncs_the_idle_clock(self):
        channel = FakeChannel([FakeMessage(2)])
        self.bot._proactive = self.bot.proactive.Proactive(
            state={'pending': {}, 'daily': {}, 'last_post': {}, 'last_human': {}},
            now=time.time)
        self.run_quiet(channel)
        self.assertIn(str(channel.id), self.bot._proactive.state['last_human'])

    def test_seed_activity_starts_at_boot_not_at_the_stored_time(self):
        tracker = self.bot.proactive.Proactive(
            state={'pending': {}, 'daily': {}, 'last_post': {},
                   'last_human': {'999': time.time() - 6 * 3600}},
            now=time.time)
        tracker.seed_activity(999)
        self.assertFalse(tracker.opener_due(999))


if __name__ == '__main__':
    unittest.main()
