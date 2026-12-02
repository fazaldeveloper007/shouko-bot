import types, unittest
import continuity as C


class Weak(unittest.TestCase):
    def mk(self):
        t = [0.0]
        c = C.Continuity(clock=lambda: t[0], enabled=True)
        return c, t

    def test_directed(self):
        self.assertTrue(C.looks_directed("tum ek second me pura paragraph kaise likh leti ho?"))
        self.assertTrue(C.looks_directed("you are funny!"))
        self.assertFalse(C.looks_directed("lol"))
        self.assertFalse(C.looks_directed(""))

    def test_window(self):
        c, t = self.mk()
        c.note_bot_reply(1, 7, "Sahi hai. Waise data bachakar rakhiyega!")
        self.assertTrue(c.is_weak_continuation(1, 7, "tum kaise likh leti ho?"))
        self.assertFalse(c.is_weak_continuation(1, 7, "tum kaise likh leti ho?"))  # consumed

    def test_guards(self):
        for kw, who, when in (({"mentions_other": True}, 7, 1), ({"has_reference": True}, 7, 1), ({}, 8, 1), ({}, 7, 200)):
            c, t = self.mk()
            c.note_bot_reply(1, 7, "ok!")
            t[0] = when
            self.assertFalse(c.is_weak_continuation(1, who, "tum kaise ho?", **kw), (kw, who, when))
        c, t = self.mk()
        c.note_bot_reply(1, 7, "ok!")
        c.note_interruption(1)  # someone else spoke
        self.assertFalse(c.is_weak_continuation(1, 7, "tum kaise ho?"))
        c, t = self.mk()
        c.note_bot_reply(1, 7, "ok!")
        self.assertFalse(c.is_weak_continuation(1, 7, "lol"))

    def test_question_window_unchanged(self):
        c, t = self.mk()
        c.note_bot_reply(1, 7, "kaisa raha?")
        self.assertTrue(c.is_continuation(1, 7))
        self.assertFalse(c.is_weak_continuation(1, 7, "tum kaise ho?"))


if __name__ == "__main__":
    unittest.main()
