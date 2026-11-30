import json, os, tempfile, unittest
from pathlib import Path
import diary


class DiaryEditTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self._old = diary.MEMORY_DIR
        diary.MEMORY_DIR = Path(self.d.name)

    def tearDown(self):
        diary.MEMORY_DIR = self._old
        self.d.cleanup()

    def test_add_replace_remove(self):
        self.assertTrue(diary.add_fact(7, "Mains Furina", (1, 2)))
        diary.add_fact(7, "Likes tea")
        n, saved = diary.replace_fact(7, "furina", "Mains Ganyu")
        self.assertEqual((n, saved), (1, "Mains Ganyu"))
        self.assertEqual(diary.replace_fact(7, "nothing", "x"), (0, ""))
        self.assertEqual(diary.remove_facts(7, "tea"), 1)
        self.assertEqual([f["t"] for f in diary.load(7)["facts"]], ["Mains Ganyu"])
        self.assertEqual(diary.remove_facts(7, "1"), 1)
        self.assertEqual(diary.remove_facts(7, "9"), 0)
        self.assertEqual(diary.list_facts(7), [])

    def test_no_auto_prune(self):
        for i in range(120):
            diary.add_fact(9, f"unique fact number {i} zeta{i}")
        self.assertEqual(len(diary.load(9)["facts"]), 120)

    def test_shared_block_all_channels(self):
        data = {"name": "Rin", "facts": [{"t": "Mains Ganyu", "ts": 1}, {"t": "Likes tea", "ts": 1, "ch": 5, "g": 6}]}
        old = diary.SHARE_ALL
        try:
            diary.SHARE_ALL = True
            blk = diary.shared_block(data, "X", 1, 2)
            self.assertIn("Mains Ganyu", blk); self.assertIn("Likes tea", blk)
            diary.SHARE_ALL = False
            self.assertEqual(diary.shared_block(data, "X", 1, 2), "")
        finally:
            diary.SHARE_ALL = old

    def test_others_parsing_and_attribution(self):
        raw = '{"name":"","facts":[],"others":[{"member":1,"fact":"Mains Ganyu"},{"member":9,"fact":"x"},{"member":"a","fact":"y"}]}'
        self.assertEqual(diary.parse_others(raw, 2), [(0, "Mains Ganyu")])
        self.assertEqual(diary.parse_others("junk", 2), [])
        self.assertEqual(diary.attribute("Mains Ganyu", "Rahul"), "Mains Ganyu (said by Rahul)")
        self.assertLessEqual(len(diary.attribute("z" * 300, "Rahul")), 140)
        p = diary.extraction_prompt(diary.empty_diary(), "A", [("A", "hi")], ["B"])
        self.assertIn("1) B", p)
        self.assertNotIn("others", diary.extraction_prompt(diary.empty_diary(), "A", [("A", "hi")]))

    def test_store_accepts_more_than_40_facts(self):
        from voice_live.member_store import MemberStore
        for i in range(60):
            diary.add_fact(5, f"unique fact number {i} zeta{i}")
        s = MemberStore(diary.MEMORY_DIR)
        gen, mem = s.snapshot(5)
        s.merge_reviewed(5, expected_generation=gen, facts=("brand new thing",), merge=diary.merge)
        self.assertEqual(len(diary.load(5)["facts"]), 61)


if __name__ == "__main__":
    unittest.main()
