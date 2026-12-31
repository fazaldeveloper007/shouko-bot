"""Server custom emojis (Fazal, 2026-12-16).

Kristy should know the server's own emojis, prefer them when they fit, and never
let a made-up <:name:id> reach Discord as a broken ":name:". These tests pin the
parsing, the capped prompt list, and the outgoing check.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')
import unittest
from types import SimpleNamespace as S

import server_emojis as se
import bot as bot_mod


GOOD_ID = 111111111111111111
ANIM_ID = 222222222222222222
BAD_ID = 999999999999999999


def emoji(name, eid, animated=False):
    return S(name=name, id=eid, animated=animated)


class Parsing(unittest.TestCase):
    def test_parses_emoji_objects(self):
        items = se.parse_emojis([emoji('kristy_happy', GOOD_ID), emoji('party_parrot', ANIM_ID, True)])
        self.assertEqual(items, [('kristy_happy', GOOD_ID, False), ('party_parrot', ANIM_ID, True)])

    def test_parses_dicts_and_skips_junk(self):
        items = se.parse_emojis([
            {'name': 'ok_hand', 'id': str(GOOD_ID), 'animated': False},
            {'name': None, 'id': 5},
            {'name': 'bad_id', 'id': 'not-a-number'},
            emoji('', GOOD_ID),
            None,
        ])
        self.assertEqual(items, [('ok_hand', GOOD_ID, False)])

    def test_never_raises_on_garbage(self):
        self.assertEqual(se.parse_emojis(None), [])
        self.assertEqual(se.parse_emojis('nope'), [])


class PromptBlock(unittest.TestCase):
    def setUp(self):
        se._catalog.clear()
        se._warned.clear()

    def test_guild_with_no_custom_emojis_has_no_block(self):
        se.store(7, [])
        self.assertEqual(se.prompt_block(7, 'hello'), '')

    def test_unknown_or_unreadable_guild_has_no_block(self):
        self.assertEqual(se.prompt_block(None, 'hello'), '')
        self.assertEqual(se.prompt_block(404, 'hello'), '')
        se.mark_unavailable(8, 'Forbidden')
        self.assertEqual(se.prompt_block(8, 'hello'), '')

    def test_prefers_the_emoji_matching_the_message(self):
        items = [('kristy_happy', GOOD_ID, False), ('sad_pepe', ANIM_ID, True)]
        se.store(7, items)
        block = se.prompt_block(7, 'kristy happy ho rahi hai?')
        lines = [line for line in block.splitlines() if line.startswith('- ')]
        self.assertTrue(lines[0].startswith('- kristy_happy'), block)
        self.assertIn('<:kristy_happy:%d>' % GOOD_ID, block)
        self.assertIn('prefer one of these over a standard emoji', block.lower())

    def test_animated_emoji_uses_the_animated_token(self):
        se.store(7, [('party_parrot', ANIM_ID, True)])
        block = se.prompt_block(7, 'party')
        self.assertIn('<a:party_parrot:%d>' % ANIM_ID, block)

    def test_prompt_list_is_capped(self):
        items = [(f'emoji_{i}', 100000000000000000 + i, False) for i in range(200)]
        se.store(7, items)
        block = se.prompt_block(7, 'emoji_7 bhejo')
        lines = [line for line in block.splitlines() if line.startswith('- ')]
        self.assertLessEqual(len(lines), se.MAX_IN_PROMPT)
        self.assertLessEqual(len(block), se.PROMPT_HARD_CAP)
        self.assertIn('custom emojis hain is server me', block)   # says the rest exist
        self.assertTrue(lines[0].startswith('- emoji_7'), block)  # the relevant one first


class Sanitize(unittest.TestCase):
    def setUp(self):
        se._catalog.clear()
        se._warned.clear()
        se.store(7, [('kristy_happy', GOOD_ID, False), ('party_parrot', ANIM_ID, True)])

    def test_keeps_real_emojis(self):
        text = 'arey <:kristy_happy:%d> mast!' % GOOD_ID
        self.assertEqual(se.sanitize(text, 7), text)

    def test_strips_an_unknown_id(self):
        text = 'lo <:kristy_happy:%d> aur <:made_up:%d> bhi' % (GOOD_ID, BAD_ID)
        cleaned = se.sanitize(text, 7)
        self.assertIn('<:kristy_happy:%d>' % GOOD_ID, cleaned)
        self.assertNotIn('made_up', cleaned)
        self.assertNotIn(str(BAD_ID), cleaned)

    def test_keeps_animated_and_strips_fake_animated(self):
        good = 'yay <a:party_parrot:%d>' % ANIM_ID
        self.assertEqual(se.sanitize(good, 7), good)
        bad = 'yay <a:party_parrot:%d> <a:fake:%d>' % (ANIM_ID, BAD_ID)
        self.assertNotIn('fake', se.sanitize(bad, 7))

    def test_plain_emojis_untouched(self):
        self.assertEqual(se.sanitize('acha 😄👍', 7), 'acha 😄👍')

    def test_unknown_guild_leaves_text_alone(self):
        text = 'lo <:made_up:%d>' % BAD_ID
        self.assertEqual(se.sanitize(text, 404), text)
        se.mark_unavailable(9, 'Forbidden')
        self.assertEqual(se.sanitize(text, 9), text)

    def test_guild_without_emojis_strips_everything_custom(self):
        se.store(10, [])
        self.assertEqual(se.sanitize('lo <:made_up:%d> bhai' % BAD_ID, 10), 'lo bhai')

    def test_repairs_a_token_missing_its_type_colon(self):
        # Fazal's report, 2026-12-31: '<emoji_7:<id>>' reached Discord as text
        self.assertEqual(se.sanitize('arey <kristy_happy:%d> mast!' % GOOD_ID, 7),
                         'arey <:kristy_happy:%d> mast!' % GOOD_ID)

    def test_repaired_token_keeps_the_animated_form(self):
        self.assertEqual(se.sanitize('<party_parrot:%d>' % ANIM_ID, 7),
                         '<a:party_parrot:%d>' % ANIM_ID)

    def test_repaired_token_uses_the_real_name(self):
        self.assertEqual(se.sanitize('<wrong_name:%d>' % GOOD_ID, 7),
                         '<:kristy_happy:%d>' % GOOD_ID)

    def test_drops_a_broken_token_with_an_unknown_id(self):
        self.assertEqual(se.sanitize('lo <made_up:%d> bhai' % BAD_ID, 7), 'lo bhai')

    def test_repairs_a_bare_shortcode(self):
        # Fazal's screenshot, 2026-12-31: the reply ended with ':emoji_44:',
        # no angle brackets and no id, which Discord printed as plain text.
        self.assertEqual(se.sanitize('mast tha :kristy_happy:', 7),
                         'mast tha <:kristy_happy:%d>' % GOOD_ID)

    def test_shortcode_repair_keeps_the_animated_form(self):
        self.assertEqual(se.sanitize(':party_parrot: go', 7),
                         '<a:party_parrot:%d> go' % ANIM_ID)

    def test_shortcode_repair_uses_the_catalogue_name(self):
        self.assertEqual(se.sanitize(':KRISTY_HAPPY:', 7),
                         '<:kristy_happy:%d>' % GOOD_ID)

    def test_unknown_shortcode_is_left_alone(self):
        # Ordinary text between two colons must never be eaten or rebuilt.
        for text in (':not_an_emoji: hi', 'ratio 10:30:45 tha', ':emoji_44: nahi'):
            self.assertEqual(se.sanitize(text, 7), text)

    def test_a_correct_token_is_not_read_as_a_shortcode(self):
        text = '<:kristy_happy:%d> aur <a:party_parrot:%d> mast' % (GOOD_ID, ANIM_ID)
        self.assertEqual(se.sanitize(text, 7), text)
        mixed = '<:kristy_happy:%d> phir :party_parrot:' % GOOD_ID
        self.assertEqual(se.sanitize(mixed, 7),
                         '<:kristy_happy:%d> phir <a:party_parrot:%d>' % (GOOD_ID, ANIM_ID))

    def test_code_is_left_alone(self):
        inline = 'aise likho `:kristy_happy:  double  space` warna'
        self.assertEqual(se.sanitize(inline, 7), inline)
        fence = '```\n:kristy_happy:  x\n```'
        self.assertEqual(se.sanitize(fence, 7), fence)
        mixed = 'lo `:kristy_happy:` aur :party_parrot:'
        self.assertEqual(se.sanitize(mixed, 7),
                         'lo `:kristy_happy:` aur <a:party_parrot:%d>' % ANIM_ID)


class BotWiring(unittest.TestCase):
    def test_bot_uses_the_module(self):
        self.assertIs(bot_mod.server_emojis, se)
        self.assertGreaterEqual(bot_mod.EMOJI_REFRESH_SECONDS, 60)
        self.assertTrue(callable(bot_mod.emoji_refresh_loop))
        self.assertTrue(callable(bot_mod.start_emoji_refresh))


if __name__ == '__main__':
    unittest.main()
