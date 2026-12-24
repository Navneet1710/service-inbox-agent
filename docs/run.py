"""Process a finite inbox export and write a review queue. No send path."""
import argparse
import csv
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import model
from policy import case_number, check_ticket, classify, human, redact, render

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(
 id TEXT PRIMARY KEY, received TEXT, case_id TEXT, subject TEXT, body TEXT,
 route TEXT, category TEXT, priority TEXT, reason TEXT, draft TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transitions(
 seq INTEGER PRIMARY KEY, message_id TEXT REFERENCES messages(id),
 state TEXT, reason TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON messages(case_id)
 WHERE route='DRAFT_FOR_APPROVAL';
"""
COLUMNS = "id received case_id route priority category reason draft".split()


def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("Timezone required")
    return dt


def lookup(records, ref):
    matches = [r for r in records if ref and r.get("ticket") == ref]
    if not matches:
        return None
    record, = matches  # duplicates are ambiguous
    ticket = {k: record.get(k) for k in ("ticket", "status", "visit_date", "slot")}
    if not re.fullmatch("[a-z_]{1,40}", ticket["status"]):
        raise ValueError("Invalid status")
    if ticket["status"] == "scheduled":
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", ticket["visit_date"]):
            raise ValueError("Invalid date")
        if not re.fullmatch(r"\d\d:\d\d-\d\d:\d\d", ticket["slot"]):
            raise ValueError("Invalid slot")
    return ticket


def handle(db, raw, export, chat, index):
    fields = ("id", "subject", "body", "received")
    valid = all(isinstance(raw.get(k), str) for k in fields)
    mid, subject, body, received = (redact(raw[k]) if isinstance(raw.get(k), str) else "" for k in fields)
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", mid):
        mid, valid = f"invalid-{index}", False
    text = subject + "\n" + body
    ref = case_number(text)
    if db.execute("SELECT 1 FROM messages WHERE id=?", (mid,)).fetchone():
        return

    def log(state, reason, message=mid):
        db.execute("INSERT INTO transitions(message_id,state,reason) VALUES(?,?,?)",
                   (message, state, reason))

    history = []
    if ref:
        history = [dict(r) for r in db.execute(
            "SELECT received,route,category,priority FROM messages WHERE case_id=? ORDER BY rowid", (ref,))]
        for row in db.execute("SELECT id FROM messages WHERE case_id=? AND route='DRAFT_FOR_APPROVAL'", (ref,)):
            why = f"Replaced by {mid}. Earlier draft retained in history."
            db.execute("UPDATE messages SET route='SUPERSEDED',reason=? WHERE id=?", (why, row["id"]))
            log("SUPERSEDED", why, row["id"])

    db.execute("INSERT INTO messages(id,received,case_id,subject,body) VALUES(?,?,?,?,?)",
               (mid, received, ref, subject, body))
    log("RECEIVED", "Inbox entry accepted.")
    log("REDACTED", "Phone and Aadhaar filter applied before persistence.")
    draft, trace = "", []
    count = len(history) + 1
    decision = classify(text, count, False)
    try:
        if not valid:
            raise ValueError("Incomplete message")
        exported = stamp(export["exported_at"])
        at = stamp(received).astimezone(exported.tzinfo)
        ticket = lookup(export["tickets"], ref) if ref.startswith("SR-") else None
        same_day = bool(ticket and ticket["visit_date"] == at.date().isoformat())
        decision = classify(text, count, same_day)
        log("CLASSIFIED", decision.reason)
        if decision.route == "DRAFT_FOR_APPROVAL":
            decision = check_ticket(ticket, at)
            log("LOOKED_UP", decision.reason)
            if decision.route == "DRAFT_FOR_APPROVAL" and chat:
                email = dict(subject=subject, body=body, case_id=ref, received=received)
                decision = model.review(chat, email, ticket, history, decision, trace)
            if decision.route == "DRAFT_FOR_APPROVAL":
                draft = render(text, ticket, exported)
                log("DRAFTED", "Filled local template from the export.")
                if any(ticket[k] not in draft for k in ("ticket", "visit_date", "slot")):
                    raise ValueError("Missing record facts")
                if check_ticket(ticket, at) != decision:
                    raise ValueError("Eligibility changed")
                log("CHECKED", "Verified reference, visit date, slot and eligibility.")
    except Exception:
        draft = ""
        decision = human("error", "Invalid record, model failure or processing error. Review manually.",
                         decision.priority == "urgent")
    db.execute("UPDATE messages SET route=?,category=?,priority=?,reason=?,draft=? WHERE id=?",
               (*decision, draft, mid))
    log(decision.route, decision.reason)
    if trace:
        return dict(message_id=mid, calls=trace, final_route=decision.route)


def reports(db, out):
    rows = [dict(r) for r in db.execute("""
        SELECT id,received,case_id,route,priority,category,reason,
               CASE WHEN route='DRAFT_FOR_APPROVAL' THEN draft ELSE '' END AS draft
        FROM messages ORDER BY rowid""")]
    with (out / "decisions.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# Inbox review", "", "Urgent first. Drafts require approval. Nothing has been sent.", ""]
    for r in sorted(rows, key=lambda r: r["priority"] != "urgent"):
        lines.extend([f"## {r['id']} | {r['priority']} | {r['route']}", "",
                      f"{r['received']} · {r['case_id'] or 'No verified reference'} · {r['category']}",
                      "", r["reason"], ""])
        if r["draft"]:
            lines.extend(["> " + r["draft"], ""])
    (out / "review.md").write_text("\n".join(lines), encoding="utf-8")


def sort_key(message):
    try:
        return stamp(message["received"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return float("inf")


def process(data, out, chat=None, database="state.sqlite3"):
    out.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(out / database)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        for index, msg in enumerate(sorted(data["inbox"], key=sort_key)):
            with db:
                trace = handle(db, msg if isinstance(msg, dict) else {},
                               data.get("open_tickets_export"), chat, index)
            target = out / "tool-trace.json"
            if trace and not target.exists():
                target.write_text(json.dumps(trace, indent=2), encoding="utf-8")
        reports(db, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="Enable Groq review of eligible requests")
    parser.add_argument("--input", type=Path, default=Path("client-inbox.json"))
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    if args.llm:
        process(data, args.out, model.request, database="llm.sqlite3")
    else:
        process(data, args.out)
    print(f"Review {len(data['inbox'])} messages in {args.out}. Nothing sent.")


if __name__ == "__main__":
    main()
