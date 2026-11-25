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
        "failed": 0, "deferred": 0, "gaveUp": 0, "stoppedBy": None, "error": None, "used24h": 0,
        "dailyLimit": 400, "maxRequests": 12}
    # 최신 발행 순으로 보낸다
    assert sent_titles(gemini)[0][0] == "Made-up: Saka fitness boost before Chelsea clash"


def test_same_articles_again_make_no_ai_calls_and_no_rows(store):
    run(store)
    gemini = FakeGemini()
    result, sleeps = run(store, gemini=gemini, now=NOW + timedelta(hours=1))
    assert gemini.calls == [] and result["articles"] == 0 and result["status"] == "success"
    assert raw(store, result)["articles"] == [] and raw(store, result)["run"]["ai"]["candidates"] == 0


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
    third, _ = run(store, gemini=gemini, now=NOW + timedelta(hours=24, minutes=1))  # 첫 실행이 24시간 밖
    assert third["ai"]["used24h"] == 0 and third["ai"]["requests"] == 3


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


def test_an_article_deferred_first_still_gets_three_real_attempts(store):
    event = {"feeds": ["sky-pl"]}
    run(store, gemini=FakeGemini(quota_error()), event=event)  # 새 기사 2건이 미룸으로 원본에 남는다
    down = http.HttpError("u", 500, "internal", "POST")
    for hour in (1, 2, 3):
        gemini = FakeGemini(down, down)
        result, _ = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=hour))
        assert len(gemini.calls) == 2 and result["ai"]["failed"] == 2
    result, _ = run(store, gemini=FakeGemini(), event=event, now=NOW + timedelta(hours=4))
    assert result["ai"]["gaveUp"] == 2 and result["ai"]["requests"] == 0


def test_per_minute_429_waits_once_then_continues(store):
    gemini = FakeGemini(quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "7s"))
    result, sleeps = run(store, gemini=gemini)
    assert sleeps[-1] == 7.0 and result["ai"]["requests"] == 2 and result["status"] == "success"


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

def test_call_failure_is_retried_once_then_counts_and_gives_up_after_three(store):
    event = {"feeds": ["sky-pl"]}  # 기사 2건, 묶음 1개
    down = http.HttpError("u", 500, "internal", "POST")
    for hour in range(3):
        gemini = FakeGemini(down, down)
        result, _ = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=hour))
        assert len(gemini.calls) == 2 and result["status"] == "partial" and result["ai"]["failed"] == 2
        assert result["problem"] == "summaries failed: 2"
    gemini = FakeGemini()
    result, _ = run(store, gemini=gemini, event=event, now=NOW + timedelta(hours=3))
    assert gemini.calls == [] and result["ai"]["gaveUp"] == 2 and result["status"] == "success"


def test_three_failed_batches_in_a_row_stop_the_summaries(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "2")
    down = http.HttpError("u", 500, "internal", "POST")
    gemini = FakeGemini(*[down] * 6)
    result, _ = run(store, gemini=gemini)
    assert len(gemini.calls) == 6 and result["ai"]["stoppedBy"] == "callFailed"
    assert (result["ai"]["failed"], result["ai"]["deferred"]) == (6, 4) and result["status"] == "partial"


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


def test_unreadable_old_raw_is_skipped(store):
    store.put("raw/news/2026-11-25/1100.json", b"not json")
    result, _ = run(store)
    assert result["status"] == "success" and result["new"] == ALL_TITLES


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


def test_bad_settings_fail_before_any_call(store, monkeypatch):
    monkeypatch.setenv("NEWS_AI_BATCH_SIZE", "50")
    feeds = FakeFeeds()
    with pytest.raises(Exception, match="NEWS_AI_BATCH_SIZE must be an integer 1..20"):
        run(store, feeds)
    assert feeds.calls == []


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
