"""A gateway drop + RESUME must not end music; a NEW session must; a stale voice state is cleared once."""
import asyncio, types, unittest
from unittest.mock import AsyncMock, patch
from music.integration import Music
from music.player import Manager, MusicError


def music():
    m = Music.__new__(Music)
    m.live = None
    m.manager = types.SimpleNamespace(close=AsyncMock())
    return m


class GatewayLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_resume_keeps_music(self):
        m = music()
        await m.gateway_disconnected(); await m.gateway_resumed(); await m.gateway_ready()
        m.manager.close.assert_not_awaited()
    async def test_repeated_resumes_never_close(self):
        m = music()
        for _ in range(7):
            await m.gateway_disconnected(); await m.gateway_resumed()
        m.manager.close.assert_not_awaited()
    async def test_new_session_closes_once(self):
        m = music()
        await m.gateway_disconnected(); await m.gateway_ready(); await m.gateway_ready()
        m.manager.close.assert_awaited_once()
    async def test_first_ready_without_drop_does_nothing(self):
        m = music()
        await m.gateway_ready()
        m.manager.close.assert_not_awaited()


class StaleVoice(unittest.IsolatedAsyncioTestCase):
    def setup(self, clears):
        voice = types.SimpleNamespace(channel=object())
        me = types.SimpleNamespace(voice=voice)
        perms = types.SimpleNamespace(view_channel=True, connect=True, speak=True, send_messages=True, embed_links=True)
        async def change(channel=None, self_deaf=False):
            if clears: me.voice = None
        guild = types.SimpleNamespace(id=1, me=me, change_voice_state=change)
        vc = types.SimpleNamespace(id=5, guild=guild, permissions_for=lambda m: perms)
        mgr = Manager(types.SimpleNamespace())
        mgr.caller_channel = lambda user, ch: vc
        return mgr, vc
    async def test_stale_state_is_cleared_then_join_proceeds(self):
        mgr, vc = self.setup(True)
        class P:
            def __init__(self, manager, channel): self.closed = False
            connect = AsyncMock()
        with patch('music.player.GuildPlayer', P):
            player = await mgr.get(object(), object(), join=True)
        self.assertIsInstance(player, P)
    async def test_still_in_voice_keeps_the_old_error(self):
        mgr, vc = self.setup(False)
        with patch.object(Manager, '_clear_stale_voice', AsyncMock()):
            with self.assertRaises(MusicError) as cm:
                await mgr.get(object(), object(), join=True)
        self.assertIn('already in voice', str(cm.exception))
