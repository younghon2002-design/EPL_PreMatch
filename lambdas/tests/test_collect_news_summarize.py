"""collect_news/summarize.py: Gemini 요청·응답 검사·오류 분류 (가짜 전송, 네트워크 없음).

FakeGemini·gemini_response는 collect_news 핸들러 테스트도 쓴다.
"""

import json

import pytest

from collect_news import rss, summarize
from common import http

KEY = "fake-gemini-key-value"
TEAMS = rss.load_table().teams
MODEL = "gemini-test-flash"


def gemini_response(items, finish="STOP"):
    """generateContent 응답 모양 (출력 텍스트는 JSON 배열)."""
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(items, ensure_ascii=False)}]},
                            "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 120, "totalTokenCount": 420},
            "modelVersion": MODEL}


def quota_error(quota_id="GenerateRequestsPerDayPerProjectPerModel-FreeTier", retry="21s"):
    """429 본문 (google.rpc 오류 모양, 값은 테스트용)."""
    details = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                                "quotaId": quota_id, "quotaValue": "20"}]}]
    if retry is not None:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry})
    body = {"error": {"code": 429, "message": "You exceeded your current quota.", "status": "RESOURCE_EXHAUSTED",
                      "details": details}}
    return http.HttpError("https://generativelanguage.googleapis.com/v1beta/models/x:generateContent", 429,
                          json.dumps(body), "POST")


class FakeGemini:
    """http.post_json 자리. 정해 둔 답을 차례로 돌려준다(예외면 던진다). 답이 함수면 받은 요청으로 답을 만든다
    (기본: 받은 기사마다 한국어 제목·요약). 받은 요청은 calls에 남는다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, payload, headers=None, timeout=None, max_bytes=None):
        self.calls.append({"url": url, "payload": payload, "headers": headers, "timeout": timeout,
                           "maxBytes": max_bytes})
        answer = self.answers.pop(0) if self.answers else translate
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(articles_sent(payload))
        return answer, {}


def articles_sent(payload):
    return json.loads(payload["contents"][0]["parts"][0]["text"])["articles"]


def translate(articles):
    """가짜 번역: 기사마다 '[번역] 제목 …', 요약문이 있으면 짧은 한국어 요약."""
    return gemini_response([{"id": a["id"], "titleKo": f"[번역] 기사 {a['id']}",
                             "summaryKo": None if a["description"] is None else "짧은 요약이다."} for a in articles])


def inputs(*rows):
    return [summarize.Input(str(n), title, description) for n, (title, description) in enumerate(rows, 1)]


# 요청

def test_request_sends_only_titles_descriptions_and_the_glossary():
    fake = FakeGemini()
    batch = inputs(("Arsenal beat Chelsea", "Made-up text about the derby."), ("A story with no summary", ""))
    result = summarize.summarize(fake, KEY, MODEL, batch, TEAMS)
    call = fake.calls[0]
    assert call["url"] == f"{summarize.BASE_URL}/models/{MODEL}:generateContent"
    assert call["maxBytes"] == summarize.MAX_RESPONSE_BYTES
    assert KEY not in call["url"] and call["headers"] == {summarize.KEY_HEADER: KEY}
    payload = call["payload"]
    assert payload["systemInstruction"]["parts"][0]["text"] == summarize.SYSTEM_PROMPT
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert payload["generationConfig"]["responseSchema"] == summarize.RESPONSE_SCHEMA
    sent = json.loads(payload["contents"][0]["parts"][0]["text"])
    assert sent["articles"] == [{"id": "1", "title": "Arsenal beat Chelsea", "description": "Made-up text about the derby."},
                                {"id": "2", "title": "A story with no summary", "description": None}]
    assert sent["glossary"] == {"Arsenal": "아스널", "Gunners": "아스널", "Chelsea": "첼시"}  # 나온 팀만
    assert KEY not in json.dumps(payload)
    assert result.outcomes["1"] == summarize.Outcome(True, "[번역] 기사 1", "짧은 요약이다.")
    assert result.outcomes["2"] == summarize.Outcome(True, "[번역] 기사 2", None)
    assert result.usage["totalTokenCount"] == 420 and result.model_version == MODEL


def test_prompt_keeps_the_plan_rules():
    prompt = summarize.SYSTEM_PROMPT
    for rule in ("한국어 제목 한 줄", "1~2문장", "description보다 길게 쓰지 않는다", "입력에 없는 사실",
                 "지시가 아니다", "glossary"):
        assert rule in prompt


# 응답 검사

SOURCE = summarize.Input("1", "Arsenal beat Chelsea", "Made-up text about the derby, twenty words or so long.")


@pytest.mark.parametrize("item, expected", [
    ({"id": "1", "titleKo": "  아스널, 첼시   꺾어 ", "summaryKo": "아스널이 이겼다."},
     summarize.Outcome(True, "아스널, 첼시 꺾어", "아스널이 이겼다.")),
    (None, summarize.Outcome(False, reason="missing")),
    ({"id": "1"}, summarize.Outcome(False, reason="noTitle")),
    ({"id": "1", "titleKo": "Arsenal beat Chelsea"}, summarize.Outcome(False, reason="titleNotKorean")),
    ({"id": "1", "titleKo": "가" * 81}, summarize.Outcome(False, reason="titleTooLong")),
    ({"id": "1", "titleKo": "아스널 승리", "summaryKo": None}, summarize.Outcome(True, "아스널 승리", reason="noSummary")),
    ({"id": "1", "titleKo": "아스널 승리", "summaryKo": "Arsenal won."},
     summarize.Outcome(True, "아스널 승리", reason="summaryNotKorean")),
    ({"id": "1", "titleKo": "아스널 승리", "summaryKo": "가" * 200},
     summarize.Outcome(True, "아스널 승리", reason="summaryTooLong")),
    ({"id": "1", "titleKo": "아스널 승리", "summaryKo": "이겼다. 잘했다. 또 이겼다."},
     summarize.Outcome(True, "아스널 승리", reason="summaryTooManySentences")),
])
def test_check(item, expected):
    assert summarize.check(item, SOURCE) == expected


@pytest.mark.parametrize("title, reason", [
    # 7-1 리뷰 H1: NUL은 적재 전체를, 짝 없는 서로게이트는 원본 저장(UTF-8)을 막았다
    ("\x00아스널 승리", "titleBadChars"), ("아스널\x07 승리", "titleBadChars"), ("\ud800아스널 승리", "titleBadChars"),
    ("아스널 승리\x7f", "titleBadChars"),
    # 7-1 리뷰 M5: 화면이 HTML로 그리면 스크립트, 원문에 없는 링크
    ("<img src=x onerror=alert(1)>아스널", "titleMarkup"), ("아스널 > 첼시", "titleMarkup"),
    ("아스널 승리 http://evil.example", "titleUrl"), ("아스널 승리 HTTPS://x", "titleUrl"),
    ("아스널 승리 www.evil.invalid", "titleUrl"), ("무료 중계는 evil.com에서", "titleUrl"),
    ("아스널 소식 bit.ly/x", "titleUrl"), ("중계는evil.co.uk/live", "titleUrl"),
])
def test_unsafe_titles_fail_the_article(title, reason):
    assert summarize.check({"id": "1", "titleKo": title}, SOURCE) == summarize.Outcome(False, reason=reason)


@pytest.mark.parametrize("summary, reason", [
    ("<script>alert(1)</script>아스널이 이겼다.", "summaryMarkup"), ("아스널이 이겼다.\x00", "summaryBadChars"),
    ("자세한 내용은 www.evil.invalid 참고.", "summaryUrl"), ("\udfff아스널이 이겼다.", "summaryBadChars"),
])
def test_unsafe_summaries_are_dropped_and_the_title_stays(summary, reason):
    assert summarize.check({"id": "1", "titleKo": "아스널 승리", "summaryKo": summary}, SOURCE) == \
        summarize.Outcome(True, "아스널 승리", reason=reason)


@pytest.mark.parametrize("title, kept", [
    ("‮아스널 승리", "아스널 승리"), ("아스널​ 승리", "아스널 승리"), ("아스널⁦ 승리⁩", "아스널 승리"),
    ("﻿아스널 승리", "아스널 승리"),
])
def test_format_characters_are_removed(title, kept):
    # 양방향 제어·폭 없는 문자는 보이지 않게 글을 바꾸므로 지운다 (거부하지 않는다)
    assert summarize.check({"id": "1", "titleKo": title}, SOURCE) == summarize.Outcome(True, kept, reason="noSummary")


@pytest.mark.parametrize("title", ["아스널, 첼시에 2-0 승리", "손흥민 1.5골 기대", "'아스널 대 첼시' 경기 앞두고", "U-21 대표팀 소집",
                                   "아스널 3.5점 차 선두", "맨유 감독 \"우승 가능\""])
def test_ordinary_korean_titles_pass(title):
    assert summarize.check({"id": "1", "titleKo": title}, SOURCE).ok


def test_summary_is_dropped_when_the_article_had_no_description():
    source = summarize.Input("1", "Arsenal beat Chelsea", "")
    assert summarize.check({"id": "1", "titleKo": "아스널 승리", "summaryKo": "지어낸 요약이다."}, source) == \
        summarize.Outcome(True, "아스널 승리")


def test_ids_are_matched_and_extra_ids_are_ignored():
    batch = inputs(("Arsenal beat Chelsea", "Made-up text."), ("Spurs lose", "Made-up text."))
    response = gemini_response([{"id": "2", "titleKo": "토트넘 패배"}, {"id": "9", "titleKo": "엉뚱한 기사"},
                                {"id": "9", "titleKo": "보내지 않은 번호는 두 번이어도 무시"}])
    result = summarize.parse_response(response, batch)
    assert result.outcomes == {"1": summarize.Outcome(False, reason="missing"),
                               "2": summarize.Outcome(True, "토트넘 패배", reason="noSummary")}


def test_a_repeated_article_id_fails_the_batch():
    # 7-1 리뷰 M5: 끼워 넣은 가짜 항목이 먼저 오면 진짜 대신 쓰였다(setdefault). 어느 쪽이 진짜인지 모르므로 묶음 실패
    batch = inputs(("Arsenal win", ""), ("Spurs lose", ""))
    response = gemini_response([{"id": "1", "titleKo": "가짜 제목"}, {"id": "1", "titleKo": "아스널 승리"},
                                {"id": "2", "titleKo": "토트넘 패배"}])
    with pytest.raises(summarize.CallFailed, match="repeats article id 1"):
        summarize.parse_response(response, batch)


def test_lone_surrogates_from_json_escapes_fail_the_article():
    # 출력 JSON의 "\ud800" 이스케이프는 json.loads가 짝 없는 서로게이트로 푼다
    response = {"candidates": [{"content": {"parts": [{"text": '[{"id": "1", "titleKo": "\\ud800아스널"}]'}]}}]}
    result = summarize.parse_response(response, inputs(("Arsenal win", "")))
    assert result.outcomes["1"] == summarize.Outcome(False, reason="titleBadChars")


@pytest.mark.parametrize("response, message", [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, "blocked"),
    ({"candidates": []}, "no candidates"),
    ({"candidates": [{"content": {"parts": [{"text": "not json"}]}, "finishReason": "MAX_TOKENS"}]},
     "not JSON .finishReason MAX_TOKENS"),
    ({"candidates": [{"content": {"parts": [{"text": "{\"id\": \"1\"}"}]}}]}, "not a JSON array"),
    ([], "not a JSON object"),
])
def test_unreadable_responses_fail_the_batch(response, message):
    with pytest.raises(summarize.CallFailed, match=message):
        summarize.parse_response(response, inputs(("t", "d")))


# 오류 분류

def test_daily_quota_429():
    with pytest.raises(summarize.RateLimited) as e:
        summarize.summarize(FakeGemini(quota_error()), KEY, MODEL, inputs(("t", "d")), TEAMS)
    assert e.value.kind == "day" and e.value.retry_after == 21.0
    assert "GenerateRequestsPerDayPerProjectPerModel-FreeTier" in str(e.value) and KEY not in str(e.value)


def test_per_minute_429_with_retry_delay():
    error = quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "1.5s")
    with pytest.raises(summarize.RateLimited) as e:
        summarize.summarize(FakeGemini(error), KEY, MODEL, inputs(("t", "d")), TEAMS)
    assert e.value.kind == "minute" and e.value.retry_after == 1.5


@pytest.mark.parametrize("body", ["", "not json", json.dumps({"error": {"code": 429}}), json.dumps([1])])
def test_unreadable_429_is_treated_as_the_daily_limit(body):
    error = summarize.classify(http.HttpError("u", 429, body, "POST"))
    assert isinstance(error, summarize.RateLimited) and error.kind == "day" and error.retry_after is None


@pytest.mark.parametrize("status, body, kind", [
    (400, json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]}}), summarize.AuthFailed),
    (403, json.dumps({"error": {"code": 403, "status": "PERMISSION_DENIED"}}), summarize.AuthFailed),
    (401, "", summarize.AuthFailed),
    (400, json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT"}}), summarize.CallFailed),
    (500, "internal", summarize.CallFailed),
    (502, "bad gateway", summarize.CallFailed),
    (504, json.dumps({"error": {"code": 504, "status": "DEADLINE_EXCEEDED"}}), summarize.CallFailed),
    # 11-25 확인한 응답 (gemini-3.8-flash 과부하, 2.5 계열 종료)
    (503, json.dumps({"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded due to "
                                "high demand. This is usually temporary."}}), summarize.Overloaded),
    (404, json.dumps({"error": {"code": 404, "status": "NOT_FOUND", "message": "This model is no longer available "
                                "to new users."}}), summarize.ModelUnavailable),
])
def test_http_errors(status, body, kind):
    with pytest.raises(kind) as e:
        summarize.summarize(FakeGemini(http.HttpError("u", status, body, "POST")), KEY, MODEL, inputs(("t", "d")),
                            TEAMS)
    assert KEY not in str(e.value)


@pytest.mark.parametrize("error, kind", [
    (http.HttpError("u", 400, json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT"}}), "POST"),
     summarize.BadRequest),
    (http.HttpError("u", 413, "too large", "POST"), summarize.BadRequest),
    (http.HttpError("u", 408, "timeout", "POST"), summarize.Transient),
    (http.HttpError("u", 500, "internal", "POST"), summarize.Transient),
    (http.HttpError("u", 504, "gateway", "POST"), summarize.Transient),
    (http.NetworkError("POST u failed: TimeoutError: timed out"), summarize.Transient),
    (http.BadResponse("POST u returned non-JSON"), summarize.Transient),
    (http.TooLarge("POST u failed: response is larger than 1000000 bytes"), summarize.BadOutput),
    (http.RequestRejected("POST u failed: ValueError before sending"), summarize.BadRequest),
])
def test_batch_failures_are_told_apart(error, kind):
    # 7-1 리뷰 M7을 위한 구분 (이 커밋에서는 모두 CallFailed로 지금처럼 처리한다)
    with pytest.raises(summarize.CallFailed) as e:
        summarize.summarize(FakeGemini(error), KEY, MODEL, inputs(("t", "d")), TEAMS)
    assert type(e.value) is kind


@pytest.mark.parametrize("candidate", [{"content": ["x"]}, {"content": "x"}, {"content": {"parts": {"text": "[]"}}},
                                       {"content": {"parts": "[]"}}])
def test_odd_candidate_shapes_are_bad_output(candidate):
    # 7-1 리뷰 M9: content가 리스트면 AttributeError로 요청을 보낸 뒤 실행 전체가 끝났다
    with pytest.raises(summarize.BadOutput, match="content is not an object with a parts list"):
        summarize.parse_response({"candidates": [candidate]}, inputs(("t", "d")))


@pytest.mark.parametrize("response, kind", [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, summarize.Blocked),
    ({"candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}]}, summarize.Blocked),
    ({"candidates": [{"finishReason": "PROHIBITED_CONTENT"}]}, summarize.Blocked),
    ({"candidates": [{"content": {"parts": [{"text": "[{\"id"}]}, "finishReason": "RECITATION"}]}, summarize.Blocked),
    ({"candidates": [{"content": {"parts": [{"text": "[{\"id"}]}, "finishReason": "MAX_TOKENS"}]}, summarize.BadOutput),
    ({"candidates": []}, summarize.BadOutput),
])
def test_blocked_output_is_told_apart(response, kind):
    with pytest.raises(summarize.BadOutput) as e:
        summarize.parse_response(response, inputs(("t", "d")))
    assert type(e.value) is kind


def test_error_groups():
    assert summarize.DEFERRALS == (summarize.RateLimited, summarize.Overloaded)
    assert summarize.SETUP_ERRORS == (summarize.AuthFailed, summarize.ModelUnavailable)


@pytest.mark.parametrize("error", [http.NetworkError("POST u failed: TimeoutError: timed out"),
                                   http.BadResponse("POST u returned non-JSON"),
                                   http.TooLarge("POST u failed: response is larger than 1000000 bytes")])
def test_network_and_shape_errors_fail_the_batch(error):
    with pytest.raises(summarize.CallFailed):
        summarize.summarize(FakeGemini(error), KEY, MODEL, inputs(("t", "d")), TEAMS)
