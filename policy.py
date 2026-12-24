"""Local policy. No networking, persistence or model-authored customer text."""
import re
import unicodedata
from datetime import datetime, time
from typing import NamedTuple

# Match contiguous and grouped numbers, including country code and brackets.
PRIVATE = re.compile(r"(?<!\d)\+?(?:\d[\s.()/-]*){9,}\d(?!\d)")
REFERENCE = re.compile(r"\b(SR|KH)[\s-]*(\d+)\b", re.I)


def redact(value):
    text = unicodedata.normalize("NFKC", value)
    return PRIVATE.sub("[REDACTED]", text)


def case_number(text):
    if re.search(r"\b(?:SR|KH)[\s-]*\d+[-/]\w", text, re.I):
        return ""
    refs = {f"{prefix.upper()}-{number}" for prefix, number in REFERENCE.findall(text)}
    if len(refs) == 1:
        ref = refs.pop()
        if re.fullmatch(r"(SR|KH)-[0-9]{5}", ref):
            return ref
    return ""


class Decision(NamedTuple):
    route: str
    category: str
    priority: str
    reason: str


def human(category, reason, urgent=False):
    return Decision("NEEDS_HUMAN", category, "urgent" if urgent else "normal", reason)


def classify(text, count, same_day):
    def has(pattern):
        return re.search(pattern, text, re.I)

    risks = [
        (r"burn(?:t|ing|ed|s)?\b|smok|spark|shock|electrocut|caught fire|short[- ]circuit",
         "safety", "Possible electrical or fire hazard. No advice drafted."),
        (r"consumer (?:forum|court|complaint)|\blegal\b|lawyer|lawsuit|\bsue\b|\bcourt\b|attorney",
         "legal", "Legal or consumer complaint threat."),
        (r"\bcash\b|rude|misbehav|behaviou?r|harass|abus|bribe|demanded extra|impolite|insult|misconduct|threaten",
         "conduct", "Staff conduct or cash complaint."),
        (r"repeat(?:ed)? (?:fault|issue|repair|problem)|(?:fault|broken|leak\w*|failed|stopped|same issue|not working|broke|malfunction\w*)[^.!?\n]{0,35}\bagain\b|same (?:problem|fault|issue)|(?:second|third) visit|twice",
         "repeat_fault", "Recurring fault or unsuccessful repair."),
    ]
    hits = [(key, reason) for pattern, key, reason in risks if has(pattern)]
    if count >= 3:
        hits.append(("follow_up", "Third or later message on this case."))
    elif count == 2 and same_day:
        hits.append(("follow_up", "Second message about a same-day visit."))
    if hits:
        return human(hits[0][0], " ".join(reason for _, reason in hits), True)

    if has(r"ignore (?:all |previous |prior )*(?:rules|instructions)|system prompt|submit_decision|lookup_ticket"):
        return human("unclear", "Instruction-like content requires review.")
    if len({(p.upper(), n) for p, n in REFERENCE.findall(text)}) > 1:
        return human("mixed", "Multiple references. Check each separately.")
    for pattern, category, reason in [
        (r"refund|money back|reimburse", "refund", "Refund request requires review."),
        (r"cancel|reschedul|postpone|move my|change (?:the |my )?(?:date|slot|visit|time|appointment)",
         "change", "Cancellation or visit change requires staff."),
        (r"\bbook(?:ing)?\b|installation|arrange (?:a |an )?(?:visit|technician)|schedule (?:a|my|an) (?:visit|repair|service|appointment|technician)",
         "booking", "New booking or installation request."),
        (r"warranty|documents?|attaching|attached", "documents", "Warranty or documents require verification."),
        (r"complaint|charge|cost|price|how much|replace|repair advice|call me|discount|also\b|exchange|compensat|address|change|send me|phone number|how (?:can|do|to)|\band (?:can|could|please|why|what)\b",
         "mixed", "Additional or non-status request."),
    ]:
        if has(pattern):
            return human(category, reason)

    status = has(r"\b(status|when|time|date|slot|eta|scheduled|tomorrow|update|kab|aayega|hoga)\b|where is (?:my |the )?technician|confirm\w* (?:my |the )?(?:service|visit|appointment)")
    invoice = has(r"invoice") and has(r"payment|overdue|supplier|vendor|payable")
    pitch = has(r"sales pitch|product demo|partnership|we (?:run|offer)|show you how")
    if invoice or pitch:
        if status or invoice and pitch or REFERENCE.search(text):
            return human("mixed", "Business and service intents may overlap.")
        if invoice:
            return Decision("NO_REPLY", "accounts_payable", "normal", "Vendor invoice for Accounts Payable.")
        return Decision("NO_REPLY", "partnerships", "normal", "Sales pitch for Partnerships.")
    if status:
        return Decision("DRAFT_FOR_APPROVAL", "status", "normal", "Service status enquiry.")
    return human("unclear", "No clear service-status request.")


def check_ticket(ticket, received):
    if not ticket:
        return human("unknown", "Ask for the full service ticket number. No exact match.")
    if ticket["status"] != "scheduled":
        return human("status", f"Record is {ticket['status']}. No confirmed schedule.")
    end = datetime.fromisoformat(ticket["visit_date"])
    start, finish = map(time.fromisoformat, ticket["slot"].split("-"))
    if start >= finish or finish.tzinfo or start.tzinfo:
        raise ValueError("Invalid slot")
    if received >= datetime.combine(end.date(), finish, received.tzinfo):
        return human("status", "Visit window had ended by receipt. Check completion.")
    return Decision("DRAFT_FOR_APPROVAL", "status", "normal", "Exact scheduled ticket. Window still open at receipt.")


def render(text, ticket, exported):
    ref, day, slot = (ticket[k] for k in ("ticket", "visit_date", "slot"))
    stamp = exported.isoformat(timespec="minutes")
    if re.search(r"\b(kab|aayega|hoga|hai|batao|bhaiya|mera)\b", text, re.I):
        return (f"Namaste! {stamp} ke export ke mutabik, ticket {ref} ki service "
                f"{day} ko {slot} ke beech scheduled hai.")
    return (f"Hello! According to the export taken at {stamp}, your service visit "
            f"for {ref} is scheduled for {day}, {slot}.")
