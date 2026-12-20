"""Custom emoji meanings (Fazal, 2026-12-20).

He reported that Kristy copies server emojis without knowing them and treats
every one as laughter. The emoji list she gets is names only, so the meanings
live in an owner-editable file that she reads like facts: seeded only where a
name states its meaning plainly, filled with !emoji, listed with !emojis, and
"unknown" for everything else - never assumed to mean laughter.
"""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

import server_emojis as se


def items(*names):
    return [(name, 100000000000000000 + i, False) for i, name in enumerate(names)]


class ObviousNames(unittest.TestCase):
    def test_a_name_that_states_its_meaning_is_seeded(self):
        self.assertEqual(se.obvious_meaning("laugh"), "laughing / finds it funny")
        self.assertEqual(se.obvious_meaning("sad_cat"), "sad")
        self.assertEqual(se.obvious_meaning("heart_red"), "love / affection")
        self.assertEqual(se.obvious_meaning("kekw"), "laughing")
        self.assertEqual(se.obvious_meaning("cryingPepe"), "crying / sad")

    def test_ambiguous_names_stay_empty(self):
        for name in ("catjam", "blob", "pepe", "skull", "dead", "100", "omegalul_no", "nyaon"):
            self.assertIsNone(se.obvious_meaning(name), name)

    def test_two_meanings_in_one_name_is_not_obvious(self):
        self.assertIsNone(se.obvious_meaning("laugh_cry"))
        self.assertIsNone(se.obvious_meaning("angry_love"))


class MeaningsFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._seeded_once = False

    def tearDown(self):
        self._tmp.cleanup()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._seeded_once = False

    def test_first_run_seeds_only_the_obvious_ones(self):
        seeded = se.ensure_seeded(items("laugh", "catjam", "heart_red", "bonk"), self.path)
        self.assertEqual(set(seeded), {"laugh", "heart_red", "bonk"})
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("_help", on_disk)          # hand-editing instructions stay in the file
        self.assertEqual(on_disk["laugh"], "laughing / finds it funny")
        self.assertNotIn("catjam", on_disk)      # left for Fazal on purpose
        self.assertEqual(se.load_meanings(self.path)["bonk"], "bonk / light teasing")

    def test_hand_edit_is_picked_up_without_a_restart(self):
        se.ensure_seeded(items("laugh"), self.path)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        raw["catjam"] = "a cat dancing to music"
        raw["laugh"] = "laughing hard"
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        meanings = se.load_meanings(self.path)
        self.assertEqual(meanings["catjam"], "a cat dancing to music")
        self.assertEqual(meanings["laugh"], "laughing hard")

    def test_a_broken_hand_edit_keeps_the_last_good_copy(self):
        se.ensure_seeded(items("laugh"), self.path)
        self.assertIn("laugh", se.load_meanings(self.path))
        self.path.write_text("{not json", encoding="utf-8")
        self.assertIn("laugh", se.load_meanings(self.path))   # no crash, no wipe

    def test_set_update_remove(self):
        se.ensure_seeded(items("catjam"), self.path)
        status, key = se.set_meaning("catjam", "a cat dancing", self.path)
        self.assertEqual((status, key), ("added", "catjam"))
        self.assertEqual(se.load_meanings(self.path)["catjam"], "a cat dancing")
        status, _ = se.set_meaning("catjam", "a cat vibing", self.path)
        self.assertEqual(status, "updated")
        self.assertEqual(se.load_meanings(self.path)["catjam"], "a cat vibing")
        status, _ = se.set_meaning("catjam", "", self.path)
        self.assertEqual(status, "removed")
        self.assertNotIn("catjam", se.load_meanings(self.path))

    def test_meaning_is_cleaned_and_capped(self):
        se.ensure_seeded(items("catjam"), self.path)
        se.set_meaning(":CatJam:", "  a   cat\ndancing  ", self.path)
        self.assertEqual(se.load_meanings(self.path)["catjam"], "a cat dancing")
        se.set_meaning("long", "x" * 400, self.path)
        self.assertEqual(len(se.load_meanings(self.path)["long"]), se.MAX_MEANING_CHARS)

    def test_remove_of_an_unknown_name_says_nothing_was_removed(self):
        se.ensure_seeded(items("laugh"), self.path)
        status, _ = se.set_meaning("nope", "", self.path)
        self.assertEqual(status, "missing")


class PromptBlock(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        self._saved_path = se.MEANINGS_PATH
        se.MEANINGS_PATH = self.path

    def tearDown(self):
        se.MEANINGS_PATH = self._saved_path
        self._tmp.cleanup()
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None

    def test_meaning_sits_next_to_its_token(self):
        se.store(7, items("laugh", "catjam"))
        se.save_meanings({"laugh": "laughing / finds it funny"}, self.path)
        block = se.prompt_block(7, "laugh")
        laugh_line = [l for l in block.splitlines() if l.startswith("- laugh")][0]
        self.assertIn("laughing / finds it funny", laugh_line)
        catjam_line = [l for l in block.splitlines() if l.startswith("- catjam")][0]
        self.assertNotIn("funny", catjam_line)      # no meaning is invented for it
        self.assertIn("<:catjam:", catjam_line)     # the token is still usable
        self.assertIn("meaning not set", catjam_line)

    def test_unknown_emojis_are_never_called_laughter(self):
        se.store(7, items("catjam", "blob"))
        block = se.prompt_block(7, "catjam bhejo")
        self.assertIn("never assume one means laughter", block)
        self.assertIn("A name is not a meaning", block)
        self.assertIn("when its own name makes the meaning obvious", block)

    def test_known_meanings_come_first(self):
        se.store(7, items("catjam", "laugh"))
        se.save_meanings({"laugh": "laughing / finds it funny"}, self.path)
        block = se.prompt_block(7, "")
        lines = [l for l in block.splitlines() if l.startswith("- ")]
        self.assertTrue(lines[0].startswith("- laugh"), block)

    def test_block_still_fits_the_budget(self):
        se.store(7, [(f"emoji_{i}", 100000000000000000 + i, False) for i in range(200)])
        block = se.prompt_block(7, "emoji_7 bhejo")
        self.assertLessEqual(len(block), se.PROMPT_HARD_CAP)
        self.assertIn("custom emojis hain is server me", block)
        self.assertIn("prefer one of these over a standard emoji", block.lower())


class Commands(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._seeded_once = False
        se.store(7, items("laugh", "catjam", "bonk"))
        se.ensure_seeded(items("laugh", "catjam", "bonk"), self.path)   # what startup does

    def tearDown(self):
        self._tmp.cleanup()
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._seeded_once = False

    def test_parse(self):
        self.assertEqual(se.parse_command("!emojis"), ("emojis", ""))
        self.assertEqual(se.parse_command("!emoji list"), ("emojis", ""))
        self.assertEqual(se.parse_command("!emoji catjam = a cat dancing"),
                         ("emoji", "catjam = a cat dancing"))
        self.assertIsNone(se.parse_command("!facts"))
        self.assertIsNone(se.parse_command("kristy emojis batao"))
        self.assertIsNone(se.parse_command(""))

    def test_set_and_list(self):
        reply = se.handle_command("emoji", "catjam = a cat dancing to music", 7, self.path)
        self.assertIn("catjam", reply)
        self.assertIn("a cat dancing to music", reply)
        listing = se.handle_command("emojis", "", 7, self.path)
        self.assertIn("catjam: a cat dancing to music", listing)
        self.assertIn("laugh: laughing / finds it funny", listing)   # seeded
        self.assertIn("bonk: bonk / light teasing", listing)

    def test_unknown_name_is_refused_with_the_list_hint(self):
        reply = se.handle_command("emoji", "catjamz = typo", 7, self.path)
        self.assertIn("nahi mila", reply)
        self.assertIn("!emojis", reply)
        self.assertNotIn("catjamz", se.load_meanings(self.path))

    def test_usage_when_the_equals_sign_is_missing(self):
        self.assertIn("!emoji name = meaning", se.handle_command("emoji", "catjam", 7, self.path))
        self.assertIn("!emoji name = meaning", se.handle_command("emoji", "", 7, self.path))

    def test_clearing_a_meaning(self):
        se.handle_command("emoji", "catjam = dancing cat", 7, self.path)
        reply = se.handle_command("emoji", "catjam =", 7, self.path)
        self.assertIn("Hata diya", reply)
        self.assertNotIn("catjam", se.load_meanings(self.path))

    def test_dm_has_no_server_emojis(self):
        reply = se.handle_command("emojis", "", None, self.path)
        self.assertIn("server channel", reply)


class ScopedMeanings(unittest.TestCase):
    """A generic name like emoji_9 only means something inside one server."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None

    def tearDown(self):
        self._tmp.cleanup()
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None

    def test_scoped_entry_applies_in_its_server_only(self):
        se.set_meaning("emoji_9", "gun / joking dhamki", self.path, guild_id=111)
        self.assertEqual(se.meanings_for(111, self.path)["emoji_9"], "gun / joking dhamki")
        self.assertNotIn("emoji_9", se.meanings_for(222, self.path))
        self.assertEqual(se.load_meanings(self.path), {"111:emoji_9": "gun / joking dhamki"})

    def test_scoped_entry_wins_over_a_global_one(self):
        se.save_meanings({"emoji_9": "global guess", "111:emoji_9": "this server only"},
                         self.path)
        self.assertEqual(se.meanings_for(111, self.path)["emoji_9"], "this server only")
        self.assertEqual(se.meanings_for(222, self.path)["emoji_9"], "global guess")

    def test_the_server_seeds_land_only_where_they_belong(self):
        items = [("emoji_9", 1, False), ("emoji_5", 2, False), ("laugh", 3, False)]
        added = se.ensure_seeded(items, self.path, guild_id=1438772090130923584)
        self.assertIn("1438772090130923584:emoji_9", added)
        self.assertIn("laugh", added)                      # the name-based seed
        self.assertIn("gun", se.meanings_for(1438772090130923584, self.path)["emoji_9"])
        self.assertIn("dhamki", se.meanings_for(1438772090130923584, self.path)["emoji_9"])
        self.assertNotIn("emoji_9", se.meanings_for(999, self.path))

    def test_a_deleted_seed_never_comes_back(self):
        items = [("emoji_9", 1, False)]
        se.ensure_seeded(items, self.path, guild_id=1438772090130923584)
        se.set_meaning("emoji_9", "", self.path, guild_id=1438772090130923584)
        self.assertNotIn("emoji_9", se.meanings_for(1438772090130923584, self.path))
        added = se.ensure_seeded(items, self.path, guild_id=1438772090130923584)
        self.assertEqual(added, {})                        # remembered as seeded, left deleted
        self.assertNotIn("emoji_9", se.meanings_for(1438772090130923584, self.path))

    def test_a_hand_added_scoped_entry_is_kept(self):
        se.save_meanings({"111:catjam": "a cat dancing"}, self.path)
        se.ensure_seeded([("catjam", 1, False)], self.path, guild_id=111)
        self.assertEqual(se.meanings_for(111, self.path)["catjam"], "a cat dancing")


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


class UnknownUsed(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._image_cache.clear()
        se._image_failed.clear()
        self._saved_path = se.MEANINGS_PATH
        se.MEANINGS_PATH = self.path

    def tearDown(self):
        se.MEANINGS_PATH = self._saved_path
        self._tmp.cleanup()
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._image_cache.clear()
        se._image_failed.clear()

    def test_only_the_unknown_ones_used_here(self):
        se.store(7, [("emoji_9", 900, False), ("emoji_5", 500, False), ("laugh", 100, False)])
        se.save_meanings({"1438772090130923584:emoji_9": "gun", "laugh": "laughing"}, self.path)
        text = "ye dekho <:emoji_9:900> aur <:laugh:100> aur <:emoji_5:500>"
        # in his server the scoped meaning applies, so emoji_9 needs no picture
        self.assertEqual(se.unknown_used(text, 1438772090130923584), [("emoji_5", 500)])
        # in any other server that scoped meaning says nothing about its emoji_9
        self.assertEqual(se.unknown_used(text, 7), [("emoji_9", 900), ("emoji_5", 500)])

    def test_duplicates_and_the_cap(self):
        se.store(7, [])
        text = " ".join(f"<:e{i}:{i}>" for i in range(10)) + " <:e0:0>"
        used = se.unknown_used(text, 7, limit=3)
        self.assertEqual(len(used), 3)
        self.assertEqual(len({eid for _n, eid in used}), 3)

    def test_pictures_are_named_in_order_and_fetched_once(self):
        se.store(7, [])
        calls = []

        async def download(url):
            calls.append(url)
            return b"\x89PNG" + url.encode(), "image/png"

        parts = run(se.image_parts("<:emoji_9:900> aur <:emoji_5:500>", 7, download))
        self.assertEqual(len(calls), 2)
        self.assertIn("emoji_9, emoji_5", parts[0]["text"])
        self.assertIn("Do not assume any of them means laughter", parts[0]["text"])
        self.assertEqual(len(parts[1]["inline_data"]["data"]) > 0, True)
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/png")
        # the second reply reuses the cache
        run(se.image_parts("<:emoji_9:900>", 7, download))
        self.assertEqual(len(calls), 2)

    def test_a_failed_fetch_falls_back_to_nothing(self):
        se.store(7, [])

        async def download(url):
            return None

        self.assertEqual(run(se.image_parts("<:emoji_9:900>", 7, download)), [])

    def test_a_known_emoji_sends_no_picture(self):
        se.store(7, [("emoji_9", 900, False)])
        se.save_meanings({"1438772090130923584:emoji_9": "gun"}, self.path)

        async def download(url):
            raise AssertionError("no fetch for a known emoji")

        self.assertEqual(run(se.image_parts("<:emoji_9:900>", 1438772090130923584, download)), [])

    def test_a_gif_answer_is_refused(self):
        se.store(7, [])

        async def download(url):
            return b"GIF89a", "image/gif"

        self.assertEqual(run(se.image_parts("<:emoji_9:900>", 7, download)), [])


def gemini_says(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


class Labeller(unittest.TestCase):
    """!emojilabel: what the model says the blank emojis show, a few per run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "memory" / "emoji_meanings.json"
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._image_cache.clear()
        se._image_failed.clear()
        self._saved_path = se.MEANINGS_PATH
        se.MEANINGS_PATH = self.path
        self.items = [("emoji_4", 400, False), ("emoji_11", 1100, False),
                      ("emoji_12", 1200, False), ("emoji_9", 900, False)]
        se.store(1438772090130923584, self.items)

    def tearDown(self):
        se.MEANINGS_PATH = self._saved_path
        self._tmp.cleanup()
        se._catalog.clear()
        se._warned.clear()
        se._mean_cache = {}
        se._mean_sig = None
        se._mean_bad_sig = None
        se._image_cache.clear()
        se._image_failed.clear()

    def _download(self):
        async def download(url):
            return b"\x89PNG" + url.encode(), "image/png"
        return download

    def _generate(self, answers):
        calls = []

        async def generate(payload):
            calls.append(payload)
            return gemini_says(answers[min(len(calls) - 1, len(answers) - 1)])

        generate.calls = calls
        return generate

    def test_reads_the_two_lines(self):
        self.assertEqual(se.label_lines("Furina\ncheerful, jab koi khush ho"),
                         ("Furina", "cheerful, jab koi khush ho"))
        self.assertEqual(se.label_lines("Name: Neuvillette\nMeaning: serious/deadpan"),
                         ("Neuvillette", "serious/deadpan"))
        self.assertEqual(se.label_lines("Furina"), ("Furina", ""))

    def test_unsure_answers_are_never_turned_into_a_name(self):
        for text in ("unknown", "Unknown\n-", "I am not sure who this is",
                     "This looks like a smiling character from a game I cannot name", ""):
            self.assertEqual(se.label_lines(text), ("", ""), text)

    def test_labels_a_batch_and_marks_it_auto(self):
        generate = self._generate(["Furina\ncheerful, jab koi khush ho",
                                   "unknown\n-"])
        report = run(se.label_unknown(1438772090130923584, self.items,
                                      self._download(), generate, limit=2))
        self.assertEqual(report["batch"], 2)
        self.assertEqual([k for k, _v in report["labelled"]], ["emoji_4"])
        self.assertEqual(report["unknown"], ["emoji_11"])
        meanings = se.meanings_for(1438772090130923584, self.path)
        self.assertEqual(meanings["emoji_4"], "Furina: cheerful, jab koi khush ho")
        self.assertNotIn("emoji_11", meanings)
        self.assertIn("1438772090130923584:emoji_4", se.load_auto(self.path))
        self.assertEqual(report["left"], 3)          # emoji_11, 12, 9 still blank

    def test_the_second_run_does_not_pay_for_the_unsure_ones_again(self):
        generate = self._generate(["unknown\n-"])
        first = run(se.label_unknown(1438772090130923584, self.items,
                                     self._download(), generate, limit=1))
        self.assertEqual(first["unknown"], ["emoji_4"])
        second = run(se.label_unknown(1438772090130923584, self.items,
                                      self._download(), generate, limit=1))
        self.assertEqual(second["batch"], 1)
        self.assertNotIn("emoji_4", [k for k, _v in second["labelled"]] + second["unknown"])

    def test_retry_tries_them_again(self):
        generate = self._generate(["unknown\n-"])
        run(se.label_unknown(1438772090130923584, self.items, self._download(), generate, limit=1))
        retry = run(se.label_unknown(1438772090130923584, self.items,
                                     self._download(), generate, limit=1, retry=True))
        self.assertEqual(retry["batch"], 1)
        self.assertEqual(retry["unknown"], ["emoji_4"])

    def test_a_known_emoji_is_never_labelled(self):
        se.save_meanings({"1438772090130923584:emoji_9": "gun: mazaak ki dhamki"}, self.path)

        async def generate(payload):
            raise AssertionError("no call for an emoji that already has a meaning")

        report = run(se.label_unknown(1438772090130923584, self.items,
                                      self._download(), generate, limit=5))
        self.assertNotIn("emoji_9", [k for k, _v in report["labelled"]])

    def test_a_failed_call_is_reported_not_invented(self):
        async def download(url):
            return None

        async def generate(payload):
            raise AssertionError("no call without a picture")

        report = run(se.label_unknown(1438772090130923584, self.items, download, generate, limit=2))
        self.assertEqual(report["labelled"], [])
        self.assertEqual(len(report["failed"]), 2)
        self.assertEqual(se.meanings_for(1438772090130923584, self.path), {})

    def test_the_report_says_what_happened(self):
        text = se.format_label_report({"batch": 2, "labelled": [("emoji_4", "Furina: cheerful")],
                                       "unknown": ["emoji_11"], "failed": [], "left": 2})
        self.assertIn("1 emoji label kiye", text)
        self.assertIn("emoji_4 = Furina: cheerful", text)
        self.assertIn("1 identify nahi ho paye", text)
        self.assertIn("Abhi 2 emoji bache hain", text)
        self.assertIn("_auto", text)
        empty = se.format_label_report({"batch": 0})
        self.assertIn("bacha nahi", empty)

    def test_his_own_edit_takes_the_entry_back(self):
        generate = self._generate(["Furina\ncheerful"])
        run(se.label_unknown(1438772090130923584, self.items, self._download(), generate, limit=1))
        self.assertIn("1438772090130923584:emoji_4", se.load_auto(self.path))
        se.set_meaning("emoji_4", "shant/cool, jab koi chill ho", self.path,
                       guild_id=1438772090130923584)
        self.assertNotIn("1438772090130923584:emoji_4", se.load_auto(self.path))
        self.assertEqual(se.meanings_for(1438772090130923584, self.path)["emoji_4"],
                         "shant/cool, jab koi chill ho")

    def test_listing_marks_the_auto_entries(self):
        generate = self._generate(["Furina\ncheerful, jab koi khush ho"])
        run(se.label_unknown(1438772090130923584, self.items, self._download(), generate, limit=1))
        listing = se.handle_command("emojis", "", 1438772090130923584, self.path)
        self.assertIn("emoji_4: Furina: cheerful, jab koi khush ho (auto)", listing)
        self.assertIn("emoji_11: (meaning nahi set)", listing)


if __name__ == "__main__":
    unittest.main()
