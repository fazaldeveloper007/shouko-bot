import datetime, tempfile, os, unittest
import presence_roast as pr

IST = pr.IST


class RoastTests(unittest.TestCase):
    def test_classify(self):
        night = datetime.datetime(2026, 12, 1, 2, 0, tzinfo=IST)
        day = datetime.datetime(2026, 12, 1, 15, 0, tzinfo=IST)
        self.assertEqual(pr.classify(["Genshin Impact"], None, day), ("game", "Genshin Impact"))
        self.assertEqual(pr.classify(["VALORANT"], None, day)[0], "game")
        self.assertIsNone(pr.classify(["Chrome"], None, day))
        self.assertEqual(pr.classify([], "Sad song", night), ("spotify", "Sad song"))
        self.assertIsNone(pr.classify([], "Sad song", day))

    def test_gates(self):
        with tempfile.TemporaryDirectory() as d:
            t = [1_800_000_000.0]
            r = pr.Roaster(os.path.join(d, "s.json"), rng=lambda: 0.0, clock=lambda: t[0])
            self.assertTrue(r.should_roast(1))
            self.assertFalse(r.should_roast(1))        # per-user cooldown
            t[0] += pr.USER_COOLDOWN + 1
            self.assertTrue(r.should_roast(1))
            r.set_opt(2, True)
            self.assertFalse(r.should_roast(2))        # opted out
            r.set_opt(2, False)
            self.assertTrue(r.should_roast(2))
            r2 = pr.Roaster(os.path.join(d, "s.json"), rng=lambda: 0.99, clock=lambda: t[0])
            self.assertFalse(r2.should_roast(3))       # probability gate
            r3 = pr.Roaster(os.path.join(d, "s.json"), rng=lambda: 0.0, clock=lambda: t[0])
            for u in range(10, 10 + pr.DAILY_CAP + 2):
                r3.should_roast(u)
            self.assertLessEqual(r3.state["count"], pr.DAILY_CAP)

    def test_prompt_and_clean(self):
        p = pr.build_prompt("game", "A<@1>\nB", "x\ny")
        self.assertNotIn("<@", p)
        self.assertIn("\nNAME:", p)
        self.assertEqual(pr.clean_line('"go sleep <@123> @everyone"'), "go sleep")
        self.assertTrue(pr.OPT_RE.match("roast off"))


if __name__ == "__main__":
    unittest.main()
