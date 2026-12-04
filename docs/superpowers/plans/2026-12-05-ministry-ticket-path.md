# Ministry ticket path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A ministry ticket entered once on the operator page splits into one board case per hospitality centre, records "resolved X of N" and justified shortfalls with time and who, and prints a response pack built only from recorded steps.

**Architecture:** Pure rules in a new `rasd/tickets.py` (row validation, closure %, note and reason checks). Each centre is an ordinary `cases` row (type `ministry_ticket`, `stays_alone=True`) plus four new tables in `app/store.py`; `Store._public` gets one branch for ticket children. Routes live under `/operator` so the existing PIN middleware covers them.

**Tech Stack:** Python, FastAPI (plain `def` handlers, `list[str] = Form()` for the 12 repeated rows), SQLite, Jinja2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-ministry-ticket-path-design.md`

## Global Constraints

- All Arabic in `app/copy.py`. No new colours, fonts or animations (a new CSS rule may only position an existing style).
- Page handlers plain `def`. Operator forms work with no script.
- Actions sign with `store.setting("board_name")`; empty name → `copy.NAME_NEEDED`, nothing recorded.
- Nothing added to `rasd/schema.TYPES` or `rasd/schema.OWNERS`.
- Label `«محاكاة: لا ربط حقيقي بنظام الوزارة»` on the operator section, the board (corner, while any ticket case is on it) and the pack.
- Notes: `rasd.privacy.redact` before storing, at most 200 characters; never on the board.
- Tests never touch `data/holdout/`; no API call anywhere.
- Build choices go to `QUESTIONS.md` from decision 131.

## Review Focus

1. A deadline typed in the form in a format the browser sends (`2026-12-23T16:00`, `datetime-local`) or empty → parsed, or refused with a message; never a 500. Test in Task 1 (`parse_deadline`).
2. An update X typed with Arabic digits or as text ("٤٠", "abc", "-1", "121" for N=120) → accepted or refused with a message, store unchanged. Test in Task 2/3.
3. The board's own close/acknowledge API called on a ticket child (old browser tab, curl) → refused with 409, no step recorded. Test in Task 2/3.
4. Two forms open, the second posts to a centre already closed → `ALREADY_CLOSED`, nothing recorded. Test in Task 2.
5. Pack for a ticket id that does not exist → 404, not 500. Test in Task 3.

---

### Task 1: Pure rules `rasd/tickets.py`

**Files:** Create `rasd/tickets.py`; Test `tests/test_ministry_ticket.py`.

**Interfaces (produces):**
- `TICKET_TYPE = "ministry_ticket"`; `KINDS = ("housing_confirmation", "departure_request", "other")`; `SHORTFALL_REASONS = ("in_hospital", "did_not_arrive", "already_departed", "other")`; `MAX_NOTE = 200`; `ROWS = 12`.
- `class TicketError(ValueError)` with `.code: str` (a key of `copy.TICKET_ERRORS`).
- `@dataclass(frozen=True) CentreRow(centre: int, total: int, deadline: datetime)`.
- `parse_deadline(text: str) -> datetime` (`datetime.fromisoformat` after `to_western_digits`; error code `bad_deadline`).
- `parse_number(text: str) -> str` (letters Arabic/Latin, digits, `-`, `/`, 1–30 chars; `bad_number`).
- `parse_rows(rows: list[tuple[str, str, str]], ticket_deadline: datetime) -> list[CentreRow]` — codes `bad_centre` (not 1–9999), `bad_count` (not 1–10000), `duplicate_centre`, `no_rows`, `row_after_ticket`, `bad_deadline`; a row with all three cells empty is ignored; a half-filled row (centre without count or the reverse) is `bad_count`/`bad_centre`.
- `closure(resolved: int, total: int) -> tuple[float, float]` — `tenths = resolved * 1000 // total`; returns `(tenths / 10, (1000 - tenths) / 10)`.
- `overall(pairs: list[tuple[int, int]]) -> tuple[float, float]` = `closure(sum resolved, sum total)`.
- `clean_note(text: str, required: bool = False) -> str` — strip, `redact(...)[0]`, refuse > 200 (`note_too_long`), refuse empty when required (`note_needed`).
- `check_shortfall(reason: str, note: str) -> str` — `bad_reason` if not in the list; `other` requires a note; returns the cleaned note.
- `parse_resolved(text: str, total: int) -> int` — whole number 0..total, Arabic digits accepted, else `bad_resolved`.

- [ ] Write failing tests: `parse_rows` (bad centre "0", "10000", "مركز"; duplicate; count 0; row deadline after ticket's → `row_after_ticket`; Arabic digits "١٠٢"/"٤٥" → 102/45; empty rows ignored; row deadline defaults to the ticket's; all empty → `no_rows`); `closure(199, 200) == (99.5, 0.5)`, `closure(0, 7) == (0.0, 100.0)`, `closure(7, 7) == (100.0, 0.0)`, `closure(1, 3) == (33.3, 66.7)`; `overall([(10, 10), (0, 90)]) == (10.0, 90.0)` (not 50.0); `clean_note("رقم 0551234567")` holds no `0551234567`; `check_shortfall` refusals and acceptance for each reason; `parse_number`; `parse_deadline("")` → `bad_deadline`; `parse_resolved("٤٠", 120) == 40`, `"121"`, `"-1"`, `"abc"` refused.
- [ ] Run `python -m pytest tests/test_ministry_ticket.py -q` → FAIL (module missing).
- [ ] Implement `rasd/tickets.py`.
- [ ] Run again → PASS.

### Task 2: Store

**Files:** Modify `app/store.py`, `rasd/routing.py` (`TICKET_PRIORITY = "urgent"`, SAMPLE), `app/copy.py` (labels the store uses). Test: same file.

**Interfaces (produces):**
- Tables `tickets (id, number, kind, deadline, created_at, created_by)`, `ticket_centres (case_id primary key, ticket_id, centre, total, deadline)`, `centre_updates (id, case_id, at, who, resolved, note)`, `centre_shortfalls (case_id primary key, at, who, reason, note, short)`; `clear()` empties them.
- `Store.open_ticket(number: str, kind: str, deadline: datetime, rows: list[CentreRow], who: str, at: datetime) -> int` — one child per row: `Incident(type=TICKET_TYPE, hotel=None, loc_kind="none", loc_number=None, urgency=TICKET_PRIORITY, report_ids=[], first_at=at, last_at=at, stays_alone=True)`; steps `received` (who) and `assigned` ("rasd"); event `ticket opened`.
- `Store.record_resolved(case_id: int, resolved: int, note: str, who: str, at: datetime) -> None` — raises `NoSuchCase`, `CaseClosed`, `TicketError("bad_resolved")`; X>0 → step `in_progress`; X=N → closes (same code path as `close`).
- `Store.close_with_shortfall(case_id: int, reason: str, note: str, who: str, at: datetime) -> None` — raises `NoSuchCase`, `CaseClosed`, `TicketError("nothing_short")` when X=N, reason errors from `check_shortfall`; inserts `centre_shortfalls` with `short = N − X`.
- `Store.close` raises `TicketError("not_all_resolved")` for a ticket child with X<N; `Store.acknowledge` raises `TicketError("ticket_card")` for a ticket child (in progress comes only from an update — decision 13x).
- `Store.tickets(now: datetime) -> list[dict]` and `Store.ticket(ticket_id: int, now: datetime) -> dict` (raises `NoSuchCase`): `{id, number, kind, kind_label, deadline, created_at, created_by, owner (copy.LIAISON_OFFICER), centres: [...], resolved, total, closure, shortfall, complete}`; each centre `{case_id, centre, place, owner, total, resolved, closure, shortfall, deadline, state, late, shortfall_record: {short, reason, reason_label, note, who, at} | None, updates: [{at, who, resolved, note}], steps: step_record}`.
- `_public` for a ticket child: `label`, `type`, `place`, `owner` from copy helpers; `acknowledge_due None`; `close_due` = centre deadline; extra keys `ticket: True`, `progress_text`, `shortfall_text` (no note). Report cases get `ticket: False`.

- [ ] Write failing tests: one child per centre with owner «رئيس مركز N» for each kind, deadline, steps received + assigned; update → in_progress; X=N → closed, steps complete, signed by who; `close` with X<N refused; closed child refuses updates; child past its deadline is `late` and in board_view's late section; a report never merges into a child (`add_report` with a stays-alone check); board JSON holds no note; masked note; `clear()` empties the four tables; shortfall rules (bad reason, `other` without note, X=N, closed, twice, each reason accepted, X/closure/shortfall/overall unchanged, steps skipped, board shortfall line); acknowledge refused on a child.
- [ ] Run → FAIL. Implement. Run → PASS.

### Task 3: Routes and templates

**Files:** Modify `app/main.py`, `app/copy.py`, `app/templates/operator.html`, `app/templates/board_fragment.html`, `app/static/style.css` (one positioning rule), Create `app/templates/ticket_pack.html`.

**Interfaces:**
- `POST /operator/tickets` form: `number`, `kind`, `deadline`, `centre: list[str]`, `count: list[str]`, `centre_deadline: list[str]` → 303 to `/operator`, message `copy.ticket_opened(number, n)` or the error.
- `POST /operator/tickets/centres/{case_id}/resolved` form: `resolved`, `note`.
- `POST /operator/tickets/centres/{case_id}/shortfall` form: `reason`, `note`, `supervisor_pin`.
- `GET /operator/tickets/{ticket_id}/pack` → `ticket_pack.html`; 404 when missing.
- `check_typed_pin(typed: str) -> str | None` inside `create_app`, shared by `/pin` and the shortfall form (same `doors` lock; skipped when the PIN is `off`).
- `act()` maps `TicketError` → 409 with `copy.TICKET_ERRORS[code]`.
- `board_view()` adds `ticket_on_board`.

- [ ] Write failing tests: forms through `TestClient` (create, update, shortfall); typed-PIN tests on an app built with `pin="4821"` (missing, wrong, fifth wrong locks — and the right PIN is then refused while shut — right PIN accepted); the three new routes ask for the PIN; label on operator page, board (only with a ticket case) and pack; pack prints recorded steps, updates, shortfall count/reason/note/who/when and nothing for an unreached step; board close/acknowledge API → 409; pack 404.
- [ ] Run → FAIL. Implement. Run → PASS.

### Task 4: Demo scene

**Files:** Modify `demo/scene.py` (`TICKET_NUMBER`, `TICKET_KIND`, `TICKET_HOURS = 6`, `TICKET_CENTRES: list[tuple[int, int, int | None]]` (centre, count, own deadline minutes or None), `app/main.py` (`play("ticket")`), `app/copy.py` (`STEP_TICKET`), `operator.html` button, `scenario_card.html`, `DEMO.md`.

- [ ] Failing tests: scene ticket has 9 centres numbered 101–109, counts 35–180, exactly one early deadline (2 minutes); the operator button makes 9 cases; after 3 minutes one is late.
- [ ] Implement. Run → PASS.

### Task 5: Finish

- [ ] `/ponytail-review`, fix findings.
- [ ] `python -m pytest` (baseline 1192 passed, 1 known failure, 16 deselected).
- [ ] `QUESTIONS.md` 131+, `PROGRESS.md`, `README.md`, `handover/02-ministry-ticket-build.md`; commit; push `main`.
