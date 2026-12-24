"""The browser bridge must run exactly the same batch as the CLI."""
import json
import tempfile
import unittest
from pathlib import Path

import run
from docs.browser_agent import evaluate


def fixture():
    return {
        "inbox": [{"id":"t1", "subject":"Which time?", "body":"Visit time SR-72931?",
                   "received":"2031-08-04T13:01:00+05:30"}],
        "open_tickets_export": {
            "exported_at":"2031-08-04T08:00:00+05:30",
            "tickets":[{"ticket":"SR-72931", "status":"scheduled",
                        "visit_date":"2031-08-05","slot":"16:00-17:00"}]}}


class BrowserTests(unittest.TestCase):
    def test_matches_cli(self):
        raw = Path("client-inbox.json").read_text(encoding="utf-8")
        result = json.loads(evaluate(raw))
        with tempfile.TemporaryDirectory() as tmp:
            run.process(json.loads(raw), Path(tmp))
            for file in ("decisions.csv", "review.md"):
                self.assertEqual(result[file], (Path(tmp) / file).read_bytes().decode())
        self.assertEqual(len(result["rows"]), len(json.loads(raw)["inbox"]))
        for row in result["rows"]:
            self.assertEqual(row["events"][-1]["state"], row["route"])
            if row["route"] != "DRAFT_FOR_APPROVAL":
                self.assertEqual(row["draft"], "")

    def test_fresh_run(self):
        data = fixture()
        first = json.loads(evaluate(json.dumps(data)))
        self.assertIn("16:00-17:00", first["rows"][0]["draft"])
        data["inbox"][0]["body"] = "SR-72931 sparked while in use."
        second = json.loads(evaluate(json.dumps(data)))
        self.assertEqual(second["rows"][0]["priority"], "urgent")
        self.assertNotIn("16:00-17:00", str(second))

    def test_redacted_view(self):
        data = fixture()
        number = "3245" + " 1298" + " 4567"
        data["inbox"][0]["body"] += " Aadhaar " + number
        result = evaluate(json.dumps(data))
        self.assertNotIn(number, result)
        self.assertIn("[REDACTED]", result)

    def test_invalid(self):
        data = fixture()
        data["inbox"] *= 2
        for raw in ("{", "[]", "{}", json.dumps(data), '{"inbox":[]}'):
            self.assertIn("error", json.loads(evaluate(raw)))

    def test_browser_code_matches_root(self):
        for name in ("run.py", "policy.py", "model.py"):
            self.assertEqual(Path(name).read_text(encoding="utf-8"),
                             (Path("docs")/name).read_text(encoding="utf-8"))
