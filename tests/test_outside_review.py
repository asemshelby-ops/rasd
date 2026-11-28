"""What the outside review of 27 November 2026 found. Each test is one finding.

No AI model and no network here. Everything is invented.
"""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from tests.sender_client import SenderClient

from app import copy
from app.main import create_app
from rasd.elm import SimulatedElm
from rasd.understand import Reading, build_report

HOTEL = "برج السكينة"


def reading(**fields) -> Reading:
    base = dict(
        type="water", hotel="", location_kind="room", number_words="907", location_number="907", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    base.update(fields)
    return Reading(**base)


class Engine:
    def __init__(self):
        self.elm, self.read_texts = SimulatedElm(), []

    def read(self, text, photo_attached=False):
        self.read_texts.append(text)
        return build_report(text, reading(), photo_attached=photo_attached)


def make_site(tmp_path, **options):
    engine = Engine()
    client = SenderClient(create_app(engine=engine, db_path=tmp_path / "rasd.db", now=lambda: datetime(2026, 12, 23, 10), **options))
    client.engine = engine
    return client


def a_case(site) -> int:
    return site.post("/api/reports", data={"text": "ما في موية في غرفة 907", "hotel": HOTEL}).json()["case_id"]


# --- 2. the case actions ask for the PIN; a closed case cannot be confirmed ------------------------------------

CASE_ACTIONS = ["acknowledge", "confirm", "close"]  # the card needs the sender's token instead (review of 28 November)


@pytest.mark.parametrize("action", CASE_ACTIONS)
def test_without_the_pin_a_case_action_is_refused(tmp_path, monkeypatch, action):
    monkeypatch.setenv("RASD_PIN", "4821")
    site = make_site(tmp_path)
    case_id = a_case(site)
    files = {"photo": ("card.png", b"a photo", "image/png")} if action == "card" else None
    reply = site.post(f"/api/cases/{case_id}/{action}", data={"who": "أي أحد"}, files=files)
    assert reply.status_code == 401
    assert reply.json()["message"] == copy.PIN_NEEDED


def test_with_the_pin_a_case_action_works(tmp_path, monkeypatch):
    monkeypatch.setenv("RASD_PIN", "4821")
    site = make_site(tmp_path)
    case_id = a_case(site)
    site.post("/pin", data={"pin": "4821"})
    assert site.post(f"/api/cases/{case_id}/acknowledge", data={"who": "مشرف التجربة"}).status_code == 200


def test_a_closed_case_cannot_be_confirmed(tmp_path):
    site = make_site(tmp_path)
    case_id = a_case(site)
    assert site.post(f"/api/cases/{case_id}/close", data={"who": "مشرف التجربة"}).status_code == 200
    reply = site.post(f"/api/cases/{case_id}/confirm", data={"who": "مشرف التجربة"})
    assert reply.status_code == 409
    assert reply.json()["message"] == copy.ALREADY_CLOSED
    assert "confirmed" not in site.get(f"/api/cases/{case_id}/events").text


# --- 4. the benchmark can print every question ask-back can put ---------------------------------------------------


@pytest.mark.parametrize("field", ["type", "place", "hotel", "hotel_confirm", "name"])  # every Question.field in rasd/askback.py
def test_every_ask_back_question_has_an_arabic_label_in_the_scoring(field):
    from rasd import scoring

    assert scoring._shown("ask", field)


# --- 5. in replay mode an unknown message never waits for the internet ----------------------------------------------


def test_in_replay_mode_an_unknown_message_goes_to_the_supervisor_at_once_without_the_live_reader(tmp_path):
    import time

    site = make_site(tmp_path)  # the replay engine is built by the app itself, from the saved scene
    site.post("/api/operator/mode", data={"mode": "replay"})
    started = time.monotonic()
    reply = site.post("/api/reports", data={"text": "ما في موية في غرفة 907", "hotel": HOTEL}).json()
    assert time.monotonic() - started < 3
    assert site.engine.read_texts == []  # the live reader was never asked
    case = next(case for case in site.get("/api/board").json()["cases"] if case["id"] == reply["case_id"])
    assert reply["type"] == "unclear" and case["priority"] == "urgent" and case["waiting"]


# --- 7. foreign phone numbers and spaced ID numbers are hidden too (all numbers made up) ----------------------------

from rasd.privacy import redact  # noqa: E402


@pytest.mark.parametrize(
    "text, secret",
    [
        ("جوال ابنه +92 300 1234567", "1234567"),
        ("جوال ابنه 0092 300 1234567", "1234567"),
        ("رقمه +20 100 123 4567", "4567"),
        ("رقمه +20-100-123-4567", "4567"),
        ("جواله الباكستاني 0300 1234567", "1234567"),
        ("جواله المصري 0100 123 4567", "4567"),
        ("هويته 1 0234 56789", "56789"),
        ("رقم الإقامة 2123 456 789", "789"),
        ("CNIC 35202-1234567-1", "1234567"),
    ],
)
def test_foreign_phone_numbers_and_spaced_id_numbers_are_hidden(text, secret):
    safe, private = redact(text)
    assert secret not in safe
    assert private.other


@pytest.mark.parametrize(
    "text", ["الغرف 412 413 414 بدون موية", "غرفة 1203 الدور 12 ما فيها كهرباء", "من 5 ساعات في الدور الثالث", "الغرف 101 102 103 104 بدون موية"]
)
def test_lists_of_rooms_are_still_not_hidden(text):
    assert redact(text)[0] == text


# --- 9. when live speech to text fails, its own error is the one kept -------------------------------------------------


def test_the_live_voice_error_is_kept_when_the_saved_notes_are_tried_first():
    from rasd.voice import FirstThatWorks, SavedTranscripts, VoiceError

    class Live:
        def transcribe(self, audio, filename):
            raise VoiceError("the speech-to-text key was rejected (401)")

    # The order of make_transcriber: the saved notes first, then the live service.
    with pytest.raises(VoiceError, match="401"):
        FirstThatWorks(SavedTranscripts({}), Live()).transcribe(b"a new recording", "note.m4a")
