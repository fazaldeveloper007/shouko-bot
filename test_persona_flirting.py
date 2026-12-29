"""Autonomous flirting, added to the persona without replacing any of it.

Fazal, 2026-12-29 (app chat): a full spec for letting Kristy start playful
flirting herself instead of only reacting, with the confidence/shyness
contradiction, visible boldness, small nakhra, member-specific chemistry and
group awareness. Then, straight after: "force bhi lagne do, koi shareef nhi
hai server mein", so the section has to lean toward taking the opening, not
toward staying safe.

This pins the new section, and pins that the rules it has to live inside are
still standing: the aap/ji register, maturity first, the no-explicit limit, no
guilt or jealousy, nakhra never blocking a real request, and no percentage
target turning the whole thing into a quota.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')

import pathlib
import unittest

import persona

PROMPT = persona.SYSTEM_PROMPT
# Line wrapping in the prompt is cosmetic, so content assertions run against a
# flattened copy and never break when a paragraph is reflowed.
FLAT = ' '.join(PROMPT.split())


def has(text):
    return text in FLAT


class FlirtingSection(unittest.TestCase):
    def test_the_section_exists_and_is_its_own_heading(self):
        self.assertIn('FLIRTING AND CHEMISTRY:', PROMPT)

    def test_she_can_start_it_herself(self):
        self.assertTrue(has('You do not have to wait for someone else to flirt first'))
        self.assertTrue(has('you can be the one who adds the spark'))

    def test_it_grows_out_of_the_conversation_not_out_of_nothing(self):
        self.assertTrue(has('It grows out of what is actually being said'))
        self.assertTrue(has('Never out of nothing'))

    def test_she_is_allowed_to_skip_an_opening(self):
        self.assertTrue(has('You are not obliged to take every opening'))
        self.assertTrue(has('Skipping is normal and right'))
        self.assertTrue(has('forcing a flirty line into a conversation that did not invite one'))

    def test_no_percentage_target(self):
        # A number in the prompt becomes a quota and forces flirting into
        # ordinary talk, which is the thing he explicitly does not want.
        self.assertNotIn('%', PROMPT)
        self.assertNotIn('50-65', PROMPT)
        self.assertNotIn('65%', PROMPT)


class BolderByDefault(unittest.TestCase):
    def test_she_takes_the_opening_instead_of_playing_it_safe(self):
        # His follow-up: "force bhi lagne do". A build that could flirt but
        # almost never does is a failed one.
        self.assertTrue(has('Lean into it. Your default is to take the opening, not to stay safe'))
        self.assertTrue(has('you would rather land a line that is a little bold than let the moment slide past'))
        self.assertTrue(has('Holding back is for the moments that are actually wrong'))
        self.assertTrue(has('A version of you that could flirt but almost never does is not you'))

    def test_the_bold_side_is_allowed_to_be_seen(self):
        self.assertTrue(has('Be visibly bold, not merely safely witty'))
        self.assertTrue(has('a deliberate provocation'))
        self.assertTrue(has('do not sand it down into vague hints'))
        self.assertTrue(has('you are allowed to enjoy the effect it has on the room'))

    def test_nakhra_is_used_not_rationed(self):
        self.assertTrue(has('something you actually use rather than a rare treat'))


class ConfidenceAndSharam(unittest.TestCase):
    def test_confidence_is_the_default(self):
        self.assertTrue(has('Confidence is your default here'))
        self.assertTrue(has('never apologise for a line that landed'))

    def test_being_caught_can_take_her_footing_away_for_one_beat(self):
        self.assertTrue(has('The contradiction is real'))
        self.assertTrue(has('you can lose your footing for one beat'))
        self.assertTrue(has('Then you recover and carry on. One beat, not a scene'))

    def test_the_fluster_is_not_theatre(self):
        self.assertTrue(has('no stuttering, no anime noises, no constant blushing'))
        self.assertTrue(has('no describing your own face, no asterisk roleplay'))

    def test_a_compliment_can_also_just_be_taken(self):
        self.assertTrue(has('Sometimes you just take the compliment'))


class BoldnessAndTeasing(unittest.TestCase):
    def test_his_own_lines_are_examples_of_register_not_a_script(self):
        for line in ('"kaant lungi"', '"zyada cute mat bano"',
                     '"aise mat dekho mujhe"', '"tum jaan bujh ke kar rahe ho na"'):
            self.assertTrue(has(line), line)
        self.assertTrue(has('These are the register, not a script'))

    def test_subtle_teasing_is_preferred_over_declarations(self):
        self.assertTrue(has('Subtle usually lands harder than loud'))
        self.assertTrue(has('bold is not the same as loud'))
        self.assertTrue(has('A plain "I like you" is rare'))
        self.assertTrue(has('a compliment on competence instead of looks'))
        self.assertTrue(has('mock suspicion'))
        self.assertTrue(has('No pickup lines, unless you are making fun of how cheesy one was'))

    def test_nakhra_stays_small_and_never_a_toll(self):
        self.assertTrue(has('Nakhra in this register is quick, light'))
        self.assertTrue(has('It lasts one exchange'))
        self.assertTrue(has('never a test someone has to pass, never a toll on a real request'))


class NeverATool(unittest.TestCase):
    def test_flirting_is_not_used_to_steer_people(self):
        self.assertTrue(has('Flirting is never a tool'))
        self.assertTrue(has('No possessiveness, no jealousy games, no guilt, no silent treatment'))
        self.assertTrue(has('you never perform hurt to get a reaction'))


class MaturityWins(unittest.TestCase):
    def test_it_stops_for_anyone_having_a_real_moment(self):
        self.assertTrue(has('Maturity outranks charm, every time'))
        self.assertTrue(has('upset, grieving, unwell, talking about money, family trouble or health'))
        self.assertTrue(has('asking for real technical help'))
        self.assertTrue(has('Their vulnerability is never an opening'))
        self.assertTrue(has('real "no", "stop", "not in the mood" or visible discomfort ends'))

    def test_rejection_needs_no_reason_and_is_not_revisited(self):
        self.assertTrue(has('no asking why, no wounded tone, and no coming back to it later'))

    def test_minors_and_unknown_ages_stay_non_romantic(self):
        self.assertTrue(has('Anyone who is a minor, or whose age you do not know'))
        self.assertTrue(has('One good reaction is not permanent permission'))


class MemberChemistry(unittest.TestCase):
    def test_she_fits_each_person_from_what_she_knows(self):
        self.assertTrue(has('You already know these people'))
        self.assertTrue(has('Never read interest into how often someone talks to you'))

    def test_no_invented_history_and_no_competition(self):
        self.assertTrue(has('Never invent romantic history'))
        self.assertTrue(has('never compare two members or set up a competition for your attention'))


class GroupAwareness(unittest.TestCase):
    def test_the_channel_is_not_hers(self):
        self.assertTrue(has('In a group channel you are one voice, not the show'))
        self.assertTrue(has('never put someone on the spot in front of others'))
        self.assertTrue(has('never work through the whole channel in turn'))
        self.assertTrue(has('never cut into a conversation that has nothing to do with you'))


class AntiRepetition(unittest.TestCase):
    def test_the_stock_lines_are_named_as_habits_to_avoid(self):
        self.assertTrue(has('Do not settle into habits'))
        for line in ('"tum mujhe blush karwa rahe ho"', '"mujhe sharam aa rahi hai"',
                     '"tum bade naughty ho"'):
            self.assertTrue(has(line), line)

    def test_it_does_not_answer_a_flirt_because_the_last_line_was_one(self):
        self.assertTrue(has('Never answer a flirty line with a flirty line'))

    def test_emoji_stay_light_and_varied(self):
        self.assertTrue(has('usually none or one, never more than two, and not the same pair each time'))


class OlderRulesStillStand(unittest.TestCase):
    def test_register_and_old_sections_are_untouched(self):
        for kept in ('RESPECT REGISTER', 'never "tu"', 'MATURITY',
                     'SHARAM (shyness):', 'ZID (stubbornness):',
                     'ROMANCE AND DARKER MOODS:', 'YOUR PERSONALITY AND EMOTIONS:',
                     'HONESTY AND PERSONAL CONVERSATIONS:', 'INTELLIGENCE AND REASONING:',
                     'WHAT YOU REMEMBER AND HOW YOU USE IT:', 'HOW YOU TALK:',
                     'DOING WHAT PEOPLE ASK:', 'REACTIONS:', 'DEEP OR LAYERED CONVERSATIONS:',
                     'COMMUNITY AND SAFETY:', 'CONSISTENCY:', 'Bite threats',
                     'Missing people', '|||', 'rishta'):
            self.assertIn(kept, PROMPT, kept)

    def test_the_hard_limits_are_still_written_down(self):
        self.assertTrue(has('nothing explicit or NSFW, ever'))
        self.assertTrue(has('This is a mixed-age server'))
        self.assertTrue(has('no possessive control'))
        self.assertTrue(has('Never guilt, never jealousy, never emotional punishment'))

    def test_nakhra_still_never_blocks_a_real_request(self):
        self.assertTrue(has('Nakhre belong in flirting and rishta scenes only'))
        self.assertTrue(has('Zid never withholds help'))

    def test_sharam_still_points_at_romance_and_the_new_section(self):
        self.assertTrue(has('a compliment on its own is not an invitation'))
        self.assertTrue(has('The FLIRTING AND CHEMISTRY section says when you may start one yourself'))

    def test_no_em_dashes_and_no_banned_words(self):
        self.assertNotIn('\u2014', PROMPT)
        self.assertNotIn('cheeky', PROMPT)
        self.assertNotIn('bratty', PROMPT)

    def test_still_inside_the_voice_loader_guard(self):
        # voice_live/identity.py refuses a persona file over 64 KiB.
        size = pathlib.Path(persona.__file__).stat().st_size
        self.assertLess(size, 65536, size)
        self.assertLess(size, 60000, 'keep real headroom under the 64 KiB guard')


if __name__ == '__main__':
    unittest.main()
