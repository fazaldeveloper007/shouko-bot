import unittest
import server_builder as sb


class PlanExtractTests(unittest.TestCase):
    J = '{"summary": "x", "ops": [{"op": "create_category", "name": "INFO"}]}'

    def test_clean(self):
        self.assertEqual(sb.extract_plan_json("[[do:server plan]]\n" + self.J), self.J)

    def test_fenced_and_trailing_chatter(self):
        r = "[[do:server plan]]\n```json\n" + self.J + "\n```\nlo ye plan ready hai!"
        self.assertEqual(sb.extract_plan_json(r), self.J)

    def test_truncated_is_none(self):
        self.assertIsNone(sb.extract_plan_json("[[do:server plan]]\n" + self.J[:40]))

    def test_not_plan(self):
        self.assertIsNone(sb.extract_plan_json("hello"))
