"""Exercise the --llm entry point offline, replacing only the HTTP transport."""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import run
from test_agent import call, email, proposal, ticket


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sample = dict(inbox=[dict(email("When is SR-50234? Reach me on [REDACTED]."), id="example")],
                      open_tickets_export=dict(exported_at="2031-03-04T07:00:00+05:30", tickets=[ticket()]))
        source = folder / "example.json"
        source.write_text(json.dumps(sample), encoding="utf8")
        calls = [[call("lookup_ticket", ticket_id="SR-50234")],
                 [call("get_case_history", case_id="SR-50234")], [proposal()]]
        args = ["run.py", "--llm", "--input", str(source), "--out", tmp]
        with patch.object(sys, "argv", args), patch("model.request", side_effect=calls):
            run.main()
        trace = json.loads((folder / "tool-trace.json").read_text(encoding="utf8"))
        assert trace["final_route"] == "DRAFT_FOR_APPROVAL" and len(trace["calls"]) == 3
        example = {"source": "Simulated --llm run, mocked Groq responses. No network call.", **trace}
        Path("example-trace.json").write_text(json.dumps(example, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
