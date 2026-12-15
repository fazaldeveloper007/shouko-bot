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


LONG_FACT = (
    "Neuvillette build guide: weapon choice is Tome of the Eternal Flow, then Sacrificial Jade, "
    "then Prototype Amber for free to play. Artifacts are four piece Marechaussee Hunter, "
    "sands HP percent, goblet Hydro damage bonus, circlet crit damage, with crit rate and crit "
    "damage and HP percent as the substats to chase. Aim for at least sixty percent crit rate "
    "before stacking crit damage, because his damage scales off HP and the set gives crit rate "
    "when his HP changes. Team options are Furina, Kazuha and Baizhu for a comfortable rotation, "
    "or Furina, Kazuha and Charlotte if the healer slot needs cryo application, and Zhongli is "
    "the safe pick when the player keeps dying to the boss. Rotation is skill, burst, then swap "
    "to the supports and come back to him for charged attacks; his charged attack is what "
    "actually deals the damage, so do not cancel it early. Energy needs are around one hundred "
    "and thirty percent with Furina in the team, less with another hydro unit, and he wants a "
    "hydro battery if the burst is not ready every rotation. Talents priority is normal attack "
    "first, then burst, then skill, because the charged attack multiplier is where the damage "
    "lives. Constellations are not needed for a comfortable clear, but C1 gives interruption "
    "resistance and C2 is a large damage jump if the player is pulling anyway. Against bosses "
    "with hydro resistance, bring Kazuha with the Viridescent set and make sure the swirl lands "
    "before his burst so the resistance shred is active for the whole duration. In the abyss, "
    "pair him with a healer who can keep the HP change going, since the artifact set only gives "
    "its crit rate bonus while HP is moving, and a shielder alone will leave the bonus inactive "
    "for most of the fight. Finally, keep the weapon refinement in mind: refinement one is fine, "
    "but refinement three on Tome of the Eternal Flow is a noticeable jump for a free player who "
    "has been saving primogems for months. One more practical note: when the player runs him "
    "with Furina, start the fight with her skill and burst so the fanfare stacks are already "
    "high before his first charged attack, and only then swap in Kazuha for the swirl, because "
    "swirling hydro after the burst wastes the resistance shred window. If the player owns "
    "Sigewinne, she is a comfortable healer for the team and keeps the HP movement going "
    "without stealing field time, and if not, Charlotte with the Noblesse set is the next best "
    "choice. Do not run him with two other hydro units, because the team then has no "
    "resistance shred and the damage falls off in later abyss floors. For the open world, any "
    "healer works and the player can ignore the rotation entirely, since nothing there survives "
    "one full charged attack sequence anyway."
)


class FactsStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "facts.json"
        # File-backed facts resolve inside the repo root; point it at the temp dir.
        self._old_root = facts.REPO_ROOT
        facts.REPO_ROOT = Path(self._tmp.name) / "repo"
        facts.REPO_ROOT.mkdir(parents=True, exist_ok=True)
        facts.load(self.path)  # cache starts empty for a missing file

    def tearDown(self):
        facts.REPO_ROOT = self._old_root
        self._tmp.cleanup()

    def write_note(self, rel, text):
        path = facts.REPO_ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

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
        self.assertEqual(len(value), 500)  # no truncation on write

    def test_long_fact_stored_intact(self):
        value = LONG_FACT
        self.assertGreater(len(value), 2400)
        status, key, stored = facts.set_fact('neuvillette_build', value, self.path)
        self.assertEqual(status, 'added')
        self.assertEqual(stored, value)
        self.assertEqual(facts.load(self.path)['neuvillette_build'], value)
        # Round-trips through the file byte for byte.
        self.assertEqual(self.on_disk()['neuvillette_build'], value)

    def test_long_fact_injected_in_full_on_match(self):
        facts.set_fact('neuvillette_build', LONG_FACT, self.path)
        block = facts.prompt_block('neuvillette ka build kya hai?', self.path)
        self.assertIn(LONG_FACT, block)
        self.assertIn('poora note', block)

    def test_long_fact_reduced_to_key_and_first_line(self):
        facts.set_fact('neuvillette_build', LONG_FACT, self.path)
        block = facts.prompt_block('aaj mausam kaisa hai', self.path)
        self.assertIn('neuvillette_build', block)
        self.assertIn(LONG_FACT.splitlines()[0][:40], block)
        self.assertIn('lamba note', block)
        self.assertNotIn(LONG_FACT[-80:], block)   # tail stays out of the prompt
        self.assertNotIn('poora note', block)

    def test_two_matching_long_facts_one_full(self):
        second = LONG_FACT.replace('Neuvillette', 'Furina').replace('neuvillette', 'furina')
        facts.set_fact('neuvillette_build', LONG_FACT, self.path)
        facts.set_fact('furina_build', second, self.path)
        block = facts.prompt_block('neuvillette aur furina ka build batao', self.path)
        full = [name for name in ('neuvillette_build', 'furina_build')
                if f'- {name} (poora note):' in block]
        self.assertEqual(len(full), 1, block)
        other = 'furina_build' if full[0] == 'neuvillette_build' else 'neuvillette_build'
        self.assertIn(other, block)                       # mentioned by key
        self.assertNotIn(second, block)                   # never both in full
        self.assertEqual(block.count('(poora note)'), 1)

    def test_prompt_budget_bounded_with_long_facts(self):
        for i in range(6):
            facts.set_fact(f'long_note_{i}', LONG_FACT + f' {i}', self.path)
        for i in range(40):
            facts.set_fact(f'short_{i}', 'chhota fact ' * 8, self.path)
        block = facts.prompt_block('neuvillette build batao', self.path)
        self.assertLessEqual(len(block), facts.PROMPT_MAX_CHARS)
        self.assertLessEqual(len(block), 7000)
        self.assertLessEqual(block.count('poora note'), 1)

    def test_remember_reply_stays_short_for_long_value(self):
        reply = facts.handle_command('remember', 'neuvillette_build = ' + LONG_FACT, self.path)
        self.assertLess(len(reply), 200)
        self.assertIn('neuvillette_build', reply)
        self.assertIn(str(len(LONG_FACT)), reply)
        self.assertEqual(facts.load(self.path)['neuvillette_build'], LONG_FACT)

    def test_facts_list_shows_long_fact_compactly(self):
        facts.set_fact('neuvillette_build', LONG_FACT, self.path)
        reply = facts.handle_command('facts', '', self.path)
        self.assertLess(len(reply), 500)
        self.assertIn('neuvillette_build', reply)
        self.assertIn('chars', reply)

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


    # --- file-backed facts ------------------------------------------------

    def test_file_ref_stored_as_reference(self):
        self.write_note('memory/notes/note1.txt', 'Neuvillette build: Tome, Marechaussee.')
        status, key, stored = facts.set_fact('build_note', 'file:memory/notes/note1.txt', self.path)
        self.assertEqual(status, 'added')
        self.assertEqual(stored, 'file:memory/notes/note1.txt')
        self.assertEqual(self.on_disk()['build_note'], 'file:memory/notes/note1.txt')
        # The text itself is not copied into the store.
        self.assertNotIn('Marechaussee', self.path.read_text(encoding='utf-8'))

    def test_file_ref_injected_on_match(self):
        self.write_note('memory/notes/note1.txt', 'Neuvillette build: Tome, Marechaussee, Furina.')
        facts.set_fact('build_note', 'file:memory/notes/note1.txt', self.path)
        block = facts.prompt_block('build_note wala note batao', self.path)
        self.assertIn('Tome, Marechaussee, Furina', block)
        self.assertIn('file:memory/notes/note1.txt', block)

    def test_file_ref_reread_after_edit(self):
        self.write_note('memory/notes/note1.txt', 'first version of the note')
        facts.set_fact('build_note', 'file:memory/notes/note1.txt', self.path)
        self.assertIn('first version', facts.prompt_block('build_note', self.path))
        self.write_note('memory/notes/note1.txt', 'second version of the note')
        block = facts.prompt_block('build_note', self.path)
        self.assertIn('second version', block)
        self.assertNotIn('first version', block)

    def test_file_ref_rejects_traversal_and_absolute(self):
        for bad in ('file:../secret.txt', 'file:memory/../../secret.txt',
                    'file:/etc/passwd', 'file:~/secret.txt', 'file:C:/Windows/win.ini'):
            status, _k, _v = facts.set_fact('bad', bad, self.path)
            self.assertEqual(status, 'bad_path', bad)
        self.assertEqual(facts.load(self.path), {})
        reply = facts.handle_command('remember', 'bad = file:../secret.txt', self.path)
        self.assertIn('repo ke andar', reply)
        self.assertEqual(facts.load(self.path), {})

    def test_file_ref_missing_falls_back(self):
        status, key, _v = facts.set_fact('build_note', 'file:memory/notes/nope.txt', self.path)
        self.assertEqual(status, 'added')       # saved; the file can come later
        block = facts.prompt_block('build_note batao', self.path)
        self.assertIn('build_note', block)
        self.assertIn('file nahi mili', block)
        listing = facts.handle_command('facts', '', self.path)
        self.assertIn('file:memory/notes/nope.txt', listing)
        self.assertIn('file nahi mili', listing)

    def test_file_ref_listing_shows_size(self):
        self.write_note('memory/notes/note1.txt', 'x' * 2048)
        facts.set_fact('build_note', 'file:memory/notes/note1.txt', self.path)
        listing = facts.handle_command('facts', '', self.path)
        self.assertIn('file:memory/notes/note1.txt', listing)
        self.assertIn('2.0 KB', listing)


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
