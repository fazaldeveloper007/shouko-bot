import unittest
import persona


class Register(unittest.TestCase):
    def test_respect_register_and_guardrails_present(self):
        p = persona.SYSTEM_PROMPT
        self.assertIn("RESPECT REGISTER", p)
        self.assertIn('"aap', p)
        self.assertIn("never \"tu\"", p)
        self.assertIn("ONLY for someone who is bothering you on purpose", p)
        self.assertNotIn("bratty", p)
        self.assertNotIn("cheeky", p)
        self.assertIn("Long answers", p)
        for kept in ("Bite threats", "Missing people", "|||", "rishta", "Never pressure someone"):
            self.assertIn(kept, p)


if __name__ == "__main__":
    unittest.main()
