"""A dropped voice session is rebuilt in the same VC instead of clearing the queue.

Fazal, 2026-12-20: "Voice connection failed (VOICE_REMOVED). Queue cleared;
request /joinvckristy to start a fresh session." A drop is usually transient, so
the player now rejoins and keeps the queue, and only gives up after its rebuilds
are spent.
"""
import types
import unittest
from unittest.mock import AsyncMock

from music.player import GuildPlayer, RECOVER_LIMIT


class FakeGuild:
    id = 111
    me = types.SimpleNamespace(voice=None)

    async def change_voice_state(self, **kwargs):
        return None


class FakeChannel:
    id = 222
    guild = FakeGuild()


class FakeManager:
    queue_limit = 50

    def __init__(self):
        self.notes = []
        self.panels = 0
        self.removed = []

    async def panel(self, player, status=None):
        self.panels += 1

    async def note(self, player, text):
        self.notes.append(text)

    async def remove(self, player, reason=None):
        self.removed.append(reason)
        return True

    async def _clear_stale_voice(self, guild, wait=0.0):
        return None


class RecoverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.manager = FakeManager()
        self.player = GuildPlayer(self.manager, FakeChannel())
        self.player.connect = AsyncMock()
        self.player._prefetch_cancel = AsyncMock()
        self.player.bridge = types.SimpleNamespace(disconnect=AsyncMock())

    async def asyncTearDown(self):
        self.player.temp.cleanup()

    async def test_recover_rebuilds_the_session(self):
        self.assertTrue(await self.player.recover('VOICE_REMOVED'))
        self.player.connect.assert_awaited_once()
        self.assertEqual(self.player.recoveries, 1)

    async def test_recover_gives_up_once_the_budget_is_spent(self):
        for _ in range(RECOVER_LIMIT):
            self.assertTrue(await self.player.recover('VOICE_REMOVED'))
        self.assertFalse(await self.player.recover('VOICE_REMOVED'))
        self.assertEqual(self.player.connect.await_count, RECOVER_LIMIT)

    async def test_failed_rebuild_does_not_raise(self):
        self.player.connect = AsyncMock(side_effect=RuntimeError('no voice'))
        self.assertFalse(await self.player.recover('VOICE_REMOVED'))

    async def test_engine_failure_keeps_the_queue_after_a_rebuild(self):
        track = types.SimpleNamespace(id='abcdefghijk', title='song', duration=10)
        self.player.queue.append(track)
        self.player.run = AsyncMock()
        self.player.bridge.failure_code = 'VOICE_REMOVED'
        await self.player.engine_failed()
        self.assertEqual(self.manager.removed, [])
        self.assertEqual(list(self.player.queue), [track])

    async def test_engine_failure_reports_only_when_rebuilds_are_spent(self):
        self.player.recoveries = RECOVER_LIMIT
        self.player.bridge.failure_code = 'VOICE_REMOVED'
        await self.player.engine_failed()
        self.assertEqual(len(self.manager.removed), 1)
        self.assertIn('VOICE_REMOVED', self.manager.removed[0])
        self.assertIn('joinvckristy', self.manager.removed[0])


if __name__ == '__main__':
    unittest.main()
