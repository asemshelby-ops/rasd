"""Owner's decisions 129 and 130 (QUESTIONS.md). No AI model and no network here; everything is made up."""

from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import Store
from rasd.understand import Reading, build_report

AT = datetime(2026, 12, 23, 10, 0)
RECORD = SimpleNamespace(company="شركة متخيلة", hotel="برج السكينة", room="412", supervisor="مشرف متخيل")


def lost_report(confidence="high"):
    reading = Reading(
        type="lost_pilgrim", hotel="", location_kind="none", number_words="", location_number="", pilgrim_name="",
        risks=[], partial_words="", confidence=confidence,
    )  # fmt: skip
    return build_report("عندنا حاج تايه", reading)


def waiting(store, case_id) -> bool:
    return next(case for case in store.board(AT) if case["id"] == case_id)["waiting"]


# --- 130. confirm() and answer_question() clear the card's wait, so identify() never undoes them --------------------


def test_a_case_confirmed_after_its_card_was_refused_stays_confirmed_when_the_pilgrim_is_identified(tmp_path):
    store = Store(tmp_path / "rasd.db")
    _, case_id, _ = store.add_report(lost_report(confidence="low"), AT, "برج السكينة", "text", "a")
    assert waiting(store, case_id)  # it waited for the supervisor before the card
    store.send_to_supervisor(case_id, AT, "card not read in replay")
    store.confirm(case_id, "مشرف التجربة", AT)
    store.identify(case_id, "ZAHID KARIM", "9990007788", RECORD, AT)
    assert not waiting(store, case_id)


def test_a_case_answered_after_its_card_was_refused_stays_answered_when_the_pilgrim_is_identified(tmp_path):
    store = Store(tmp_path / "rasd.db")
    report_id, case_id, _ = store.add_report(lost_report(), AT, None, "text", "a")  # no hotel: a question is open
    assert waiting(store, case_id)
    store.send_to_supervisor(case_id, AT, "card not read in replay")
    store.answer_question(report_id, "برج السكينة", AT)
    store.identify(case_id, "ZAHID KARIM", "9990007788", RECORD, AT)
    assert not waiting(store, case_id)


# --- 129. clearing the demo starts a new demo session, which the phone page compares ---------------------------------


def test_clearing_the_demo_gives_the_reporting_page_a_new_session(tmp_path, monkeypatch):
    monkeypatch.setenv("RASD_PIN", "off")
    site = TestClient(create_app(engine=SimpleNamespace(), db_path=tmp_path / "rasd.db", now=lambda: AT))
    before = site.app.state.store.setting("demo_session", "")
    assert before and before in site.get("/report").text
    site.post("/api/operator/reset", data={"confirm": "yes"})
    after = site.app.state.store.setting("demo_session", "")
    assert after and after != before and after in site.get("/report").text
