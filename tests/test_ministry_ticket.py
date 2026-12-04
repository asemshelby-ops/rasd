"""The ministry ticket path (design of 5 December 2026, approved by the owner).

Every ticket number, centre, count and note here is invented. Nothing calls the model or the network.
"""

from datetime import datetime, timedelta

import pytest

from rasd import tickets
from rasd.tickets import CentreRow, TicketError

T0 = datetime(2026, 12, 23, 10, 0, 0)
TICKET_DEADLINE = T0 + timedelta(hours=6)


def error_code(call):
    with pytest.raises(TicketError) as raised:
        call()
    return raised.value.code


# --- 1. the table of centres -------------------------------------------------------------------------


def test_rows_become_centres_with_the_tickets_deadline_by_default():
    rows = tickets.parse_rows([("101", "120", ""), ("102", "45", "")], TICKET_DEADLINE)
    assert rows == [CentreRow(101, 120, TICKET_DEADLINE), CentreRow(102, 45, TICKET_DEADLINE)]


def test_a_row_may_have_its_own_earlier_deadline():
    rows = tickets.parse_rows([("101", "120", "2026-12-23T11:30")], TICKET_DEADLINE)
    assert rows[0].deadline == datetime(2026, 12, 23, 11, 30)


def test_a_row_deadline_after_the_tickets_is_refused():
    assert error_code(lambda: tickets.parse_rows([("101", "120", "2026-12-23T17:00")], TICKET_DEADLINE)) == "row_after_ticket"


@pytest.mark.parametrize("centre", ["0", "10000", "مركز", "12.5", "-3"])
def test_a_centre_is_a_number_from_1_to_9999(centre):
    assert error_code(lambda: tickets.parse_rows([(centre, "10", "")], TICKET_DEADLINE)) == "bad_centre"


@pytest.mark.parametrize("count", ["0", "10001", "عشرة", ""])
def test_a_count_is_a_whole_number_from_1_to_10000(count):
    assert error_code(lambda: tickets.parse_rows([("101", count, "")], TICKET_DEADLINE)) == "bad_count"


def test_a_count_without_a_centre_is_refused():
    assert error_code(lambda: tickets.parse_rows([("", "10", "")], TICKET_DEADLINE)) == "bad_centre"


def test_the_same_centre_twice_is_refused():
    rows = [("101", "10", ""), ("101", "20", "")]
    assert error_code(lambda: tickets.parse_rows(rows, TICKET_DEADLINE)) == "duplicate_centre"


def test_arabic_digits_are_accepted():
    assert tickets.parse_rows([("١٠٢", "٤٥", "")], TICKET_DEADLINE) == [CentreRow(102, 45, TICKET_DEADLINE)]


def test_empty_rows_are_ignored_but_at_least_one_row_is_needed():
    assert len(tickets.parse_rows([("", "", ""), ("101", "10", ""), (" ", " ", "")], TICKET_DEADLINE)) == 1
    assert error_code(lambda: tickets.parse_rows([("", "", "")] * 12, TICKET_DEADLINE)) == "no_rows"


@pytest.mark.parametrize("text", ["", "غداً", "2026-13-40T10:00"])
def test_a_deadline_the_form_cannot_read_is_refused(text):
    assert error_code(lambda: tickets.parse_deadline(text)) == "bad_deadline"


def test_the_browsers_deadline_format_is_read():
    assert tickets.parse_deadline("2026-12-23T16:00") == datetime(2026, 12, 23, 16, 0)


@pytest.mark.parametrize("number", ["تجريبية-0417", "MOC/2026/17", "٠٤١٧"])
def test_a_ticket_number_of_letters_digits_dash_and_slash_is_kept(number):
    assert tickets.parse_number(number) == number.replace("٠", "0").replace("٤", "4").replace("١", "1").replace("٧", "7")


@pytest.mark.parametrize("number", ["", "0417 <b>", "x" * 31, "a;b"])
def test_any_other_ticket_number_is_refused(number):
    assert error_code(lambda: tickets.parse_number(number)) == "bad_number"


# --- 2. closure and shortfall ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "resolved, total, expected",
    [(199, 200, (99.5, 0.5)), (0, 7, (0.0, 100.0)), (7, 7, (100.0, 0.0)), (1, 3, (33.3, 66.7)), (40, 120, (33.3, 66.7))],
)
def test_closure_is_rounded_down_and_shortfall_is_the_rest(resolved, total, expected):
    assert tickets.closure(resolved, total) == expected


def test_one_pilgrim_short_of_many_never_shows_100():
    assert tickets.closure(9999, 10000)[0] < 100


def test_the_overall_is_weighted_by_pilgrims_not_the_average_of_centres():
    assert tickets.overall([(10, 10), (0, 90)]) == (10.0, 90.0)


@pytest.mark.parametrize("text, expected", [("40", 40), ("٤٠", 40), ("0", 0), (" 120 ", 120)])
def test_a_resolved_count_is_read(text, expected):
    assert tickets.parse_resolved(text) == expected


@pytest.mark.parametrize("text", ["-1", "abc", "", "4.5"])
def test_a_resolved_count_that_is_not_a_whole_number_is_refused(text):
    assert error_code(lambda: tickets.parse_resolved(text)) == "bad_resolved"  # above N: the store refuses it


# --- 3. notes and the justified shortfall ------------------------------------------------------------


def test_a_note_with_a_ten_digit_number_is_masked():
    assert "0551234567" not in tickets.clean_note("اتصلنا على 0551234567")


def test_a_note_longer_than_200_characters_is_refused():
    assert error_code(lambda: tickets.clean_note("ا" * 201)) == "note_too_long"


@pytest.mark.parametrize("reason", ["in_hospital", "did_not_arrive", "already_departed"])
def test_a_listed_reason_needs_no_note(reason):
    assert tickets.check_shortfall(reason, "") == ""


def test_other_needs_a_note():
    assert error_code(lambda: tickets.check_shortfall("other", "  ")) == "note_needed"
    assert tickets.check_shortfall("other", "نُقلوا إلى مركز آخر") == "نُقلوا إلى مركز آخر"


@pytest.mark.parametrize("reason", ["", "lost", "IN_HOSPITAL"])
def test_a_reason_not_on_the_list_is_refused(reason):
    assert error_code(lambda: tickets.check_shortfall(reason, "ملاحظة")) == "bad_reason"


def test_every_error_code_has_an_arabic_message():
    from app import copy

    codes = {"bad_deadline", "bad_number", "bad_centre", "bad_count", "duplicate_centre", "no_rows", "row_after_ticket",
             "bad_resolved", "note_too_long", "note_needed", "bad_reason", "bad_kind",
             "not_all_resolved", "ticket_card"}  # fmt: skip
    assert codes <= set(copy.TICKET_ERRORS)


# --- 4. the store: one child case per centre -----------------------------------------------------------

from app import copy  # noqa: E402
from app.store import CaseClosed, Store  # noqa: E402
from rasd.understand import Reading, build_report  # noqa: E402

WHO = "منسق العرض"
NUMBER = "0417"
ROWS = [CentreRow(101, 120, TICKET_DEADLINE), CentreRow(102, 45, T0 + timedelta(minutes=2))]


@pytest.fixture
def store(tmp_path):
    made = Store(tmp_path / "ticket.db")
    yield made
    made.db.close()


def open_ticket(store, kind="housing_confirmation", rows=ROWS):
    ticket_id = store.open_ticket(NUMBER, kind, TICKET_DEADLINE, rows, WHO, T0)
    return ticket_id, {centre["centre"]: centre["case_id"] for centre in store.ticket(ticket_id, T0)["centres"]}


def card(store, case_id, now=T0):
    return next(case for case in store.board(now) if case["id"] == case_id)


@pytest.mark.parametrize("kind", tickets.KINDS)
def test_each_centre_becomes_a_case_owned_by_its_head_whatever_the_kind(store, kind):
    _, children = open_ticket(store, kind)
    shown = card(store, children[101])
    assert shown["owner"] == "رئيس مركز 101"
    assert shown["place"] == "مركز ضيافة 101"
    assert shown["label"] == "تذكرة 0417"
    assert shown["type"] == f"تذكرة الوزارة: {copy.TICKET_KINDS[kind]}"
    assert shown["priority"] == "urgent"
    assert shown["ticket"] is True
    assert card(store, children[102])["owner"] == "رئيس مركز 102"


def test_the_parent_ticket_is_owned_by_the_liaison_officer(store):
    ticket_id, _ = open_ticket(store)
    assert store.ticket(ticket_id, T0)["owner"] == copy.LIAISON_OFFICER == "ضابط الاتصال"


def test_a_child_has_the_centres_deadline_and_no_acknowledge_clock(store):
    _, children = open_ticket(store)
    shown = card(store, children[102])
    assert shown["close_due"] == (T0 + timedelta(minutes=2)).isoformat()
    assert shown["acknowledge_due"] is None


def test_a_new_child_is_received_by_the_board_name_and_assigned_by_rasd(store):
    _, children = open_ticket(store)
    record = store.step_record(children[101])
    assert [(step["step"], step["who"]) for step in record] == [("received", WHO), ("assigned", copy.STEP_BY_RASD)]


def test_the_first_update_above_zero_puts_the_centre_in_progress(store):
    _, children = open_ticket(store)
    store.record_resolved(children[101], 0, "", WHO, T0 + timedelta(minutes=1))
    assert "in_progress" not in [step["step"] for step in store.step_record(children[101])]
    store.record_resolved(children[101], 40, "", "مشرف المركز", T0 + timedelta(minutes=5))
    step = store.step_record(children[101])[-1]
    assert (step["step"], step["who"]) == ("in_progress", "مشرف المركز")
    assert card(store, children[101])["progress_text"] == "حُلّ 40 من 120 · الإغلاق 33.3% · العجز 66.7%"


def test_resolving_every_pilgrim_closes_the_centre_with_all_four_steps(store):
    _, children = open_ticket(store)
    store.record_resolved(children[102], 45, "", WHO, T0 + timedelta(minutes=1))
    shown = card(store, children[102])
    assert shown["state"] == "closed" and shown["closed_by"] == WHO
    assert [step["step"] for step in store.step_record(children[102]) if not step["skipped"]] == list(copy.STEPS)


def test_x_may_go_down_again_and_each_change_is_kept(store):
    ticket_id, children = open_ticket(store)
    store.record_resolved(children[101], 50, "", WHO, T0 + timedelta(minutes=1))
    store.record_resolved(children[101], 30, "تصحيح العدد", WHO, T0 + timedelta(minutes=2))
    centre = store.ticket(ticket_id, T0)["centres"][0]
    assert centre["resolved"] == 30
    assert [update["resolved"] for update in centre["updates"]] == [50, 30]


def test_x_outside_0_to_n_is_refused_by_the_store_too(store):
    _, children = open_ticket(store)
    assert error_code(lambda: store.record_resolved(children[101], 121, "", WHO, T0)) == "bad_resolved"
    assert error_code(lambda: store.record_resolved(children[101], -1, "", WHO, T0)) == "bad_resolved"


def test_a_centre_cannot_be_closed_before_every_pilgrim_is_resolved(store):
    _, children = open_ticket(store)
    store.record_resolved(children[101], 119, "", WHO, T0)
    assert error_code(lambda: store.close(children[101], WHO, T0)) == "not_all_resolved"
    assert card(store, children[101])["state"] != "closed"


def test_a_closed_centre_takes_no_more_updates(store):
    _, children = open_ticket(store)
    store.record_resolved(children[102], 45, "", WHO, T0)
    with pytest.raises(CaseClosed):
        store.record_resolved(children[102], 44, "", WHO, T0)


def test_a_centre_cannot_be_acknowledged_from_the_board(store):
    _, children = open_ticket(store)
    assert error_code(lambda: store.acknowledge(children[101], WHO, T0)) == "ticket_card"
    assert "in_progress" not in [step["step"] for step in store.step_record(children[101])]


def test_a_centre_past_its_own_deadline_is_late(store):
    _, children = open_ticket(store)
    later = T0 + timedelta(minutes=3)
    assert card(store, children[102], later)["state"] == "late"
    assert card(store, children[101], later)["state"] == "routed"


def test_no_report_ever_merges_into_a_centre(store):
    open_ticket(store)
    reading = Reading(type="unclear", hotel="", location_kind="none", number_words="", location_number="",
                      pilgrim_name="", risks=[], partial_words="", confidence="high")  # fmt: skip
    _, _, joined = store.add_report(build_report("بلاغ مخترع", reading), T0, None, "text", "بلاغ مخترع")
    assert joined is False


def test_the_board_never_carries_a_note(store):
    import json

    _, children = open_ticket(store)
    store.record_resolved(children[101], 40, "ملاحظة سرية للمركز", WHO, T0)
    assert "ملاحظة سرية" not in json.dumps(store.board(T0), ensure_ascii=False)


def test_a_ten_digit_number_in_an_update_note_is_masked(store):
    ticket_id, children = open_ticket(store)
    store.record_resolved(children[101], 40, "اتصلنا على 0551234567", WHO, T0)
    assert "0551234567" not in str(store.ticket(ticket_id, T0))


def test_clearing_the_board_empties_the_tickets(store):
    _, children = open_ticket(store)
    store.record_resolved(children[101], 40, "", WHO, T0)
    store.close_with_shortfall(children[102], "in_hospital", "", WHO, T0)
    store.clear()
    for table in ("tickets", "ticket_centres", "centre_updates", "centre_shortfalls", "cases"):
        assert store.db.execute(f"select count(*) from {table}").fetchone()[0] == 0


def test_the_overall_is_weighted_by_pilgrims(store):
    ticket_id, children = open_ticket(store)
    store.record_resolved(children[102], 45, "", WHO, T0)
    ticket = store.ticket(ticket_id, T0)
    assert (ticket["resolved"], ticket["total"]) == (45, 165)
    assert (ticket["closure"], ticket["shortfall"]) == tickets.overall([(0, 120), (45, 45)])
    assert ticket["complete"] is False


# --- 5. close with justified shortfall (owner's rule) ----------------------------------------------------


def test_a_shortfall_needs_a_reason_from_the_list(store):
    _, children = open_ticket(store)
    assert error_code(lambda: store.close_with_shortfall(children[101], "", "", WHO, T0)) == "bad_reason"
    assert error_code(lambda: store.close_with_shortfall(children[101], "lost", "ملاحظة", WHO, T0)) == "bad_reason"
    assert card(store, children[101])["state"] != "closed"


def test_other_needs_a_note_before_the_centre_closes(store):
    _, children = open_ticket(store)
    assert error_code(lambda: store.close_with_shortfall(children[101], "other", "", WHO, T0)) == "note_needed"
    assert card(store, children[101])["state"] != "closed"


def test_a_centre_with_every_pilgrim_resolved_takes_no_shortfall(store):
    _, children = open_ticket(store)
    store.record_resolved(children[102], 45, "", WHO, T0)  # X = N closes it
    with pytest.raises(CaseClosed):
        store.close_with_shortfall(children[102], "in_hospital", "", WHO, T0)


def test_a_shortfall_close_happens_once(store):
    _, children = open_ticket(store)
    store.close_with_shortfall(children[101], "did_not_arrive", "", WHO, T0)
    with pytest.raises(CaseClosed):
        store.close_with_shortfall(children[101], "did_not_arrive", "", WHO, T0)
    assert store.db.execute("select count(*) from centre_shortfalls").fetchone()[0] == 1


@pytest.mark.parametrize("reason", tickets.SHORTFALL_REASONS)
def test_each_listed_reason_closes_the_centre_without_counting_it_resolved(store, reason):
    ticket_id, children = open_ticket(store)
    store.record_resolved(children[101], 115, "", WHO, T0 + timedelta(minutes=1))
    before = store.ticket(ticket_id, T0)
    at = T0 + timedelta(minutes=4)
    store.close_with_shortfall(children[101], reason, "سبب مكتوب" if reason == "other" else "", "مشرف الوردية", at)
    after = store.ticket(ticket_id, T0)
    centre_before, centre_after = before["centres"][0], after["centres"][0]
    for key in ("resolved", "closure", "shortfall"):
        assert centre_after[key] == centre_before[key]
    assert (after["resolved"], after["closure"], after["shortfall"]) == (before["resolved"], before["closure"], before["shortfall"])
    shown = card(store, children[101])
    assert shown["state"] == "closed" and shown["closed_by"] == "مشرف الوردية"
    record = centre_after["shortfall_record"]
    assert (record["short"], record["reason"], record["who"]) == (5, reason, "مشرف الوردية")
    assert record["at"] == at.isoformat(timespec="seconds")


def test_a_shortfall_with_no_update_records_in_progress_as_skipped(store):
    _, children = open_ticket(store)
    store.close_with_shortfall(children[101], "already_departed", "", WHO, T0)
    steps = {step["step"]: step for step in store.step_record(children[101])}
    assert steps["in_progress"]["skipped"] is True
    assert steps["closed"]["who"] == WHO


def test_the_board_shows_the_shortfall_line(store):
    _, children = open_ticket(store)
    store.record_resolved(children[101], 115, "", WHO, T0)
    store.close_with_shortfall(children[101], "in_hospital", "", WHO, T0)
    assert card(store, children[101])["shortfall_text"] == "قصور مبرَّر: 5 حجاج — الحاج في المستشفى"


def test_a_ten_digit_number_in_a_shortfall_note_is_masked(store):
    ticket_id, children = open_ticket(store)
    store.close_with_shortfall(children[101], "other", "رقم الجوال 0551234567", WHO, T0)
    assert "0551234567" not in str(store.ticket(ticket_id, T0))


def test_the_ticket_is_complete_when_every_centre_is_closed(store):
    ticket_id, children = open_ticket(store)
    store.record_resolved(children[102], 45, "", WHO, T0)
    store.close_with_shortfall(children[101], "in_hospital", "", WHO, T0)
    assert store.ticket(ticket_id, T0)["complete"] is True


# --- 6. the pages: operator forms, board card, response pack --------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

PIN = "4821"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def make_site(tmp_path, pin=None):
    clock = Clock()
    client = TestClient(create_app(db_path=tmp_path / "rasd.db", now=clock, pin=pin))
    client.clock = clock
    if pin:
        client.post("/pin", data={"pin": pin})
    client.post("/operator/board-name", data={"name": WHO})
    return client


@pytest.fixture
def site(tmp_path):
    client = make_site(tmp_path)
    yield client
    client.app.state.store.db.close()


@pytest.fixture
def locked(tmp_path):
    client = make_site(tmp_path, pin=PIN)
    yield client
    client.app.state.store.db.close()


def form(rows=(("101", "120", ""), ("102", "45", "2026-12-23T10:02")), number=NUMBER, kind="housing_confirmation", deadline="2026-12-23T16:00"):
    rows = list(rows) + [("", "", "")] * (tickets.ROWS - len(rows))
    return {"number": number, "kind": kind, "deadline": deadline,
            "centre": [r[0] for r in rows], "count": [r[1] for r in rows], "centre_deadline": [r[2] for r in rows]}  # fmt: skip


def enter(site, **fields):
    return site.post("/operator/tickets", data=form(**fields), follow_redirects=True)


def centres(site):
    return {c["centre"]: c for t in site.app.state.store.tickets(site.clock.now) for c in t["centres"]}


def test_the_form_enters_a_ticket_and_the_operator_page_shows_it(site):
    page = enter(site)
    assert copy.ticket_opened(NUMBER, 2) in page.text
    assert copy.SIMULATED_TICKET in page.text and copy.LIAISON_OFFICER in page.text
    assert set(centres(site)) == {101, 102}
    board_cards = [case for case in site.get("/api/board").json()["cases"] if case["ticket"]]
    assert len(board_cards) == 2


def test_the_ticket_section_and_its_label_are_on_the_operator_page_before_any_ticket(site):
    page = site.get("/operator").text
    assert copy.TICKETS_TITLE in page and copy.SIMULATED_TICKET in page


def test_a_ticket_without_the_board_name_is_not_entered(site):
    site.post("/operator/board-name", data={"name": ""})
    assert copy.NAME_NEEDED in enter(site).text
    assert centres(site) == {}


@pytest.mark.parametrize("fields, code", [
    ({"rows": [("101", "0", "")]}, "bad_count"),
    ({"rows": [("101", "10", ""), ("101", "5", "")]}, "duplicate_centre"),
    ({"rows": [("101", "10", "2026-12-23T18:00")]}, "row_after_ticket"),
    ({"deadline": ""}, "bad_deadline"),
    ({"number": "<b>"}, "bad_number"),
    ({"kind": "audit"}, "bad_kind"),
])  # fmt: skip
def test_a_bad_form_says_why_and_enters_nothing(site, fields, code):
    assert copy.TICKET_ERRORS[code] in enter(site, **fields).text
    assert centres(site) == {}


def test_the_resolved_form_records_x_with_arabic_digits(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    page = site.post(f"/operator/tickets/centres/{case_id}/resolved", data={"resolved": "٤٠", "note": "تأكد السكن"}, follow_redirects=True)
    assert copy.RESOLVED_SAVED in page.text
    assert centres(site)[101]["resolved"] == 40
    assert "حُلّ 40 من 120" in site.get("/board").text


def test_the_resolved_form_refuses_a_bad_x(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    page = site.post(f"/operator/tickets/centres/{case_id}/resolved", data={"resolved": "abc", "note": ""}, follow_redirects=True)
    assert copy.TICKET_ERRORS["bad_resolved"] in page.text
    assert centres(site)[101]["updates"] == []


def test_the_resolved_form_on_a_closed_centre_says_so(site):
    enter(site)
    case_id = centres(site)[102]["case_id"]
    site.post(f"/operator/tickets/centres/{case_id}/resolved", data={"resolved": "45"})
    page = site.post(f"/operator/tickets/centres/{case_id}/resolved", data={"resolved": "40"}, follow_redirects=True)
    assert copy.ALREADY_CLOSED in page.text


def test_the_boards_own_close_and_acknowledge_are_refused_on_a_centre(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    closing = site.post(f"/api/cases/{case_id}/close")
    assert closing.status_code == 409 and closing.json()["message"] == copy.TICKET_ERRORS["not_all_resolved"]
    taking = site.post(f"/api/cases/{case_id}/acknowledge")
    assert taking.status_code == 409 and taking.json()["message"] == copy.TICKET_ERRORS["ticket_card"]


def test_a_centre_card_on_the_board_has_no_close_or_acknowledge_button(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    board = site.get("/board/fragment").text
    assert f'data-action="close" data-case="{case_id}"' not in board
    assert f'data-action="acknowledge" data-case="{case_id}"' not in board


def test_the_board_shows_the_label_only_while_a_ticket_case_is_on_it(site):
    assert copy.SIMULATED_TICKET not in site.get("/board").text
    enter(site)
    assert copy.SIMULATED_TICKET in site.get("/board").text


def test_a_late_centre_moves_to_the_overdue_column(site):
    enter(site)
    site.clock.now = T0 + timedelta(minutes=3)
    late = site.get("/api/board").json()["sections"]["late"]
    assert [case["place"] for case in late] == ["مركز ضيافة 102"]


def test_with_the_pin_off_the_shortfall_form_closes_the_centre(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    page = site.post(f"/operator/tickets/centres/{case_id}/shortfall", data={"reason": "in_hospital", "note": ""}, follow_redirects=True)
    assert copy.SHORTFALL_CLOSED in page.text
    assert centres(site)[101]["state"] == "closed"


def test_the_shortfall_form_refuses_a_bad_reason(site):
    enter(site)
    case_id = centres(site)[101]["case_id"]
    page = site.post(f"/operator/tickets/centres/{case_id}/shortfall", data={"reason": "lost"}, follow_redirects=True)
    assert copy.TICKET_ERRORS["bad_reason"] in page.text
    assert centres(site)[101]["state"] != "closed"


# --- the supervisor PIN typed into the shortfall form (built with a real PIN) -----------------------------


def shortfall(locked, typed, reason="in_hospital", centre=101):
    case_id = centres(locked)[centre]["case_id"]
    data = {"reason": reason, "note": ""} | ({} if typed is None else {"supervisor_pin": typed})
    return locked.post(f"/operator/tickets/centres/{case_id}/shortfall", data=data, follow_redirects=True)


def test_a_shortfall_without_the_typed_pin_is_refused(locked):
    enter(locked)
    assert copy.SUPERVISOR_PIN_NEEDED in shortfall(locked, None).text
    assert copy.SUPERVISOR_PIN_NEEDED in shortfall(locked, "  ").text
    assert centres(locked)[101]["state"] != "closed"


def test_a_shortfall_with_a_wrong_typed_pin_is_refused(locked):
    enter(locked)
    assert copy.PIN_WRONG in shortfall(locked, "0000").text
    assert centres(locked)[101]["state"] != "closed"


def test_the_fifth_wrong_typed_pin_locks_even_the_right_one_for_a_while(locked):
    enter(locked)
    for _ in range(4):
        assert copy.PIN_WRONG in shortfall(locked, "0000").text
    assert copy.PIN_LOCKED in shortfall(locked, "0000").text
    assert copy.PIN_LOCKED in shortfall(locked, PIN).text
    assert centres(locked)[101]["state"] != "closed"
    locked.clock.now = T0 + timedelta(seconds=61)
    assert copy.SHORTFALL_CLOSED in shortfall(locked, PIN).text


def test_the_right_typed_pin_closes_with_a_shortfall(locked):
    enter(locked)
    assert copy.SHORTFALL_CLOSED in shortfall(locked, "٤٨٢١").text
    assert centres(locked)[101]["shortfall_record"]["who"] == WHO


def test_the_new_routes_ask_for_the_page_pin(locked):
    enter(locked)
    case_id = centres(locked)[101]["case_id"]
    stranger = TestClient(locked.app)
    for path in ("/operator/tickets", f"/operator/tickets/centres/{case_id}/resolved", f"/operator/tickets/centres/{case_id}/shortfall"):
        assert stranger.post(path, data={}, follow_redirects=False).status_code == 303, path
    assert stranger.get("/operator/tickets/1/pack", follow_redirects=False).status_code == 303
    assert centres(locked)[101]["updates"] == []


# --- the response pack ----------------------------------------------------------------------------------


def test_the_pack_prints_only_what_was_recorded(site):
    enter(site, rows=[("101", "120", ""), ("102", "45", ""), ("103", "10", "")])
    ids = {centre: c["case_id"] for centre, c in centres(site).items()}
    site.clock.now = T0 + timedelta(minutes=7)
    site.post(f"/operator/tickets/centres/{ids[101]}/resolved", data={"resolved": "115", "note": "اتصلنا على 0551234567"})
    site.post(f"/operator/tickets/centres/{ids[101]}/shortfall", data={"reason": "other", "note": "نُقلوا إلى مستشفى 0551234567"})
    site.post(f"/operator/tickets/centres/{ids[102]}/shortfall", data={"reason": "did_not_arrive"})
    pack = site.get("/operator/tickets/1/pack").text
    assert copy.SIMULATED_TICKET in pack and NUMBER in pack and copy.TICKET_KINDS["housing_confirmation"] in pack
    assert WHO in pack and copy.LIAISON_OFFICER in pack
    assert "0551234567" not in pack
    assert copy.shortfall_text(5, "other") in pack and "نُقلوا إلى مستشفى" in pack
    assert copy.shortfall_text(45, "did_not_arrive") in pack
    assert "10:07" in pack  # the update, the shortfall and the close carry their time
    # Centre 103 has no update: its in-progress step was never recorded, so the pack prints none for it.
    section_103 = pack.split('id="centre-103"')[1]
    assert copy.STEPS["in_progress"] not in section_103
    # Centre 102 closed with no update: in progress is printed as skipped, with no time.
    section_102 = pack.split('id="centre-102"')[1].split('id="centre-103"')[0]
    assert copy.STEP_STATES["skipped"] in section_102


def test_the_pack_of_a_ticket_that_does_not_exist_is_404(site):
    assert site.get("/operator/tickets/99/pack").status_code == 404


# --- 7. the demo scene --------------------------------------------------------------------------------------

from demo import scene  # noqa: E402


def test_the_scene_ticket_has_nine_invented_centres_and_exactly_one_early_deadline():
    assert [centre for centre, _, _ in scene.TICKET_CENTRES] == list(range(101, 110))
    assert all(35 <= count <= 180 for _, count, _ in scene.TICKET_CENTRES)
    assert [minutes for _, _, minutes in scene.TICKET_CENTRES if minutes is not None] == [2]
    assert scene.TICKET_NUMBER == "تجريبية-0417" and scene.TICKET_KIND == "housing_confirmation"
    assert scene.TICKET_HOURS == 6


def test_the_operator_button_enters_the_scene_ticket_and_one_centre_is_late_soon(site):
    assert copy.STEP_TICKET in site.get("/operator").text
    page = site.post("/operator/scene/ticket", follow_redirects=True)
    assert copy.ticket_opened(scene.TICKET_NUMBER, 9) in page.text
    site.clock.now = T0 + timedelta(minutes=3)
    sections = site.get("/api/board").json()["sections"]
    assert len([case for case in sections["now"] + sections["late"] if case["ticket"]]) == 9
    early = next(centre for centre, _, minutes in scene.TICKET_CENTRES if minutes)
    assert [case["place"] for case in sections["late"]] == [copy.centre_place(early)]


def test_the_scenario_card_tells_the_ticket_scene(site):
    card_page = site.get("/scenario-card").text
    assert copy.STEP_TICKET in card_page and copy.SIMULATED_TICKET in card_page and copy.OPEN_PACK in card_page


def test_the_progress_line_does_not_wear_the_merged_or_closed_colour(site):
    enter(site)
    board = site.get("/board/fragment").text
    line = board.split("حُلّ 0 من 120")[0].rsplit("<p", 1)[1]
    assert "stamp" not in line  # .stamp is --done: merged or closed, and nothing else


def test_the_ticket_kinds_use_the_monitoring_centres_own_words():
    # Owner's decision of 5 December 2026 (QUESTIONS.md 139): «طلب الترحيل», the ministry centre's wording.
    assert copy.TICKET_KINDS == {"housing_confirmation": "تأكيد السكن", "departure_request": "طلب الترحيل", "other": "أخرى"}
