"""Owner's decision 128 (QUESTIONS.md): privacy, when in doubt, mask.

Every run of seven or more digits is hidden, whatever the separators, and so is a passport shape
(letters and digits, with or without a space). The only exception is a list of rooms right after
"غرف" or "الغرف", made of same-length groups of 3 or 4 digits. Every number here is made up.
"""

import pytest

from rasd.privacy import redact
from rasd.understand import Reading, build_report

NBSP, EN_DASH = chr(0xA0), chr(0x2013)  # written by code point: neither shows in an editor


@pytest.mark.parametrize(
    "text, secret",
    [
        ("رقمه 1234567", "1234567"),
        ("رقمه 123 4567", "4567"),
        ("جواله 055 123 4567", "4567"),
        (f"جواله 055{NBSP}123{NBSP}4567", "4567"),
        (f"جواله 055{EN_DASH}123{EN_DASH}4567", "4567"),
        ("جواله 055/123/4567", "4567"),
        ("جواله 055.123.4567", "4567"),
        ("جواله (055) 123 4567", "4567"),
        ("جواله 966 551 234 567", "551"),
        ("معه الجواز A1234567", "1234567"),
        ("الورقة فيها A 1234567", "1234567"),
        ("الورقة فيها AB-123456", "123456"),
        ("غرفة 412 413 414 بدون موية", "413"),
        ("412 413 414 بدون موية", "413"),
        ("غرف 101 1102 1103 بدون موية", "1102"),  # groups of different lengths
        ("غرف 966 967 968 بدون موية", "967"),  # starts with a country code (decision 124)
    ],
)
def test_seven_digits_or_a_passport_shape_are_hidden(text, secret):
    safe, private = redact(text)
    assert secret not in safe
    assert private.other or private.passport


@pytest.mark.parametrize(
    "text",
    ["غرف 101 102 103 بدون موية", "الغرف 412 413 414 بدون موية", "الغرف 1203 1204 1205", "والغرف 101 102 103"],
)
def test_a_room_list_right_after_ghuraf_stays(text):
    assert redact(text)[0] == text


@pytest.mark.parametrize("text", ["غرفة 1203 الدور 12", "باص 9 يتحرك 5 ونص", "غرفة 412 في الدور 4", "مكيف 518"])
def test_numbers_under_seven_digits_stay(text):
    assert redact(text)[0] == text


def test_a_masked_room_list_sends_the_report_to_the_supervisor():
    safe, _ = redact("غرفة 412 413 414 بدون موية")
    reading = Reading(
        type="water", hotel="", location_kind="room", number_words="412", location_number="412", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    report = build_report(safe, reading)
    assert report.needs_confirmation and "number_not_confirmed" in report.reasons
