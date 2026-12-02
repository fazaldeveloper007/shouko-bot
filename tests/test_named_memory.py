import importlib.util, os, pathlib, tempfile, types, unittest, warnings
from unittest.mock import patch

ROOT = pathlib.Path(__file__).parents[1]


class Named(unittest.IsolatedAsyncioTestCase):
    async def test_named_recall_and_birthday_extra(self):
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY', 'MUSIC_ENABLED': '0',
               'MEMORY_DIR': tempfile.mkdtemp(), 'DIARY_SHARE_ALL': '1'}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('offline_named_bot', ROOT / 'bot.py')
            m = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                spec.loader.exec_module(m)
        self.addAsyncCleanup(m.client.close)
        mem = lambda i, dn, bot=False: types.SimpleNamespace(id=i, display_name=dn, name=dn.lower(), global_name=None, bot=bot)
        nilou, bot, me = mem(5, "Nilou"), mem(6, "Loti", True), mem(1, "Fazal")
        g = types.SimpleNamespace(id=7, members=[nilou, bot, me], get_member=lambda i: None)
        msg = types.SimpleNamespace(guild=g, channel=types.SimpleNamespace(id=9), mentions=[],
                                    content="Kristy nilou ke baare mein batao")
        self.assertEqual(m.named_members(msg, exclude_id=1), [(5, "Nilou")])
        self.assertEqual(m.named_members(types.SimpleNamespace(guild=g, mentions=[], content="nilouu hi"), 1), [])
        facts = {"v": 1, "name": "", "facts": [{"t": "Called Scammer by the server", "ts": 1}], "updated": 1}
        blk = m.shared_memory_block(msg, 1, load=lambda uid: facts if uid == 5 else {})
        self.assertIn("Scammer", blk)
        self.assertIn("do not remember", blk)
        self.assertEqual(m.shared_memory_block(msg, 5, load=lambda uid: facts), "")  # never about the speaker
        import announcements
        txt = announcements._birthday_text("Nilou", "💧", "line")
        self.assertIn("HAPPY BIRTHDAY NILOU", txt)
        self.assertIn("Scammer", txt)
        self.assertNotIn("Scammer", announcements._birthday_text("Ganyu", "x", "line"))


if __name__ == "__main__":
    unittest.main()


class Repeat(unittest.IsolatedAsyncioTestCase):
    async def test_repeat_dedupe(self):
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY', 'MUSIC_ENABLED': '0',
               'MEMORY_DIR': tempfile.mkdtemp()}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('offline_repeat_bot', ROOT / 'bot.py')
            m = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                spec.loader.exec_module(m)
        self.addAsyncCleanup(m.client.close)
        msg = types.SimpleNamespace(channel=types.SimpleNamespace(id=1), author=types.SimpleNamespace(id=2))
        txt = "tum ek second me pura paragraph kaise likh leti ho?"
        self.assertFalse(m._is_repeat_message(msg, txt, now=100.0))
        self.assertTrue(m._is_repeat_message(msg, txt, now=130.0))
        self.assertFalse(m._is_repeat_message(msg, txt, now=300.0))  # window passed
        self.assertFalse(m._is_repeat_message(msg, "ok", now=301.0))  # too short to judge
        other = types.SimpleNamespace(channel=msg.channel, author=types.SimpleNamespace(id=3))
        self.assertFalse(m._is_repeat_message(other, txt, now=302.0))
