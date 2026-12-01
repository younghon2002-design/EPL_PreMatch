"""외부 API GET·POST (표준 라이브러리만). 요청 헤더(키 포함)는 예외 메시지·로그에 넣지 않는다.
POST는 Gemini 요약(collect_news)이 쓴다. 키는 헤더로만 보내고 URL에 넣지 않는다(오류 문장에 URL이 들어가므로).

리디렉션은 따라가지 않는다: urllib은 리디렉션할 때 요청 헤더(API 키)를 다른 호스트에도 그대로 보내기 때문이다.
3xx 응답은 HttpError가 되고, 메시지에 Location을 남겨 URL을 고칠 수 있게 한다.

본문 상한 (7-1 리뷰 M2, 믿을 수 없는 RSS): max_bytes를 주면 그보다 큰 본문은 다 받기 전에 TooLarge로 멈추고,
total_seconds를 주면 본문 읽기가 그 시간을 넘을 때 NetworkError로 멈춘다(timeout은 소켓 읽기 한 번마다라 조금씩
흘려 보내는 응답을 끝내지 못한다). 둘 다 주지 않으면 지금까지처럼 한 번에 읽는다(다른 수집 함수는 그대로).
오류 응답의 본문은 언제나 MAX_BODY_KEPT까지만 읽는다.
"""

import http.client
import json
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 30
MAX_BODY_IN_ERROR = 300
# HttpError.body로 남기는 오류 본문의 상한 (Gemini 429 본문의 quota 종류·retryDelay를 읽는다. 키는 요청 헤더에만 있다)
MAX_BODY_KEPT = 4000
# max_bytes·total_seconds가 있을 때 한 번에 읽는 크기
READ_CHUNK = 64 * 1024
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


class TooLarge(FetchError):
    """본문이 max_bytes보다 크다 (다 받기 전에 멈췄다)."""


class RequestRejected(FetchError):
    """보내기 전에 거절된 요청 (헤더 값의 줄바꿈 등). 문장에 헤더 값이 없다."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 3xx를 HTTPError로 남긴다


_OPENER = urllib.request.build_opener(_NoRedirect)


def get_response(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS, max_bytes=None, total_seconds=None):
    """(본문 바이트, 응답 헤더 {소문자 이름: 값}). max_bytes·total_seconds는 이 모듈 맨 위."""
    return _open(urllib.request.Request(url, headers=headers or {}), url, "GET", timeout, max_bytes, total_seconds)


def _read(response, url, method, max_bytes, total_seconds, started):
    if max_bytes is None and total_seconds is None:
        return response.read()
    # read(n)은 n바이트가 찰 때까지 기다리므로 조금씩 오는 응답에서 시간을 볼 수 없다. read1(n)은 소켓 읽기 한 번에 온 만큼만
    read = getattr(response, "read1", response.read)
    chunks, size = [], 0
    while True:
        if total_seconds is not None and time.monotonic() - started > total_seconds:
            raise NetworkError(f"{method} {url} failed: response took longer than {total_seconds}s in total")
        chunk = read(READ_CHUNK if max_bytes is None else min(READ_CHUNK, max_bytes + 1 - size))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        size += len(chunk)
        if max_bytes is not None and size > max_bytes:
            raise TooLarge(f"{method} {url} failed: response is larger than {max_bytes} bytes (not read further)")


def _open(request, url, method, timeout, max_bytes=None, total_seconds=None):
    started = time.monotonic()
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            body = _read(response, url, method, max_bytes, total_seconds, started)
            return body, {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise HttpError(url, e.code, f"redirect to {e.headers.get('Location')} (not followed)", method) from None
        raise HttpError(url, e.code, _error_body(e), method) from None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
        # IncompleteRead·BadStatusLine은 OSError가 아니라 따로 잡는다 (빠뜨리면 수집 함수의 경기별 실패 처리를 지나친다)
        reason = getattr(e, "reason", e)
        raise NetworkError(f"{method} {url} failed: {type(reason).__name__}: {reason}") from None
    except ValueError as e:
        # 보내기 전에 거절된 요청(헤더 값의 줄바꿈 등). http.client는 헤더 값 전체(API 키)를 문장에 넣으므로 종류만 남긴다
        # (7-1 리뷰 M4). UnicodeEncodeError(latin-1로 못 쓰는 헤더 값)도 ValueError다
        raise RequestRejected(f"{method} {url} failed: {type(e).__name__} before sending "
                              f"(a header value or the URL is invalid; values are not shown)") from None


def _error_body(error):
    """HTTP 오류 응답의 본문. 읽다가 끊기거나 시간이 지나면(IncompleteRead·시간 초과) 그 사실만 남긴다.
    예외로 두면 FetchError가 아니어서 수집 함수의 경기별 실패 처리를 지나치고, 상태 코드(401·403·429 멈춤 판단)도 잃는다."""
    try:
        return error.read(MAX_BODY_KEPT).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as e:
        return f"(body unreadable: {type(e).__name__})"


def failure_text(error):
    """수집 결과 failed 항목에 남기는 오류 문장 (자른 것). HttpError 문장은 URL과 본문뿐이라 키·헤더가 없다."""
    return str(error)[:MAX_FAILURE_TEXT]


def get_bytes(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS, max_bytes=None, total_seconds=None):
    """본문 바이트. max_bytes·total_seconds는 이 모듈 맨 위(주지 않으면 한 번에 읽는다)."""
    return get_response(url, headers, timeout, max_bytes, total_seconds)[0]


def _json(url, body, method="GET"):
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BadResponse(f"{method} {url} returned non-JSON: {e}") from None


def get_json(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS, max_bytes=None, total_seconds=None):
    """JSON 본문. max_bytes·total_seconds는 이 모듈 맨 위(주지 않으면 한 번에 읽는다)."""
    body, _ = get_response(url, {"Accept": "application/json", **(headers or {})}, timeout, max_bytes, total_seconds)
    return _json(url, body)


def get_json_with_headers(url, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    """(JSON, 응답 헤더). API-Football 남은 호출 수 헤더를 읽을 때 쓴다."""
    body, response_headers = get_response(url, {"Accept": "application/json", **(headers or {})}, timeout)
    return _json(url, body), response_headers


def post_json(url, payload, headers=None, timeout=DEFAULT_TIMEOUT_SECONDS, max_bytes=None):
    """JSON을 POST하고 (JSON, 응답 헤더 {소문자 이름: 값}). 키는 headers로만 준다(URL에 넣지 않는다).
    max_bytes를 주면 그보다 큰 응답은 TooLarge다."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "Accept": "application/json", **(headers or {})})
    body, response_headers = _open(request, url, "POST", timeout, max_bytes)
    return _json(url, body, "POST"), response_headers
