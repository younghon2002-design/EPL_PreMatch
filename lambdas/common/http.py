"""외부 API GET·POST (표준 라이브러리만). 요청 헤더(키 포함)는 예외 메시지·로그에 넣지 않는다.
POST는 Gemini 요약(collect_news)이 쓴다. 키는 헤더로만 보내고 URL에 넣지 않는다(오류 문장에 URL이 들어가므로).

리디렉션은 따라가지 않는다: urllib은 리디렉션할 때 요청 헤더(API 키)를 다른 호스트에도 그대로 보내기 때문이다.
3xx 응답은 HttpError가 되고, 메시지에 Location을 남겨 URL을 고칠 수 있게 한다.
"""

import http.client
import json
import urllib.error
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 30
MAX_BODY_IN_ERROR = 300
# HttpError.body로 남기는 오류 본문의 상한 (Gemini 429 본문의 quota 종류·retryDelay를 읽는다. 키는 요청 헤더에만 있다)
MAX_BODY_KEPT = 4000
# 수집 결과 failed 항목·로그에 남기는 오류 문장의 상한 (API-Football의 MAX_ERROR_LENGTH와 같다)
MAX_FAILURE_TEXT = 300


class FetchError(Exception):
    """외부 호출 실패 (HTTP 오류·네트워크·응답 형식). 수집 함수가 한 경기 실패로 처리할 수 있는 오류."""


class HttpError(FetchError):

    def __init__(self, url, status, body, method="GET"):
        super().__init__(f"{method} {url} failed with HTTP {status}: {body[:MAX_BODY_IN_ERROR]}")
        self.status = status
        self.body = body[:MAX_BODY_KEPT]


class NetworkError(FetchError):
    """연결 실패·시간 초과·응답 도중 끊김(http.client.HTTPException: IncompleteRead·BadStatusLine 등)."""


class BadResponse(FetchError):
    """JSON이 아닌 응답."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 3xx를 HTTPError로 남긴다


_OPENER = urllib.request.build_opener(_NoRedirect)


def get_response(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    """(본문 바이트, 응답 헤더 {소문자 이름: 값})."""
    return _open(urllib.request.Request(url, headers=headers or {}), url, "GET", timeout)


def _open(request, url, method, timeout):
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.read(), {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise HttpError(url, e.code, f"redirect to {e.headers.get('Location')} (not followed)", method) from None
        raise HttpError(url, e.code, _error_body(e), method) from None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
        # IncompleteRead·BadStatusLine은 OSError가 아니라 따로 잡는다 (빠뜨리면 수집 함수의 경기별 실패 처리를 지나친다)
        reason = getattr(e, "reason", e)
        raise NetworkError(f"{method} {url} failed: {type(reason).__name__}: {reason}") from None


def _error_body(error):
    """HTTP 오류 응답의 본문. 읽다가 끊기거나 시간이 지나면(IncompleteRead·시간 초과) 그 사실만 남긴다.
    예외로 두면 FetchError가 아니어서 수집 함수의 경기별 실패 처리를 지나치고, 상태 코드(401·403·429 멈춤 판단)도 잃는다."""
    try:
        return error.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as e:
        return f"(body unreadable: {type(e).__name__})"


def failure_text(error):
    """수집 결과 failed 항목에 남기는 오류 문장 (자른 것). HttpError 문장은 URL과 본문뿐이라 키·헤더가 없다."""
    return str(error)[:MAX_FAILURE_TEXT]


def get_bytes(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    return get_response(url, headers, timeout)[0]


def _json(url, body, method="GET"):
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BadResponse(f"{method} {url} returned non-JSON: {e}") from None


def get_json(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    body, _ = get_response(url, {"Accept": "application/json", **(headers or {})}, timeout)
    return _json(url, body)


def get_json_with_headers(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    """(JSON, 응답 헤더). API-Football 남은 호출 수 헤더를 읽을 때 쓴다."""
    body, response_headers = get_response(url, {"Accept": "application/json", **(headers or {})}, timeout)
    return _json(url, body), response_headers


def post_json(url, payload, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    """JSON을 POST하고 (JSON, 응답 헤더 {소문자 이름: 값}). 키는 headers로만 준다(URL에 넣지 않는다)."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "Accept": "application/json", **(headers or {})})
    body, response_headers = _open(request, url, "POST", timeout)
    return _json(url, body, "POST"), response_headers
