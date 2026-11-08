"""외부 API GET (표준 라이브러리만). 요청 헤더(키 포함)는 예외 메시지·로그에 넣지 않는다."""

import json
import urllib.error
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 30
MAX_BODY_IN_ERROR = 300


class HttpError(Exception):

    def __init__(self, url, status, body):
        super().__init__(f"GET {url} failed with HTTP {status}: {body[:MAX_BODY_IN_ERROR]}")
        self.status = status


def get_bytes(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        raise HttpError(url, e.code, e.read().decode("utf-8", "replace")) from None


def get_json(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    body = get_bytes(url, {"Accept": "application/json", **(headers or {})}, timeout)
    return json.loads(body.decode("utf-8"))
