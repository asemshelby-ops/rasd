"""The ministry ticket path: the plain rules (no AI, no database).

A ministry ticket covers several hospitality centres. Each centre has a number of
pilgrims (N) and a count resolved so far (X). The rules here check what the
operator types, and work out the closure and shortfall percentages.

    rows = parse_rows([("101", "120", ""), ...], ticket_deadline)
    closure(40, 120)  ->  (33.3, 66.7)

SIMULATED: nothing here talks to a ministry system.
"""

import re
from dataclasses import dataclass
from datetime import datetime

from rasd.privacy import redact
from rasd.text import to_western_digits

# An app-only case type: never in rasd/schema.TYPES (that list is the model's and the benchmark's).
TICKET_TYPE = "ministry_ticket"
KINDS = ("housing_confirmation", "departure_request", "other")
SHORTFALL_REASONS = ("in_hospital", "did_not_arrive", "already_departed", "other")
MAX_NOTE = 200
ROWS = 12  # rows in the operator's form
MAX_CENTRE = 9999
MAX_COUNT = 10000

_TICKET_NUMBER = re.compile(r"[A-Za-zء-ي0-9/\-]{1,30}")


class TicketError(ValueError):
    """What the operator typed breaks a rule. code is a key of app.copy.TICKET_ERRORS."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class CentreRow:
    centre: int
    total: int
    deadline: datetime


def _whole(text: str) -> int | None:
    text = to_western_digits(text).strip()
    return int(text) if text.isascii() and text.isdigit() else None


def parse_deadline(text: str) -> datetime:
    """A time as the browser's date-and-time box sends it ("2026-12-23T16:00")."""
    try:
        return datetime.fromisoformat(to_western_digits(text).strip())
    except ValueError:
        raise TicketError("bad_deadline") from None


def parse_number(text: str) -> str:
    """The ministry's ticket number: letters, digits, "-" and "/", at most 30 characters."""
    number = to_western_digits(text).strip()
    if not _TICKET_NUMBER.fullmatch(number):
        raise TicketError("bad_number")
    return number


def parse_rows(rows: list[tuple[str, str, str]], ticket_deadline: datetime) -> list[CentreRow]:
    """The form's rows (centre, count, own deadline or "") as centres. Empty rows are ignored."""
    centres = []
    for centre_text, count_text, deadline_text in rows:
        if not (centre_text.strip() or count_text.strip() or deadline_text.strip()):
            continue
        centre, total = _whole(centre_text), _whole(count_text)
        if centre is None or not 1 <= centre <= MAX_CENTRE:
            raise TicketError("bad_centre")
        if total is None or not 1 <= total <= MAX_COUNT:
            raise TicketError("bad_count")
        if any(known.centre == centre for known in centres):
            raise TicketError("duplicate_centre")
        deadline = parse_deadline(deadline_text) if deadline_text.strip() else ticket_deadline
        if deadline > ticket_deadline:
            raise TicketError("row_after_ticket")
        centres.append(CentreRow(centre, total, deadline))
    if not centres:
        raise TicketError("no_rows")
    return centres


def parse_resolved(text: str) -> int:
    """X, the pilgrims resolved so far, as typed: a whole number. The store refuses one above N."""
    resolved = _whole(text)
    if resolved is None:
        raise TicketError("bad_resolved")
    return resolved


def closure(resolved: int, total: int) -> tuple[float, float]:
    """(closure %, shortfall %). Closure is rounded DOWN to one decimal, so it never says 100% too early;
    shortfall is the rest. 199 of 200 is (99.5, 0.5)."""
    tenths = resolved * 1000 // total
    return tenths / 10, (1000 - tenths) / 10


def overall(pairs: list[tuple[int, int]]) -> tuple[float, float]:
    """The whole ticket, weighted by pilgrims: all resolved over all pilgrims. pairs: (resolved, total)."""
    return closure(sum(resolved for resolved, _ in pairs), sum(total for _, total in pairs))


def clean_note(text: str, required: bool = False) -> str:
    """A short note, with any long run of digits (a phone, an ID) masked before it is kept."""
    note = text.strip()
    if len(note) > MAX_NOTE:
        raise TicketError("note_too_long")
    if required and not note:
        raise TicketError("note_needed")
    return redact(note)[0] if note else ""


def check_shortfall(reason: str, note: str) -> str:
    """A justified shortfall needs a reason from the fixed list; "other" needs a note. Returns the clean note."""
    if reason not in SHORTFALL_REASONS:
        raise TicketError("bad_reason")
    return clean_note(note, required=reason == "other")
