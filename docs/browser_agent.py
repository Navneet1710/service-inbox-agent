"""JSON boundary for the review desk. Run in an isolated browser worker."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import run
from policy import redact


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("inbox"), list):
        return "Expected an object containing inbox and open_tickets_export. Download the example for the format."
    inbox = data["inbox"]
    if not 1 <= len(inbox) <= 500:
        return "The inbox must contain between 1 and 500 emails."
    export = data.get("open_tickets_export")
    if not isinstance(export, dict) or not isinstance(export.get("tickets"), list):
        return "Include open_tickets_export with exported_at and a tickets array."
    if len(export["tickets"]) > 5000 or not all(isinstance(t, dict) for t in export["tickets"]):
        return "Provide up to 5,000 ticket records as JSON objects."
    try:
        run.stamp(export.get("exported_at"))
    except (TypeError, ValueError):
        return "Use an ISO timestamp with a UTC offset for open_tickets_export.exported_at."
    ids = set()
    for n, msg in enumerate(inbox, 1):
        if not isinstance(msg, dict) or not all(isinstance(msg.get(k), str)
                                               for k in ("id", "subject", "body", "received")):
            return f"Email {n} needs text fields for id, subject, body and received."
        mid = redact(msg["id"])
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", mid) or mid in ids:
            return f"Email {n} needs a unique ID such as msg-123. Avoid personal numbers."
        ids.add(mid)
        try:
            run.stamp(msg["received"])
        except (TypeError, ValueError):
            return f"Email {n} needs a received timestamp with a UTC offset."
    return None


def evaluate(raw):
    try:
        data = json.loads(raw.lstrip("\ufeff"))
    except (ValueError, RecursionError):
        return json.dumps({"error": "Invalid JSON. Check the file syntax and try again."})
    issue = validate(data)
    if issue:
        return json.dumps({"error": issue})
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        run.process(data, folder)
        with closing(sqlite3.connect(folder / "state.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(r, events=[]) for r in db.execute("SELECT * FROM messages ORDER BY rowid")]
            by_id = {r["id"]: r for r in rows}
            for event in db.execute("SELECT message_id, state, reason FROM transitions ORDER BY seq"):
                by_id[event["message_id"]]["events"].append(
                    {"state": event["state"], "reason": event["reason"]})
            for row in rows:
                if row["route"] != "DRAFT_FOR_APPROVAL":
                    row["draft"] = ""
        return json.dumps({"rows": rows, **{
            name: (folder / name).read_bytes().decode("utf-8")
            for name in ("decisions.csv", "review.md")}})
