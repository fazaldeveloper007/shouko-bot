import os, tempfile, unittest
import chaos

NOW = 1_800_000_000.0


class NickTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(chaos.parse_nick_cmd("nick on"), ("opt", True))
        self.assertEqual(chaos.parse_nick_cmd("nick off"), ("opt", False))
        k, v = chaos.parse_nick_cmd("nick <@123> 50/50 victim")
        self.assertEqual((k, v), ("prank", "50/50 Victim"))
        k, v = chaos.parse_nick_cmd("nick <@123> some offensive custom text")
        self.assertIn(v, chaos.PRESET_NICKS)  # never free text
        self.assertIsNone(chaos.parse_nick_cmd("nick hello"))
        self.assertIsNone(chaos.parse_nick_cmd("poll a | b"))

    def _r(self, **kw):
        a = dict(target_is_bot=False, target_is_owner=False, requester_is_target=False, opted_in=True,
                 has_perm=True, hierarchy_ok=True, cooldown_left=0, pending=False, daily_used=0)
        a.update(kw)
        return chaos.nick_block_reason(**a)

    def test_block_reasons(self):
        self.assertIsNone(self._r())
        for kw in ({"target_is_bot": True}, {"target_is_owner": True}, {"opted_in": False},
                   {"has_perm": False}, {"hierarchy_ok": False}, {"pending": True},
                   {"cooldown_left": 5}, {"daily_used": chaos.NICK_DAILY_CAP}):
            self.assertIsNotNone(self._r(**kw), kw)

    def test_store(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "n.json")
            t = [NOW]
            s = chaos.NickStore(p, clock=lambda: t[0])
            self.assertFalse(s.opted_in(1))
            s.set_opt(1, True)
            s.start(5, 1, "Old", "Skill Issue")
            s2 = chaos.NickStore(p, clock=lambda: t[0])  # survives restart
            self.assertTrue(s2.opted_in(1) and s2.is_pending(5, 1))
            self.assertEqual(s2.due(), [])
            t[0] += chaos.NICK_REVERT_SECONDS + 1
            self.assertEqual(len(s2.due()), 1)
            self.assertGreater(s2.cooldown_left(1), 0)
            s2.finish(5, 1)
            self.assertFalse(s2.is_pending(5, 1))
            s2.set_opt(1, False)
            self.assertFalse(s2.opted_in(1))

    def test_corrupt_store(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "n.json")
            open(p, "w").write("{bad")
            self.assertEqual(chaos.NickStore(p).data["optin"], [])


class PollTests(unittest.TestCase):
    def test_parse_poll(self):
        q, o = chaos.parse_poll_cmd("poll Best girl? | Furina | Ayaka | furina")
        self.assertEqual((q, o), ("Best girl?", ["Furina", "Ayaka"]))
        self.assertIsNone(chaos.parse_poll_cmd("poll only one | a"))
        self.assertIsNone(chaos.parse_poll_cmd("poll q | a | b | c | d | e"))
        q, o = chaos.parse_poll_cmd("poll hi @everyone <@1> https://x.y | a | b")
        self.assertNotIn("@everyone", q); self.assertNotIn("<@", q); self.assertNotIn("http", q)

    def test_debate(self):
        r = [(1, "nahi tu galat hai", NOW - 50), (2, "wrong bro", NOW - 40), (1, "kaun better?", NOW - 30),
             (2, "no way", NOW - 20), (1, "bakwas", NOW - 10)]
        self.assertTrue(chaos.looks_like_debate(r, now=NOW))
        self.assertFalse(chaos.looks_like_debate([(1, "nahi", NOW)] * 6, now=NOW))  # monologue
        self.assertFalse(chaos.looks_like_debate(r[:3], now=NOW))
        self.assertFalse(chaos.looks_like_debate(r, now=NOW + 1000))  # stale

    def test_gate(self):
        t = [NOW]
        g = chaos.PollGate(clock=lambda: t[0], rng=lambda: 0.0)
        self.assertTrue(g.auto_ok(1)); self.assertFalse(g.auto_ok(1))
        t[0] += chaos.POLL_AUTO_COOLDOWN + 1
        self.assertTrue(g.auto_ok(1))
        t[0] += chaos.POLL_AUTO_COOLDOWN + 1
        self.assertTrue(g.auto_ok(1))
        t[0] += chaos.POLL_AUTO_COOLDOWN + 1
        self.assertFalse(g.auto_ok(1))  # daily cap
        self.assertTrue(g.manual_ok(9)); self.assertFalse(g.manual_ok(9))

    def test_poll_json(self):
        self.assertEqual(chaos.parse_poll_json('x {"question":"Q?","options":["a","b"]}'), ("Q?", ["a", "b"]))
        self.assertIsNone(chaos.parse_poll_json('{"question":"Q","options":["a"]}'))
        self.assertIsNone(chaos.parse_poll_json("junk"))


class VcTests(unittest.TestCase):
    def test_cmd_and_clean(self):
        self.assertTrue(chaos.VC_CMD_RE.match("vc dropin"))
        self.assertTrue(chaos.VC_CMD_RE.match("vc drop in"))
        self.assertIsNone(chaos.VC_CMD_RE.match("vc me aa"))  # music summon stays untouched
        s = chaos.clean_vc_line('hi <@1> @everyone *bold* \U0001f600 chal bhai! https://x.y')
        self.assertNotIn("<@", s); self.assertNotIn("@", s); self.assertNotIn("http", s); self.assertNotIn("*", s)
        self.assertLessEqual(len(chaos.clean_vc_line("a " * 300)), chaos.VC_MAX_CHARS)

    def test_deps_report_is_list(self):
        self.assertIsInstance(chaos.vc_deps_missing(), list)


if __name__ == "__main__":
    unittest.main()
