"""The owner's decisions of 28 November 2026 (QUESTIONS.md, decisions 111 to 115).

The room-number rule, as the owner narrowed it (decision 111):

a. Digits written in the message confirm the number only right after a word for that place
   (غرفة, دور, room, floor, ...), with a short glued prefix allowed and "رقم" allowed between.
b. If the model's quoted words read as another number than the one it returned, the report
   always goes to the supervisor.

No AI model and no network here. Every message and number is made up.
"""

import pytest

from rasd.understand import Reading, build_report


def read_as(message, kind, number, words):
    reading = Reading(
        type="ac", hotel="", location_kind=kind, number_words=words, location_number=number, pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    return build_report(message, reading)


def confirmed(report) -> bool:
    return "number_not_confirmed" not in report.reasons


HOURS = "المكيف خربان من 5 ساعات في الدور الثالث"


def test_floor_5_taken_from_five_hours_goes_to_the_supervisor():
    report = read_as(HOURS, "floor", "5", "5")
    assert not confirmed(report) and report.needs_confirmation


def test_floor_5_with_the_words_third_floor_goes_to_the_supervisor():
    report = read_as(HOURS, "floor", "5", "الثالث")
    assert not confirmed(report) and report.needs_confirmation


def test_the_third_floor_read_as_3_goes_to_the_supervisor_too():
    # Changed by decision 117: "5" is another number in the message, so nothing is confirmed.
    assert not confirmed(read_as(HOURS, "floor", "3", "الثالث"))


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        ("ما في موية في غرفة 412", "room", "412", "412"),
        ("ما في موية في غرفة 412", "room", "412", ""),
        ("بالغرفة رقم ٤١٢ ما في كهرباء", "room", "412", "٤١٢"),
        ("رقم الغرفة 412 المكيف خربان", "room", "412", "412"),
        ("ما في موية بغرفة412", "room", "412", "412"),
        ("کمرہ نمبر ۴۱۲ میں پانی نہیں ہے", "room", "412", "۴۱۲"),
        ("no water in Room 412", "room", "412", "412"),
        ("الإضاءة طافية في الدور 7", "floor", "7", "7"),
        ("المصعد 2 واقف", "elevator", "2", "2"),
    ],
)
def test_digits_right_after_a_place_word_stay_confirmed(message, kind, number, words):
    assert confirmed(read_as(message, kind, number, words))


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        ("غرفة 412 في الدور 3", "room", "3", "3"),  # the 3 is a floor, not a room
        ("3 حجاج في غرفة 412 ما عندهم موية", "room", "3", "3"),
    ],
)
def test_digits_not_right_after_a_word_for_that_place_go_to_the_supervisor(message, kind, number, words):
    assert not confirmed(read_as(message, kind, number, words))


# --- decision 115: the only number in the message confirms it, unless a time or count word follows -------------------


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        ("مكيف 518", "room", "518", "518"),
        ("مكيف 518 ما يبرد", "room", "518", ""),
        ("المكيف ٥١٨ خربان", "room", "518", "٥١٨"),
        # "الماء مقطوع 518 و الحاج تعبان" was here: five words and no place word, so decision 126 sends it
        # to the supervisor.
    ],
)
def test_the_only_number_of_the_message_is_confirmed(message, kind, number, words):
    assert confirmed(read_as(message, kind, number, words))


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        ("من 5 ساعات في الدور الثالث", "floor", "5", "5"),
        ("مكيف خربان من 5 ساعات", "room", "5", "5"),
        ("المكيف واقف من 7 دقايق", "room", "7", "7"),
        ("فيه 4 حجاج بدون موية", "room", "4", "4"),
        ("فيه 4 حجاجنا بدون موية", "room", "4", "4"),
        ("ما فيه موية من 3 أيام", "room", "3", "3"),
        ("مكيف 518 خربان من 2 ساعة", "room", "518", "518"),  # two numbers: not the only one
    ],
)
def test_a_number_that_counts_time_or_people_or_is_not_alone_is_not_confirmed(message, kind, number, words):
    assert not confirmed(read_as(message, kind, number, words))


@pytest.mark.parametrize(
    "message, kind, number",
    [
        ("غرفة 220 لا استنى 202", "room", "220"),
        ("غرفة 220 لا استنى 202", "room", "202"),
        ("الدور 6 لا قصدي الدور 9", "floor", "9"),
    ],
)
def test_two_different_numbers_for_the_same_place_send_the_report_to_the_supervisor(message, kind, number):
    report = read_as(message, kind, number, number)
    assert not confirmed(report) and report.needs_confirmation


def test_quoted_words_for_another_number_send_the_report_to_the_supervisor_even_when_the_digits_are_written():
    report = read_as("ما في موية في غرفة 412", "room", "412", "اربعمية وثلاثطعش")
    assert not confirmed(report) and report.needs_confirmation


def test_a_room_said_in_words_is_still_confirmed_by_our_parser():
    assert confirmed(read_as("ما في موية في غرفة اربعمية واثنعش", "room", "412", "اربعمية واثنعش"))


# --- owner's decision of 28 November 2026: the printed reporting link carries the scene's hotel ---------------------


def test_the_printed_reporting_link_opens_the_page_on_the_scenes_hotel():
    from urllib.parse import parse_qs, urlsplit

    from demo import scene
    from demo.run import address_lines

    link = next(word for line in address_lines(["192.168.43.120"], port=8443, https=True) for word in line.split() if "/report" in word)
    assert link.isascii()  # a Windows terminal shows Arabic badly, so the name is written %-encoded
    assert parse_qs(urlsplit(link).query)["hotel"] == [scene.REPORTING_HOTEL]


# --- owner's decision of 28 November 2026: in replay mode an unknown card photo goes to the supervisor at once ----------


def test_in_replay_a_card_photo_that_is_not_the_saved_one_sends_the_case_to_the_supervisor_at_once(tmp_path):
    import time
    from datetime import datetime

    from fastapi.testclient import TestClient

    from tests.sender_client import SenderClient

    from app import copy
    from app.main import create_app
    from demo import scene
    from rasd.elm import SimulatedElm

    class Live:
        elm, asked = SimulatedElm(), []

        def read_card(self, image, media_type):
            self.asked.append("card")
            time.sleep(5)  # the dead internet

    live = Live()
    site = SenderClient(create_app(engine=live, db_path=tmp_path / "rasd.db", now=lambda: datetime(2026, 12, 23, 10)))
    site.post("/api/operator/mode", data={"mode": "replay"})
    case_id = site.post("/api/reports", data={"text": scene.COUNTER_NOTE, "hotel": scene.REPORTING_HOTEL}).json()["case_id"]
    started = time.monotonic()
    reply = site.post(f"/api/cases/{case_id}/card", files={"photo": ("card.jpg", b"a phone photo", "image/jpeg")})
    assert time.monotonic() - started < 3
    assert live.asked == []
    assert reply.status_code == 200 and reply.json()["message"] == copy.CARD_TO_SUPERVISOR
    case = next(case for case in site.get("/api/board").json()["cases"] if case["id"] == case_id)
    assert case["waiting"]
    assert any(waiting["id"] == case_id for waiting in site.app.state.store.waiting(datetime(2026, 12, 23, 10)))


def test_the_only_number_does_not_confirm_a_place_of_another_kind():
    # Build choice under decision 115: "الدور 3" names a floor, so it does not confirm room 3.
    assert not confirmed(read_as("الإضاءة طافية في الدور 3", "room", "3", "3"))


# --- decision 116: Hajj counting words -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    ["ضاعت 3 شنط", "ضاعت 3 شنطة", "ناقص 3 وجبات", "تأخر 3 باصات", "ضاعت 3 بطاقات", "3 كراسي مكسورة",
     "ضاعت 3 أساور", "رحنا 3 مرات", "3 كراتين ماء ناقصة", "بالـ 3 حقائب", "3 بیگ گم ہو گئے"],
)  # fmt: skip
def test_a_number_of_bags_meals_buses_or_cards_is_not_a_room(message):
    assert not confirmed(read_as(message, "room", "3", "3"))


def test_the_problem_then_the_digits_is_still_confirmed():
    assert confirmed(read_as("مكيف 518", "room", "518", "518"))
