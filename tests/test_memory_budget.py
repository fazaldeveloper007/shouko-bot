"""The diary block in one reply is bounded; nothing is deleted from the store.

Fazal, 2026-12-20: her memory "sahi se kaam nahi kar raha, kuch bhi bol deti hai".
The diary is never pruned (his rule), so a long-running member's notes grew into
thousands of characters in every reply. Selection is now bounded: what the
message points at first, then the newest, inside a count and character budget.
"""
import unittest

import diary


def note(text, ts):
    return {"t": text, "ts": ts}


class MemoryBudgetTests(unittest.TestCase):
    def big_diary(self, count=200):
        facts = [note(f"old note {i} about nothing much " + "x" * 40, 1000 + i) for i in range(count)]
        facts.append(note("mains Hu Tao and loves her build", 10))
        return {"v": 1, "name": "Mayank", "facts": facts, "updated": 1}

    def test_prompt_block_stays_inside_the_budget(self):
        data = self.big_diary()
        block = diary.prompt_block(data, "Mayank", "hu tao ka build batao")
        self.assertLess(len(block), 2400)
        self.assertIn("Hu Tao", block)          # the note the message points at
        self.assertIn("older notes", block)     # and it says more exist

    def test_prompt_block_keeps_every_fact_stored(self):
        data = self.big_diary()
        before = len(data["facts"])
        diary.prompt_block(data, "Mayank", "hello")
        self.assertEqual(len(data["facts"]), before)

    def test_small_diary_is_shown_whole(self):
        data = {"v": 1, "name": "", "facts": [note("plays Genshin on mobile", 5)], "updated": 1}
        block = diary.prompt_block(data, "Junaid", "")
        self.assertIn("plays Genshin on mobile", block)
        self.assertNotIn("older notes", block)

    def test_shared_block_is_bounded_too(self):
        data = self.big_diary()
        block = diary.shared_block(data, "Mayank", 1, 2)
        self.assertLess(len(block), 1200)
        self.assertIn("older notes", block)

    def test_matching_notes_come_first(self):
        facts = [note(f"note {i} " + "y" * 80, 1000 + i) for i in range(40)]
        facts.append(note("his exam is on 24 December", 1))
        block = diary.prompt_block({"v": 1, "name": "", "facts": facts, "updated": 1},
                                   "Mayank", "exam kab hai")
        self.assertIn("24 December", block)


if __name__ == '__main__':
    unittest.main()
