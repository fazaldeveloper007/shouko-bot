import unittest
import diary

DAY = 86400


class MoodTests(unittest.TestCase):
    def test_parse_mood_clamps(self):
        self.assertEqual(diary.parse_mood('{"facts":[],"mood":-1}'), -1)
        self.assertEqual(diary.parse_mood('x {"mood": 1} y'), 1)
        for bad in ('{"mood":5}', '{"mood":"1"}', '{"mood":true}', 'junk', None, '{"mood":0}'):
            self.assertEqual(diary.parse_mood(bad), 0)

    def test_apply_and_bounds(self):
        d = {}
        for _ in range(30):
            diary.apply_mood(d, -1, now=1000)
        self.assertEqual(d["mood"], diary.MOOD_MIN)
        diary.apply_mood(d, 7, now=1000)  # model cannot jump by more than 1
        self.assertEqual(d["mood"], diary.MOOD_MIN + 1)

    def test_decay_and_blocks(self):
        d = {"mood": -6, "mood_ts": 1000}
        self.assertIn("sour", diary.mood_block(d, now=1000))
        self.assertEqual(diary.mood_block(d, now=1000 + 3 * diary.MOOD_DECAY_DAYS * DAY), "")
        self.assertIn("fond", diary.mood_block({"mood": 9, "mood_ts": 1000}, now=1000))
        self.assertEqual(diary.mood_block({}), "")

    def test_prompt_and_extraction_prompt(self):
        d = {"name": "", "facts": [{"t": "Likes Furina", "ts": 1}], "mood": -8, "mood_ts": 4102444800}
        self.assertIn("sour", diary.prompt_block(d, "X"))
        self.assertIn('"mood"', diary.extraction_prompt(diary.empty_diary(), "X", [("X", "hi")]))


if __name__ == "__main__":
    unittest.main()
