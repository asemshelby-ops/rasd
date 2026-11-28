"""Owner's decision 117 (QUESTIONS.md): one rule for a room, floor or elevator number.

A number is confirmed only if ALL hold:
1. it is the only number in the message, digits or spoken words alike;
2. no count or time word follows it;
3. if a place word comes before it, that word is for the same kind of place;
4. the same checks apply to spoken numbers: words never confirm what digits would not.
Anything else goes to the supervisor. No AI model and no network here; every message is made up.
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
        ("مكيف 518", "room", "518", "518"),
        ("ما في موية في غرفة 412", "room", "412", "412"),
        ("بالغرفة رقم ٤١٢ ما في كهرباء", "room", "412", "٤١٢"),
        ("ما في موية في غرفة اربعمية واثنعش", "room", "412", "اربعمية واثنعش"),
        ("غرفة 412 يعني اربعمية واثنعش", "room", "412", "412"),  # the same number twice
        ("الإضاءة طافية في الدور السابع", "floor", "7", "السابع"),
        ("الإضاءة طافية في المنزل 7", "floor", "7", "7"),
        ("الإضاءة طافية في فلور 7", "floor", "7", "7"),
        ("ما في مية في غرفة 412", "room", "412", "412"),  # "مية" alone is water here, not a hundred
    ],
)
def test_the_only_number_with_nothing_against_it_is_confirmed(message, kind, number, words):
    assert confirmed(read_as(message, kind, number, words))


@pytest.mark.parametrize(
    "message, kind, number, words",
    [
        # 1. another number in the message, digits or words
        ("المكيف خربان من خمس ساعات في الدور الثالث", "floor", "3", "الثالث"),
        ("المكيف خربان من 5 ساعات في الدور الثالث", "floor", "3", "الثالث"),
        ("باص 9 تأخر والحاج في غرفة 412", "room", "412", "412"),
        ("الحاج عمره 70 سنة وهو في غرفة 412", "room", "412", "412"),
        ("غرفة 412 في الدور 4", "room", "412", "412"),
        ("غرفة 220 لا استنى 202", "room", "202", "202"),
        ("غرفة ثلاثمية وثلاثين لا قصدي 303", "room", "303", "303"),
        # 2. a count or time word after it, Arabic or Urdu, digits or words
        ("المكيف خربان من خمس ساعات في الدور", "floor", "5", "خمس"),
        ("ضاعت ثلاث شنط", "room", "3", "ثلاث"),
        ("پانی 5 گھنٹے سے نہیں ہے", "room", "5", "5"),
        ("3 حاجی کمرے میں ہیں", "room", "3", "3"),
        ("4 لوگ بیمار ہیں", "room", "4", "4"),
        ("2 بجے سے بجلی نہیں", "room", "2", "2"),
        ("10 منٹ سے انتظار", "room", "10", "10"),
        ("کھانا 3 دن سے نہیں ملا", "room", "3", "3"),
        # 3. a place word of another kind before it, digits or words
        ("الإضاءة طافية في الدور 3", "room", "3", "3"),
        ("الإضاءة طافية في الدور الثالث", "room", "3", "الثالث"),
        ("الإضاءة طافية في المنزل 7", "room", "7", "7"),
        # the quote reads as another number
        ("ما في موية في غرفة 412", "room", "412", "اربعمية وثلاثطعش"),
        # the number is not in the message at all
        ("ما في موية في الغرفة", "room", "412", "اربعمية واثنعش"),
    ],
)
def test_anything_else_goes_to_the_supervisor(message, kind, number, words):
    report = read_as(message, kind, number, words)
    assert not confirmed(report) and report.needs_confirmation


# --- the owner's decision 119 (QUESTIONS.md 122): "مية" right after a place word is a hundred, and is checked --------


@pytest.mark.parametrize("message", ["غرفة مية ما فيها كهرباء", "الكهرباء طافية في الدور مية"])
def test_mia_right_after_a_place_word_is_read_as_a_hundred_and_goes_to_the_supervisor(message):
    kind = "floor" if "الدور" in message else "room"
    report = read_as(message, kind, "100", "مية")
    assert not confirmed(report) and report.needs_confirmation


def test_mia_right_after_a_place_word_counts_as_another_number():
    # Read as water, "مية" would leave 412 as the only number and confirm it; as a hundred it is a second number.
    assert not confirmed(read_as("غرفة مية لا قصدي 412", "room", "412", "412"))


def test_mia_alone_elsewhere_is_still_water():
    assert confirmed(read_as("ما في مية في غرفة 412", "room", "412", "412"))


# --- the owner's decision 120 (QUESTIONS.md 123): "مرة ثانية" means again, it is not a number -------------------------


@pytest.mark.parametrize(
    "message",
    [
        "المكيف خرب مرة ثانية في غرفة 518",
        "مره ثانيه الموية مقطوعة في غرفة 518",
        "ثاني مرة يخرب المكيف في غرفة 518",
        "المكيف خرب مرة ثالثة في غرفة 518",
        # "للمرة الثالثة" and "المرة الثانية" were here; decision 127 keeps only four exact phrases
        # (tests/test_decision_126.py now checks that they go to the supervisor).
    ],
)
def test_again_is_not_a_second_number(message):
    assert confirmed(read_as(message, "room", "518", "518"))


def test_an_ordinal_that_is_not_about_again_is_still_a_number():
    assert confirmed(read_as("الإضاءة طافية في الدور الثاني", "floor", "2", "الثاني"))
    assert not confirmed(read_as("غرفة 518 في الدور الثاني", "room", "518", "518"))
