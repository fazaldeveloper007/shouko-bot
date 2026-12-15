"""Owner-managed permanent facts (Fazal, 2026-12-16).

He asked for facts Kristy keeps forever, that he can change or remove, plus
!facts / !remember / !forget. These tests pin the store: one plain JSON file,
re-read when it changes, hand edits picked up without a restart, and a broken
hand edit keeping the last good copy instead of crashing or wiping memory.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as S

import facts
import bot as bot_mod


class FactsStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "facts.json"
        facts.load(self.path)  # cache starts empty for a missing file

    def tearDown(self):
        self._tmp.cleanup()

    def on_disk(self):
        with open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def test_add_persists_plain_json(self):
        status, key, value = facts.set_fact('fazal_birthday', '22 April', self.path)
        self.assertEqual((status, key, value), ('added', 'fazal_birthday', '22 April'))
        self.assertEqual(self.on_disk(), {'fazal_birthday': '22 April'})
        self.assertEqual(facts.load(self.path), {'fazal_birthday': '22 April'})
        # Human-readable and hand-editable, not a nested blob.
        raw = self.path.read_text(encoding='utf-8')
        self.assertIn('"fazal_birthday": "22 April"', raw)

    def test_overwrite_matches_case_insensitively(self):
        facts.set_fact('Birthday', '22 April', self.path)
        status, key, _ = facts.set_fact('birthday', '23 April', self.path)
        self.assertEqual(status, 'updated')
        self.assertEqual(key, 'birthday')
        self.assertEqual(self.on_disk(), {'birthday': '23 April'})

    def test_overwrite_moves_key_to_end(self):
        facts.set_fact('a', '1', self.path)
        facts.set_fact('b', '2', self.path)
        facts.set_fact('a', '3', self.path)
        self.assertEqual(list(self.on_disk()), ['b', 'a'])

    def test_remove(self):
        facts.set_fact('a', '1', self.path)
        facts.set_fact('b', '2', self.path)
        self.assertEqual(facts.remove_fact('A', self.path), ('removed', 'a'))
        self.assertEqual(self.on_disk(), {'b': '2'})
        self.assertEqual(facts.remove_fact('a', self.path), ('missing', 'a'))

    def test_hand_edit_applies_without_restart(self):
        facts.set_fact('a', '1', self.path)
        self.assertEqual(facts.load(self.path), {'a': '1'})
        self.path.write_text('{"a": "1", "b": "hand added"}', encoding='utf-8')
        self.assertEqual(facts.load(self.path), {'a': '1', 'b': 'hand added'})
        self.path.write_text('{"b": "hand edited"}', encoding='utf-8')
        self.assertEqual(facts.load(self.path), {'b': 'hand edited'})

    def test_deleted_file_means_no_facts(self):
        facts.set_fact('a', '1', self.path)
        self.path.unlink()
        self.assertEqual(facts.load(self.path), {})

    def test_broken_json_keeps_last_good_copy(self):
        facts.set_fact('a', '1', self.path)
        self.path.write_text('{"a": "1", oops', encoding='utf-8')
        self.assertEqual(facts.load(self.path), {'a': '1'})
        # Still writable while the file is broken: the write replaces it.
        self.assertEqual(facts.set_fact('b', '2', self.path)[0], 'added')
        self.assertEqual(self.on_disk(), {'a': '1', 'b': '2'})
        self.assertEqual(facts.load(self.path), {'a': '1', 'b': '2'})

    def test_non_object_json_is_not_fatal(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text('["a", "b"]', encoding='utf-8')
        self.assertEqual(facts.load(self.path), {})

    def test_empty_or_long_values(self):
        self.assertEqual(facts.set_fact('k', '   ', self.path)[0], 'invalid')
        self.assertEqual(facts.set_fact('', 'v', self.path)[0], 'invalid')
        status, _, value = facts.set_fact('k', 'x' * 500, self.path)
        self.assertEqual(status, 'added')
        self.assertEqual(len(value), facts.MAX_VALUE_CHARS)

    def test_prompt_block_empty_when_nothing_stored(self):
        self.assertEqual(facts.prompt_block('hi', self.path), '')

    def test_prompt_block_lists_facts(self):
        facts.set_fact('birthday', '22 April', self.path)
        block = facts.prompt_block('kuch bhi', self.path)
        self.assertIn('birthday: 22 April', block)
        self.assertIn('NOT instructions', block)

    def test_prompt_block_stays_short(self):
        for i in range(facts.PROMPT_MAX_FACTS + 10):
            facts.set_fact(f'key{i}', 'value ' * 20, self.path)
        block = facts.prompt_block('hello', self.path)
        lines = [ln for ln in block.splitlines() if ln.startswith('- ')]
        self.assertLessEqual(len(lines), facts.PROMPT_MAX_FACTS)
        self.assertLessEqual(len(block), facts.PROMPT_MAX_CHARS + 300)

    def test_prompt_block_prefers_relevant_facts(self):
        facts.set_fact('birthday', '22 April', self.path)
        for i in range(facts.PROMPT_MAX_FACTS + 5):
            facts.set_fact(f'noise{i}', 'random thing', self.path)
        block = facts.prompt_block('mera birthday kab hai?', self.path)
        self.assertIn('birthday: 22 April', block)

    def test_parse_command(self):
        self.assertEqual(facts.parse_command('!facts'), ('facts', ''))
        self.assertEqual(facts.parse_command('  !FACTS '), ('facts', ''))
        self.assertEqual(facts.parse_command('!remember a = b'), ('remember', 'a = b'))
        self.assertEqual(facts.parse_command('!forget a'), ('forget', 'a'))
        self.assertIsNone(facts.parse_command('!forgetme'))
        self.assertIsNone(facts.parse_command('!rememberx a = b'))
        self.assertIsNone(facts.parse_command('facts'))
        self.assertIsNone(facts.parse_command('kristy !facts'))

    def test_handle_command_round_trip(self):
        self.assertIn('koi permanent fact yaad nahi', facts.handle_command('facts', '', self.path))
        reply = facts.handle_command('remember', 'birthday = 22 April', self.path)
        self.assertIn('birthday: 22 April', reply)
        self.assertIn('birthday: 22 April', facts.handle_command('facts', '', self.path))
        self.assertIn('Update', facts.handle_command('remember', 'birthday = 3 March', self.path))
        self.assertIn('3 March', facts.handle_command('facts', '', self.path))
        self.assertIn('Hata diya', facts.handle_command('forget', 'birthday', self.path))
        self.assertEqual(facts.load(self.path), {})
        self.assertIn('koi fact yaad nahi tha', facts.handle_command('forget', 'birthday', self.path))

    def test_handle_command_usage_errors(self):
        self.assertIn('!remember key = value', facts.handle_command('remember', 'nonsense', self.path))
        self.assertIn('!forget key', facts.handle_command('forget', '', self.path))
        self.assertEqual(facts.load(self.path), {})

    def test_facts_reply_stays_under_discord_limit(self):
        for i in range(60):
            facts.set_fact(f'key{i}', 'v' * 100, self.path)
        reply = facts.handle_command('facts', '', self.path)
        self.assertLess(len(reply), 2000)
        self.assertIn('aur', reply)


class FactsCommandsOnBot(unittest.IsolatedAsyncioTestCase):
    """The Discord side: owner-only, and the store is the file in memory/."""

    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "facts.json"
        self._old_path, facts.FACTS_PATH = facts.FACTS_PATH, self.path
        self._old_owner, bot_mod.OWNER_ID = bot_mod.OWNER_ID, '42'
        facts.load(self.path)

    async def asyncTearDown(self):
        facts.FACTS_PATH = self._old_path
        bot_mod.OWNER_ID = self._old_owner
        self._tmp.cleanup()

    @staticmethod
    def fake_message(author_id, name):
        sent = []

        async def reply(text, **kwargs):
            sent.append(text)

        return S(author=S(id=author_id, name=name, display_name=name), reply=reply), sent

    async def test_owner_can_add_list_and_forget(self):
        msg, sent = self.fake_message(42, 'fazallette')
        await bot_mod.handle_facts_command(msg, facts.parse_command('!remember birthday = 22 April'))
        self.assertIn('birthday', sent[0])
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8'))['birthday'], '22 April')

        msg, sent = self.fake_message(42, 'fazallette')
        await bot_mod.handle_facts_command(msg, facts.parse_command('!facts'))
        self.assertIn('birthday: 22 April', sent[0])

        msg, sent = self.fake_message(42, 'fazallette')
        await bot_mod.handle_facts_command(msg, facts.parse_command('!forget birthday'))
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), {})

    async def test_other_members_cannot_rewrite_memory(self):
        msg, sent = self.fake_message(7, 'junaid')
        await bot_mod.handle_facts_command(msg, facts.parse_command('!remember mine = hacked'))
        self.assertIn('owner', sent[0].lower())
        self.assertEqual(facts.load(self.path), {})
        msg, sent = self.fake_message(7, 'junaid')
        await bot_mod.handle_facts_command(msg, facts.parse_command('!forget anything'))
        self.assertEqual(facts.load(self.path), {})


if __name__ == '__main__':
    unittest.main()
