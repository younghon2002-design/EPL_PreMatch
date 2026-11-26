"""collect_news/handler.py (합성 RSS 픽스처 + 가짜 Gemini, 네트워크·DB 없음)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from collect_news import handler as collector
from collect_news import rss, summarize
from common import http, storage
from conftest import LambdaContext, fixture_bytes
from test_collect_news_summarize import FakeGemini, gemini_response, quota_error, translate  # noqa: F401

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
KEY = "fake-gemini-key-for-handler"
REAL = rss.load_table()
FEEDS = (rss.Feed("bbc-pl", "bbc", "https://test.invalid/bbc-pl", None),
         rss.Feed("sky-pl", "sky", "https://test.invalid/sky-pl", None),
         rss.Feed("sky-57", "sky", "https://test.invalid/sky-57", 57),
         rss.Feed("athletic-57", "athletic", "https://test.invalid/athletic-57", 57),
         rss.Feed("athletic-61", "athletic", "https://test.invalid/athletic-61", 61))
TABLE = rss.FeedTable(FEEDS, REAL.teams, REAL.paths)
BODIES = {"bbc-pl": "bbc_pl.xml", "sky-pl": "sky_pl.xml", "sky-57": "sky_arsenal.xml",
          "athletic-57": "athletic_arsenal.xml", "athletic-61": "athletic_chelsea.xml"}
ALL_TITLES = 10  # 다섯 피드의 72시간 안 기사 (같은 기사는 하나로): BBC 4, Sky PL 2, Sky 아스널 1, Athletic 2 + 1


class FakeFeeds:
    """http.get_response 자리. 피드 id → 픽스처 바이트, 예외를 넣으면 그 피드에서 던진다."""

    def __init__(self, **overrides):
        self.answers = {fid: fixture_bytes(f"news/{name}") for fid, name in BODIES.items()}
        self.answers.update(overrides)
        self.calls = []

    def __call__(self, url, headers=None, timeout=None, max_bytes=None, total_seconds=None):
        feed_id = url.rsplit("/", 1)[1]
        self.calls.append((feed_id, headers, timeout))
        self.limits = (max_bytes, total_seconds)
        answer = self.answers[feed_id]
        if isinstance(answer, Exception):
            raise answer
        return answer, {}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    for name in collector.AI_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("SECRET_ID", raising=False)


def run(store, feeds=None, gemini=None, event=None, now=NOW, context=None):
    sleeps = []
    result = collector.handler(event or {}, context, fetch=feeds or FakeFeeds(), post=gemini or FakeGemini(),
                               sleep=sleeps.append, store=store, now=now, table=TABLE)
    return result, sleeps


def raw(store, result):
    return storage.load_raw(store, result["key"])


def by_title(bundle):
    return {a["title"]: a for a in bundle["articles"]}


def sent_titles(gemini):
    return [[a["title"] for a in json.loads(c["payload"]["contents"][0]["parts"][0]["text"])["articles"]]
            for c in gemini.calls]


# 첫 실행

def test_first_run_saves_new_articles_with_korean_titles(store):
    feeds, gemini = FakeFeeds(), FakeGemini()
    result, sleeps = run(store, feeds, gemini)
    assert result["status"] == "success" and result["articles"] == ALL_TITLES == result["new"]
    assert [c[0] for c in feeds.calls] == [f.id for f in FEEDS]
    assert all(h == collector.REQUEST_HEADERS and t == collector.FEED_TIMEOUT_SECONDS for _, h, t in feeds.calls)
    assert feeds.limits == (rss.MAX_FEED_BYTES, collector.FEED_TOTAL_SECONDS)  # 7-1 리뷰 M2: 다 받기 전에 멈춘다
    assert sleeps == [collector.FEED_INTERVAL_SECONDS] * 4  # 요청 1번이라 요약 간격은 없다
    assert len(gemini.calls) == 1 and gemini.calls[0]["headers"] == {summarize.KEY_HEADER: KEY}
    assert gemini.calls[0]["url"].endswith(f"/{summarize.DEFAULT_MODEL}:generateContent")
    bundle = raw(store, result)
    assert result["key"].startswith("raw/news/2026-11-25/1200")
    articles = by_title(bundle)
    saka = articles["Made-up: Saka fitness boost before Chelsea clash"]
    assert saka["teamIds"] == [57, 61] and saka["feedIds"] == ["sky-57", "sky-pl"]
    assert saka["url"] == "https://www.skysports.com/football/news/13600001/made-up-saka-fitness-boost-before-chelsea-clash"
    assert saka["ai"]["status"] == "ok" and saka["ai"]["titleKo"].startswith("[번역]") and saka["ai"]["summaryKo"]
    assert articles["Made-up: Man Utd confirm coaching change"]["ai"]["summaryKo"] is None  # 요약문 없음 → 제목만
    assert articles["Made-up: Premier League power rankings, week 13"]["teamIds"] == [57, 61]
    assert articles["Spurs, Liverpool, Everton, Fulham and Leeds all fined"]["teamIds"] == []
    assert bundle["itemsSkipped"] == {"skippedPath": 5, "old": 1, "noDate": 1, "future": 1}
    assert bundle["feeds"]["bbc-pl"]["status"] == 200 and len(bundle["feeds"]["bbc-pl"]["sha256"]) == 64
    run_info = bundle["run"]
    assert (run_info["status"], run_info["calls"], run_info["failed"], run_info["skipped"]) == ("success", 5, [], {})
    assert "problem" not in run_info
    assert run_info["ai"] | {"model": None} == {
        "model": None, "requests": 1, "batchSize": 10, "candidates": 10, "summarized": 10, "titleOnly": 1,
        "failed": 0, "deferred": 0, "serverDeferred": 0, "isolated": 0, "gaveUp": 0, "stoppedBy": None,
        "error": None, "used24h": 0, "dailyLimit": 400, "maxRequests": 12}
    # 최신 발행 순으로 보낸다
    assert sent_titles(gemini)[0][0] == "Made-up: Saka fitness boost before Chelsea clash"


def test_same_articles_again_make_no_ai_calls_and_no_rows(store):
    run(store)
    gemini = FakeGemini()
    result, sleeps = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert gemini.calls == [] and result["articles"] == 0 and result["status"] == "success"
    assert raw(store, result)["articles"] == [] and raw(store, result)["run"]["ai"]["candidates"] == 0


# 썸네일 (11-26): 사진이 새로 생기거나 바뀐 기사는 다시 내보낸다, 없어진 것은 아니다

PICTURE = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/test/made-up-0001.jpg"
PREVIEW = "Arsenal and Chelsea meet in a test of nerve"


def bbc_with(url):
    body = fixture_bytes("news/bbc_pl.xml")
    assert PICTURE.encode() in body
    return body.replace(PICTURE.encode(), url.encode()) if url else body.replace(
        f' url="{PICTURE}"'.encode(), b"")


def test_the_raw_carries_the_picture(store):
    result, _ = run(store)
    articles = by_title(raw(store, result))
    assert articles[PREVIEW]["thumbnailUrl"] == PICTURE
    assert all("thumbnailUrl" in a for a in articles.values())
    assert sum(1 for a in articles.values() if a["thumbnailUrl"]) == 1  # 다른 픽스처 사진은 허용 호스트 밖


def test_a_picture_that_appears_later_sends_the_article_again_without_ai_calls(store):
    run(store, feeds=FakeFeeds(**{"bbc-pl": bbc_with("https://example.invalid/not-allowed.jpg")}))
    gemini = FakeGemini()
    second, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert gemini.calls == []  # 이미 요약한 기사: 요약 후보가 아니다
    assert [a["title"] for a in raw(store, second)["articles"]] == [PREVIEW]
    assert raw(store, second)["articles"][0]["thumbnailUrl"] == PICTURE
    # 같은 사진이면 다시 내보내지 않는다
    third, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=2))
    assert raw(store, third)["articles"] == []


def test_a_changed_picture_is_sent_again_but_a_missing_one_is_not(store):
    run(store)
    changed = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/test/made-up-0002.jpg"
    second, _ = run(store, feeds=FakeFeeds(**{"bbc-pl": bbc_with(changed)}), now=NOW + timedelta(hours=1))
    assert [(a["title"], a["thumbnailUrl"]) for a in raw(store, second)["articles"]] == [(PREVIEW, changed)]
    third, _ = run(store, feeds=FakeFeeds(**{"bbc-pl": bbc_with(None)}), now=NOW + timedelta(hours=2))
    assert raw(store, third)["articles"] == []  # 사진이 빠진 것은 '바뀜'이 아니다 (적재가 옛 주소를 지킨다)


def test_raws_from_before_the_thumbnail_change_count_as_no_picture(store):
    first, _ = run(store)
    bundle = raw(store, first)
    for article in bundle["articles"]:
        del article["thumbnailUrl"]  # 썸네일 전 수집 함수의 원본
    (store.root / first["key"]).write_bytes(json.dumps(bundle).encode("utf-8"))  # put은 덮어쓰지 않는다
    second, _ = run(store, now=NOW + timedelta(hours=1))
    assert [a["title"] for a in raw(store, second)["articles"]] == [PREVIEW]


# 상한·하루 예산·이어서 요약

def test_request_limit_defers_and_the_next_run_continues(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "3")
    monkeypatch.setenv("NEWS_AI_MAX_REQUESTS", "2")
    gemini = FakeGemini()
    first, sleeps = run(store, gemini=gemini)
    assert first["status"] == "success" and first["ai"]["stoppedBy"] == "requestLimit"
    assert (first["ai"]["requests"], first["ai"]["summarized"], first["ai"]["deferred"]) == (2, 6, 4)
    assert sleeps[-1] == 5  # 요청 사이 간격 (기본 5초)
    deferred = [a for a in raw(store, first)["articles"] if a["ai"]["status"] == "deferred"]
    assert len(deferred) == 4 and {a["ai"]["reason"] for a in deferred} == {"requestLimit"}
    second, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert (second["ai"]["candidates"], second["ai"]["requests"], second["ai"]["summarized"]) == (4, 2, 4)
    assert second["articles"] == 4 and second["new"] == 0
    assert sorted(sum(sent_titles(gemini)[2:], [])) == sorted(a["title"] for a in deferred)
    third, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=2))
    assert third["ai"]["candidates"] == 0 and len(gemini.calls) == 4


def test_daily_budget_counts_every_sent_request_including_failures(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "2")
    monkeypatch.setenv("NEWS_AI_DAILY_REQUESTS", "3")
    gemini = FakeGemini(http.HttpError("u", 500, "internal", "POST"))  # 첫 요청 실패 → 다시 보냄
    first, sleeps = run(store, gemini=gemini)
    assert first["ai"]["requests"] == 3 and len(gemini.calls) == 3  # 실패 1 + 다시 1 + 다음 묶음 1
    assert first["ai"]["stoppedBy"] == "dailyBudget" and first["ai"]["summarized"] == 4
    assert first["status"] == "success"  # 우리가 정한 예산이라 실패가 아니다
    second, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=23))
    assert len(gemini.calls) == 3 and second["ai"]["used24h"] == 3 and second["ai"]["stoppedBy"] == "dailyBudget"
    third, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=24, minutes=9))  # 첫 실행이 24시간 + 8분 밖
    assert third["ai"]["used24h"] == 0 and third["ai"]["requests"] == 3


@pytest.mark.parametrize("minutes, counted", [(0, True), (8, True), (9, False)])
def test_a_run_that_started_24_hours_ago_is_counted_while_it_could_still_send(store, minutes, counted):
    # 7-1 리뷰 L4: 키 시각은 실행 시작(분 내림)이고 요청은 그 뒤 최대 7분(제한 420초)에 나간다
    run(store)  # 요청 1번
    result, _ = run(store, gemini=FakeGemini(), event={"summarize": False},
                    now=NOW + timedelta(hours=24, minutes=minutes))
    assert result["ai"]["used24h"] == (1 if counted else 0)


def test_event_request_limit_and_summarize_off(store):
    gemini = FakeGemini()
    result, _ = run(store, gemini=gemini, event={"summarize": False})
    assert gemini.calls == [] and result["status"] == "success" and result["ai"]["stoppedBy"] == "off"
    assert {a["ai"]["reason"] for a in raw(store, result)["articles"]} == {"off"}
    result, _ = run(store, gemini=gemini, event={"aiMaxRequests": 0}, now=NOW + timedelta(hours=1))
    assert gemini.calls == [] and result["ai"]["stoppedBy"] == "requestLimit"
    result, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=2))
    assert result["ai"]["summarized"] == ALL_TITLES


# 429·503·설정 오류

def test_daily_429_defers_everything_and_is_partial(store, caplog):
    gemini = FakeGemini(quota_error())
    with caplog.at_level("WARNING"):
        result, _ = run(store, gemini=gemini)
    assert result["status"] == "partial" and result["ai"]["stoppedBy"] == "rateLimited"
    assert result["ai"]["deferred"] == ALL_TITLES and result["ai"]["requests"] == 1 and result["ai"]["failed"] == 0
    assert result["problem"].startswith("summaries stopped: rateLimited (HTTP 429 RESOURCE_EXHAUSTED day quota")
    assert raw(store, result)["run"]["problem"] == result["problem"]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    # 시도로 세지 않으므로 다음 실행이 다 요약한다
    result, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert result["ai"]["summarized"] == ALL_TITLES and result["status"] == "success"


def test_deferrals_never_count_as_attempts(store):
    # 429·503로 세 번 미뤄도 포기하지 않는다 (실패만 3번에서 포기)
    overloaded = http.HttpError("u", 503, json.dumps({"error": {"code": 503, "status": "UNAVAILABLE"}}), "POST")
    for hour, error in enumerate([quota_error(), overloaded, quota_error()]):
        result, _ = run(store, gemini=FakeGemini(error), now=NOW + timedelta(hours=hour))
        assert result["ai"]["deferred"] == ALL_TITLES
    result, _ = run(store, now=NOW + timedelta(hours=3))
    assert result["ai"]["summarized"] == ALL_TITLES and result["ai"]["gaveUp"] == 0


NOT_JSON = {"candidates": [{"content": {"parts": [{"text": "not json"}]}, "finishReason": "STOP"}]}


def test_an_article_deferred_first_still_gets_three_real_attempts(store):
    event = {"feeds": ["sky-pl"]}
    run(store, gemini=FakeGemini(quota_error()), event=event)  # 새 기사 2건이 미룸으로 원본에 남는다
    for hour in (1, 2, 3):
        gemini = FakeGemini(NOT_JSON, NOT_JSON)  # 응답 형식 실패는 시도로 센다
        result, _ = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=hour))
        assert len(gemini.calls) == 2 and result["ai"]["failed"] == 2
    result, _ = run(store, gemini=FakeGemini(), event=event, now=NOW + timedelta(hours=4))
    assert result["ai"]["gaveUp"] == 2 and result["ai"]["requests"] == 0


def test_per_minute_429_waits_once_then_continues(store):
    gemini = FakeGemini(quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "7s"))
    result, sleeps = run(store, gemini=gemini)
    assert sleeps[-1] == 7.0 and result["ai"]["requests"] == 2 and result["status"] == "success"


def test_per_minute_429_waits_at_least_the_request_interval(store):
    # 7-1 리뷰 L6: retryDelay가 짧아도 요청 간격(5초)보다 빨리 다시 보내지 않는다
    gemini = FakeGemini(quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "1s"))
    result, sleeps = run(store, gemini=gemini)
    assert sleeps[-1] == 5 and result["ai"]["requests"] == 2


def test_second_per_minute_429_stops(store):
    minute = quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "7s")
    result, _ = run(store, gemini=FakeGemini(minute, minute))
    assert result["ai"]["stoppedBy"] == "rateLimited" and result["status"] == "partial"


def test_overloaded_503_is_a_deferral(store):
    error = http.HttpError("u", 503, json.dumps({"error": {"code": 503, "status": "UNAVAILABLE"}}), "POST")
    gemini = FakeGemini(error)
    result, _ = run(store, gemini=gemini)
    assert result["status"] == "partial" and result["ai"]["stoppedBy"] == "overloaded"
    assert result["ai"]["failed"] == 0 and result["ai"]["deferred"] == ALL_TITLES and len(gemini.calls) == 1
    result, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert result["ai"]["summarized"] == ALL_TITLES


@pytest.mark.parametrize("error, stop", [
    (http.HttpError("u", 404, json.dumps({"error": {"code": 404, "status": "NOT_FOUND"}}), "POST"), "model"),
    (http.HttpError("u", 403, json.dumps({"error": {"code": 403, "status": "PERMISSION_DENIED"}}), "POST"), "auth"),
])
def test_setup_errors_stop_summaries_with_one_error_line(store, caplog, error, stop):
    with caplog.at_level("WARNING"):
        result, _ = run(store, gemini=FakeGemini(error))
    assert result["status"] == "partial" and result["ai"]["stoppedBy"] == stop and result["articles"] == ALL_TITLES
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1


def test_missing_key_keeps_the_articles(store, monkeypatch, caplog):
    monkeypatch.delenv("GEMINI_API_KEY")
    gemini = FakeGemini()
    with caplog.at_level("WARNING"):
        result, _ = run(store, gemini=gemini)
    assert gemini.calls == [] and result["status"] == "partial" and result["ai"]["stoppedBy"] == "missingKey"
    assert result["ai"]["requests"] == 0 and result["articles"] == ALL_TITLES
    assert "GEMINI_API_KEY" in result["problem"]
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1


# 실패와 포기

def test_bad_output_is_retried_once_then_counts_and_gives_up_after_three(store):
    event = {"feeds": ["sky-pl"]}  # 기사 2건, 묶음 1개
    for hour in range(3):
        gemini = FakeGemini(NOT_JSON, NOT_JSON)
        result, sleeps = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=hour))
        assert len(gemini.calls) == 2 and result["status"] == "partial" and result["ai"]["failed"] == 2
        assert result["problem"] == "summaries failed: 2"
        assert sleeps == [5]  # 다시 보내기 전에 요청 간격만큼 기다린다 (7-1 리뷰 변형 D)
    gemini = FakeGemini()
    result, _ = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=3))
    assert gemini.calls == [] and result["ai"]["gaveUp"] == 2 and result["status"] == "success"


@pytest.mark.parametrize("error", [
    http.HttpError("u", 500, "internal", "POST"), http.HttpError("u", 502, "bad gateway", "POST"),
    http.HttpError("u", 408, "timeout", "POST"), http.NetworkError("POST u failed: TimeoutError: timed out"),
])
def test_server_errors_are_retried_once_then_deferred_and_never_count(store, error):
    # 7-1 리뷰 M7: 몇 시간 이어지는 500에도 기사가 영구 포기되지 않는다
    event = {"feeds": ["sky-pl"]}
    for hour in range(4):
        gemini = FakeGemini(error, error)
        result, sleeps = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=hour))
        assert len(gemini.calls) == 2 and sleeps == [5] and result["status"] == "partial"
        assert (result["ai"]["failed"], result["ai"]["serverDeferred"], result["ai"]["deferred"]) == (0, 2, 2)
        assert result["problem"].startswith("summaries deferred after server errors: 2 (")
    result, _ = run(store, event=event, now=NOW + timedelta(hours=4))
    assert result["ai"]["summarized"] == 2 and result["ai"]["gaveUp"] == 0


def test_three_failed_batches_in_a_row_stop_the_summaries(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "2")
    down = http.HttpError("u", 500, "internal", "POST")
    gemini = FakeGemini(*[down] * 6)
    result, _ = run(store, gemini=gemini)
    assert len(gemini.calls) == 6 and result["ai"]["stoppedBy"] == "callFailed" and result["status"] == "partial"
    assert (result["ai"]["failed"], result["ai"]["serverDeferred"], result["ai"]["deferred"]) == (0, 6, 10)
    result, _ = run(store, gemini=FakeGemini(*[NOT_JSON] * 6), now=NOW + timedelta(hours=1))
    assert result["ai"]["stoppedBy"] == "callFailed" and (result["ai"]["failed"], result["ai"]["deferred"]) == (6, 4)


def test_other_400_is_a_setup_error(store, caplog):
    error = http.HttpError("u", 400, json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT"}}), "POST")
    gemini = FakeGemini(error)
    with caplog.at_level("WARNING"):
        result, _ = run(store, gemini=gemini)
    assert len(gemini.calls) == 1 and result["ai"]["stoppedBy"] == "badRequest" and result["status"] == "partial"
    assert (result["ai"]["failed"], result["ai"]["deferred"]) == (0, ALL_TITLES)
    assert result["problem"] == "summaries stopped: badRequest (HTTP 400 INVALID_ARGUMENT)"
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1
    result, _ = run(store, now=NOW + timedelta(hours=1))  # 시도로 세지 않았다
    assert result["ai"]["summarized"] == ALL_TITLES


BLOCKED = {"promptFeedback": {"blockReason": "SAFETY"}}


def blocking(bad_title):
    """bad_title이 든 요청은 차단, 나머지는 번역."""
    def answer(articles):
        return BLOCKED if any(a["title"] == bad_title for a in articles) else translate(articles)
    return answer


@pytest.mark.parametrize("bad", [BLOCKED, {"candidates": [{"finishReason": "SAFETY"}]},
                                 gemini_response([{"id": "1", "titleKo": "가짜"}, {"id": "1", "titleKo": "진짜"}])])
def test_a_blocked_batch_is_sent_one_by_one_next_run(store, monkeypatch, bad):
    # 7-1 리뷰 M7: 차단(또는 번호 중복) 묶음의 죄 없는 기사가 벌받지 않는다
    monkeypatch.setenv("NEWS_AI_MAX_REQUESTS", "20")
    gemini = FakeGemini(bad)
    first, _ = run(store, gemini=gemini)
    assert len(gemini.calls) == 1 and first["status"] == "partial"
    assert (first["ai"]["failed"], first["ai"]["isolated"], first["ai"]["deferred"]) == (0, ALL_TITLES, ALL_TITLES)
    assert first["problem"] == f"blocked batches, one by one next run: {ALL_TITLES}"
    reason = "repeatedId" if "candidates" in bad and "content" in bad["candidates"][0] else "blocked"
    assert {a["ai"]["reason"] for a in raw(store, first)["articles"]} == {reason}
    bad_title = "Made-up: Saka fitness boost before Chelsea clash"
    gemini = FakeGemini(blocking(bad_title))
    second, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert [len(t) for t in sent_titles(gemini)] == [1] * ALL_TITLES  # 한 건씩
    assert (second["ai"]["summarized"], second["ai"]["failed"]) == (ALL_TITLES - 1, 1)
    failed = [a for a in raw(store, second)["articles"] if a["ai"]["status"] == "failed"]
    assert [(a["title"], a["ai"]["reason"]) for a in failed] == [(bad_title, "blocked")]
    for hour in (2, 3):  # 그 기사만 한 건씩 3번까지
        gemini = FakeGemini(blocking(bad_title))
        result, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=hour))
        assert sent_titles(gemini) == [[bad_title]]
    result, _ = run(store, gemini=FakeGemini(), now=NOW + timedelta(hours=4))
    assert result["ai"]["gaveUp"] == 1 and result["ai"]["candidates"] == 0


def test_already_seen_articles_in_a_blocked_batch_are_saved_so_the_next_run_isolates_them(store):
    event = {"feeds": ["sky-pl"]}
    run(store, gemini=FakeGemini(NOT_JSON, NOT_JSON), event=event)  # 2건 실패 1번 (이미 본 기사가 된다)
    second, _ = run(store, gemini=FakeGemini(BLOCKED), event=event, now=NOW + timedelta(hours=1))
    assert second["articles"] == 2 and second["new"] == 0  # 미룸이어도 원본에 남는다
    gemini = FakeGemini()
    run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=2))
    assert [len(t) for t in sent_titles(gemini)] == [1, 1]


def test_an_article_blocked_alone_stays_alone_next_to_new_articles(store):
    bad_title = "Made-up: Saka fitness boost before Chelsea clash"
    run(store, gemini=FakeGemini(BLOCKED), event={"feeds": ["sky-pl"]})            # 2건 묶음 차단
    run(store, gemini=FakeGemini(blocking(bad_title)), event={"feeds": ["sky-pl"]}, now=NOW + timedelta(hours=1))
    gemini = FakeGemini(blocking(bad_title))
    result, _ = run(store, gemini=gemini, event={"feeds": ["sky-pl", "bbc-pl"]}, now=NOW + timedelta(hours=2))
    assert [bad_title] in sent_titles(gemini) and len(sent_titles(gemini)) == 2  # 그 기사 따로 + BBC 새 기사 4건 묶음
    assert result["ai"]["isolated"] == 0 and result["ai"]["summarized"] == 4


def test_a_blocked_batch_does_not_count_toward_the_stop(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "2")
    gemini = FakeGemini(BLOCKED, BLOCKED, BLOCKED, BLOCKED)
    result, _ = run(store, gemini=gemini)
    assert result["ai"]["stoppedBy"] is None and len(gemini.calls) == 5 and result["ai"]["isolated"] == 8


def test_one_bad_article_output_is_a_failed_attempt(store):
    def mostly(articles):
        return gemini_response([{"id": a["id"], "titleKo": "English only" if a["id"] == "1" else "한국어 제목"}
                                for a in articles])
    result, _ = run(store, gemini=FakeGemini(mostly))
    assert (result["ai"]["summarized"], result["ai"]["failed"]) == (ALL_TITLES - 1, 1)
    assert result["status"] == "partial" and result["problem"] == "summaries failed: 1"
    failed = [a for a in raw(store, result)["articles"] if a["ai"]["status"] == "failed"]
    assert len(failed) == 1 and failed[0]["ai"]["reason"] == "titleNotKorean"
    gemini = FakeGemini()
    run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert sent_titles(gemini) == [[failed[0]["title"]]]  # 실패한 기사만 다시


def test_unsafe_outputs_fail_only_their_articles_and_the_raw_is_saved(store):
    # 7-1 리뷰 H1: 서로게이트가 든 제목은 원본을 UTF-8로 저장하지 못해 실행 전체가 끝났다
    bad = {"1": "\ud800아스널", "2": "\x00아스널", "3": "<b>아스널</b>"}

    def answer(articles):
        return gemini_response([{"id": a["id"], "titleKo": bad.get(a["id"], "한국어 제목")} for a in articles])
    result, _ = run(store, gemini=FakeGemini(answer))
    assert (result["ai"]["summarized"], result["ai"]["failed"]) == (ALL_TITLES - 3, 3) and result["status"] == "partial"
    bundle = raw(store, result)  # 저장됐다
    reasons = sorted(a["ai"]["reason"] for a in bundle["articles"] if a["ai"]["status"] == "failed")
    assert reasons == ["titleBadChars", "titleBadChars", "titleMarkup"]
    assert "\x00" not in json.dumps(bundle, ensure_ascii=False)


# 피드 실패 (11-25 결정: 일부 실패는 partial)

def test_some_feeds_failing_is_partial_and_the_rest_is_summarized(store, caplog):
    feeds = FakeFeeds(**{"athletic-61": http.HttpError("https://test.invalid/athletic-61", 404, "missing")})
    with caplog.at_level("WARNING"):
        result, _ = run(store, feeds)
    assert result["status"] == "partial" and result["feedsOk"] == 4
    assert [(f["feed"], f["runs"]) for f in result["failed"]] == [("athletic-61", 1)]
    assert result["problem"] == "failed feeds: athletic-61"
    assert result["ai"]["summarized"] == ALL_TITLES - 1  # 그 피드에만 있던 기사 1건 빼고 평소대로
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    bundle = raw(store, result)
    assert bundle["feeds"]["athletic-61"] == {"status": 404, "error": result["failed"][0]["error"]}


@pytest.mark.parametrize("encoding", ["EUC-KR", "x-bogus"])
def test_one_feed_with_an_unreadable_encoding_fails_only_that_feed(store, encoding):
    # 7-1 리뷰 H2: 인코딩 하나로 62개 피드 실행 전체가 예외로 끝나지 않는다
    body = f'<?xml version="1.0" encoding="{encoding}"?><rss><channel><title>t</title></channel></rss>'.encode()
    result, _ = run(store, FakeFeeds(**{"athletic-61": body}))
    assert result["status"] == "partial" and result["feedsOk"] == 4 and result["ai"]["summarized"] == ALL_TITLES - 1
    assert [f["feed"] for f in result["failed"]] == ["athletic-61"] and "encoding" in result["failed"][0]["error"]
    assert raw(store, result)["run"]["status"] == "partial"


@pytest.mark.parametrize("error, status", [
    (http.TooLarge("GET u failed: response is larger than 3000000 bytes (not read further)"), 200),
    (http.NetworkError("GET u failed: response took longer than 20s in total"), "network"),
])
def test_too_large_or_too_slow_feed_fails_only_that_feed(store, error, status):
    result, _ = run(store, FakeFeeds(**{"athletic-61": error}))
    assert result["status"] == "partial" and [f["feed"] for f in result["failed"]] == ["athletic-61"]
    assert raw(store, result)["feeds"]["athletic-61"]["status"] == status


def test_one_out_of_range_publish_time_skips_only_that_item(store):
    body = (b'<rss><channel><title>t</title><item><title>x</title><link>https://www.nytimes.com/athletic/1/x/</link>'
            b'<pubDate>Fri, 31 Dec 9999 23:59:00 -0100</pubDate></item></channel></rss>')
    result, _ = run(store, FakeFeeds(**{"athletic-61": body}))
    assert result["status"] == "success" and result["feedsOk"] == 5 and result["ai"]["summarized"] == ALL_TITLES - 1
    assert result["itemsSkipped"]["noDate"] == 2  # bbc_pl.xml의 날짜 없는 항목 + 이 항목


def test_consecutive_feed_failures_are_counted_in_the_problem(store):
    broken = {"athletic-61": http.NetworkError("GET u failed: TimeoutError: timed out"),
              "sky-57": fixture_bytes("news/doctype.xml")}
    for hour in range(3):
        result, _ = run(store, FakeFeeds(**broken), now=NOW + timedelta(hours=hour))
    assert [(f["feed"], f["runs"]) for f in result["failed"]] == [("sky-57", 3), ("athletic-61", 3)]
    assert result["problem"] == "failed feeds: sky-57 (3 runs), athletic-61 (3 runs)"
    result, _ = run(store, FakeFeeds(**{"athletic-61": broken["athletic-61"]}), now=NOW + timedelta(hours=3))
    assert result["problem"] == "failed feeds: athletic-61 (4 runs)"  # sky-57은 다시 됐다
    result, _ = run(store, FakeFeeds(**broken), now=NOW + timedelta(hours=4))
    assert result["problem"] == "failed feeds: sky-57, athletic-61 (5 runs)"  # sky-57은 처음부터 다시 센다


def test_runs_that_skip_a_feed_neither_count_nor_reset_it(store):
    broken = FakeFeeds(**{"athletic-61": http.HttpError("u", 404, "missing")})
    run(store, broken)
    run(store, FakeFeeds(), event={"feeds": ["bbc-pl"]}, now=NOW + timedelta(hours=1))
    result, _ = run(store, broken, now=NOW + timedelta(hours=2))
    assert [(f["feed"], f["runs"]) for f in result["failed"]] == [("athletic-61", 2)]


def test_feed_failure_streak_only_reads_the_state_window(store):
    broken = FakeFeeds(**{"athletic-61": http.HttpError("u", 404, "missing")})
    run(store, broken, now=NOW - timedelta(hours=74))
    result, _ = run(store, broken)
    assert result["failed"][0]["runs"] == 1


def test_every_feed_failing_is_failed(store, caplog):
    down = http.NetworkError("GET u failed: OSError: unreachable")
    with caplog.at_level("ERROR"):
        result, _ = run(store, FakeFeeds(**{f.id: down for f in FEEDS}))
    assert result["status"] == "failed" and result["articles"] == 0
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1
    assert raw(store, result)["run"]["status"] == "failed"  # 실행 기록이 남는다


def test_both_common_feeds_failing_is_failed_even_with_club_feeds(store):
    down = http.HttpError("u", 503, "busy")
    result, _ = run(store, FakeFeeds(**{"bbc-pl": down, "sky-pl": down}))
    assert result["status"] == "failed" and result["feedsOk"] == 3 and result["articles"] > 0
    assert result["problem"] == "failed feeds: bbc-pl, sky-pl"


def test_one_common_feed_failing_is_partial(store):
    result, _ = run(store, FakeFeeds(**{"bbc-pl": http.HttpError("u", 503, "busy")}))
    assert result["status"] == "partial"


def test_running_out_of_time_is_failed(store):
    # 남은 시간이 저장 여유 + HTTP 대기만큼도 안 남으면 피드를 부르지 않는다
    feeds = FakeFeeds()
    result, _ = run(store, feeds, context=LambdaContext(30))
    assert feeds.calls == [] and result["status"] == "failed"
    assert raw(store, result)["run"]["skipped"] == {"overTime": [f.id for f in FEEDS]}
    assert result["problem"] == "over time: 5 feeds not fetched"


def test_the_first_request_also_leaves_time_for_reading_the_key(store):
    # 7-1 리뷰 L5: 첫 요청은 Secrets Manager 최악 13초까지 남아야 보낸다 (100초: 요청만이면 90초로 되지만 103초가 필요)
    context = LambdaContext(100)
    gemini = FakeGemini()
    result, _ = run(store, context.timed(FakeFeeds(), 0), gemini, context=context)
    assert gemini.calls == [] and result["ai"]["stoppedBy"] == "overTime"
    context = LambdaContext(103)
    result, _ = run(store, context.timed(FakeFeeds(), 0), FakeGemini(), context=context, now=NOW + timedelta(hours=1))
    assert result["ai"]["requests"] == 1


def test_later_requests_do_not_wait_for_the_key_again(store, monkeypatch):
    # 두 번째 요청은 키를 이미 읽었다: 간격 5 + 45 + 저장 45 = 95초면 보낸다 (키 시간까지 보면 108초)
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "5")
    context = LambdaContext(103)
    result, _ = run(store, context.timed(FakeFeeds(), 0), context.timed(FakeGemini(), 3), context=context)
    assert result["ai"]["requests"] == 2 and result["ai"]["stoppedBy"] is None


def test_not_enough_time_to_read_the_state_stops_before_any_call(store):
    run(store, now=NOW - timedelta(hours=1))
    feeds = FakeFeeds()
    with pytest.raises(collector.StateTooSlow):
        run(store, feeds, context=LambdaContext(87))  # S3 13 + HTTP 30 + 저장 45 = 88초가 안 남았다
    assert feeds.calls == []
    result, _ = run(store, FakeFeeds(), context=LambdaContext(400), now=NOW + timedelta(minutes=1))
    assert result["status"] == "success"


def test_running_out_of_time_before_summaries_is_failed(store):
    context = LambdaContext(200)
    gemini = FakeGemini()
    result, _ = run(store, context.timed(FakeFeeds(), 30), gemini, context=context)
    assert gemini.calls == [] and result["status"] == "failed" and result["ai"]["stoppedBy"] == "overTime"
    assert result["articles"] > 0


# 팀·상태

def test_club_feed_teams_add_up_across_runs(store):
    gemini = FakeGemini()
    first, _ = run(store, gemini=gemini, event={"feeds": ["athletic-57"]})
    assert by_title(raw(store, first))["Made-up: Premier League power rankings, week 13"]["teamIds"] == [57]
    second, _ = run(store, gemini=gemini, event={"feeds": ["athletic-61"]}, now=NOW + timedelta(hours=1))
    ranking = by_title(raw(store, second))["Made-up: Premier League power rankings, week 13"]
    assert ranking["teamIds"] == [57, 61] and ranking["ai"] is None  # 팀이 바뀌어 다시 넣지만 요약하지 않는다
    assert sent_titles(gemini)[1] == ["Made-up: Chelsea injury update"]


# 요청 뒤 예외 (7-1 리뷰 M9)

def test_an_exception_after_gemini_requests_saves_the_request_count(store, monkeypatch, caplog):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "4")
    gemini = FakeGemini(translate, RuntimeError("unexpected"))  # 두 번째 요청에서 예상 밖 예외
    with caplog.at_level("ERROR"), pytest.raises(RuntimeError, match="unexpected"):
        run(store, gemini=gemini)
    keys = storage.keys_of(store, collector.SOURCE)
    assert len(keys) == 1
    bundle = storage.load_raw(store, keys[0])
    assert bundle["articles"] == [] and bundle["run"]["status"] == "failed"
    assert bundle["run"]["ai"]["requests"] == 2 and bundle["run"]["problem"] == \
        "raised RuntimeError after 2 Gemini request(s)"
    assert len(bundle["feeds"]) == len(FEEDS)
    assert [r.levelname for r in caplog.records] == ["ERROR"]
    # 다음 실행은 그 요청을 하루 예산에 센다 (기사는 원본에 없으니 다시 요약한다)
    result, _ = run(store, now=NOW + timedelta(hours=1))
    assert result["ai"]["used24h"] == 2 and result["new"] == ALL_TITLES


def test_an_exception_while_saving_still_keeps_the_request_count(store, monkeypatch):
    monkeypatch.setattr(collector, "article_of", lambda record: (_ for _ in ()).throw(TypeError("bad record")))
    with pytest.raises(TypeError):
        run(store)
    bundle = storage.load_raw(store, storage.keys_of(store, collector.SOURCE)[0])
    assert bundle["run"]["ai"]["requests"] == 1 and bundle["run"]["problem"].startswith("raised TypeError after 1")


def test_no_request_count_raw_when_nothing_was_sent(store, monkeypatch):
    monkeypatch.setattr(collector._Run, "batches", lambda self, candidates: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run(store)
    assert storage.keys_of(store, collector.SOURCE) == []  # 요청이 없었으니 남길 것이 없다 (Lambda 오류로 보인다)


def test_if_the_request_count_cannot_be_saved_the_first_error_is_raised(store, monkeypatch, caplog):
    gemini = FakeGemini(RuntimeError("first"))
    monkeypatch.setattr(storage, "save_raw", lambda *a, **k: (_ for _ in ()).throw(storage.StorageError("disk")))
    with caplog.at_level("ERROR"), pytest.raises(RuntimeError, match="first"):
        run(store, gemini=gemini)
    assert "could not be saved (StorageError)" in caplog.text


def test_an_odd_candidate_shape_is_a_failed_batch_not_an_exception(store):
    odd = {"candidates": [{"content": ["x"]}]}
    result, _ = run(store, gemini=FakeGemini(odd, odd), event={"feeds": ["sky-pl"]})
    assert result["ai"]["failed"] == 2 and result["status"] == "partial"


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'"text"', b"\xff\xfe"])
def test_unreadable_raw_is_skipped_and_counted_as_a_full_run(store, caplog, body):
    # 7-1 리뷰 M8: 조용히 건너뛰면 그 원본의 요청 수가 빠져 하루 예산을 넘는다 → 실행 상한(12)만큼 보냈다고 센다
    store.put("raw/news/2026-11-25/1100.json", body)
    with caplog.at_level("WARNING"):
        result, _ = run(store)
    assert result["status"] == "success" and result["new"] == ALL_TITLES
    assert result["ai"]["used24h"] == 12 and result["stateSkipped"] == {"raws": 1, "items": 0}
    assert raw(store, result)["run"]["stateSkipped"] == {"raws": 1, "items": 0}
    assert [r.levelname for r in caplog.records if "collect-news state" in r.getMessage()] == ["WARNING"]


def test_unreadable_raw_older_than_a_day_is_skipped_but_not_counted(store):
    store.put("raw/news/2026-11-24/1000.json", b"not json")  # 26시간 전 (상태 창 73시간 안)
    result, _ = run(store)
    assert result["ai"]["used24h"] == 0 and result["stateSkipped"] == {"raws": 1, "items": 0}


def bundle_with(store, change):
    """요약까지 한 첫 실행 원본을 고쳐 1분 앞에 다시 저장한다 (원래 원본은 지운다)."""
    first, _ = run(store, now=NOW - timedelta(hours=1))
    bundle = raw(store, first)
    store.delete(first["key"])
    change(bundle)
    storage.save_raw(store, collector.SOURCE, bundle, NOW - timedelta(hours=1))
    return bundle


@pytest.mark.parametrize("change", [
    lambda b: b["articles"][0].update(ai="ok"),
    lambda b: b["articles"][0].update(feedTeamIds=5),
    lambda b: b["articles"][0].update(teamIds="57"),
    lambda b: b["articles"][0].update(aliasTeamIds=[[57]]),
    lambda b: b["articles"][0].update(teamIds=[True]),
    lambda b: b["articles"][0].update(articleId=5),
    lambda b: b["articles"][0].update(ai={"status": 1}),
    lambda b: b["articles"].insert(0, "not an article"),
])
def test_a_malformed_article_is_skipped_and_the_rest_of_the_raw_is_read(store, caplog, change):
    # 예전에는 AttributeError·TypeError로 73시간 동안 모든 실행이 끝났다
    bundle_with(store, change)
    gemini = FakeGemini()
    with caplog.at_level("WARNING"):
        result, _ = run(store, gemini=gemini)
    assert result["stateSkipped"] == {"raws": 0, "items": 1} and result["ai"]["used24h"] == 1
    # 나머지 기사는 '요약 성공'으로 읽혀 다시 요약하지 않는다 (건너뛴 1건만 새 기사로 보인다)
    assert result["ai"]["candidates"] <= 1 and len(sent_titles(gemini)) <= 1
    assert any("collect-news state" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("requests", [-1000, "12", True, 61, 3.5, None])
def test_an_unreadable_request_count_counts_as_a_full_run(store, requests):
    bundle_with(store, lambda b: b["run"]["ai"].update(requests=requests))
    result, _ = run(store)
    assert result["ai"]["used24h"] == 12 and result["stateSkipped"] == {"raws": 0, "items": 1}


@pytest.mark.parametrize("change", [lambda b: b.update(run="x"), lambda b: b.update(feeds=["bbc-pl"]),
                                    lambda b: b.update(articles={"a": 1}), lambda b: b["run"].update(failed="x")])
def test_malformed_run_feeds_or_lists_are_skipped(store, change):
    bundle_with(store, change)
    result, _ = run(store)
    assert result["stateSkipped"]["raws"] == 0 and result["stateSkipped"]["items"] >= 1
    assert result["status"] == "success"


def test_a_clean_state_reports_nothing_skipped(store):
    run(store, now=NOW - timedelta(hours=1))
    result, _ = run(store)
    assert result["stateSkipped"] == {"raws": 0, "items": 0} and "stateSkipped" not in raw(store, result)["run"]


def test_state_reads_only_the_last_73_hours(store, tmp_path):
    bundle = raw(store, run(store)[0])  # 기사 10건을 요약한 원본
    for minutes, new in ((73 * 60 + 1, ALL_TITLES), (73 * 60 - 1, 0)):
        other = storage.LocalStorage(tmp_path / str(minutes))
        storage.save_raw(other, collector.SOURCE, bundle, NOW - timedelta(minutes=minutes))
        gemini = FakeGemini()
        result, _ = run(other, gemini=gemini)
        assert result["new"] == new and len(gemini.calls) == (1 if new else 0)


@pytest.mark.parametrize("bad", [KEY + "\n", KEY + " "])
def test_a_key_with_a_line_break_stops_summaries_without_showing_it(store, monkeypatch, caplog, bad):
    # 7-1 리뷰 M4: 값 끝의 줄바꿈이 ValueError 문장으로 Lambda 오류·로그에 나가지 않고, 설정 오류(ERROR 1줄)로 멈춘다
    monkeypatch.setenv("GEMINI_API_KEY", bad)
    gemini = FakeGemini()
    with caplog.at_level("DEBUG"):
        result, _ = run(store, gemini=gemini)
    assert gemini.calls == [] and result["ai"]["stoppedBy"] == "missingKey" and result["articles"] == ALL_TITLES
    assert "GEMINI_API_KEY in the environment has spaces, line breaks" in result["problem"]
    assert len([r for r in caplog.records if r.levelname == "ERROR"]) == 1
    for text in (caplog.text, json.dumps(result), json.dumps(raw(store, result))):
        assert KEY not in text


def test_the_key_is_never_logged_saved_or_returned(store, caplog):
    with caplog.at_level("DEBUG"):
        result, _ = run(store, gemini=FakeGemini(quota_error()))
    assert KEY not in caplog.text and KEY not in json.dumps(result)
    assert KEY not in json.dumps(raw(store, result))


@pytest.mark.parametrize("event", [{"feeds": []}, {"feeds": ["nope"]}, {"feeds": ["bbc-pl", "bbc-pl"]},
                                   {"summarize": "false"}, {"aiMaxRequests": -1}, {"aiMaxRequests": 61},
                                   {"aiMaxRequests": True}, {"limit": 3}])
def test_bad_events_fail_before_any_call(store, event):
    feeds = FakeFeeds()
    with pytest.raises(ValueError):
        run(store, feeds, event=event)
    assert feeds.calls == []


@pytest.mark.parametrize("name, value, message", [
    ("NEWS_AI_BATCH_SIZE", "50", "NEWS_AI_BATCH_SIZE must be an integer 1..20"),
    # 7-1 리뷰 L6: 무료 한도(RPM 15·RPD 500)를 넘는 값은 받지 않는다
    ("NEWS_AI_INTERVAL_SECONDS", "4", "NEWS_AI_INTERVAL_SECONDS must be an integer 5..120"),
    ("NEWS_AI_INTERVAL_SECONDS", "0", "5..120"),
    ("NEWS_AI_DAILY_REQUESTS", "501", "NEWS_AI_DAILY_REQUESTS must be an integer 0..500"),
])
def test_bad_settings_fail_before_any_call(store, monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)
    feeds = FakeFeeds()
    with pytest.raises(Exception, match=message):
        run(store, feeds)
    assert feeds.calls == []


def test_ai_settings_cannot_exceed_the_free_tier():
    low_interval = collector.AI_SETTINGS["NEWS_AI_INTERVAL_SECONDS"][1]
    assert 60 / low_interval <= 15 and collector.AI_SETTINGS["NEWS_AI_DAILY_REQUESTS"][2] <= 500


def test_model_comes_from_gemini_model(store, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-other")
    gemini = FakeGemini()
    result, _ = run(store, gemini=gemini)
    assert gemini.calls[0]["url"].endswith("/gemini-test-other:generateContent")
    assert result["ai"]["model"] == "gemini-test-other"


def test_second_run_in_the_same_minute_stops_before_calls(store):
    run(store)
    feeds = FakeFeeds()
    with pytest.raises(storage.StorageError):
        run(store, feeds)
    assert feeds.calls == []
