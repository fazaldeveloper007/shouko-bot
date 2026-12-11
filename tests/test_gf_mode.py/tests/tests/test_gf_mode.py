import importlib.util
import os
import pathlib
import tempfile
import types
import unittest
import warnings
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = pathlib.Path(__file__).parents[1]
GF_ID = 1379369873334993057      # the member Fazal asked for on 2026-12-11
OTHER = 2
GUILD = 555
CHAN = 555000


def _load_gf():
    spec = importlib.util.spec_from_file_location('gf_mode_under_test', ROOT / 'gf_mode.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()
        self.day = datetime(2026, 12, 11).date()

    def test_plan_has_two_to_four_slots_inside_the_day_window(self):
        for seed in range(50):
            slots = self.gf.plan_day(self.day, __import__('random').Random(seed))
            self.assertGreaterEqual(len(slots), 2)
            self.assertLessEqual(len(slots), 4)
            minutes = [s.hour * 60 + s.minute for s in slots]
            self.assertEqual(minutes, sorted(minutes), 'slots must be in order')
            self.assertGreaterEqual(minutes[0], self.gf.WINDOW_START)
            self.assertLessEqual(minutes[-1], self.gf.WINDOW_END)
            for a, b in zip(minutes, minutes[1:]):
                self.assertGreaterEqual(b - a, self.gf.MIN_GAP_MINUTES)

    def test_plan_differs_between_days(self):
        import random
        first = self.gf.plan_day(self.day, random.Random(1))
        second = self.gf.plan_day(self.day + timedelta(days=1), random.Random(1))
        self.assertNotEqual([s.isoformat() for s in first], [s.isoformat() for s in second])


class PersonaTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()

    def test_only_the_listed_member_gets_the_note(self):
        self.assertTrue(self.gf.is_gf(GF_ID))
        self.assertTrue(self.gf.is_gf(str(GF_ID)))
        self.assertEqual(self.gf.persona_note(OTHER, 'UG'), '')
        self.assertEqual(self.gf.persona_note(None), '')
        note = self.gf.persona_note(GF_ID, 'UG')
        self.assertIn('GIRLFRIEND MODE', note)
        self.assertIn('UG', note)
        self.assertIn('Everyone else', note)

    def test_clean_message_strips_tags_and_prefix(self):
        raw = 'Kristy: <@1379369873334993057> khana khaya? @everyone  \n\n jaan'
        out = self.gf.clean_message(raw)
        self.assertNotIn('<@', out)
        self.assertNotIn('@everyone', out)
        self.assertNotIn('Kristy:', out)
        self.assertNotIn('\n', out)
        self.assertTrue(out.startswith('khana khaya?'))
        self.assertLessEqual(len(self.gf.clean_message('x' * 900)), self.gf.MAX_MESSAGE_CHARS)

    def test_auto_prompt_carries_name_and_recent_lines(self):
        prompt = self.gf.auto_prompt('UG', ['kal ka pull yaad hai?'])
        self.assertIn('UG', prompt)
        self.assertIn('kal ka pull yaad hai?', prompt)
        self.assertIn('ONLY the message text', prompt)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = datetime(2026, 12, 11, 15, 0, tzinfo=self.gf.IST)

    def _chat(self):
        return self.gf.AutoChat(path=pathlib.Path(self.tmp.name) / 'gf-auto-state.json',
                                now=lambda: self.now)

    def test_plans_once_per_day_and_survives_restart(self):
        chat = self._chat()
        chat.ensure_plan()
        planned = list(chat.state['slots'])
        self.assertTrue(planned)
        self.assertFalse(chat.due())          # nothing due before the first slot
        reloaded = self._chat()
        reloaded.ensure_plan()
        self.assertEqual(reloaded.state['slots'], planned)

    def test_due_slot_inside_grace_then_not_again(self):
        chat = self._chat()
        slot = self.now - timedelta(minutes=5)
        chat.state = {'date': self.now.date().isoformat(), 'slots': [slot.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.assertEqual(chat.due(), slot)
        chat.mark_sent(slot, 'khana khaya?')
        self.assertIsNone(chat.due())
        self.assertIn('khana khaya?', chat.recent())

    def test_missed_slot_is_skipped_not_sent_late(self):
        chat = self._chat()
        stale = self.now - timedelta(hours=3)
        chat.state = {'date': self.now.date().isoformat(), 'slots': [stale.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.assertIsNone(chat.due())
        self.assertIn(stale.isoformat(), chat.state['skipped'])

    def test_new_day_replans(self):
        chat = self._chat()
        chat.state = {'date': '2026-12-10', 'slots': ['2026-12-10T09:00:00+05:30'],
                      'sent': ['2026-12-10T09:00:00+05:30'], 'skipped': [], 'recent': ['old line']}
        chat.ensure_plan()
        self.assertEqual(chat.state['date'], '2026-12-11')
        self.assertEqual(chat.state['sent'], [])
        self.assertIn('old line', chat.state['recent'])


def member(mid, name, bot_=False):
    return types.SimpleNamespace(id=mid, name=name, display_name=name,
                                 global_name=None, bot=bot_, mention=f'<@{mid}>')


class BotWiringTests(unittest.IsolatedAsyncioTestCase):
    """Drive the real bot.py with fake Discord objects and a scripted model."""

    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY',
               'MUSIC_ENABLED': '0', 'MUSIC_SYNC_COMMANDS': '0',
               'MEMORY_DIR': self._tmp.name,
               'ALIASES_FILE': str(pathlib.Path(self._tmp.name) / 'aliases.json'),
               'OWNER_ID': '1'}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('gf_bot_harness', ROOT / 'bot.py')
            self.bot = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore', category=DeprecationWarning)
                spec.loader.exec_module(self.bot)
        self.addAsyncCleanup(self.bot.client.close)
        self.gf_member = member(GF_ID, 'UG')
        self.other = member(OTHER, 'Junaid')
        self.me = member(99, 'Kristy', bot_=True)
        self.guild = types.SimpleNamespace(id=GUILD, name='Gaming Impact',
                                           members=[self.gf_member, self.other, self.me],
                                           me=self.me)
        self.guild.get_member = lambda uid: next(
            (m for m in self.guild.members if m.id == uid), None)
        self.sent = types.SimpleNamespace(jump_url='https://discord.com/channels/555/555000/1')
        self.channel = types.SimpleNamespace(
            id=CHAN, name='general', send=AsyncMock(return_value=self.sent),
            permissions_for=lambda who: types.SimpleNamespace(mention_everyone=True))
        self.channel.typing = MagicMock()
        self.channel.typing.return_value.__aenter__ = AsyncMock()
        self.channel.typing.return_value.__aexit__ = AsyncMock()
        self.guild.text_channels = [self.channel]
        self.bot.client.get_channel = lambda cid: {CHAN: self.channel}.get(cid)
        self.bot.client.music = None
        self.brain = AsyncMock()
        for name, mock in (('try_reaction', AsyncMock()),
                           ('maybe_schedule_extraction', MagicMock()),
                           ('gemini_generate', self.brain)):
            p = patch.object(self.bot, name, mock)
            p.start()
import os
import pathlib
import tempfile
import types
import unittest
import warnings
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = pathlib.Path(__file__).parents[1]
GF_ID = 1379369873334993057      # the member Fazal asked for on 2026-12-11
OTHER = 2
GUILD = 555
CHAN = 555000


def _load_gf():
    spec = importlib.util.spec_from_file_location('gf_mode_under_test', ROOT / 'gf_mode.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()
        self.day = datetime(2026, 12, 11).date()

    def test_plan_has_two_to_four_slots_inside_the_day_window(self):
        for seed in range(50):
            slots = self.gf.plan_day(self.day, __import__('random').Random(seed))
            self.assertGreaterEqual(len(slots), 2)
            self.assertLessEqual(len(slots), 4)
            minutes = [s.hour * 60 + s.minute for s in slots]
            self.assertEqual(minutes, sorted(minutes), 'slots must be in order')
            self.assertGreaterEqual(minutes[0], self.gf.WINDOW_START)
            self.assertLessEqual(minutes[-1], self.gf.WINDOW_END)
            for a, b in zip(minutes, minutes[1:]):
                self.assertGreaterEqual(b - a, self.gf.MIN_GAP_MINUTES)

    def test_plan_differs_between_days(self):
        import random
        first = self.gf.plan_day(self.day, random.Random(1))
        second = self.gf.plan_day(self.day + timedelta(days=1), random.Random(1))
        self.assertNotEqual([s.isoformat() for s in first], [s.isoformat() for s in second])


class PersonaTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()

    def test_only_the_listed_member_gets_the_note(self):
        self.assertTrue(self.gf.is_gf(GF_ID))
        self.assertTrue(self.gf.is_gf(str(GF_ID)))
        self.assertEqual(self.gf.persona_note(OTHER, 'UG'), '')
        self.assertEqual(self.gf.persona_note(None), '')
        note = self.gf.persona_note(GF_ID, 'UG')
        self.assertIn('GIRLFRIEND MODE', note)
        self.assertIn('UG', note)
        self.assertIn('Everyone else', note)

    def test_clean_message_strips_tags_and_prefix(self):
        raw = 'Kristy: <@1379369873334993057> khana khaya? @everyone  \n\n jaan'
        out = self.gf.clean_message(raw)
        self.assertNotIn('<@', out)
        self.assertNotIn('@everyone', out)
        self.assertNotIn('Kristy:', out)
        self.assertNotIn('\n', out)
        self.assertTrue(out.startswith('khana khaya?'))
        self.assertLessEqual(len(self.gf.clean_message('x' * 900)), self.gf.MAX_MESSAGE_CHARS)

    def test_auto_prompt_carries_name_and_recent_lines(self):
        prompt = self.gf.auto_prompt('UG', ['kal ka pull yaad hai?'])
        self.assertIn('UG', prompt)
        self.assertIn('kal ka pull yaad hai?', prompt)
        self.assertIn('ONLY the message text', prompt)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.gf = _load_gf()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = datetime(2026, 12, 11, 15, 0, tzinfo=self.gf.IST)

    def _chat(self):
        return self.gf.AutoChat(path=pathlib.Path(self.tmp.name) / 'gf-auto-state.json',
                                now=lambda: self.now)

    def test_plans_once_per_day_and_survives_restart(self):
        chat = self._chat()
        chat.ensure_plan()
        planned = list(chat.state['slots'])
        self.assertTrue(planned)
        self.assertFalse(chat.due())          # nothing due before the first slot
        reloaded = self._chat()
        reloaded.ensure_plan()
        self.assertEqual(reloaded.state['slots'], planned)

    def test_due_slot_inside_grace_then_not_again(self):
        chat = self._chat()
        slot = self.now - timedelta(minutes=5)
        chat.state = {'date': self.now.date().isoformat(), 'slots': [slot.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.assertEqual(chat.due(), slot)
        chat.mark_sent(slot, 'khana khaya?')
        self.assertIsNone(chat.due())
        self.assertIn('khana khaya?', chat.recent())

    def test_missed_slot_is_skipped_not_sent_late(self):
        chat = self._chat()
        stale = self.now - timedelta(hours=3)
        chat.state = {'date': self.now.date().isoformat(), 'slots': [stale.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.assertIsNone(chat.due())
        self.assertIn(stale.isoformat(), chat.state['skipped'])

    def test_new_day_replans(self):
        chat = self._chat()
        chat.state = {'date': '2026-12-10', 'slots': ['2026-12-10T09:00:00+05:30'],
                      'sent': ['2026-12-10T09:00:00+05:30'], 'skipped': [], 'recent': ['old line']}
        chat.ensure_plan()
        self.assertEqual(chat.state['date'], '2026-12-11')
        self.assertEqual(chat.state['sent'], [])
        self.assertIn('old line', chat.state['recent'])


def member(mid, name, bot_=False):
    return types.SimpleNamespace(id=mid, name=name, display_name=name,
                                 global_name=None, bot=bot_, mention=f'<@{mid}>')


class BotWiringTests(unittest.IsolatedAsyncioTestCase):
    """Drive the real bot.py with fake Discord objects and a scripted model."""

    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY',
               'MUSIC_ENABLED': '0', 'MUSIC_SYNC_COMMANDS': '0',
               'MEMORY_DIR': self._tmp.name,
               'ALIASES_FILE': str(pathlib.Path(self._tmp.name) / 'aliases.json'),
               'OWNER_ID': '1'}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('gf_bot_harness', ROOT / 'bot.py')
            self.bot = importlib.util.module_from_spec(spec)
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore', category=DeprecationWarning)
                spec.loader.exec_module(self.bot)
        self.addAsyncCleanup(self.bot.client.close)
        self.gf_member = member(GF_ID, 'UG')
        self.other = member(OTHER, 'Junaid')
        self.me = member(99, 'Kristy', bot_=True)
        self.guild = types.SimpleNamespace(id=GUILD, name='Gaming Impact',
                                           members=[self.gf_member, self.other, self.me],
                                           me=self.me)
        self.guild.get_member = lambda uid: next(
            (m for m in self.guild.members if m.id == uid), None)
        self.sent = types.SimpleNamespace(jump_url='https://discord.com/channels/555/555000/1')
        self.channel = types.SimpleNamespace(
            id=CHAN, name='general', send=AsyncMock(return_value=self.sent),
            permissions_for=lambda who: types.SimpleNamespace(mention_everyone=True))
        self.channel.typing = MagicMock()
        self.channel.typing.return_value.__aenter__ = AsyncMock()
        self.channel.typing.return_value.__aexit__ = AsyncMock()
        self.guild.text_channels = [self.channel]
        self.bot.client.get_channel = lambda cid: {CHAN: self.channel}.get(cid)
        self.bot.client.music = None
        self.brain = AsyncMock()
        for name, mock in (('try_reaction', AsyncMock()),
                           ('maybe_schedule_extraction', MagicMock()),
                           ('gemini_generate', self.brain)):
            p = patch.object(self.bot, name, mock)
            p.start()
            self.addCleanup(p.stop)

    def msg(self, author, content):
        return types.SimpleNamespace(
            guild=self.guild, author=author, content=content, mentions=[],
            channel_mentions=[], attachments=[], stickers=[], embeds=[],
            reference=None, id=100, channel=self.channel, reply=AsyncMock())

    def script(self, reply_text):
        self.brain.side_effect = None
        self.brain.return_value = {'candidates': [{'content': {'parts': [{'text': reply_text}]}}]}

    def system_prompt(self):
        return self.brain.await_args.args[0]['system_instruction']['parts'][0]['text']

    async def test_gf_member_gets_the_note_others_do_not(self):
        self.script('haan jaan, batao')
        await self.bot.on_message(self.msg(self.gf_member, 'Kristy aaj kya karun?'))
        self.assertIn('GIRLFRIEND MODE', self.system_prompt())
        self.brain.reset_mock()
        self.script('theek hai, batao')
        await self.bot.on_message(self.msg(self.other, 'Kristy aaj kya karun?'))
        self.assertNotIn('GIRLFRIEND MODE', self.system_prompt())

    async def test_auto_message_tags_him_once_and_remembers_it(self):
        chat = self.bot.gf_mode.AutoChat(path=pathlib.Path(self._tmp.name) / 'gf.json')
        now = datetime.now(self.bot.gf_mode.IST)
        slot = now - timedelta(minutes=2)
        chat.state = {'date': now.date().isoformat(), 'slots': [slot.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.bot._gf_auto = chat
        self.bot.call_text = AsyncMock(return_value='UG: khana khaya? <@1> @everyone')
        self.assertTrue(await self.bot._gf_auto_tick(self.channel, self.guild))
        text = self.channel.send.await_args.args[0]
        self.assertTrue(text.startswith(f'<@{GF_ID}> '))
        self.assertIn('khana khaya?', text)
        self.assertNotIn('@everyone', text)
        mentions = self.channel.send.await_args.kwargs['allowed_mentions']
        self.assertEqual([m.id for m in mentions.users], [GF_ID])
        self.assertFalse(mentions.everyone)
        self.assertIn(slot.isoformat(), chat.state['sent'])
        self.channel.send.reset_mock()
        self.assertFalse(await self.bot._gf_auto_tick(self.channel, self.guild))
        self.channel.send.assert_not_called()

    async def test_auto_message_skips_when_he_is_already_chatting(self):
        chat = self.bot.gf_mode.AutoChat(path=pathlib.Path(self._tmp.name) / 'gf.json')
        now = datetime.now(self.bot.gf_mode.IST)
        slot = now - timedelta(minutes=2)
        chat.state = {'date': now.date().isoformat(), 'slots': [slot.isoformat()],
                      'sent': [], 'skipped': [], 'recent': []}
        self.bot._gf_auto = chat
        self.bot.call_text = AsyncMock(return_value='hello')
        self.bot.record_message(CHAN, 'UG', GF_ID, 'koi hai')
        self.assertFalse(await self.bot._gf_auto_tick(self.channel, self.guild))
        self.channel.send.assert_not_called()
        self.assertIn(slot.isoformat(), chat.state['skipped'])


if __name__ == '__main__':
    unittest.main()
