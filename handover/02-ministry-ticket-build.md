# Step 2: Ministry ticket path, build

Date: 5 December 2026.

## What was done

- Read `.claude/napkin.md`, `handover/01-ministry-ticket-design.md` and the approved design
  `docs/superpowers/specs/2026-12-05-ministry-ticket-path-design.md`.
- Wrote the plan (`superpowers:writing-plans`): `docs/superpowers/plans/2026-12-05-ministry-ticket-path.md`.
- Built it test first (`superpowers:test-driven-development`): every group of tests was run and seen
  failing before the code, then passing. Order: `rasd/tickets.py`, Store methods, routes and
  templates, demo scene.
- Every item of the design is built: ticket form; one child case per centre (owner «رئيس مركز N»,
  parent «ضابط الاتصال», priority urgent as a sample value); «حُلّ X من N» with note and who;
  closure % rounded down and shortfall = 100 − closure; overall weighted by pilgrims; close with
  justified shortfall (fixed reasons, `other` needs a note, supervisor PIN typed into the form and
  counted toward the five-tries lock, never counted as resolved); late centre in the overdue column;
  printable pack built only from recorded steps; the simulation label on the operator section, the
  board corner (while a ticket case is on it) and the pack; the 9-centre scene with one centre due
  after 2 minutes; scenario card and `DEMO.md` lines.
- `/ponytail-review`: one finding (the operator table showed a centre's deadline without its date).
  Fixed. A look in the browser found a second one: the board's progress line used the merge
  stamp (green = merged or closed). Fixed, with a test.
- Checked by hand in the in-app browser on a throwaway database (scratchpad, PIN off): scene ticket,
  centre 101 resolved to 120 of 120 and closed with four steps, board card, pack (overall
  120 of 845 = 14.2%, only recorded steps printed).
- Full suite: `python -m pytest` printed `1 failed, 1306 passed, 16 deselected`. The failure is the
  known `test_every_report_type_is_covered`. 1195 tests existed before (3 more than the 4 December
  baseline, added by commit 29671a4); 112 are new in `tests/test_ministry_ticket.py`.
  The 16 deselected are the browser tests (`-m e2e`); they were not run.
- No API call, no benchmark run, nothing in `data/holdout/` opened.

## Decisions made and why

QUESTIONS.md 131 to 140. The main ones:
- One reason covers the whole remainder (131).
- An empty typed PIN has its own message and does not count; a wrong one counts toward the shared
  lock, which also shuts the PIN page for 60 seconds (132).
- A centre cannot be acknowledged from the board; «قيد المعالجة» comes only from an update with X > 0 (133).
- X = N closes in the same transaction, so a shortfall on X = N is refused as already closed; the
  planned «nothing short» error was unreachable and dropped (134).
- The form only checks X is a whole number; the store refuses X > N (135).

## Files changed

- New: `rasd/tickets.py`, `app/templates/ticket_pack.html`, `tests/test_ministry_ticket.py`,
  `docs/superpowers/plans/2026-12-05-ministry-ticket-path.md`, this file.
- Changed: `app/store.py` (four tables, `open_ticket`, `record_resolved`, `close_with_shortfall`,
  `ticket`, `tickets`, `_centre`, `_close` split out of `close`, a ticket branch in `_public`,
  `clear`), `app/main.py` (`check_typed_pin` shared with `/pin`, `enter_ticket`, three POST routes,
  the pack, `play("ticket")`, `act` maps `TicketError` to 409), `app/copy.py`, `rasd/routing.py`
  (`TICKET_PRIORITY`), `demo/scene.py`, `app/templates/operator.html`, `board_fragment.html`,
  `scenario_card.html`, `app/static/style.css` (date box style, label position), `DEMO.md`,
  `README.md`, `PROGRESS.md`, `QUESTIONS.md`.

## Open questions

- Wording for the owner to confirm (QUESTIONS.md 139): kind labels and the Arabic plurals.
- `CLAUDE.md` still describes the project as of 4 December (test count, "Not built" list). Not
  changed here, as the task did not name it; the owner may want a line on the ticket path there.
- Not tried on a real phone or the real laptop; the operator section is long on a phone (12 rows).

## Exact next step

When the owner says so: a rehearsal of the ticket scene on the real laptop and a phone
(`python -m demo.run`, operator page, «أنشئ تذكرة الوزارة التجريبية», two centres resolved, wait for
centre 104 to turn late, print the pack), and the owner's answers to QUESTIONS.md 131 to 140.
