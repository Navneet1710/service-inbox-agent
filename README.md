# Service inbox agent

[Open the interactive review desk](https://navneet1710.github.io/service-inbox-agent/) · [Browse the code](https://github.com/Navneet1710/service-inbox-agent)

The read-only demo shows a saved Python run on 24 synthetic emails. Search by ticket, filter by outcome or inspect the decision history. Run the CLI below to process a new export.

A Python 3.11+ command-line program that drafts scheduled service updates for approval, flags exceptions for a person and files vendor or sales mail without replying. There is no send function. Only the optional Groq reviewer uses the network.

## Run

From the folder containing `run.py`, with Python 3.11 or newer:

```sh
python run.py
python -m unittest -v
```

No packages or API key are needed. The included `client-inbox.json` is a redacted fictional example. Use a separate output folder for a different export:

```sh
python run.py --input other.local.json --out out/other
```

* `out/decisions.csv` contains one row per email, including priority, reason and any **active** draft.
* `out/review.md` puts urgent reviews first. All times use the export's UTC offset.
* `out/state.sqlite3` holds redacted messages, historical drafts and the ordered transition log. A superseded draft stays here only.

## How decisions work

1. Sort by timezone-aware receipt time. Redact phone and Aadhaar digit groups in memory before persistence. Email content never grants permissions. The client brief is ignored.
2. Normalize one SR or KH reference with five digits. A partial, ambiguous or unknown service reference cannot authorize a draft. Only exact matches qualify.
3. Use SQLite transactions per message. An earlier unsent draft becomes SUPERSEDED on any newer message in its case. A second message for a same-day visit and any third or later message require urgent human review. Unidentified messages are kept separate.
4. Local rules flag hazards, repeat faults, legal threats, conduct and cash complaints as urgent. Refunds, changes, bookings, mixed and unclear requests need a person. Vendor invoices go to Accounts Payable and pitches to Partnerships without a reply.
5. Only pure status enquiries for scheduled visits qualify. At or after the slot end, require manual verification. English or Hinglish templates take all dates, the slot and export timestamp from the record. No model text enters the draft.

For an audit, run this in a SQLite client:

```sql
SELECT message_id, state, reason FROM transitions ORDER BY seq;
```

## Optional Groq review

Set `GROQ_API_KEY` and `GROQ_MODEL` in the environment. Choose a model supporting [local tool calling](https://console.groq.com/docs/tool-use/local-tool-calling). Never commit credentials.

```sh
python run.py --llm
```

Only locally eligible status messages reach this step. The payload starts with one redacted email. The model can request its exact scheduled ticket, inspect metadata for earlier messages in that case, and submit a proposed decision. Four calls maximum, one at a time, with a 15-second socket timeout. Responses are validated. Missing credentials, timeouts, invalid calls, scope violations or disagreement block drafting. The reviewer can escalate a candidate, never clear a blocked case.

The two modes use separate databases (`state.sqlite3` and `llm.sqlite3`) and regenerate the same report paths. Use distinct `--out` folders to keep both reports. The first valid tool trace is saved as `tool-trace.json` in the output folder. Model reasons are omitted from traces. The included [example trace](example-trace.json) was recorded with simulated Groq responses. Reproduce it with `python trace_example.py`. No live credentials were available during development.

## Scope and limits

This is a batch prototype. Each output folder represents one immutable export with unique message IDs. Repeating it skips processed IDs. Use a fresh folder for corrections, late arrivals, another inbox or a retry after a failed model run. An unreadable file or unavailable database is a batch error. Bad individual records go to review.

The wording, risk and language checks are heuristics. They can miss unfamiliar phrasing, mixed intents and obfuscated identifiers. Redaction targets numeric phone and Aadhaar patterns only. Other personal information may remain, so review the data before enabling Groq. No attachment processing, live ticket refresh, sender authentication, approval workflow or scheduled delivery is included. Before production, evaluate on labeled multilingual examples, harden privacy checks, and add case ownership and a live ticket recheck before approval.
