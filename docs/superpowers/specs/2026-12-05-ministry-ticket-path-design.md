# Ministry ticket path (مسار تذكرة الوزارة): design

Status: **draft, waiting for the owner's approval.** No code is written until it is approved.
Date: 5 December 2026. Track 2 (operational intelligence and integration). Takes priority over the محضر-reply feature.

## 1. Why

In a real season the ministry's monitoring and control centre opens one ticket
(for example "housing not confirmed on arrival", or "pilgrims without a
departure request"). It reaches the company's liaison officer by email. One
ticket covers several hospitality centres (one covered 9). For each centre the
ministry tracks a total, a closed count, a closure % and a shortfall %, and asks
for proof before the ticket closes. Today that is spreadsheets and email.

Rasd shows the integration story: the ticket enters once, splits into one case
per centre, each centre's progress is recorded with time and who, late centres
surface on the same board, and the proof is one printable page built only
from what was recorded.

## 2. Goals, non-goals, anti-goals

Goals (the owner's list, unchanged): ticket form on the operator page; one
parent ticket and one child case per centre with owner and deadline; partial
closure "resolved X of N" with note and who; per-centre and overall closure %
and shortfall %; a late child moves to the existing overdue column; a
printable response pack; the simulation label; a 9-centre demo scene.

Non-goals: any real link to a ministry system; email in or out; photos as
proof; editing or deleting a ticket after it is entered; reopening a closed
centre; a ticket summary on the big screen (the operator page and the pack
show the totals).

Anti-goals (a failure even if it works): any pilgrim name, passport, visa or
phone number anywhere in a ticket; a step in the pack that was not recorded;
a percentage that says 100% before every pilgrim is resolved; a ticket
looking like a real ministry ticket without the simulation label.

## 3. Constraints (from CLAUDE.md and the request)

Reuse `Store`, the `steps` table and `app/copy.py`; all Arabic in `copy.py`;
no new colours, fonts or animations; page handlers stay plain `def`; operator
pages work with no script (plain forms); actions sign with the board name saved
on the operator page, never a name the caller sends; no API calls are needed
(nothing here reads a message with the model); never open `data/holdout/`.

## 4. Approaches

- **A. Child = an ordinary row in `cases` (recommended).** The child gets a case
  id, so `steps`, `events`, `Store.close`, the board's overdue column and
  `Store.clear` all work as they are. Three small new tables hold what a
  report case does not have. Cost: one branch in `Store._public` for the
  label, type, place, owner and deadline of a ticket child.
- **B. Separate tables with their own steps and board column.** Duplicates the
  step record and the overdue rule. Against "reuse current rules". Dropped.
- **C. Add `ministry_ticket` to `rasd/schema.TYPES`.** That list is the
  model's type list and the benchmark's coverage list: it would touch the
  prompt and add a second failing type to `test_every_report_type_is_covered`.
  Dropped.

## 5. Design (approach A)

### Data (SQLite, `app/store.py`)

```
tickets         (id, number, kind, deadline, created_at, created_by)
ticket_centres  (case_id primary key, ticket_id, centre, total, deadline)
centre_updates  (id, case_id, at, who, resolved, note)
```

A child's row in `cases` stores an `Incident` with type `ministry_ticket`
(an app-only code, not in `rasd/schema.TYPES`), no hotel, `loc_kind "none"`,
`report_ids []`, `first_at` = when the ticket was entered, and
`stays_alone=True`. Checked in `rasd/incidents.py`: `_may_take` refuses any
`stays_alone` incident and `_same_lost_pilgrim` needs type `lost_pilgrim`, so
no report can ever merge into a child. `Store.clear()` also empties the three
new tables.

### Pure rules (`rasd/tickets.py`, tested first)

- `parse_rows(rows, ticket_deadline)`: validates the table. A centre is a
  number 1 to 9999 (shown as «مركز ضيافة 12»), so no name can be typed into
  it; a count is a whole number 1 to 10000; no centre twice; at least one
  row; empty rows are ignored; a row's own deadline is optional, defaults to
  the ticket's, and may not be after the ticket's. Arabic-Indic digits are
  accepted (`to_western_digits`).
- `closure(resolved, total)`: closure % is rounded DOWN to one decimal, and
  shortfall % = 100 − closure %. So 199 of 200 shows 99.5% / 0.5%, never 100%.
- Overall % = sum resolved ÷ sum total (weighted by pilgrims, not the average
  of the centres' percentages).
- Ticket number: Arabic or Latin letters, digits, `-` and `/`, at most 30
  characters. It is not personal data, so it is shown as typed.
  Kinds: `housing_confirmation`, `departure_request`, `other`.

### Owner, priority, deadline (`rasd/routing.py`, SAMPLE values)

Team-editable tables, labelled sample like the other deadlines:
`TICKET_OWNER = {housing_confirmation: pilgrim_affairs, departure_request:
departure_team, other: supervisor}`; `TICKET_PRIORITY` = `urgent` for all three
(so children sit in the "now" column, not the critical band). The deadline is
the ministry's, typed in the form, not `DEADLINE_MINUTES`; a child has no
acknowledge clock.

### Steps (the existing four, existing `Store._step`)

- received: when the ticket is entered, by the board name.
- assigned: at once, by Rasd (the owner comes from the table).
- in progress: the first update with X > 0, by the board name.
- closed: the update that reaches X = N goes through `Store.close`, signed by
  the board name. Steps never reached are recorded as skipped, as today.

Every update (time, who, X, note) is its own row in `centre_updates` and an
event in `events`. X may go up or down between 0 and N (each change is
evidence); a closed child takes no more updates. The board's close and
acknowledge buttons do not appear on a ticket card, and `Store.close` refuses
a ticket child whose X < N, so a centre cannot be closed with a shortfall.
The parent has no state of its own: it is complete when every child is closed.

### Overdue

`Store._public` uses the child's own deadline as `close_due`; the existing
rule `now > next_due → state "late"` puts it in the overdue column. Nothing
new in `board_view`.

### Screens

- **Operator page** (PIN), new section «تذاكر الوزارة»: the form (number,
  kind, ministry deadline, 12 fixed rows of centre / count / optional
  deadline; no script) and, per open ticket, a small table: centre, X of N,
  closure %, shortfall %, deadline, and a form «سجّل المحلول» (X, note up to
  200 characters, save). Overall % and a link to the pack.
- **Board card of a child**: label «تذكرة 0417»; type «تذكرة الوزارة: تأكيد
  السكن»; place «مركز ضيافة 12»; owner; one line «حُلّ 40 من 120 · الإغلاق
  33.3% · العجز 66.7%»; the progress steps; the close countdown. No note, no
  name. The board shows the simulation label in a corner while any ticket
  case is on it (same style as the replay label).
- **Response pack** `/operator/tickets/{id}/pack` (PIN, printable A4, like
  the scenario card): ticket number, kind, ministry deadline, entered when and
  by whom; overall totals and %; per centre: N, X, closure %, shortfall %,
  deadline, late or not, then the step record from `Store.step_record`
  (time and who, or «تُخطّيت») and every update with its note. A step that
  has no row is not printed. Printed time of the pack itself.
- Label «محاكاة: لا ربط حقيقي بنظام الوزارة» on the operator section, every
  ticket card's board corner, and the pack.

### Notes and privacy

A note goes through `rasd.privacy.redact` before it is stored, so any run of
seven digits or more is masked, and the form says «بلا أسماء ولا أرقام
هويات». Notes appear only on the operator page and in the pack, never on the
big screen. No field accepts a name.

### Demo scene (`demo/scene.py` stays the one source)

`TICKET`: number `تجريبية-0417`, kind housing confirmation, deadline 6 hours
after it is entered, 9 invented centres (numbers 101 to 109, counts between
35 and 180, all invented). One centre gets its own deadline 2 minutes after
entry, so it is in the overdue column by the time the presenter reaches it.
Operator button «أنشئ تذكرة الوزارة التجريبية». On stage: the presenter
records two centres as fully resolved with the real forms, points at the late
centre, opens the pack and prints it. Scenario card and `DEMO.md` gain these
lines.

## 6. Tests (written first, `superpowers:test-driven-development`)

`tests/test_ministry_ticket.py`: row validation (bad centre, duplicate,
count 0, row deadline after ticket's, Arabic digits, empty rows); closure
rounding (199/200, 0/N, N/N); overall weighting; one child per centre with
owner, deadline and steps received + assigned; update → in progress; X = N →
closed and steps complete; X < N close refused; closed child refuses updates;
child past its deadline is `late` and in the overdue column; no merge into a
child; the board JSON of a child holds no note; a note with a 10-digit number
is masked; the pack lists exactly the recorded steps and updates (a never-
acknowledged centre shows no in-progress time); every ticket screen carries
the label; PIN on the new routes; `clear()` empties tickets; the scene ticket
has 9 centres and exactly one early deadline.

## 7. Open questions for the owner (my provisional answer in brackets)

1. Owner per ticket kind [housing → شؤون الحجاج, departure → فريق المغادرة,
   other → مشرف الوردية]. Or should each centre own its child («مدير مركز 12»)?
2. Priority of a child [urgent, sample].
3. Per-centre deadlines [optional column, never after the ministry's]. Needed
   for "one goes overdue" in the scene.
4. Overall % weighted by pilgrims [yes]. Is that how the ministry computes it?
5. A centre that can never reach N (pilgrims did not arrive): no way to close
   it with a shortfall [none for now; it stays open and late, and the pack
   shows the shortfall].
6. The label "on every screen" read as every screen that shows a ticket, not
   the phone's reporting page [yes].
