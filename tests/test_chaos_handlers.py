"""Offline handler tests with fakes. Nothing touches Discord."""
import asyncio, importlib.util, os, pathlib, tempfile, types, unittest, warnings
from unittest.mock import patch

ROOT = pathlib.Path(__file__).parents[1]


class Fake:
    pass


class Handlers(unittest.IsolatedAsyncioTestCase):
    async def load(self, **env):
        base = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY', 'MUSIC_ENABLED': '0',
                'MEMORY_DIR': tempfile.mkdtemp()}
        base.update(env)
        pd = patch.dict(os.environ, base)
        pd.start()
        self.addCleanup(pd.stop)
        if True:
            spec = importlib.util.spec_from_file_location('offline_chaos_bot', ROOT / 'bot.py')
            m = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                spec.loader.exec_module(m)
            import chaos
            chaos.NICK_STATE_PATH = os.path.join(base['MEMORY_DIR'], 'n.json')
        m._nick_store = m.chaos.NickStore(os.path.join(base['MEMORY_DIR'], 'n.json'))
        self.addAsyncCleanup(m.client.close)
        replies = []

        async def fake_reply(message, text):
            replies.append(text)
        m._alias_reply = fake_reply
        return m, replies

    def member(self, uid, nick=None, bot=False, role=1):
        mem = Fake()
        mem.id, mem.nick, mem.bot, mem.top_role = uid, nick, bot, role
        mem.edits = []

        async def edit(nick=None, reason=None):
            mem.edits.append(nick)
            mem.nick = nick
        mem.edit = edit
        return mem

    def msg(self, m, author, mentions, content, perm=True, my_role=5):
        g = Fake()
        g.id, g.owner_id = 77, 999
        g.me = Fake()
        g.me.top_role = my_role
        g.me.guild_permissions = types.SimpleNamespace(manage_nicknames=perm)
        g.get_member = lambda uid: next((x for x in mentions if x.id == uid), None)
        m.client.get_guild = lambda gid: g
        msg = Fake()
        msg.guild, msg.author, msg.mentions, msg.content = g, author, mentions, content
        return msg

    async def test_default_off(self):
        m, r = await self.load()
        a, t = self.member(1), self.member(2)
        self.assertFalse(await m.handle_chaos(self.msg(m, a, [t], "kristy nick <@2>"), "kristy nick <@2>"))
        self.assertFalse(await m.handle_chaos(self.msg(m, a, [], "kristy poll a | b | c"), "kristy poll a | b | c"))
        self.assertEqual(t.edits, [])

    async def test_prank_needs_optin_then_reverts(self):
        m, r = await self.load(NICK_PRANKS='1', NICK_REVERT_SECONDS='600')
        a, t = self.member(1), self.member(2, nick="Real")
        msg = self.msg(m, a, [t], "kristy nick <@2> skill issue")
        await m.handle_chaos(msg, "kristy nick <@2> skill issue")
        self.assertEqual(t.edits, [])  # not opted in
        await m.handle_chaos(self.msg(m, t, [], "kristy nick on"), "kristy nick on")
        await m.handle_chaos(msg, "kristy nick <@2> skill issue")
        self.assertEqual(t.edits, ["Skill Issue"])
        self.msg(m, a, [t], "x")
        await m._nick_revert(77, 2)
        self.assertEqual(t.nick, "Real")
        self.assertFalse(m._nicks().is_pending(77, 2))

    async def test_revert_keeps_member_own_change(self):
        m, r = await self.load(NICK_PRANKS='1')
        t = self.member(2, nick="Skill Issue")
        self.msg(m, t, [t], "x")
        m._nicks().start(77, 2, "Real", "Skill Issue")
        t.nick = "Changed Myself"
        await m._nick_revert(77, 2)
        self.assertEqual(t.edits, [])  # left alone
        self.assertFalse(m._nicks().is_pending(77, 2))

    async def test_blocked_without_permission_or_hierarchy(self):
        m, r = await self.load(NICK_PRANKS='1')
        a, t = self.member(1), self.member(2, role=9)
        m._nicks().set_opt(2, True)
        await m.handle_chaos(self.msg(m, a, [t], "kristy nick <@2>", my_role=5), "kristy nick <@2>")
        await m.handle_chaos(self.msg(m, a, [t], "kristy nick <@2>", perm=False, my_role=50), "kristy nick <@2>")
        self.assertEqual(t.edits, [])
        self.assertEqual(len(r), 2)


if __name__ == "__main__":
    unittest.main()
