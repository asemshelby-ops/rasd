"""A test client that acts like the sender's phone and the big screen, for tests that are not about either.

- It keeps the token the server gives each report (/api/reports, /api/voice) and sends it with that
  report's answer and with a card photo for its case, as the reporting page does.
- A test that sends "who" with a board action has the name written on the operator page first, as the
  operator does; the server itself never takes a name from the caller.

The tests of the token and of the saved name (tests/test_review_2026_11_28.py) use a plain TestClient.
"""

import re

from fastapi.testclient import TestClient

_ANSWER = re.compile(r"/api/reports/(\d+)/answer")
_CARD = re.compile(r"/api/cases/(\d+)/card")
_BOARD_ACTION = re.compile(r"/api/cases/\d+/(acknowledge|confirm|close)")


class SenderClient(TestClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.report_tokens, self.case_tokens = {}, {}

    def post(self, url, *args, data=None, **kwargs):
        path = str(url)
        data = dict(data or {})
        if (answer := _ANSWER.fullmatch(path)) and "token" not in data:
            data["token"] = self.report_tokens.get(int(answer.group(1)), "")
        if (card := _CARD.fullmatch(path)) and "token" not in data:
            data["token"] = self.case_tokens.get(int(card.group(1)), "")
        if _BOARD_ACTION.fullmatch(path) and "who" in data:
            super().post("/operator/board-name", data={"name": data.pop("who")})
        response = super().post(url, *args, data=data or None, **kwargs)
        try:
            body = response.json()
        except ValueError:
            return response
        if isinstance(body, dict) and body.get("report_id"):
            token = body.get("token") or self.report_tokens.get(body["report_id"])
            if token:
                self.report_tokens[body["report_id"]] = token
                if body.get("case_id"):
                    self.case_tokens[body["case_id"]] = token
        return response
