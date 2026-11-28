"""Owner's decisions 126 and 127 (QUESTIONS.md): the room-number rule is an ALLOW list.

A number (digits or spoken) is confirmed only when it is the only number in the message, the quote
check passes, no count or time word follows it, and one of these holds:
  a. it comes right after a singular place word of the same kind ("غرفة 412", "کمرہ نمبر 412");
  b. it comes right before one, in Urdu order ("3 منزل", "2 لفٹ");
  c. the whole message is shorthand: at most four words, the number among them ("مكيف 518").
Every other case goes to the supervisor. No AI model and no network here; every message is made up.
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


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        # a. right after a singular place word of the same kind
        ("غرفة 412 ما فيها موية من الصبح", "room", "412", "412"),
        ("بالغرفة 412 المكيف خربان من الصبح", "room", "412", "412"),
        ("رقم الغرفة 412 المكيف خربان من الصبح", "room", "412", "412"),
        ("الدور 3 الإضاءة طافية من الصبح", "floor", "3", "3"),
        ("المصعد 2 واقف من الصبح يا جماعة", "elevator", "2", "2"),
        ("کمرہ نمبر 412 میں پانی نہیں ہے", "room", "412", "412"),
        ("ما في موية في غرفة اربعمية واثنعش من الصبح", "room", "412", "اربعمية واثنعش"),
        ("الإضاءة طافية في الدور الثالث من الصبح", "floor", "3", "الثالث"),
        # b. right before one, in Urdu order
        ("3 منزل پر بجلی نہیں ہے", "floor", "3", "3"),
        ("2 لفٹ خراب ہے بھائی", "elevator", "2", "2"),
        # c. shorthand: at most four words
        ("مكيف 518", "room", "518", "518"),
        ("مكيف خربان 518", "room", "518", "518"),
        ("ما في موية 518", "room", "518", "518"),
    ],
)
def test_a_number_in_one_of_the_allowed_places_is_confirmed(message, kind, number, words):
    assert confirmed(read_as(message, kind, number, words))


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        ("المكيف 412 خربان من الصبح", "room", "412", "412"),  # no place word, and more than four words
        ("الحاج في 412 ومحتاج مساعدة", "room", "412", "412"),
        ("3 غرف بدون موية", "room", "3", "3"),  # a plural place word: a count, never a location
        ("عندنا 3 أدوار بدون كهرباء", "floor", "3", "3"),
        ("2 مصاعد واقفة", "elevator", "2", "2"),
        ("5 ساعات", "room", "5", "5"),  # shorthand, but a time
        ("ضاعت 3 شنط", "room", "3", "3"),  # shorthand, but a count
        ("الدور 3 الإضاءة طافية", "room", "3", "3"),  # a place word of another kind
        ("3 منزل پر بجلی نہیں ہے", "room", "3", "3"),
        ("غرفة 412 في الدور 4", "room", "412", "412"),  # not the only number
        ("غرفة 412 ما فيها موية", "room", "412", "اربعمية وثلاثطعش"),  # the quote reads as another number
    ],
)
def test_every_other_number_goes_to_the_supervisor(message, kind, number, words):
    report = read_as(message, kind, number, words)
    assert not confirmed(report) and report.needs_confirmation


# --- decision 127: "مرة" means "again" only in four exact phrases ------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "المكيف خرب مرة ثانية في غرفة 518",
        "مره ثانيه الموية مقطوعة في غرفة 518",
        "ثاني مرة يخرب المكيف في غرفة 518",
        "المكيف خرب مرة ثالثة في غرفة 518",
    ],
)
def test_the_four_again_phrases_are_not_a_number(message):
    assert confirmed(read_as(message, "room", "518", "518"))


@pytest.mark.parametrize(
    "message",
    ["للمرة الثالثة المكيف خربان في غرفة 518", "غرفة 518 المكيف رجع خرب المرة الثانية"],
)
def test_other_phrases_with_an_ordinal_are_a_second_number(message):
    assert not confirmed(read_as(message, "room", "518", "518"))


def test_an_ordinal_right_after_a_place_word_stays_a_number_even_before_mara():
    # "مرة" alone means "very" in Hijazi and Gulf Arabic: "the fourth floor is very hot".
    assert confirmed(read_as("الدور الرابع مرة حار والمكيف ما يشتغل", "floor", "4", "الرابع"))
