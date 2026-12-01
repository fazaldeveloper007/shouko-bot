import importlib.util, os, pathlib, tempfile, unittest, warnings
from unittest.mock import patch

ROOT = pathlib.Path(__file__).parents[1]


class PromptFormat(unittest.IsolatedAsyncioTestCase):
    async def test_prompts_format_and_keep_json_example(self):
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY', 'MUSIC_ENABLED': '0',
               'MEMORY_DIR': tempfile.mkdtemp()}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('offline_prompt_bot', ROOT / 'bot.py')
            m = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                spec.loader.exec_module(m)
        self.addAsyncCleanup(m.client.close)
        p = m.PROACTIVE_DECIDE_PROMPT.format(history="a: hi {x}", author="Bob", question="what {is} this?")
        self.assertIn('{"answered": true/false', p)
        self.assertIn("what {is} this?", p)
        self.assertIn("MESSAGE from Bob", p)
        m.OPENER_PROMPT.format(history="h")
        seen = []

        async def fake(prompt):
            seen.append(prompt)
            return '{"answered": false, "can_help": true, "reply": "hi"}'
        m.call_extractor = fake
        v = await m._proactive_decide("q?", "Bob", ["a: hi"])
        self.assertTrue(seen, "decide must reach the model instead of raising KeyError")
        self.assertIsNotNone(v)


if __name__ == "__main__":
    unittest.main()
