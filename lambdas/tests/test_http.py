"""common/http.py: 로컬 테스트 서버로 리디렉션·오류·헤더를 확인한다 (외부 네트워크 없음)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from common import http

SECRET = "secret-key-value"
# Gemini 429 본문 모양 (google.rpc 오류). 값은 테스트용
RATE_LIMITED = {"error": {"code": 429, "message": "Resource has been exhausted " + "x" * 400,
                          "status": "RESOURCE_EXHAUSTED",
                          "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "21s"}]}}


class Handler(BaseHTTPRequestHandler):
    seen = []  # (경로, 받은 키 헤더)

    def log_message(self, *args):
        pass

    def do_GET(self):
        Handler.seen.append((self.path, self.headers.get("x-apisports-key")))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/target")
            self.end_headers()
        elif self.path == "/target":
            self._send(200, b'{"reached": true}')
        elif self.path == "/json":
            self._send(200, b'{"ok": 1}', {"x-ratelimit-requests-remaining": "41", "X-RateLimit-Remaining": "9"})
        elif self.path == "/html":
            self._send(200, b"<html>maintenance</html>")
        elif self.path == "/cut":
            # 본문 길이를 100이라 하고 10바이트만 보낸 뒤 연결을 닫는다 → IncompleteRead
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b'{"partial"')
        elif self.path == "/cut-error":
            # 오류 응답(429)의 본문이 중간에 끊긴다 → 본문을 읽을 때 IncompleteRead
            self.send_response(429)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b'{"errors"')
        elif self.path == "/garbage":
            # 상태 줄이 HTTP 형식이 아니다 → BadStatusLine
            self.wfile.write(b"NOT-HTTP\r\n\r\n")
        else:
            self._send(503, b"busy")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        Handler.seen.append((self.path, self.headers.get("x-goog-api-key"), self.headers.get("Content-Type"),
                             json.loads(body.decode("utf-8"))))
        if self.path == "/echo":
            self._send(200, json.dumps({"got": json.loads(body.decode("utf-8"))}, ensure_ascii=False).encode("utf-8"),
                       {"X-Quota-Note": "none"})
        elif self.path == "/limited":
            self._send(429, json.dumps(RATE_LIMITED).encode("utf-8"))
        elif self.path == "/redirect":
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/echo")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._send(200, b"<html>not json</html>")

    def _send(self, status, body, extra=None):
        self.send_response(status)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def clear_seen():
    Handler.seen.clear()


def test_redirect_is_not_followed_and_the_key_is_not_forwarded(server):
    with pytest.raises(http.HttpError, match="HTTP 302.*redirect to .*/target") as e:
        http.get_json(server + "/redirect", {"x-apisports-key": SECRET})
    assert e.value.status == 302
    assert Handler.seen == [("/redirect", SECRET)]  # /target에는 요청이 가지 않았다
    assert SECRET not in str(e.value)


def test_json_with_lowercased_response_headers(server):
    body, headers = http.get_json_with_headers(server + "/json")
    assert body == {"ok": 1}
    assert headers["x-ratelimit-requests-remaining"] == "41" and headers["x-ratelimit-remaining"] == "9"


@pytest.mark.parametrize("path, error", [("/html", http.BadResponse), ("/down", http.HttpError)])
def test_bad_body_and_server_errors_are_fetch_errors(server, path, error):
    with pytest.raises(error) as e:
        http.get_json(server + path, {"x-apisports-key": SECRET})
    assert isinstance(e.value, http.FetchError) and SECRET not in str(e.value)


def test_connection_failure_is_a_network_error():
    with pytest.raises(http.NetworkError):
        http.get_bytes("http://127.0.0.1:9/never", timeout=2)


@pytest.mark.parametrize("path", ["/cut", "/garbage"])
def test_broken_responses_are_network_errors(server, path):
    # http.client.HTTPException(IncompleteRead·BadStatusLine)은 OSError가 아니어서 따로 바꿔야 FetchError가 된다
    with pytest.raises(http.NetworkError) as e:
        http.get_json(server + path, {"x-apisports-key": SECRET})
    assert SECRET not in str(e.value)


def test_error_response_with_a_cut_body_keeps_its_status(server):
    # 예전에는 오류 본문을 읽다 난 IncompleteRead가 그대로 올라가 FetchError가 아니었다(수집 함수가 예외로 끝남)
    with pytest.raises(http.HttpError) as e:
        http.get_json(server + "/cut-error", {"x-apisports-key": SECRET})
    assert e.value.status == 429 and "body unreadable: IncompleteRead" in str(e.value)
    assert SECRET not in str(e.value)


def test_bytes_are_returned_as_is(server):
    assert json.loads(http.get_bytes(server + "/target")) == {"reached": True}


def test_post_json_sends_json_and_the_key_header_only(server):
    body, headers = http.post_json(server + "/echo", {"text": "아스널"}, {"x-goog-api-key": SECRET})
    assert body == {"got": {"text": "아스널"}} and headers["x-quota-note"] == "none"
    path, key, content_type, sent = Handler.seen[0]
    assert (path, key, sent) == ("/echo", SECRET, {"text": "아스널"})
    assert content_type.startswith("application/json")


def test_post_error_keeps_the_status_and_the_whole_body(server):
    with pytest.raises(http.HttpError) as e:
        http.post_json(server + "/limited", {"q": 1}, {"x-goog-api-key": SECRET})
    assert e.value.status == 429 and str(e.value).startswith("POST ")
    assert json.loads(e.value.body) == RATE_LIMITED  # 메시지(300자)보다 긴 본문도 남는다
    assert SECRET not in str(e.value) and SECRET not in e.value.body


def test_post_redirect_is_not_followed(server):
    with pytest.raises(http.HttpError, match="HTTP 307.*not followed") as e:
        http.post_json(server + "/redirect", {"q": 1}, {"x-goog-api-key": SECRET})
    assert [p for p, *_ in Handler.seen] == ["/redirect"] and SECRET not in str(e.value)


def test_post_non_json_answer_is_a_bad_response(server):
    with pytest.raises(http.BadResponse, match="^POST "):
        http.post_json(server + "/other", {"q": 1})


def test_post_connection_failure_is_a_network_error():
    with pytest.raises(http.NetworkError, match="^POST "):
        http.post_json("http://127.0.0.1:9/never", {"q": 1}, timeout=2)


def test_get_error_message_is_unchanged(server):
    with pytest.raises(http.HttpError) as e:
        http.get_json(server + "/down")
    assert str(e.value).startswith(f"GET {server}/down failed with HTTP 503: busy") and e.value.body == "busy"
