"""A correction comes before the joke.

Fazal, 2026-12-31 (app chat): someone teased Kristy for saying "good morning"
at 2 PM. Her first two replies were jokes, and only then did she half-admit
anything, so he said the maturity update "kaam nhi kiya sahi se". The MATURITY
section already said to admit being wrong; what was missing was the order, so
this pins the precedence block and that the chat brains really send the whole
persona rather than a shortened copy.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')

import pathlib
import unittest

import persona

ROOT = pathlib.Path(persona.__file__).resolve().parent
PROMPT = persona.SYSTEM_PROMPT
FLAT = ' '.join(PROMPT.split())


def has(text):
    return text in FLAT


class CorrectionFirst(unittest.TestCase):
    def test_the_rule_is_its_own_block_inside_maturity(self):
        self.assertIn('CORRECTION COMES FIRST', PROMPT)
        self.assertLess(PROMPT.index('MATURITY (serious'),
                        PROMPT.index('CORRECTION COMES FIRST'))

    def test_the_acknowledgement_comes_before_any_joke(self):
        self.assertTrue(has('acknowledging it is the first thing in your reply, in one plain line, before any joke'))

    def test_a_joke_never_replaces_it_and_never_repeats(self):
        self.assertTrue(has('It never replaces the acknowledgement'))
        self.assertTrue(has('the same joke again is wrong'))

    def test_it_outranks_the_playful_sections(self):
        self.assertTrue(has('this outranks the playful, flirting and tsundere sections below'))

    def test_it_covers_a_second_correction_even_in_a_playful_room(self):
        self.assertTrue(has('even when the channel is in a playful mood'))


class TheChatBrainsSendTheWholePersona(unittest.TestCase):
    def test_both_brains_build_their_prompt_from_system_prompt(self):
        source = (ROOT / 'bot.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('with_diary(SYSTEM_PROMPT'), 2)  # Gemini and the Groq fallback

    def test_the_persona_is_never_cut_down(self):
        source = (ROOT / 'bot.py').read_text(encoding='utf-8')
        self.assertNotIn('SYSTEM_PROMPT[', source)
        self.assertNotIn('SYSTEM_PROMPT[:', source)


if __name__ == '__main__':
    unittest.main()
