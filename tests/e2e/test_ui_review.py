"""The three behaviour bugs of the interface review of 29 November 2026, in a real browser.

Run with: python -m pytest -m e2e -q
"""

import pytest
from playwright.sync_api import expect

from app import copy
from demo import scene
from tests.e2e.test_demo import BIG_SCREEN, PHONE, REPORT_PAGE, SIGNED_BY, a_case_on_the_board, send_voice_note

pytestmark = pytest.mark.e2e


def test_enter_in_the_typed_answer_sends_the_answer_and_not_the_main_form(open_page, site):
    """A water report with no room number: the question has no buttons, the sender types the room."""
    from rasd.understand import Reading, build_report

    no_room = Reading(
        type="water", hotel="", location_kind="room", number_words="", location_number="", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    site.engine.read = lambda text, photo_attached=False: build_report(text, no_room, photo_attached=photo_attached)
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    phone.fill("#text", "ما في موية في الغرفة")  # invented
    phone.get_by_role("button", name=copy.SEND).click()
    typed = phone.locator("#chat .options input")
    expect(typed).to_be_visible(timeout=8000)

    with phone.expect_response("**/answer") as answered:
        typed.fill("305")  # invented
        typed.press("Enter")
    assert answered.value.status == 200
    expect(phone.locator("#report-message")).not_to_have_text(copy.EMPTY_MESSAGE)
    expect(phone.locator("#chat .options")).to_have_count(0)


def test_closing_a_case_takes_a_second_tap(open_page, site):
    board = a_case_on_the_board(open_page, site)
    board.request.post(site.url + "/operator/board-name", form={"name": SIGNED_BY})
    case = board.locator("article[data-case]")
    close = case.locator('button[data-action="close"]')

    close.click()
    expect(close).to_have_text(copy.CLOSE_AGAIN)
    board.wait_for_timeout(1500)  # a board refresh or two go by: still open
    expect(case).not_to_have_attribute("data-state", "closed")

    close.click()
    expect(case).to_have_attribute("data-state", "closed")


def test_the_close_button_goes_back_when_the_second_tap_does_not_come(open_page, site):
    board = a_case_on_the_board(open_page, site)
    close = board.locator('article[data-case] button[data-action="close"]')
    close.click()
    expect(close).to_have_text(copy.CLOSE_AGAIN)
    expect(close).to_have_text(copy.CLOSE, timeout=6000)


def test_acknowledge_is_the_filled_button_and_close_the_outlined_one(open_page, site):
    board = a_case_on_the_board(open_page, site)
    case = board.locator("article[data-case]")
    background = "el => getComputedStyle(el).backgroundColor"
    filled = case.locator('button[data-action="acknowledge"]').evaluate(background)
    outlined = case.locator('button[data-action="close"]').evaluate(background)
    assert filled == "rgb(16, 32, 43)", filled  # --text
    assert outlined == "rgb(255, 255, 255)", outlined  # --card


def test_a_voice_note_is_one_bubble_that_becomes_what_was_heard(open_page, operator):
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    send_voice_note(phone, scene.COUNTER_FILE)
    expect(phone.locator("#chat li.theirs")).to_have_count(1, timeout=8000)
    mine = phone.locator("#chat li.mine")
    expect(mine).to_have_count(1)
    expect(mine).to_contain_text(copy.HEARD + ": ")
