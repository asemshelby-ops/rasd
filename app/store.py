"""Where the pages keep reports and cases: one SQLite file.

What is in it:
  reports          every message that came in, with the engine's reading of it
  cases            what the board shows; a case holds one or more reports
  events           the log: who did what to a case, and when
  private_numbers  passport and visa numbers. Nothing reads this table for a page.
  notifications    simulated notifications shown on the board
  tickets, ticket_centres, centre_updates, centre_shortfalls
                   the ministry ticket path (SIMULATED): one case per hospitality centre

Merging uses the tested rules in rasd/incidents.py; nothing is decided here.
"""

import hmac
import json
import secrets
import sqlite3
import threading
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path

from app import copy
from rasd.askback import answer, ask_back
from rasd.cases import replacement_request
from rasd.display import screen_label
from rasd.incidents import Incident, add_report, can_merge, close_incident
from rasd.privacy import PrivateNumbers
from rasd.routing import ACKNOWLEDGE_MINUTES, DEADLINE_MINUTES, HOTELS, OWNER_BY_TYPE, TICKET_PRIORITY
from rasd.schema import URGENCIES
from rasd.tickets import KINDS, TICKET_TYPE, CentreRow, TicketError, check_shortfall, clean_note, closure
from rasd.understand import Understanding

TABLES = """
create table if not exists reports (
    id integer primary key, case_id integer, received_at text, reporting_hotel text,
    source text, safe_text text, report text);
create table if not exists cases (
    id integer primary key, incident text, pilgrim_name text, photo_attached integer default 0,
    waiting integer default 0, acknowledged_at text, acknowledged_by text, identified text, replacement text);
create table if not exists events (id integer primary key, case_id integer, at text, who text, what text);
create table if not exists private_numbers (
    id integer primary key, report_id integer, case_id integer, kind text, value text);
create table if not exists notifications (id integer primary key, case_id integer, at text, text text);
create table if not exists settings (name text primary key, value text);
create table if not exists steps (
    case_id integer, step text, at text, who text, skipped integer default 0, primary key (case_id, step));
create table if not exists tickets (id integer primary key, number text, kind text, deadline text, created_at text, created_by text);
create table if not exists ticket_centres (case_id integer primary key, ticket_id integer, centre integer, total integer, deadline text);
create table if not exists centre_updates (id integer primary key, case_id integer, at text, who text, resolved integer, note text);
create table if not exists centre_shortfalls (case_id integer primary key, at text, who text, reason text, note text, short integer);
"""

# One row per centre case: its ticket, its pilgrims, X (the latest update, 0 before any) and its justified shortfall.
_CENTRES = """
select c.case_id, c.ticket_id, c.centre, c.total, c.deadline, t.number, t.kind,
    coalesce((select u.resolved from centre_updates u where u.case_id = c.case_id order by u.id desc limit 1), 0) as resolved,
    s.short, s.reason, s.note as short_note, s.who as short_who, s.at as short_at
from ticket_centres c join tickets t on t.id = c.ticket_id left join centre_shortfalls s on s.case_id = c.case_id
"""

# How a report reached us. "saved" is a voice note the operator sent from the saved scene files.
SAVED_SOURCE = "saved"


class CaseClosed(Exception):
    pass


class NoSuchCase(Exception):
    pass


class NothingToAnswer(Exception):
    pass


def _report_to_json(report: Understanding) -> str:
    return json.dumps(asdict(report), ensure_ascii=False)


def _report_from_json(text: str) -> Understanding:
    fields = json.loads(text)
    for name in ("reasons", "risks", "risk_words"):
        fields[name] = tuple(fields[name])
    return Understanding(**fields)


def _screen_hotel(hotel: str | None) -> str | None:
    """A hotel as the big screen may show it. A name that is not in the team's list is words
    from a message (it could be a person's name), so the screen only says that it is not listed."""
    return hotel if hotel is None or hotel in HOTELS else copy.UNLISTED_HOTEL


def _steps_view(reached: dict[str, str], skipped: set[str] = frozenset()) -> list[dict]:
    """The four steps with their state. reached: step -> when it happened. skipped: steps the case went past.

    The furthest step reached is the current one. A step is "done" only when it really happened;
    one the case went past without it happening is "skipped", with no time.
    """
    keys = list(copy.STEPS)
    current = max((keys.index(step) for step in reached), default=0)

    def state(index: int, key: str) -> str:
        if index == current:
            return "current"
        if index > current:
            return "todo"
        return "done" if key in reached and key not in skipped else "skipped"

    return [
        {"key": key, "label": copy.STEPS[key], "state": state(index, key), "at": reached.get(key)}
        for index, key in enumerate(keys)
    ]


def _incident_to_json(incident: Incident) -> str:
    fields = asdict(incident)
    for name in ("first_at", "last_at", "closed_at"):
        fields[name] = fields[name].isoformat() if fields[name] else None
    return json.dumps(fields, ensure_ascii=False)


def _incident_from_json(text: str) -> Incident:
    fields = json.loads(text)
    for name in ("first_at", "last_at", "closed_at"):
        fields[name] = datetime.fromisoformat(fields[name]) if fields[name] else None
    return Incident(**fields)


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(TABLES)
        if "language" not in [row["name"] for row in self.db.execute("pragma table_info(reports)")]:
            self.db.execute("alter table reports add column language text")  # a file made before the design pass
        if "skipped" not in [row["name"] for row in self.db.execute("pragma table_info(steps)")]:
            self.db.execute("alter table steps add column skipped integer default 0")  # a file made before skipped steps
        if "token" not in [row["name"] for row in self.db.execute("pragma table_info(reports)")]:
            self.db.execute("alter table reports add column token text")  # a file made before sender tokens
        if "waiting_before_card" not in [row["name"] for row in self.db.execute("pragma table_info(cases)")]:
            self.db.execute("alter table cases add column waiting_before_card integer")  # a file made before this
        self.lock = threading.Lock()  # the pages are served from several threads
        if not self.setting("demo_session", ""):
            self.set_setting("demo_session", secrets.token_hex(8))

    # --- settings and clearing ------------------------------------------------------------

    def setting(self, name: str, default: str) -> str:
        with self.lock:
            row = self.db.execute("select value from settings where name = ?", (name,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, name: str, value: str) -> None:
        with self.lock, self.db:
            self.db.execute("insert or replace into settings (name, value) values (?, ?)", (name, value))

    def clear(self) -> None:
        """Empties the board between two demos. Settings (the live or replay mode) stay.

        A new demo session starts: a phone page that sees another session drops what it saved (decision 129).
        """
        with self.lock, self.db:
            for table in ("reports", "cases", "events", "private_numbers", "notifications", "steps",
                          "tickets", "ticket_centres", "centre_updates", "centre_shortfalls"):
                self.db.execute(f"delete from {table}")
            self.db.execute(
                "insert or replace into settings (name, value) values ('demo_session', ?)", (secrets.token_hex(8),)
            )

    def open_lost_pilgrim_case(self) -> int | None:
        """The latest lost-pilgrim case that is still open, for the operator's card step."""
        with self.lock:
            rows = self.db.execute("select id, incident from cases order by id desc").fetchall()
        for row in rows:
            incident = _incident_from_json(row["incident"])
            if incident.type == "lost_pilgrim" and incident.closed_at is None:
                return row["id"]
        return None

    # --- reports coming in ---------------------------------------------------------------

    def add_report(
        self,
        report: Understanding,
        received_at: datetime,
        reporting_hotel: str | None,
        source: str,
        safe_text: str,
        private: PrivateNumbers = PrivateNumbers(),
        language: str | None = None,
    ) -> tuple[int, int | None, bool]:
        """Saves a report and puts it in a case. Returns (report id, case id or None, joined an existing case)."""
        with self.lock, self.db:
            report_id = self.db.execute(
                "insert into reports (received_at, reporting_hotel, source, safe_text, report, language) values (?, ?, ?, ?, ?, ?)",
                # The words of a message that is not a report are not kept: only that it came.
                (received_at.isoformat(), reporting_hotel, source, safe_text if report.is_report else "", _report_to_json(report), language),
            ).lastrowid
            if not report.is_report:
                return report_id, None, False

            rows = self.db.execute("select id, incident from cases order by id").fetchall()
            incidents = [_incident_from_json(row["incident"]) for row in rows]
            incident = add_report(incidents, report_id, received_at, report)
            position = next((i for i, known in enumerate(incidents[: len(rows)]) if known is incident), None)
            joined = position is not None
            if joined:
                case_id = rows[position]["id"]
                self.db.execute("update cases set incident = ? where id = ?", (_incident_to_json(incident), case_id))
            else:
                case_id = self.db.execute(
                    "insert into cases (incident, waiting) values (?, ?)",
                    (_incident_to_json(incident), int(report.needs_confirmation)),
                ).lastrowid
            self.db.execute("update reports set case_id = ? where id = ?", (case_id, report_id))
            if not joined:
                self._step(case_id, "received", received_at, "sender")
                if not report.needs_confirmation:  # nothing to confirm: Rasd assigns it to its owner at once
                    self._step(case_id, "assigned", received_at, "rasd")
            self._absorb(case_id, report, received_at)
            for kind in ("passport", "visa", "other"):
                for value in getattr(private, kind):
                    self.db.execute(
                        "insert into private_numbers (report_id, case_id, kind, value) values (?, ?, ?, ?)",
                        (report_id, case_id, kind, value),
                    )
            self._log(case_id, received_at, source, "reported")
            return report_id, case_id, joined

    def give_token(self, report_id: int) -> str:
        """A random token for the phone that sent this report: only that phone may answer it or send its card."""
        token = secrets.token_urlsafe(24)
        with self.lock, self.db:
            self.db.execute("update reports set token = ? where id = ?", (token, report_id))
        return token

    def token_is_for_report(self, report_id: int, token: str) -> bool:
        with self.lock:
            row = self.db.execute("select token from reports where id = ?", (report_id,)).fetchone()
        return bool(token and row and row["token"]) and hmac.compare_digest(row["token"], token)

    def token_is_for_case(self, case_id: int, token: str) -> bool:
        """True if the token belongs to one of the reports in this case."""
        with self.lock:
            rows = self.db.execute("select token from reports where case_id = ? and token is not null", (case_id,)).fetchall()
        return bool(token) and any(hmac.compare_digest(row["token"], token) for row in rows)

    def _absorb(self, case_id: int, report: Understanding, at: datetime) -> None:
        """Takes into the case what a report adds to it: a name, a photo, a replacement request."""
        case = self.db.execute("select * from cases where id = ?", (case_id,)).fetchone()
        if report.pilgrim_name and not case["pilgrim_name"]:
            self.db.execute("update cases set pilgrim_name = ? where id = ?", (report.pilgrim_name, case_id))
        if report.photo_attached:
            self.db.execute("update cases set photo_attached = 1 where id = ?", (case_id,))
        request = replacement_request(report, at)
        if request and not case["replacement"]:
            saved = {
                "hotel": request.hotel,
                "room": request.room,
                "reported_at": request.reported_at.isoformat(),
                "due_at": request.due_at.isoformat(),
                "missing": list(request.missing),
            }
            self.db.execute("update cases set replacement = ? where id = ?", (json.dumps(saved, ensure_ascii=False), case_id))

    def _step(self, case_id: int, step: str, at: datetime, who: str, skipped: bool = False) -> None:
        """Records that a case reached a step (copy.STEPS), when, and who did it. The first time counts.

        skipped=True records the opposite: the case went past this step WITHOUT it happening.
        The record is evidence, so a skipped step is stored as skipped and never as done.
        """
        self.db.execute(
            "insert or ignore into steps (case_id, step, at, who, skipped) values (?, ?, ?, ?, ?)",
            (case_id, step, at.isoformat(timespec="seconds"), who, int(skipped)),
        )

    def step_record(self, case_id: int) -> list[dict]:
        """The history of a case's steps, in order. A step that happened has its time and who did it.
        A step that was skipped says so, with no time and no name of its own: only when that was noted."""
        with self.lock:
            rows = self.db.execute("select step, at, who, skipped from steps where case_id = ?", (case_id,)).fetchall()
        names = {"sender": copy.STEP_BY_SENDER, "rasd": copy.STEP_BY_RASD}
        found = {}
        for row in rows:
            if row["skipped"]:
                found[row["step"]] = {"step": row["step"], "at": None, "who": None, "skipped": True, "noted_at": row["at"]}
            else:
                found[row["step"]] = {"step": row["step"], "at": row["at"], "who": names.get(row["who"], row["who"]), "skipped": False}
        return [found[step] for step in copy.STEPS if step in found]

    def steps(self, case_id: int) -> list[dict]:
        """The four steps of a case as the board and the sender see them: done, current, to come or
        skipped, and when each was reached. No names: who did a step is in step_record()."""
        record = self.step_record(case_id)
        reached = {entry["step"]: entry["at"] for entry in record if not entry["skipped"]}
        return _steps_view(reached, {entry["step"] for entry in record if entry["skipped"]})

    def report_status(self, report_id: int) -> tuple[int, list[dict]] | None:
        """For the sender: the case their report belongs to NOW (also after a merge), and its steps."""
        with self.lock:
            row = self.db.execute("select case_id from reports where id = ?", (report_id,)).fetchone()
        if row is None or row["case_id"] is None:
            return None
        return row["case_id"], self.steps(row["case_id"])

    def _log(self, case_id: int, at: datetime, who: str, what: str) -> None:
        self.db.execute(
            "insert into events (case_id, at, who, what) values (?, ?, ?, ?)", (case_id, at.isoformat(), who, what)
        )

    def report(self, report_id: int) -> tuple[Understanding, int | None]:
        row = self.db.execute("select report, case_id from reports where id = ?", (report_id,)).fetchone()
        if row is None:
            raise NoSuchCase
        return _report_from_json(row["report"]), row["case_id"]

    def _join_open_case(self, case_id: int, report_id: int, report: Understanding) -> int | None:
        """Runs the duplicate check again for a report that is a case of its own, against the other cases.

        When the tested merge rules (rasd/incidents.py) put it into another open case, the report
        moves there with everything that belongs to it, its own card is removed, and that case's
        id is returned. Otherwise nothing changes and None is returned. The merge window is
        counted from when the report was SENT, not from now.
        """
        sent_at = datetime.fromisoformat(
            self.db.execute("select received_at from reports where id = ?", (report_id,)).fetchone()["received_at"]
        )
        rows = self.db.execute("select id, incident from cases where id != ? order by id", (case_id,)).fetchall()
        others = [_incident_from_json(row["incident"]) for row in rows]
        landed = add_report(others, report_id, sent_at, report)
        position = next((i for i, known in enumerate(others[: len(rows)]) if known is landed), None)
        if position is None:
            return None
        target = rows[position]["id"]
        self.db.execute("update cases set incident = ? where id = ?", (_incident_to_json(landed), target))
        for table in ("reports", "private_numbers", "events", "notifications"):
            column = "id" if table == "reports" else "case_id"
            value = report_id if table == "reports" else case_id
            self.db.execute(f"update {table} set case_id = ? where {column} = ?", (target, value))
        self.db.execute("delete from cases where id = ?", (case_id,))
        self.db.execute("delete from steps where case_id = ?", (case_id,))  # the removed card's steps go with it
        return target

    def answer_question(self, report_id: int, reply: str, at: datetime) -> tuple[Understanding, int | None, bool]:
        """The sender's reply fills the same report. Raises NothingToAnswer when no question is open.

        Returns (the report, its case, whether the reply made it join another open case).
        """
        with self.lock, self.db:
            report, case_id = self.report(report_id)
            question = ask_back(report)
            if question is None:
                raise NothingToAnswer
            if case_id is not None and self._incident(case_id).closed_at is not None:
                raise CaseClosed  # a closed case takes nothing more: its record is evidence
            completed = answer(report, question, reply)
            joined = False
            self.db.execute("update reports set report = ? where id = ?", (_report_to_json(completed), report_id))
            if case_id is not None:
                row = self.db.execute("select incident from cases where id = ?", (case_id,)).fetchone()
                incident = _incident_from_json(row["incident"])
                if incident.report_ids == [report_id]:  # the case is this one report: it follows the report
                    incident = replace(
                        incident,
                        type=completed.type,
                        hotel=completed.hotel,
                        loc_kind=completed.loc_kind,
                        loc_number=completed.loc_number,
                        urgency=completed.urgency,
                        pilgrim_name=completed.pilgrim_name or incident.pilgrim_name,
                        stays_alone=not can_merge(completed),
                    )
                    self.db.execute(  # the answer decides the wait; a card read later must not undo it (decision 130)
                        "update cases set incident = ?, waiting = ?, waiting_before_card = null where id = ?",
                        (_incident_to_json(incident), int(completed.needs_confirmation), case_id),
                    )
                # Any answer that fills in the hotel, the room, the floor or the type may make the
                # report a duplicate of an open case, so the duplicate check runs again (owner's
                # decision). A reply that only gives a name changes none of these and does not run it.
                def what_merging_looks_at(r: Understanding) -> tuple:
                    return (r.type, r.hotel, r.loc_kind, r.loc_number)

                changed = what_merging_looks_at(completed) != what_merging_looks_at(report)
                if changed and incident.report_ids == [report_id]:
                    target = self._join_open_case(case_id, report_id, completed)
                    if target is not None:
                        case_id, joined = target, True
                if not joined and incident.report_ids == [report_id] and not completed.needs_confirmation:
                    self._step(case_id, "assigned", at, "rasd")  # the answer completed it: assigned to its owner
                self._absorb(case_id, completed, at)
                self._log(case_id, at, "sender", "answered")
            return completed, case_id, joined

    # --- what people do to a case ----------------------------------------------------------

    def _incident(self, case_id: int) -> Incident:
        row = self.db.execute("select incident from cases where id = ?", (case_id,)).fetchone()
        if row is None:
            raise NoSuchCase
        return _incident_from_json(row["incident"])

    def confirm(self, case_id: int, who: str, at: datetime) -> None:
        """The supervisor confirms a waiting case. What waited for that (a lost card's 24-hour clock) starts now."""
        with self.lock, self.db:
            if self._incident(case_id).closed_at is not None:
                raise CaseClosed
            # Confirmed: nothing waits any more, and a card read later must not send it back (decision 130).
            self.db.execute("update cases set waiting = 0, waiting_before_card = null where id = ?", (case_id,))
            self._step(case_id, "assigned", at, who)
            rows = self.db.execute("select received_at, report from reports where case_id = ? order by id", (case_id,)).fetchall()
            for row in rows:
                confirmed = replace(_report_from_json(row["report"]), needs_confirmation=False)
                self._absorb(case_id, confirmed, datetime.fromisoformat(row["received_at"]))  # counted from the report
            self._log(case_id, at, who, "confirmed")

    def send_to_supervisor(self, case_id: int, at: datetime, why: str) -> None:
        """Puts an open case in the supervisor's list because its card was not read, and logs why.

        What the case waited for before is kept, so identifying the pilgrim later puts it back.
        """
        with self.lock, self.db:
            if self._incident(case_id).closed_at is not None:
                raise CaseClosed
            self.db.execute(
                "update cases set waiting_before_card = coalesce(waiting_before_card, waiting), waiting = 1 where id = ?",
                (case_id,),
            )
            self._log(case_id, at, copy.STEP_BY_RASD, why)

    def is_open_lost_pilgrim(self, case_id: int) -> bool:
        with self.lock:
            row = self.db.execute("select incident from cases where id = ?", (case_id,)).fetchone()
        if row is None:
            return False
        incident = _incident_from_json(row["incident"])
        return incident.type == "lost_pilgrim" and incident.closed_at is None

    def acknowledge(self, case_id: int, who: str, at: datetime) -> None:
        with self.lock, self.db:
            if self._incident(case_id).closed_at is not None:
                raise CaseClosed
            if self._centre(case_id) is not None:
                raise TicketError("ticket_card")  # a centre is in progress only through a recorded update
            changed = self.db.execute(
                "update cases set acknowledged_at = ?, acknowledged_by = ? where id = ? and acknowledged_at is null",
                (at.isoformat(), who, case_id),
            ).rowcount
            if changed:  # the first acknowledgement is the one that counts, and the only one logged
                self._log(case_id, at, who, "acknowledged")
                self._step(case_id, "in_progress", at, who)

    def close(self, case_id: int, who: str, at: datetime) -> None:
        """Closes a case through the one close action, which records the time and who closed it.

        A ministry ticket's centre closes only when every pilgrim is resolved, or with a justified shortfall.
        """
        with self.lock, self.db:
            incident = self._incident(case_id)
            if incident.closed_at is not None:
                raise CaseClosed
            centre = self._centre(case_id)
            if centre is not None and centre["resolved"] < centre["total"]:
                raise TicketError("not_all_resolved")
            self._close(case_id, incident, who, at)

    def _close(self, case_id: int, incident: Incident, who: str, at: datetime) -> None:
        """The close itself, inside the caller's lock and transaction."""
        close_incident(incident, closed_by=who, at=at)
        self.db.execute("update cases set incident = ? where id = ?", (_incident_to_json(incident), case_id))
        # Steps the case never went through are recorded as skipped, so the record cannot be read as if they happened.
        reached = {row["step"] for row in self.db.execute("select step from steps where case_id = ?", (case_id,))}
        for step in ("assigned", "in_progress"):
            if step not in reached:
                self._step(case_id, step, at, incident.closed_by, skipped=True)
                self._log(case_id, at, incident.closed_by, f"skipped {step}")
        self._log(case_id, at, incident.closed_by, "closed")
        self._step(case_id, "closed", at, incident.closed_by)

    # --- the ministry ticket path (SIMULATED): one case per hospitality centre ------------------------

    def _centre(self, case_id: int):
        """The centre row of a ticket's case, or None for an ordinary case. Inside the caller's lock."""
        return self.db.execute(_CENTRES + " where c.case_id = ?", (case_id,)).fetchone()

    def open_ticket(self, number: str, kind: str, deadline: datetime, rows: list[CentreRow], who: str, at: datetime) -> int:
        """Enters a ministry ticket: one case per centre, owned by that centre's head. Returns the ticket id.

        A centre's case holds no report, and stays alone: no report can ever merge into it (rasd/incidents.py).
        """
        if kind not in KINDS:
            raise TicketError("bad_kind")
        with self.lock, self.db:
            ticket_id = self.db.execute(
                "insert into tickets (number, kind, deadline, created_at, created_by) values (?, ?, ?, ?, ?)",
                (number, kind, deadline.isoformat(), at.isoformat(timespec="seconds"), who),
            ).lastrowid
            for row in rows:
                incident = Incident(
                    type=TICKET_TYPE, hotel=None, loc_kind="none", loc_number=None, urgency=TICKET_PRIORITY,
                    report_ids=[], first_at=at, last_at=at, stays_alone=True,
                )  # fmt: skip
                case_id = self.db.execute("insert into cases (incident) values (?)", (_incident_to_json(incident),)).lastrowid
                self.db.execute(
                    "insert into ticket_centres (case_id, ticket_id, centre, total, deadline) values (?, ?, ?, ?, ?)",
                    (case_id, ticket_id, row.centre, row.total, row.deadline.isoformat()),
                )
                self._step(case_id, "received", at, who)
                self._step(case_id, "assigned", at, "rasd")  # the owner comes from the table: the centre's head
                self._log(case_id, at, who, f"ticket {number} entered")
        return ticket_id

    def record_resolved(self, case_id: int, resolved: int, note: str, who: str, at: datetime) -> None:
        """Records "resolved X of N" for one centre. Each update is kept. X = N closes the centre."""
        with self.lock, self.db:
            incident = self._incident(case_id)
            centre = self._centre(case_id)
            if centre is None:
                raise NoSuchCase
            if incident.closed_at is not None:
                raise CaseClosed
            if not 0 <= resolved <= centre["total"]:
                raise TicketError("bad_resolved")
            self.db.execute(
                "insert into centre_updates (case_id, at, who, resolved, note) values (?, ?, ?, ?, ?)",
                (case_id, at.isoformat(timespec="seconds"), who, resolved, clean_note(note)),
            )
            self._log(case_id, at, who, f"resolved {resolved} of {centre['total']}")
            if resolved > 0:
                self._step(case_id, "in_progress", at, who)
            if resolved == centre["total"]:
                self._close(case_id, incident, who, at)

    def close_with_shortfall(self, case_id: int, reason: str, note: str, who: str, at: datetime) -> None:
        """Closes a centre whose pilgrims are not all resolved, for a reason from the fixed list (owner's decision).

        The shortfall is never counted as resolved: X stays what it was. The caller checks the typed supervisor PIN.
        """
        with self.lock, self.db:
            incident = self._incident(case_id)
            centre = self._centre(case_id)
            if centre is None:
                raise NoSuchCase
            if incident.closed_at is not None:
                raise CaseClosed  # also a centre with X = N: reaching N closed it
            note = check_shortfall(reason, note)
            short = centre["total"] - centre["resolved"]
            self.db.execute(
                "insert into centre_shortfalls (case_id, at, who, reason, note, short) values (?, ?, ?, ?, ?, ?)",
                (case_id, at.isoformat(timespec="seconds"), who, reason, note, short),
            )
            self._log(case_id, at, who, f"justified shortfall {short} ({reason})")
            self._close(case_id, incident, who, at)

    def tickets(self, now: datetime) -> list[dict]:
        """Every ticket, the latest first, for the operator page."""
        with self.lock:
            ids = [row["id"] for row in self.db.execute("select id from tickets order by id desc")]
        return [self.ticket(ticket_id, now) for ticket_id in ids]

    def ticket(self, ticket_id: int, now: datetime) -> dict:
        """One ticket with its centres, their updates, shortfalls and step records: what the operator page and
        the response pack show. Notes are here (masked); this never goes to the big screen."""
        with self.lock:
            head = self.db.execute("select * from tickets where id = ?", (ticket_id,)).fetchone()
            if head is None:
                raise NoSuchCase
            rows = self.db.execute(_CENTRES + " where c.ticket_id = ? order by c.case_id", (ticket_id,)).fetchall()
            incidents = {
                row["id"]: _incident_from_json(row["incident"])
                for row in self.db.execute("select id, incident from cases where id in (select case_id from ticket_centres where ticket_id = ?)", (ticket_id,))
            }  # fmt: skip
            updates: dict[int, list[dict]] = {}
            for row in self.db.execute(
                "select case_id, at, who, resolved, note from centre_updates where case_id in "
                "(select case_id from ticket_centres where ticket_id = ?) order by id", (ticket_id,)
            ):  # fmt: skip
                updates.setdefault(row["case_id"], []).append(dict(row))
        centres = []
        for row in rows:
            incident = incidents[row["case_id"]]
            done, short = closure(row["resolved"], row["total"])
            deadline = datetime.fromisoformat(row["deadline"])
            late = (incident.closed_at or now) > deadline
            centres.append({
                "case_id": row["case_id"], "centre": row["centre"], "place": copy.centre_place(row["centre"]),
                "owner": copy.centre_head(row["centre"]), "total": row["total"], "resolved": row["resolved"],
                "closure": done, "shortfall": short, "deadline": row["deadline"], "late": late,
                "state": "closed" if incident.closed_at else ("late" if late else "open"),
                "closed_at": incident.closed_at.isoformat(timespec="seconds") if incident.closed_at else None,
                "closed_by": incident.closed_by,
                "shortfall_record": None if row["short"] is None else {
                    "short": row["short"], "reason": row["reason"], "reason_label": copy.SHORTFALL_REASONS[row["reason"]],
                    "note": row["short_note"], "who": row["short_who"], "at": row["short_at"],
                },
                "updates": [{key: update[key] for key in ("at", "who", "resolved", "note")} for update in updates.get(row["case_id"], [])],
                "steps": self.step_record(row["case_id"]),
            })  # fmt: skip
        resolved, total = sum(c["resolved"] for c in centres), sum(c["total"] for c in centres)
        done, short = closure(resolved, total)
        return {
            "id": head["id"], "number": head["number"], "kind": head["kind"], "kind_label": copy.TICKET_KINDS[head["kind"]],
            "deadline": head["deadline"], "created_at": head["created_at"], "created_by": head["created_by"],
            "owner": copy.LIAISON_OFFICER, "centres": centres, "resolved": resolved, "total": total,
            "closure": done, "shortfall": short, "complete": all(c["state"] == "closed" for c in centres),
        }  # fmt: skip

    def identify(self, case_id: int, name: str, visa_number: str, record, at: datetime) -> str:
        """Records who the pilgrim is (from the simulated lookup) and the simulated notification. Returns its text."""
        with self.lock, self.db:
            incident = self._incident(case_id)
            found = {"company": record.company, "hotel": record.hotel, "room": record.room, "supervisor": record.supervisor}
            self.db.execute(
                "update cases set identified = ?, pilgrim_name = coalesce(pilgrim_name, ?) where id = ?",
                (json.dumps(found, ensure_ascii=False), name, case_id),
            )
            # A case that waited only because its card was not read stops waiting once the pilgrim is identified.
            self.db.execute(
                "update cases set waiting = coalesce(waiting_before_card, waiting), waiting_before_card = null where id = ?",
                (case_id,),
            )
            self.db.execute(
                "insert into private_numbers (report_id, case_id, kind, value) values (null, ?, 'visa', ?)",
                (case_id, visa_number),
            )
            text = copy.notification(record.supervisor, record.company, incident.hotel, case_id)
            self.db.execute(
                "insert into notifications (case_id, at, text) values (?, ?, ?)", (case_id, at.isoformat(), text)
            )
            self._log(case_id, at, "simulated lookup", "identified")
            return text

    # --- what the pages show. Nothing private leaves through these. --------------------------

    def board(self, now: datetime) -> list[dict]:
        """The cases as the big screen may show them: no full name, no number, no words of a message."""
        with self.lock:
            rows = self.db.execute("select * from cases order by id").fetchall()
            saved = self.db.execute("select distinct case_id from reports where source = ?", (SAVED_SOURCE,)).fetchall()
            spoken = self.db.execute("select case_id, language from reports where language is not null order by id").fetchall()
            stepped = self.db.execute("select case_id, step, at, skipped from steps").fetchall()
            centres = {row["case_id"]: row for row in self.db.execute(_CENTRES)}
        from_saved = {row["case_id"] for row in saved}
        languages: dict[int, list[str]] = {}
        for row in spoken:  # each language once, in the order the reports came
            names = languages.setdefault(row["case_id"], [])
            if row["language"] in copy.LANGUAGES and copy.LANGUAGES[row["language"]] not in names:
                names.append(copy.LANGUAGES[row["language"]])
        reached: dict[int, dict[str, str]] = {}
        skipped: dict[int, set[str]] = {}
        for row in stepped:
            if row["skipped"]:
                skipped.setdefault(row["case_id"], set()).add(row["step"])
            else:
                reached.setdefault(row["case_id"], {})[row["step"]] = row["at"]
        cases = [
            {
                **self._public(row, now, centres.get(row["id"])),
                "from_saved": row["id"] in from_saved,
                "languages": languages.get(row["id"], []),
                "steps": _steps_view(reached.get(row["id"], {}), skipped.get(row["id"], set())),
            }
            for row in rows
        ]
        order = list(URGENCIES)
        cases.sort(key=lambda case: (case["state"] == "closed", order.index(case["priority"]), case["first_at"]))
        return cases

    def _public(self, row, now: datetime, centre=None) -> dict:
        """One case as the board may show it. centre: its row of _CENTRES when it is a ministry ticket's centre."""
        incident = _incident_from_json(row["incident"])
        if centre is None:
            acknowledge_minutes = ACKNOWLEDGE_MINUTES.get(incident.urgency)
            acknowledge_due = incident.first_at + timedelta(minutes=acknowledge_minutes) if acknowledge_minutes else None
            close_due = incident.first_at + timedelta(minutes=DEADLINE_MINUTES[incident.urgency])
            shown = {
                # The number on the label is the one the first sender was told ("وصل البلاغ 7").
                "label": screen_label(incident.report_ids[0], row["pilgrim_name"]),
                "type": copy.TYPES[incident.type],
                "place": copy.place_text(_screen_hotel(incident.hotel), incident.loc_kind, incident.loc_number),
                "owner": copy.OWNERS[OWNER_BY_TYPE[incident.type]],
                "ticket": False,
            }
        else:  # a centre has no acknowledge clock; its deadline is the one typed for it. Never its notes.
            acknowledge_due, close_due = None, datetime.fromisoformat(centre["deadline"])
            done, short = closure(centre["resolved"], centre["total"])
            shown = {
                "label": copy.ticket_label(centre["number"]),
                "type": copy.ticket_type(centre["kind"]),
                "place": copy.centre_place(centre["centre"]),
                "owner": copy.centre_head(centre["centre"]),
                "ticket": True,
                "progress_text": copy.progress_text(centre["resolved"], centre["total"], done, short),
                "shortfall_text": copy.shortfall_text(centre["short"], centre["reason"]) if centre["short"] is not None else None,
            }
        acknowledged = row["acknowledged_at"] is not None
        next_due = acknowledge_due if acknowledge_due and not acknowledged else close_due
        if incident.closed_at is not None:
            state = "closed"
        elif now > next_due:
            state = "late"  # also when it still waits for the supervisor (owner's decision): see "waiting" below
        elif row["waiting"]:
            state = "waiting"
        else:
            state = "routed"
        found = json.loads(row["identified"]) if row["identified"] else None
        replacement = json.loads(row["replacement"]) if row["replacement"] else None
        return {
            "id": row["id"],
            **shown,
            "priority": incident.urgency,
            "priority_label": copy.URGENCIES[incident.urgency],
            "state": state,
            "waiting": bool(row["waiting"]) and state != "closed",  # the supervisor has not confirmed it yet
            "state_label": copy.STATES[state],
            "count": incident.message_count,
            "count_text": copy.count_text(incident.message_count),
            "photo_attached": bool(row["photo_attached"]),
            "first_at": incident.first_at.isoformat(),
            "acknowledge_due": acknowledge_due.isoformat() if acknowledge_due else None,
            "close_due": close_due.isoformat(),
            "acknowledged": acknowledged,
            "closed_at": incident.closed_at.isoformat() if incident.closed_at else None,
            "closed_by": incident.closed_by,
            "identified": found,
            "identified_text": copy.identified(**found) if found else None,
            "replacement_due": replacement["due_at"] if replacement else None,
        }

    def waiting(self, now: datetime) -> list[dict]:
        """For the supervisor's own page: each waiting case, why it waits, and the words of its messages.

        The words have their passport and visa numbers hidden. This never goes to the big screen.
        """
        waiting = [case for case in self.board(now) if case["waiting"]]
        with self.lock:
            for case in waiting:
                rows = self.db.execute("select safe_text, report from reports where case_id = ? order by id", (case["id"],)).fetchall()
                case["messages"] = [row["safe_text"] for row in rows]
                reasons = [reason for row in rows for reason in _report_from_json(row["report"]).reasons]
                case["reasons"] = [copy.FLAG_REASONS[reason] for reason in dict.fromkeys(reasons)]
                card = self.db.execute("select waiting_before_card from cases where id = ?", (case["id"],)).fetchone()
                if card["waiting_before_card"] is not None:
                    case["reasons"].append(copy.CARD_NOT_READ_REASON)
        return waiting

    def notifications(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("select case_id, at, text from notifications order by id desc").fetchall()
        return [dict(row) for row in rows]

    def events(self, case_id: int) -> list[dict]:
        with self.lock:
            rows = self.db.execute("select what, who, at from events where case_id = ? order by id", (case_id,)).fetchall()
        return [dict(row) for row in rows]

    def replacement(self, case_id: int) -> dict | None:
        with self.lock:
            row = self.db.execute("select id, incident, pilgrim_name, replacement from cases where id = ?", (case_id,)).fetchone()
        if row is None or not row["replacement"]:
            return None
        saved = json.loads(row["replacement"])
        saved["hotel"] = _screen_hotel(saved["hotel"])
        first_report = _incident_from_json(row["incident"]).report_ids[0]
        return {"pilgrim": screen_label(first_report, row["pilgrim_name"]), **saved}

    def replacements(self) -> list[dict]:
        """Every live replacement request, for the Elm view."""
        with self.lock:
            rows = self.db.execute("select id, incident, pilgrim_name, identified, replacement from cases where replacement is not null").fetchall()
        requests = []
        for row in rows:
            found = json.loads(row["identified"]) if row["identified"] else None
            requests.append(
                {
                    "company": found["company"] if found else copy.OUR_COMPANY,
                    "label": screen_label(_incident_from_json(row["incident"]).report_ids[0], row["pilgrim_name"]),
                    "due_at": json.loads(row["replacement"])["due_at"],
                    "live": True,
                    "simulated": False,
                }
            )
        return requests
