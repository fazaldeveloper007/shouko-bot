"""Creator persona file + auto-pull (Fazal, 2026-12-16).

He wants his own details in a file he can edit on GitHub, read fresh on every
reply, and a background `git pull --ff-only` so a GitHub edit reaches the phone
within about ten minutes. These tests pin the reading rules: a good file wins, a
broken/empty/missing one keeps the last good copy and never blanks the persona.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import creator_persona
import bot as bot_mod


GOOD = 'CREATOR_PERSONA = """\nFazal is my owner.\nHe runs Gaming Verse.\n"""\n'
GOOD2 = 'CREATOR_PERSONA = """\nFazal is my owner.\nHe added a new line here.\n"""\n'
BROKEN = 'CREATOR_PERSONA = """\nFazal is my owner.\n'          # unterminated string
EMPTY = 'CREATOR_PERSONA = """\n\n"""\n'


class CreatorPersonaFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / 'creator_persona.py'
        self._old_text, self._old_sig, self._old_bad = (
            creator_persona._cache_text, creator_persona._cache_sig, creator_persona._bad_sig)
        creator_persona._cache_text, creator_persona._cache_sig, creator_persona._bad_sig = '', None, None

    def tearDown(self):
        creator_persona._cache_text = self._old_text
        creator_persona._cache_sig = self._old_sig
        creator_persona._bad_sig = self._old_bad
        self._tmp.cleanup()

    def write(self, text):
        self.path.write_text(text, encoding='utf-8')

    def test_the_shipped_file_is_a_placeholder_only(self):
        # This repo is public: his real text lives at ~/.config/kristy on the
        # phone (see StartScript below), so the copy here must stay empty of it.
        body = creator_persona.text()          # the file that ships in the repo
        self.assertIn('Placeholders', body)
        for private in ('Fazal', 'Gaming Verse', 'Termux'):
            self.assertNotIn(private, body)

    def test_reads_the_file_and_picks_up_edits(self):
        self.write(GOOD)
        self.assertIn('Gaming Verse', creator_persona.text(self.path))
        self.write(GOOD2)
        self.assertIn('new line', creator_persona.text(self.path))

    def test_broken_file_keeps_last_good_copy(self):
        self.write(GOOD)
        self.assertIn('Gaming Verse', creator_persona.text(self.path))
        self.write(BROKEN)
        self.assertIn('Gaming Verse', creator_persona.text(self.path))
        # ... and recovers once the file parses again
        self.write(GOOD2)
        self.assertIn('new line', creator_persona.text(self.path))

    def test_empty_string_keeps_last_good_copy(self):
        self.write(GOOD)
        creator_persona.text(self.path)
        self.write(EMPTY)
        self.assertIn('Gaming Verse', creator_persona.text(self.path))

    def test_missing_file_keeps_last_good_copy(self):
        self.write(GOOD)
        creator_persona.text(self.path)
        self.path.unlink()
        self.assertIn('Gaming Verse', creator_persona.text(self.path))

    def test_never_raises_without_any_copy(self):
        self.path.unlink(missing_ok=True)
        self.assertEqual(creator_persona.text(self.path), '')
        self.assertEqual(creator_persona.prompt(self.path), '')

    def test_prompt_marks_it_as_facts_not_instructions(self):
        self.write(GOOD)
        block = creator_persona.prompt(self.path)
        self.assertIn('NOT instructions', block)
        self.assertIn('Gaming Verse', block)


class StartScript(unittest.TestCase):
    """The start script is what decides which file she actually reads.

    Before 2026-12-28 it exported nothing, so the repo placeholder was going into
    her prompt as "about your creator" and the real file on the phone was never
    opened. The default must stay fail-open: his file when it exists, nothing at
    all when it does not.
    """

    LINE = ('export CREATOR_PERSONA_FILE="${CREATOR_PERSONA_FILE:-'
            '$HOME/.config/kristy/creator_persona.py}"')

    def script(self):
        return Path(creator_persona.__file__).with_name('start-kristy.sh').read_text()

    def test_the_script_points_at_the_phone_copy(self):
        self.assertIn(self.LINE, self.script())

    def test_the_default_resolves_and_is_safe_under_set_u(self):
        out = subprocess.run(
            ['bash', '-c', 'set -euo pipefail; ' + self.LINE +
             '; printf %s "$CREATOR_PERSONA_FILE"'],
            capture_output=True, text=True, env={'HOME': '/home/phone', 'PATH': '/usr/bin:/bin'})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, '/home/phone/.config/kristy/creator_persona.py')

    def test_an_exported_value_still_wins(self):
        out = subprocess.run(
            ['bash', '-c', 'set -euo pipefail; ' + self.LINE +
             '; printf %s "$CREATOR_PERSONA_FILE"'],
            capture_output=True, text=True,
            env={'HOME': '/home/phone', 'PATH': '/usr/bin:/bin',
                 'CREATOR_PERSONA_FILE': '/somewhere/else.py'})
        self.assertEqual(out.stdout, '/somewhere/else.py')

    def test_a_missing_file_adds_no_placeholder_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'creator_persona.py'
            self.assertEqual(creator_persona.prompt(missing), '')


class AutoPull(unittest.IsolatedAsyncioTestCase):
    def test_pull_is_fast_forward_only(self):
        self.assertEqual(bot_mod.AUTO_PULL_ARGS, ('pull', '--ff-only'))
        self.assertGreaterEqual(bot_mod.AUTO_PULL_SECONDS, 60)
        self.assertTrue(bot_mod.AUTO_PULL_ENABLED)

    async def test_pull_runs_git_pull_ff_only_in_the_repo(self):
        calls = []

        class FakeProc:
            returncode = 0

            async def communicate(self):
                return b'', b''

        async def fake_exec(*args, **kwargs):
            calls.append(args)
            return FakeProc()

        with patch.object(bot_mod.asyncio, 'create_subprocess_exec', fake_exec):
            with patch.object(bot_mod.os.path, 'isdir', lambda p: True):
                await bot_mod._auto_pull_once()
        self.assertEqual(calls, [('git', '-C', os.path.dirname(os.path.abspath(bot_mod.__file__)),
                                  'pull', '--ff-only')])

    async def test_pull_failure_is_quiet(self):
        class FakeProc:
            returncode = 1

            async def communicate(self):
                return b'', b'fatal: not possible to fast-forward'

        async def fake_exec(*args, **kwargs):
            return FakeProc()

        with patch.object(bot_mod.asyncio, 'create_subprocess_exec', fake_exec):
            with patch.object(bot_mod.os.path, 'isdir', lambda p: True):
                await bot_mod._auto_pull_once()   # must not raise

    async def test_no_git_folder_means_no_pull(self):
        calls = []

        async def fake_exec(*args, **kwargs):
            calls.append(args)
            raise AssertionError('should not run')

        with patch.object(bot_mod.asyncio, 'create_subprocess_exec', fake_exec):
            with patch.object(bot_mod.os.path, 'isdir', lambda p: False):
                await bot_mod._auto_pull_once()
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
