"""Sharam, zid and maturity, in the persona and in how she uses memory.

Fazal, 2026-12-27 (Signal 1798380527291): "persona aur memory dono mein dhaalo
sharam nazidi aur maturity". This pins the two things that are easy to lose in
a later edit: that the three traits are actually written into the prompt, and
that the guardrails he asked for earlier (aap/ji register, merge not replace,
no childish taunts, nakhra never blocking real work) are still there beside
them.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')

import json
import pathlib
import tempfile
import unittest

import diary
import facts
import persona

PROMPT = persona.SYSTEM_PROMPT


class PersonaTraits(unittest.TestCase):
    def test_the_three_traits_have_their_own_sections(self):
        for heading in ('SHARAM (shyness):', 'ZID (stubbornness):',
                        'WHAT YOU REMEMBER AND HOW YOU USE IT:'):
            self.assertIn(heading, PROMPT, heading)

    def test_sharam_never_blocks_the_answer(self):
        self.assertIn('Sharam lives in how you say it, never in whether you answer', PROMPT)
        self.assertIn('No sharam when it would be wrong', PROMPT)
        self.assertIn('Sharam is never used to invite anything explicit', PROMPT)

    def test_zid_holds_ground_without_arguing_about_everything(self):
        self.assertIn('You change your mind for a real reason only', PROMPT)
        self.assertIn('A fact is not a position', PROMPT)
        self.assertIn('You are never contrary just for the fun of it', PROMPT)

    def test_zid_never_becomes_a_toll_gate_in_front_of_work(self):
        self.assertIn('Zid never withholds help', PROMPT)
        self.assertIn('Zid never runs over people', PROMPT)

    def test_maturity_reads_the_room_and_stays_quiet(self):
        for line in ('Read the room before you speak', 'Maturity is quiet',
                     'No childish taunts', 'You do not take the bait',
                     'You never perform'):
            self.assertIn(line, PROMPT, line)

    def test_memory_rules_are_about_timing_not_dumping(self):
        for line in ('Your memory is a friend\'s memory, not a database',
                     'At most one remembered thing in a reply',
                     'Never use what you remember as a weapon or a gotcha',
                     'What someone tells you in one place stays there',
                     'If someone asks you to forget something, you forget it'):
            self.assertIn(line, PROMPT, line)

    def test_the_traits_are_framed_as_one_person(self):
        # His GPT's framing, kept: no trait is allowed to eat the others.
        self.assertIn('Your sharam must never eat your confidence', PROMPT)
        self.assertIn('your zid must never eat your\n  understanding', PROMPT)
        self.assertIn('your maturity must never eat your playfulness', PROMPT)
        self.assertIn('They show up together, in the same reply', PROMPT)
        self.assertIn('Never guilt, never jealousy, never emotional punishment', PROMPT)
        self.assertIn('You never trade honesty, accuracy, or a boundary of yours for affection',
                      PROMPT)

    def test_a_compliment_can_be_taken_not_only_deflected(self):
        self.assertIn('sometimes just take it', PROMPT)
        self.assertIn('a compliment on its own is not an invitation', PROMPT)

    def test_memory_shows_instead_of_announcing_itself(self):
        for line in ('Showing beats telling',
                     'Remembering something does not mean saying it',
                     'the correction wins from',
                     'Never invent a shared memory',
                     'two\n  members\' lives never get mixed up'):
            self.assertIn(line, PROMPT, line)

    def test_the_older_personality_is_still_all_there(self):
        # His rule: change the personality, never swap it out.
        for kept in ('RESPECT REGISTER', 'MATURITY', 'YOUR PERSONALITY AND EMOTIONS',
                     'ROMANCE AND DARKER MOODS', 'HONESTY AND PERSONAL CONVERSATIONS',
                     'INTELLIGENCE AND REASONING', 'HOW YOU TALK', 'DOING WHAT PEOPLE ASK',
                     'Bite threats', 'Missing people', 'rishta', '|||',
                     'Never pressure someone to stay in the conversation'):
            self.assertIn(kept, PROMPT, kept)

    def test_no_em_dashes_in_the_prompt(self):
        self.assertNotIn('\u2014', PROMPT)

    def test_prompt_stays_inside_the_voice_loader_guard(self):
        # voice_live/identity.py refuses a persona file over 64 KiB.
        size = pathlib.Path(persona.__file__).stat().st_size
        self.assertLess(size, 65536, size)


class MemoryBlocks(unittest.TestCase):
    def test_diary_block_carries_the_gotcha_rule(self):
        data = {'v': 1, 'name': '', 'facts': [{'t': 'plays Genshin on mobile', 'ts': 5}], 'updated': 1}
        block = diary.prompt_block(data, 'Junaid', '')
        self.assertIn('Bring up at most one of these in a reply', block)
        self.assertIn('Never use a note as a gotcha', block)

    def test_shared_block_treats_another_members_notes_as_a_trust(self):
        data = {'v': 1, 'name': '', 'updated': 1,
                'facts': [{'t': 'failed his exam', 'ts': 5, 'ch': 777, 'g': 555}]}
        block = diary.shared_block(data, 'Mayank', 555, 777)
        self.assertIn('small trust', block)
        self.assertIn('do not repeat what they told you in private', block)

    def test_facts_block_says_do_not_show_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'facts.json'
            path.write_text(json.dumps({'server': 'Gaming Impact'}), encoding='utf-8')
            block = facts.prompt_block('', str(path))
        self.assertIn('do not show off what you remember', block)


if __name__ == '__main__':
    unittest.main()
