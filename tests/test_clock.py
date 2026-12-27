import datetime
import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import clock

ROOT = pathlib.Path(__file__).parents[1]


class ClockTests(unittest.TestCase):
    def test_reads_ist_whatever_the_phone_timezone_is(self):
        naive = datetime.datetime(2026, 12, 27, 18, 44)
        self.assertEqual(clock.now(naive).strftime('%H:%M'), '18:44')
        utc = datetime.datetime(2026, 12, 27, 13, 14, tzinfo=datetime.timezone.utc)
        self.assertEqual(clock.now(utc).strftime('%H:%M'), '18:44')
        self.assertEqual(clock.now(utc).utcoffset(), datetime.timedelta(hours=5, minutes=30))

    def test_date_rolls_over_in_ist_not_utc(self):
        # 23:00 UTC on the 27th is 04:30 IST on the 28th.
        line = clock.prompt_line(
            datetime.datetime(2026, 12, 27, 23, 0, tzinfo=datetime.timezone.utc))
        self.assertIn('04:30 IST', line)
        self.assertIn('28 December 2026', line)

    def test_bands(self):
        cases = {0: 'raat', 3: 'raat', 4: 'subah', 11: 'subah', 12: 'dopahar',
                 16: 'dopahar', 17: 'shaam', 20: 'shaam', 21: 'raat', 23: 'raat'}
        for hour, want in cases.items():
            at = datetime.datetime(2026, 12, 27, hour, 0)
            self.assertEqual(clock.band(at)[0], want, hour)

    def test_prompt_line_names_the_clock_and_the_band(self):
        line = clock.prompt_line(datetime.datetime(2026, 12, 27, 18, 44))
        self.assertIn('18:44 IST', line)
        self.assertIn('Sunday 27 December 2026', line)
        self.assertIn('shaam (evening)', line)
        self.assertNotIn('{', line)


class PromptWiringTests(unittest.TestCase):
    """The clock is only useful if it reaches the prompt the model actually gets."""

    def test_current_context_carries_the_clock(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {'DISCORD_TOKEN': 'OFFLINE_DUMMY', 'GEMINI_API_KEY': 'OFFLINE_DUMMY',
               'MUSIC_ENABLED': '0', 'MUSIC_SYNC_COMMANDS': '0',
               'MEMORY_DIR': tmp.name, 'OWNER_ID': '1'}
        with patch.dict(os.environ, env):
            spec = importlib.util.spec_from_file_location('clock_wiring_bot', ROOT / 'bot.py')
            bot = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bot)
        context = bot.current_context()
        self.assertIn('CURRENT TIME:', context)
        self.assertIn('IST', context)
        self.assertIn('Your training data is old', context)


if __name__ == '__main__':
    unittest.main()
