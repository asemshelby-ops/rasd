# Step 1: Ministry ticket path, design only

Date: 5 December 2026.

## What was done

- Read `.claude/napkin.md`, `CLAUDE.md`, `PROGRESS.md`, `QUESTIONS.md` (all 130 decisions).
- Refreshed the code map: `graphify update .` (code only, no LLM): 2280 nodes,
  5870 edges, 113 communities, in `graphify-out/` (not committed). Added
  `.graphifyignore` with `data/holdout/` so graphify can never read the holdout
  folder; checked that no holdout path is in `graph.json` or `manifest.json`.
- Read `app/store.py`, `app/main.py` (board view, operator, PIN middleware),
  `app/copy.py`, `app/templates/operator.html`, `board_fragment.html`,
  `rasd/incidents.py` (merge rules), `demo/scene.py`.
- Wrote the design: `docs/superpowers/specs/2026-12-05-ministry-ticket-path-design.md`.

## Decisions made and why (provisional until the owner approves)

- Approach A: each centre is an ordinary row in `cases` with an app-only type
  `ministry_ticket` and `stays_alone=True`, so steps, events, close, the
  overdue column and clear are reused. Not added to `rasd/schema.TYPES`, which
  would change the model's type list and the benchmark coverage test.
- Three new tables: `tickets`, `ticket_centres`, `centre_updates`.
- Closure % rounded down to one decimal; shortfall = 100 − closure; overall
  weighted by pilgrims.
- A centre closes only when X = N; board close/acknowledge hidden on ticket cards.
- Optional per-centre deadline, never after the ministry's; the scene uses it
  so one centre is late after 2 minutes.
- Pack at `/operator/tickets/{id}/pack` (PIN through the existing `/operator` prefix).

## Files changed

- `docs/superpowers/specs/2026-12-05-ministry-ticket-path-design.md` (new)
- `handover/01-ministry-ticket-design.md` (new)
- `.graphifyignore` (new)

No code. No tests run (nothing to test yet). No API calls.

## Open questions

The six in section 7 of the design: owner per ticket kind, child priority,
per-centre deadlines, how the ministry computes the overall %, a centre that
can never reach N, and where the simulation label must appear.

## Exact next step

After the owner approves the design (with answers to section 7): invoke
`superpowers:writing-plans`, then `superpowers:test-driven-development`. First
failing tests: `tests/test_ministry_ticket.py` for `rasd/tickets.py`
(`parse_rows`, `closure`), then the Store methods, then the routes and
templates, then the scene. Finish with `/ponytail-review`, `python -m pytest`,
`PROGRESS.md`, `README.md`, push to `main`, report in Arabic.
