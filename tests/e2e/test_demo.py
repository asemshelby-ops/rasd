"""The demo, end to end in a real browser: phone page, board, operator page. Replay mode only.

Run with: python -m pytest -m e2e -q
"""

import time

import pytest
from playwright.sync_api import expect

from app import copy
from demo import scene

pytestmark = pytest.mark.e2e

PHONE = (390, 844)
BIG_SCREEN = (1920, 1080)
REPORT_PAGE = f"/report?hotel={scene.REPORTING_HOTEL}"
SIGNED_BY = "مشرف التجربة"  # invented


def send_voice_note(phone, file_name):
    """The phone's own recorder file, attached with the "+": the page sends it as soon as it is chosen."""
    phone.set_input_files("#audio-file", str(scene.SCENE_DIR / file_name))


def test_a_voice_note_from_the_phone_reaches_the_board_and_is_closed_with_a_name(open_page, operator):
    operator.fill("#board-name", SIGNED_BY)
    operator.get_by_role("button", name=copy.BOARD_NAME_SAVE).click()
    expect(operator.get_by_role("status")).to_have_text(f"{copy.BOARD_NAME_NOW}: {SIGNED_BY}")

    board = open_page("/board", *BIG_SCREEN)
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    started = time.monotonic()
    send_voice_note(phone, scene.COUNTER_FILE)
    case = board.locator("article[data-case]")
    expect(case).to_have_count(1, timeout=8000)
    assert time.monotonic() - started < 8

    case.locator('button[data-action="acknowledge"]').click()
    expect(case.get_by_text(copy.ACKNOWLEDGED, exact=True)).to_be_visible()
    close = case.locator('button[data-action="close"]')
    close.click()  # the first tap asks for a second one
    expect(close).to_have_text(copy.CLOSE_AGAIN)
    close.click()
    expect(case).to_have_attribute("data-state", "closed")
    expect(case.get_by_text(f"{copy.CLOSED_BY} {SIGNED_BY}")).to_be_visible()

    steps = phone.locator("#chat [data-steps-of] li.step")
    expect(steps).to_have_count(4)
    # The phone asks again every 3 seconds: all four reached, none left to do and none skipped.
    expect(phone.locator("#chat li.step-todo, #chat li.step-skipped")).to_have_count(0, timeout=8000)
    for key in copy.STEPS:
        expect(phone.locator(f"#chat li.step-{key}")).to_have_count(1)


def test_two_reports_of_the_same_lost_pilgrim_in_the_same_second_are_one_case_with_nothing_private_on_the_board(
    open_page, operator
):
    board = open_page("/board", *BIG_SCREEN)
    phones = [open_page(REPORT_PAGE, *PHONE, phone=True) for _ in range(2)]
    started = time.monotonic()
    send_voice_note(phones[0], scene.COUNTER_FILE)  # the counter employee, in Arabic
    send_voice_note(phones[1], scene.PILGRIM_FILE)  # the pilgrim himself, in Urdu, who says his name
    assert time.monotonic() - started < 1

    for phone in phones:  # both were answered
        expect(phone.locator("#chat li.theirs")).to_have_count(1, timeout=8000)
    case = board.locator("article[data-case]")
    expect(case).to_have_count(1, timeout=8000)
    expect(case).to_have_attribute("data-count", "2")
    expect(case.locator(".stamp")).to_contain_text(copy.count_text(2))

    shown = board.content()  # the text and the attributes, aria labels included
    name = "زاہد کریم"
    assert name in scene.PILGRIM_NOTE
    for private in (name, *name.split(), scene.CARD_NAME, *scene.CARD_NAME.split()):
        assert private not in shown, f"the board shows a name: {private}"
    for note in (scene.COUNTER_NOTE, scene.PILGRIM_NOTE):
        for words in note.replace("۔", "،").split("،"):
            if len(words.strip()) > 10:
                assert words.strip() not in shown, f"the board shows words of a message: {words.strip()}"


# For each visible piece of text on the page: its font size in pixels, and whether it is cut off sideways.
MEASURE_TEXT = """() => [...document.querySelectorAll("body *")]
  .filter(el => el.offsetParent !== null && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
  .filter(el => !el.closest(".visually-hidden"))
  .map(el => ({text: el.textContent.trim().slice(0, 30), size: parseFloat(getComputedStyle(el).fontSize),
               cut: el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX !== "visible"}))"""
SIDEWAYS_SCROLL = "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"


def test_the_board_is_readable_on_the_big_screen_and_the_phone_page_does_not_scroll_sideways(
    open_page, operator, screenshots
):
    board = open_page("/board", *BIG_SCREEN)
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    send_voice_note(phone, scene.COUNTER_FILE)
    expect(phone.locator("#chat li.theirs")).to_have_count(1, timeout=8000)
    case = board.locator("article[data-case]")
    expect(case).to_have_count(1, timeout=8000)

    board.screenshot(path=screenshots / "board_1920x1080.png")
    phone.screenshot(path=screenshots / "phone_390x844.png", full_page=True)

    assert board.evaluate(SIDEWAYS_SCROLL) <= 0, "the board scrolls sideways at 1920 wide"
    texts = board.evaluate(MEASURE_TEXT)
    small = [t for t in texts if t["size"] < 16]
    assert not small, f"text smaller than 16px on the board: {small}"
    cut = [t for t in texts if t["cut"]]
    assert not cut, f"text cut off on the board: {cut}"
    assert float(case.locator(".case-type").evaluate("el => getComputedStyle(el).fontSize").removesuffix("px")) >= 28
    box = case.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= BIG_SCREEN[0], "the case card goes past the edge of the screen"

    assert phone.evaluate(SIDEWAYS_SCROLL) <= 0, "the phone page scrolls sideways at 390 wide"


def test_tapping_an_ask_back_option_posts_the_answer_and_completes_the_report(open_page, site):
    """Live mode with a stand-in reading (no paid call): the type is unclear, so the page asks and shows buttons."""
    from rasd.schema import TYPES
    from rasd.understand import Reading, build_report

    unclear = Reading(
        type="unclear", hotel="", location_kind="room", number_words="412", location_number="412", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    site.engine.read = lambda text, photo_attached=False: build_report(text, unclear, photo_attached=photo_attached)

    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    answers = []
    phone.on("request", lambda r: answers.append(r.url) if r.url.endswith("/answer") else None)
    phone.fill("#text", "فيه شي في غرفة 412")  # invented
    phone.get_by_role("button", name=copy.SEND).click()
    option = phone.locator("#chat .options button", has_text=TYPES["water"])
    expect(option).to_be_visible(timeout=8000)
    option.click()

    expect(phone.locator("#chat li.theirs")).to_have_count(2, timeout=8000)  # the answer to the reply came back
    assert len(answers) == 1, f"the answer was posted {len(answers)} times"
    expect(phone.locator("#chat .options")).to_have_count(0)
    expect(phone.locator("#chat li.theirs").last).to_contain_text(TYPES["water"])


def a_case_on_the_board(open_page, site):
    """The board with one case on it, sent in live mode through a stand-in reading (no paid call)."""
    from rasd.understand import Reading, build_report

    water = Reading(
        type="water", hotel="", location_kind="room", number_words="412", location_number="412", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    site.engine.read = lambda text, photo_attached=False: build_report(text, water, photo_attached=photo_attached)
    board = open_page("/board", *BIG_SCREEN)
    sent = board.request.post(site.url + "/api/reports", form={"text": "ما في موية في غرفة 412", "hotel": scene.REPORTING_HOTEL})
    assert sent.ok
    expect(board.locator("article[data-case]")).to_have_count(1, timeout=8000)
    return board


def test_a_failed_board_refresh_keeps_the_last_good_board(open_page, site):
    board = a_case_on_the_board(open_page, site)
    board.route("**/board/fragment", lambda route: route.fulfill(status=500, body="Internal Server Error"))
    expect(board.locator("#board-message")).to_have_text(copy.CONNECTION_LOST, timeout=5000)
    expect(board.locator("article[data-case]")).to_have_count(1)
    assert "Internal Server Error" not in board.locator("#board").inner_text()


def test_the_board_does_not_ask_again_while_a_refresh_is_still_on_its_way(open_page, site):
    board = a_case_on_the_board(open_page, site)
    held = []
    board.route("**/board/fragment", lambda route: held.append(route))  # never answered while the test waits
    board.wait_for_timeout(3500)  # the board asks every second
    asked = len(held)
    for route in held:
        route.abort()
    assert asked == 1, f"the board asked {asked} times while the first request was still on its way"


def test_while_a_report_is_on_its_way_the_buttons_wait_and_the_page_says_it_is_sending(open_page, site):
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    held = []
    phone.route("**/api/reports", lambda route: held.append(route))
    phone.fill("#text", "ما في موية في غرفة 412")  # invented
    send = phone.get_by_role("button", name=copy.SEND)
    send.click()
    expect(phone.locator("#report-message")).to_have_text(copy.SENDING)
    for button in (send, phone.locator("#record"), phone.locator("#resend")):
        expect(button).to_be_disabled()
    held[0].abort()
    expect(send).to_be_enabled()
    expect(phone.locator("#record")).to_be_enabled()


def test_a_report_that_gets_no_answer_in_time_stops_waiting_and_says_so(open_page, site):
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    phone.clock.install()
    held = []
    phone.route("**/api/reports", lambda route: held.append(route))
    phone.fill("#text", "ما في موية في غرفة 412")  # invented
    phone.get_by_role("button", name=copy.SEND).click()
    expect(phone.locator("#report-message")).to_have_text(copy.SENDING)
    phone.clock.fast_forward(61_000)
    expect(phone.locator("#report-message")).to_have_text(copy.SEND_TIMEOUT)
    expect(phone.locator("#resend")).to_be_visible()
    expect(phone.locator("#resend")).to_be_enabled()
    for route in held:
        route.abort()


def test_after_a_reload_the_phone_can_still_answer_the_question_and_send_the_card(open_page, site):
    """The owner's decision 122: the sender's token is kept in the phone's browser, per report."""
    from app.engine import ReplayEngine
    from rasd.elm import SimulatedElm
    from rasd.schema import TYPES
    from rasd.understand import Reading, build_report

    def reading(text):
        place = dict(location_kind="none", number_words="", location_number="")
        if "تايه" not in text:
            place = dict(location_kind="room", number_words="412", location_number="412")
        return Reading(
            type="lost_pilgrim" if "تايه" in text else "unclear", hotel="", pilgrim_name="", risks=[],
            partial_words="", confidence="high", **place,
        )  # fmt: skip

    mock_card = ReplayEngine().card  # the saved mock card: the simulated lookup knows its holder
    site.engine.read = lambda text, photo_attached=False: build_report(text, reading(text), photo_attached=photo_attached)
    site.engine.read_card = lambda image, media_type: mock_card
    site.engine.elm = SimulatedElm()

    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    for words in ("عندنا حاج تايه في المكتب", "فيه شي في غرفة 412"):  # invented
        phone.fill("#text", words)
        phone.get_by_role("button", name=copy.SEND).click()
        expect(phone.locator("#report-message")).to_be_hidden(timeout=8000)
    option = phone.locator("#chat .options button", has_text=TYPES["water"])
    expect(option).to_be_visible(timeout=8000)
    expect(phone.locator("#card-button")).to_be_visible()

    phone.reload()
    expect(option).to_be_visible(timeout=5000)
    expect(phone.locator("#card-button")).to_be_visible()

    with phone.expect_response("**/answer") as answered:
        option.click()
    assert answered.value.status == 200
    with phone.expect_response("**/card") as carded:
        phone.set_input_files("#card-photo", files=[{"name": "card.png", "mimeType": "image/png", "buffer": b"a card photo"}])
    assert carded.value.status == 200 and carded.value.json()["identified"] is True


def an_open_question_on_the_phone(open_page, site):
    """The phone with one report whose type is unclear: its question waits with buttons (no paid call)."""
    from rasd.schema import TYPES
    from rasd.understand import Reading, build_report

    unclear = Reading(
        type="unclear", hotel="", location_kind="room", number_words="412", location_number="412", pilgrim_name="",
        risks=[], partial_words="", confidence="high",
    )  # fmt: skip
    site.engine.read = lambda text, photo_attached=False: build_report(text, unclear, photo_attached=photo_attached)
    phone = open_page(REPORT_PAGE, *PHONE, phone=True)
    phone.fill("#text", "فيه شي في غرفة 412")  # invented
    with phone.expect_response("**/api/reports") as sent:
        phone.get_by_role("button", name=copy.SEND).click()
    option = phone.locator("#chat .options button", has_text=TYPES["water"])
    expect(option).to_be_visible(timeout=8000)
    return phone, option, sent.value.json()


def test_clearing_the_demo_drops_what_the_phone_saved(open_page, site):
    """The owner's decision 129: a new demo session id makes the phone page forget its saved reports."""
    phone, option, _ = an_open_question_on_the_phone(open_page, site)
    assert phone.request.post(site.url + "/api/operator/reset", form={"confirm": "yes"}).ok
    phone.reload()
    expect(phone.locator("#composer")).to_be_visible()
    expect(phone.locator("#chat .options")).to_have_count(0)


def test_a_question_whose_case_was_closed_is_not_shown_again_after_a_reload(open_page, site):
    phone, option, report = an_open_question_on_the_phone(open_page, site)
    phone.request.post(site.url + "/operator/board-name", form={"name": SIGNED_BY})
    assert phone.request.post(f"{site.url}/api/cases/{report['case_id']}/close").ok
    with phone.expect_response("**/answer") as answered:
        option.click()
    assert answered.value.status == 409
    phone.reload()
    expect(phone.locator("#composer")).to_be_visible()
    expect(phone.locator("#chat .options")).to_have_count(0)
