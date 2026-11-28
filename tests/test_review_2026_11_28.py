"""What the outside review of 28 November 2026 found (items B to E). Each test is one finding.

No AI model and no network here. Every person, number and hotel is made up.
"""

import pytest

from rasd.privacy import redact

# --- B. one rule hides phone and ID numbers; lists of rooms stay ----------------------------------------------------


@pytest.mark.parametrize(
    "text, secret",
    [
        ("جواله +62 812-3456-7890", "7890"),
        ("جواله 0812-3456-7890", "7890"),
        ("جواله 98765 43210", "43210"),
        ("جواله +91 98765 43210", "43210"),
        ("جواله (0300) 1234567", "1234567"),
        ("جواله (+92) 300-1234567", "1234567"),
        ("جواله +92 300 1234567 412", "1234567"),
        ("جواله 0551234567 412", "0551234567"),
        ("هويته 1 0234 56789", "56789"),
        ("رقم الإقامة 2123 456 789", "789"),
        ("CNIC 35202-1234567-1", "1234567"),
        ("رقمه 12345678", "12345678"),
    ],
)
def test_phone_and_id_numbers_are_hidden(text, secret):
    safe, private = redact(text)
    assert secret not in safe
    assert private.other


@pytest.mark.parametrize(
    "text, kept",
    [
        ("هويته 1 0234 56789 غرفة 412", "غرفة 412"),
        ("جواله 0551234567 غرفته 412", "غرفته 412"),
        ("جواله +62 812-3456-7890 في الدور 3", "الدور 3"),
    ],
)
def test_a_room_after_a_phone_or_id_stays(text, kept):
    assert kept in redact(text)[0]


@pytest.mark.parametrize(
    "text",
    ["غرف 101 102 103 بدون موية", "الغرف 412 413 414 415 بدون موية", "غرف 1203 1204 1205", "غرفة 1203 الدور 12", "باص 9 يتحرك 5 ونص"],
)
def test_lists_of_rooms_and_small_numbers_stay(text):
    assert redact(text)[0] == text


# --- the owner's decision 121 (QUESTIONS.md 124): a run that starts with a country code is always a phone ----------


@pytest.mark.parametrize(
    "text, secret",
    [
        ("جواله 966 551 234 567", "551"),
        ("جواله 971 501 234 567", "501"),
        ("جواله 92 300 123 456", "300"),
        ("جواله 880 171 234 567", "171"),
        ("جواله 00966 551 234 567", "551"),
    ],
)
def test_a_run_starting_with_a_country_code_is_a_phone_even_if_it_looks_like_rooms(text, secret):
    safe, private = redact(text)
    assert secret not in safe and private.other


@pytest.mark.parametrize("text", ["غرف 101 102 103", "غرف 201 202 203", "غرف 920 921 922", "غرف 621 622 623"])
def test_room_lists_whose_first_room_only_begins_like_a_country_code_stay(text):
    assert redact(text)[0] == text


# --- D. the sender's token answers the question and sends the card; the board signs with its saved name -------------

from datetime import datetime  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import copy  # noqa: E402
from app.main import create_app  # noqa: E402
from rasd.cards import CardReading  # noqa: E402
from rasd.elm import SimulatedElm  # noqa: E402
from rasd.understand import Reading, build_report  # noqa: E402

UNCLEAR = "فيه شي في غرفة 412"
LOST = "عندنا حاج تايه في الاستقبال"


class Engine:
    elm = SimulatedElm()

    def read(self, text, photo_attached=False):
        kind = dict(type="lost_pilgrim", location_kind="none", number_words="", location_number="") if text == LOST else dict(
            type="unclear", location_kind="room", number_words="412", location_number="412")
        return build_report(text, Reading(hotel="", pilgrim_name="", risks=[], partial_words="", confidence="high", **kind))

    def read_card(self, image, media_type):
        return CardReading(is_marked_as_specimen=True, full_name="ZAHID KARIM", visa_number="9990007788")


def make_site(tmp_path, monkeypatch, pin="off"):
    monkeypatch.setenv("RASD_PIN", pin)
    return TestClient(create_app(engine=Engine(), db_path=tmp_path / "rasd.db", now=lambda: datetime(2026, 12, 23, 10)))


def send(site, text):
    return site.post("/api/reports", data={"text": text, "hotel": "برج السكينة"}).json()


def test_each_report_gets_its_own_random_token(tmp_path, monkeypatch):
    site = make_site(tmp_path, monkeypatch)
    first, second = send(site, UNCLEAR), send(site, UNCLEAR)
    assert len(first["token"]) >= 16 and first["token"] != second["token"]


def test_the_answer_needs_that_reports_token(tmp_path, monkeypatch):
    site = make_site(tmp_path, monkeypatch)
    mine, other = send(site, UNCLEAR), send(site, UNCLEAR)
    path = f"/api/reports/{mine['report_id']}/answer"
    for token in ("", other["token"]):
        refused = site.post(path, data={"reply": "انقطاع الماء", "token": token})
        assert refused.status_code == 403 and refused.json()["message"] == copy.NOT_YOUR_REPORT
    assert site.post(path, data={"reply": "انقطاع الماء", "token": mine["token"]}).status_code == 200


def test_the_card_needs_a_token_of_that_case_and_no_pin(tmp_path, monkeypatch):
    site = make_site(tmp_path, monkeypatch, pin="4821")
    report = send(site, LOST)
    path, photo = f"/api/cases/{report['case_id']}/card", {"photo": ("card.png", b"a photo", "image/png")}
    refused = site.post(path, data={"token": ""}, files=photo)
    assert refused.status_code == 403 and refused.json()["message"] == copy.NOT_YOUR_REPORT
    assert site.post(path, data={"token": report["token"]}, files=photo).json()["identified"] is True


def test_the_board_signs_with_the_name_saved_on_the_operator_page_not_with_what_the_caller_sends(tmp_path, monkeypatch):
    site = make_site(tmp_path, monkeypatch)
    case_id = send(site, LOST)["case_id"]
    assert site.post(f"/api/cases/{case_id}/acknowledge", data={"who": "دخيل"}).status_code == 400  # no name saved yet
    site.post("/operator/board-name", data={"name": "مشرف التجربة"})
    assert site.post(f"/api/cases/{case_id}/acknowledge", data={"who": "دخيل"}).status_code == 200
    events = site.get(f"/api/cases/{case_id}/events").json()["events"]
    assert {"مشرف التجربة"} == {event["who"] for event in events if event["what"] == "acknowledged"}


# --- E. one host for every printed link; a refused card in replay shows why and clears once identified ---------------


def test_the_board_operator_and_report_links_use_the_same_host_so_the_pin_cookie_reaches_the_big_screen():
    from urllib.parse import urlsplit

    from demo.run import address_lines

    links = [word for line in address_lines(["192.168.43.120"], port=8443, https=True) for word in line.split() if "://" in word]
    pages = {urlsplit(link).path: urlsplit(link).netloc for link in links}
    assert {"/board", "/operator", "/report"} <= set(pages)
    assert {pages["/board"], pages["/operator"], pages["/report"]} == {"192.168.43.120:8443"}


def test_a_card_refused_in_replay_shows_its_reason_to_the_supervisor_and_identifying_clears_the_waiting(tmp_path, monkeypatch):
    from demo import scene

    site = make_site(tmp_path, monkeypatch)
    site.post("/api/operator/mode", data={"mode": "replay"})
    report = site.post("/api/reports", data={"text": scene.COUNTER_NOTE, "hotel": scene.REPORTING_HOTEL}).json()
    case_id = report["case_id"]
    photo = {"photo": ("card.jpg", b"a phone photo", "image/jpeg")}
    assert site.post(f"/api/cases/{case_id}/card", data={"token": report["token"]}, files=photo).json()["message"] == copy.CARD_TO_SUPERVISOR
    assert copy.CARD_NOT_READ_REASON in site.get("/supervisor").text

    saved_card = {"photo": ("card.png", (scene.SCENE_DIR / scene.CARD_FILE).read_bytes(), "image/png")}
    assert site.post(f"/api/cases/{case_id}/card", data={"token": report["token"]}, files=saved_card).json()["identified"] is True
    case = next(case for case in site.get("/api/board").json()["cases"] if case["id"] == case_id)
    assert not case["waiting"]
    assert copy.CARD_NOT_READ_REASON not in site.get("/supervisor").text
