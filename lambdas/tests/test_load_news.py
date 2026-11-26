"""collect-news 원본 → load_to_rds → news_articles (Testcontainers PostgreSQL, 합성 RSS + 가짜 Gemini, 네트워크 없음).

완성 기준(7-1 intent): 수집 → 적재 → 팀 57 조회가 백엔드 NewsSearch와 같은 SQL로 나온다.
"""

import copy
import hashlib
import json
from datetime import timedelta

import pg8000.native
import pytest

from collect_news import handler as collector
from collect_news import rss
from common import http, storage
from load_to_rds import handler as loader
from load_to_rds import news, pending
from conftest import fixture_json
from load_to_rds.base import ParseError
from test_collect_news_handler import ALL_TITLES, FEEDS, NOW, FakeFeeds, env, run as collect  # noqa: F401
from test_collect_news_summarize import FakeGemini, quota_error

# backend/src/main/java/com/eplprematch/backend/news/NewsSearch.java의 팀 조회(최신순)와 같은 SQL
REPOSITORY_BY_TEAM = ("SELECT * FROM news_articles WHERE team_ids @> ARRAY[CAST(:team AS integer)] "
                      "ORDER BY published_at DESC, article_id LIMIT :limit OFFSET :offset")


def load(store, connect, key):
    return loader.handler({"source": news.SOURCE, "key": key}, None, store=store, connect=connect)


def runs(query):
    return query("SELECT source, status, item_count, error, details->>'key' FROM collection_runs ORDER BY run_id")


def by_team(query, team, limit=20, offset=0):
    columns = [r[0] for r in query("SELECT column_name FROM information_schema.columns WHERE table_name = "
                                   "'news_articles' ORDER BY ordinal_position")]
    return [dict(zip(columns, row)) for row in query(REPOSITORY_BY_TEAM, team=team, limit=limit, offset=offset)]


def test_collect_then_load_then_team_57_answers(store, connect, query):
    collected, _ = collect(store)
    result = load(store, connect, collected["key"])
    assert (result["status"], result["upserted"], result["summarized"]) == ("success", ALL_TITLES, ALL_TITLES)
    assert "deleted" not in result  # 11-26: 지우지 않는다
    arsenal = by_team(query, 57)
    assert [a["title"] for a in arsenal] == [
        "Made-up: Saka fitness boost before Chelsea clash", "Arsenal and Chelsea meet in a test of nerve",
        "Made-up: Arteta praises academy graduates", "Made-up: Premier League power rankings, week 13",
        "Made-up: Arsenal training notes"]
    saka = arsenal[0]
    assert saka["team_ids"] == [57, 61] and saka["source"] == "sky"
    assert saka["title_ko"].startswith("[번역]") and saka["summary_ko"] == "짧은 요약이다."
    assert saka["summary_src"].startswith("Made-up text") and len(saka["article_id"]) == 64
    assert saka["url"] == "https://www.skysports.com/football/news/13600001/made-up-saka-fitness-boost-before-chelsea-clash"
    assert query("SELECT title_ko, summary_ko FROM news_articles WHERE title LIKE 'Made-up: Man Utd%'") == [
        ["[번역] 기사 2", None]]  # 요약문이 없던 기사는 제목만
    assert [a["title"] for a in by_team(query, 57, limit=2, offset=4)] == ["Made-up: Arsenal training notes"]
    assert query("SELECT count(*) FROM news_articles WHERE team_ids = '{}'") == [[3]]  # 여자 팀·리그 전체·5팀
    assert runs(query) == [["collect-news", "success", ALL_TITLES, None, collected["key"]]]


def test_collecting_the_same_articles_twice_adds_no_rows(store, connect, query):
    first, _ = collect(store)
    load(store, connect, first["key"])
    gemini = FakeGemini()
    second, _ = collect(store, gemini=gemini, now=NOW + timedelta(hours=1))
    result = load(store, connect, second["key"])
    assert gemini.calls == [] and result["upserted"] == 0 and result["status"] == "success"
    assert query("SELECT count(*) FROM news_articles") == [[ALL_TITLES]]
    assert [r[1:3] for r in runs(query)] == [["success", ALL_TITLES], ["success", 0]]


def test_rate_limited_run_keeps_the_articles_and_is_partial_then_fills_in(store, connect, query):
    first, _ = collect(store, gemini=FakeGemini(quota_error()))
    result = load(store, connect, first["key"])
    assert (result["status"], result["upserted"], result["summarized"]) == ("partial", ALL_TITLES, 0)
    assert query("SELECT count(*) FROM news_articles WHERE title_ko IS NULL AND summary_ko IS NULL") == [[ALL_TITLES]]
    _, status, _, error, _ = runs(query)[0]
    assert status == "partial" and error.startswith("collector run partial: summaries stopped: rateLimited (HTTP 429")
    second, _ = collect(store, now=NOW + timedelta(hours=1))
    load(store, connect, second["key"])
    assert query("SELECT count(*) FROM news_articles WHERE title_ko IS NOT NULL") == [[ALL_TITLES]]


def test_pending_mode_loads_news_in_order(store, connect, query):
    first, _ = collect(store, gemini=FakeGemini(quota_error()))
    second, _ = collect(store, now=NOW + timedelta(hours=1))
    result = loader.handler({"mode": "pending", "sources": [news.SOURCE], "days": 2}, None, store=store,
                            connect=connect, now=NOW + timedelta(hours=1, minutes=3))
    assert result["loaded"] == 2
    assert [r[4] for r in runs(query)] == [first["key"], second["key"]]
    assert query("SELECT count(*) FROM news_articles WHERE title_ko IS NOT NULL") == [[ALL_TITLES]]


def test_a_later_raw_does_not_wipe_a_summary_but_updates_teams(store, connect, query):
    collected, _ = collect(store)
    load(store, connect, collected["key"])
    bundle = storage.load_raw(store, collected["key"])
    later = copy.deepcopy(bundle)
    later["fetchedAt"] = (NOW + timedelta(hours=1)).isoformat()
    later["run"] = {"collector": "collect-news", "status": "success", "calls": 5, "failed": [], "failedDates": [],
                    "stoppedBy": None, "skipped": {}}
    for article in later["articles"]:
        article["ai"] = {"status": "deferred", "reason": "requestLimit"}
        article["teamIds"] = [57]
        article["title"] = "changed title"
    summaries = query("SELECT article_id, title_ko, summary_ko FROM news_articles ORDER BY article_id")
    key = storage.save_raw(store, news.SOURCE, later, NOW + timedelta(hours=1))
    load(store, connect, key)
    assert query("SELECT count(*) FROM news_articles WHERE title_ko IS NULL") == [[0]]
    assert query("SELECT DISTINCT team_ids FROM news_articles") == [[[57]]]
    assert query("SELECT count(*) FROM news_articles WHERE title = 'changed title'") == [[0]]  # 처음 제목 그대로
    # 한국어 제목·요약 둘 다 그대로 (살아남은 변형: summary_ko의 COALESCE를 빼도 통과했다)
    assert query("SELECT article_id, title_ko, summary_ko FROM news_articles ORDER BY article_id") == summaries
    assert sum(1 for _, _, s in summaries if s) >= 1


@pytest.mark.parametrize("later_summary", [None, "다른 요약이다."])
def test_a_later_summary_never_replaces_an_earlier_one(store, connect, query, later_summary):
    # 한국어 제목·요약은 처음 들어간 것이 남는다 (제목만 번역한 나중 결과도, 다른 요약도 덮지 않는다)
    collected, _ = collect(store, event={"feeds": ["sky-pl"]})
    load(store, connect, collected["key"])
    bundle = storage.load_raw(store, collected["key"])
    target = next(a for a in bundle["articles"] if a["ai"]["summaryKo"])
    later = copy.deepcopy(bundle)
    later["fetchedAt"] = (NOW + timedelta(hours=1)).isoformat()
    later["articles"] = [dict(target, ai={"status": "ok", "titleKo": "다른 제목", "summaryKo": later_summary,
                                          "reason": None, "model": "m"})]
    key = storage.save_raw(store, news.SOURCE, later, NOW + timedelta(hours=1))
    load(store, connect, key)
    assert query("SELECT title_ko, summary_ko FROM news_articles WHERE article_id = :a", a=target["articleId"]) == [
        [target["ai"]["titleKo"], target["ai"]["summaryKo"]]]


def test_a_raw_with_a_future_fetched_at_loads_and_removes_nothing(store, connect, query):
    # 7-1 리뷰 L3의 미래 원본 거절은 30일 삭제 기준을 지키려던 것이라 삭제와 함께 뺐다 (11-26)
    query("INSERT INTO news_articles (article_id, source, title, url, published_at) VALUES "
          "(repeat('a', 64), 'bbc', 'old', 'https://example.invalid/old', :at)", at=NOW - timedelta(days=400))
    collected, _ = collect(store, event={"feeds": ["sky-pl"]})
    bundle = storage.load_raw(store, collected["key"])
    bundle["fetchedAt"] = (NOW + timedelta(days=60)).isoformat()
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    assert load(store, connect, key)["status"] == "success"
    assert query("SELECT title FROM news_articles WHERE article_id = repeat('a', 64)") == [["old"]]


def test_old_articles_are_kept_and_nothing_is_deleted(store, connect, query):
    # 11-26: epl_loader에는 DELETE 권한이 없다. 30일 삭제가 뉴스 적재를 permission denied로 모두 실패시켜 뺐다
    query("INSERT INTO news_articles (article_id, source, title, url, published_at) VALUES "
          "(repeat('a', 64), 'bbc', 'a year ago', 'https://example.invalid/old', :at), "
          "(repeat('b', 64), 'bbc', 'last month', 'https://example.invalid/month', :month)",
          at=NOW - timedelta(days=400), month=NOW - timedelta(days=31))
    collected, _ = collect(store)
    bundle = storage.load_raw(store, collected["key"])
    old = copy.deepcopy(bundle["articles"][0])
    relink(old, "https://www.bbc.co.uk/sport/football/articles/very-old", "bbc")
    old["publishedAt"] = (NOW - timedelta(days=31)).isoformat()
    bundle["articles"].append(old)
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    assert result["status"] == "success" and "deleted" not in result
    assert result["skippedBy"] == {} and result["upserted"] == len(bundle["articles"])
    assert sorted(r[0] for r in query("SELECT title FROM news_articles WHERE article_id IN (repeat('a', 64), "
                                      "repeat('b', 64))")) == ["a year ago", "last month"]
    assert query("SELECT count(*) FROM news_articles WHERE url LIKE '%very-old'") == [[1]]


def test_unknown_team_ids_are_dropped_with_a_warning(store, connect, query):
    collected, _ = collect(store, event={"feeds": ["sky-pl"]})
    bundle = storage.load_raw(store, collected["key"])
    bundle["articles"][0]["teamIds"] = [57, 99999]
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    assert result["status"] == "partial" and result["warnings"] == {"unknownTeam": 1}
    assert query("SELECT team_ids FROM news_articles WHERE article_id = :a", a=bundle["articles"][0]["articleId"]) == [
        [[57]]]


def test_some_feeds_failing_load_as_partial_with_the_feed_names(store, connect, query):
    feeds = FakeFeeds(**{"athletic-61": http.HttpError("u", 404, "missing")})
    collected, _ = collect(store, feeds)
    result = load(store, connect, collected["key"])
    assert result["status"] == "partial" and result["upserted"] == ALL_TITLES - 1
    assert runs(query)[0][3] == "collector run partial: failed feeds: athletic-61"


def test_every_feed_failing_loads_as_failed(store, connect, query):
    down = http.NetworkError("GET u failed: OSError: unreachable")
    collected, _ = collect(store, FakeFeeds(**{f.id: down for f in FEEDS}))
    result = load(store, connect, collected["key"])
    assert (result["status"], result["upserted"]) == ("failed", 0)
    error = runs(query)[0][3]
    assert error.startswith("collector run failed: failed calls 5, failed feeds: bbc-pl, sky-pl, sky-57")


def relink(article, url, source=None):
    article.update(url=url, articleId=hashlib.sha256(url.encode()).hexdigest(), **({"source": source} if source else {}))


@pytest.mark.parametrize("change, message", [
    (lambda a: a.update(articleId="0" * 64), "sha256"),
    (lambda a: a.update(source="guardian"), "source"),
    (lambda a: a.update(url="http://insecure.invalid/x"), "https"),
    # 7-1 리뷰 M3: 그 매체의 호스트가 아니거나 링크 속성을 깨는 문자가 있는 주소
    (lambda a: relink(a, "https://evil.example/football/news/1/x"), "not a sky article link"),
    (lambda a: relink(a, "https://www.bbc.co.uk/sport/football/articles/x"), "not a sky article link"),
    (lambda a: relink(a, "https://www.skysports.com.evil.example/football/news/1/x"), "not a sky article link"),
    (lambda a: relink(a, 'https://www.skysports.com/football/news/1/"><script>x</script>'), "not a sky article link"),
    (lambda a: relink(a, "https://www.skysports.com/football/news/1/a b"), "not a sky article link"),
    (lambda a: a.update(teamIds="57"), "teamIds"),
    (lambda a: a.update(publishedAt="2026-11-25T09:00:00"), "time zone"),
    (lambda a: a.update(title=""), "title"),
])
def test_bad_articles_fail_the_whole_load(store, connect, query, change, message):
    collected, _ = collect(store, event={"feeds": ["sky-pl"]})
    bundle = storage.load_raw(store, collected["key"])
    change(bundle["articles"][0])
    with pytest.raises(ParseError, match=message):
        news.parse(bundle)
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    with pytest.raises(ParseError):  # 적재는 실패를 남기고 원래 오류를 올린다
        load(store, connect, key)
    assert runs(query)[0][1] == "failed" and query("SELECT count(*) FROM news_articles") == [[0]]


@pytest.mark.parametrize("field, value", [("titleKo", "\x00아스널"), ("summaryKo", "아스널\x00이겼다"),
                                          ("titleKo", "\ud800아스널")])
def test_bad_ai_text_is_left_empty_with_a_warning(store, connect, query, field, value):
    # 7-1 리뷰 H1: PostgreSQL text는 NUL을 받지 않아 그 원본 적재 전체(새 기사 모두)가 실패했다. 그 값만 비운다
    collected, _ = collect(store, event={"feeds": ["sky-pl"]})
    bundle = storage.load_raw(store, collected["key"])
    target = next(a for a in bundle["articles"] if a["summarySrc"])
    target["ai"][field] = value
    key = storage.raw_key(news.SOURCE, NOW + timedelta(minutes=1))
    store.put(key, json.dumps(bundle, ensure_ascii=True).encode("ascii"))  # 서로게이트는 \ud800 이스케이프로만 저장된다
    result = load(store, connect, key)
    assert result["status"] == "partial" and result["warnings"] == {"badAiText": 1}
    assert result["upserted"] == len(bundle["articles"])  # 다른 기사는 그대로 들어간다
    column = {"titleKo": "title_ko", "summaryKo": "summary_ko"}[field]
    assert query(f"SELECT {column} FROM news_articles WHERE article_id = :a", a=target["articleId"]) == [[None]]


def test_loader_hosts_match_the_feed_table():
    # 적재 zip에는 feeds.json이 없어 news.HOSTS에 다시 적었다: 둘이 같아야 한다
    table = rss.load_table()
    assert {s: tuple(table.paths[s]["hosts"]) for s in rss.SOURCES} == news.HOSTS


def test_news_is_registered_before_the_model_sources():
    assert loader.LOADERS[news.SOURCE].collector == collector.COLLECTOR == news.COLLECTOR
    assert news.SOURCE not in pending.SNAPSHOT_SOURCES  # 원본마다 새 기사라 모두 적재한다
    assert pending.LOAD_ORDER.index(news.SOURCE) < pending.LOAD_ORDER.index("model-predictions")
    assert news.SOURCES == ("bbc", "sky", "athletic") and collector.SOURCE == news.SOURCE


# 썸네일 (V10, 11-26)과 조회 수 보존

PICTURE = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/test/made-up-0001.jpg"
PREVIEW = "Arsenal and Chelsea meet in a test of nerve"


def picture_of(query, title=PREVIEW):
    return query("SELECT thumbnail_url FROM news_articles WHERE title = :t", t=title)[0][0]


def reload_with(store, connect, bundle, minutes, change):
    later = copy.deepcopy(bundle)
    later["articles"] = [a for a in later["articles"] if a["title"] == PREVIEW]
    change(later["articles"][0])
    key = storage.save_raw(store, news.SOURCE, later, NOW + timedelta(minutes=minutes))
    return load(store, connect, key)


def test_the_picture_is_stored_kept_when_missing_and_replaced_when_new(store, connect, query):
    collected, _ = collect(store)
    load(store, connect, collected["key"])
    assert picture_of(query) == PICTURE
    bundle = storage.load_raw(store, collected["key"])
    # 원본에 사진이 없으면(null·키 없음) 그대로 둔다
    reload_with(store, connect, bundle, 1, lambda a: a.update(thumbnailUrl=None))
    reload_with(store, connect, bundle, 2, lambda a: a.pop("thumbnailUrl"))
    assert picture_of(query) == PICTURE
    # 새 주소는 바꾼다
    newer = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/test/made-up-0002.jpg"
    reload_with(store, connect, bundle, 3, lambda a: a.update(thumbnailUrl=newer))
    assert picture_of(query) == newer


@pytest.mark.parametrize("value", [
    "http://ichef.bbci.co.uk/a.jpg", "https://e0.365dm.com/a.jpg", "https://ichef.bbci.co.uk.evil.example/a.jpg",
    "javascript:alert(1)", 'https://ichef.bbci.co.uk/a".jpg', "https://user@ichef.bbci.co.uk/a.jpg",
    "https://ichef.bbci.co.uk/" + "a" * 476, 57, ["x"],
])
def test_a_picture_that_fails_the_check_is_left_empty_with_a_warning(store, connect, query, value):
    collected, _ = collect(store)
    bundle = storage.load_raw(store, collected["key"])
    next(a for a in bundle["articles"] if a["title"] == PREVIEW)["thumbnailUrl"] = value
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    assert result["status"] == "partial" and result["warnings"] == {"badThumbnail": 1}
    assert result["upserted"] == ALL_TITLES  # 사진 하나로 기사를 막지 않는다
    assert picture_of(query) is None


def test_the_cap_is_500_characters_inclusive(store, connect, query):
    url = "https://ichef.bbci.co.uk/" + "a" * 475
    assert len(url) == news.MAX_THUMBNAIL_URL == 500
    collected, _ = collect(store)
    bundle = storage.load_raw(store, collected["key"])
    next(a for a in bundle["articles"] if a["title"] == PREVIEW)["thumbnailUrl"] = url
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    assert load(store, connect, key)["status"] == "success" and picture_of(query) == url


def test_switch_off_writes_no_picture_and_clears_the_stored_ones(store, connect, query, monkeypatch):
    collected, _ = collect(store)
    load(store, connect, collected["key"])
    query("INSERT INTO news_articles (article_id, source, title, url, published_at, thumbnail_url) VALUES "
          "(repeat('a', 64), 'bbc', 'older', 'https://example.invalid/older', :at, :pic)",
          at=NOW - timedelta(days=10), pic="https://ichef.bbci.co.uk/old.jpg")
    monkeypatch.setenv("NEWS_THUMBNAILS", "off")
    bundle = storage.load_raw(store, collected["key"])
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    assert result["status"] == "success" and result["thumbnailsCleared"] == 2
    assert query("SELECT count(*) FROM news_articles WHERE thumbnail_url IS NOT NULL") == [[0]]
    # 다시 켜면 원본을 다시 적재해 채운다 (runbook 1-d)
    monkeypatch.setenv("NEWS_THUMBNAILS", "on")
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=2))
    result = load(store, connect, key)
    assert "thumbnailsCleared" not in result and picture_of(query) == PICTURE


def test_sky_pictures_from_e0_e1_and_e2_are_kept(store, connect, query):
    # 11-27 피드 확인: Sky 사진은 e0·e1·e2.365dm.com에 나뉘어 있었다(e0만이면 61%가 허용 밖)
    collected, _ = collect(store)
    bundle = storage.load_raw(store, collected["key"])
    sky = [a for a in bundle["articles"] if a["source"] == "sky"]
    assert len(sky) >= 1
    for i, article in enumerate(sky):
        article["thumbnailUrl"] = f"https://e{i % 3}.365dm.com/26/11/768x432/pic-{i}.jpg?20261127"
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    assert "badThumbnail" not in result["warnings"]
    assert query("SELECT count(*) FROM news_articles WHERE source = 'sky' AND thumbnail_url LIKE 'https://e_.365dm.com/%'") == [[len(sky)]]


def test_pictures_whose_host_is_no_longer_allowed_are_cleared_on_the_next_load(store, connect, query, monkeypatch):
    # runbook 1-d '매체 하나 빼기': imageHosts에서 빼고 deploy-app만 하면 다음 뉴스 적재가 그 매체의 저장된 사진을 지운다
    collected, _ = collect(store)
    load(store, connect, collected["key"])
    query("INSERT INTO news_articles (article_id, source, title, url, published_at, thumbnail_url) VALUES "
          "(repeat('b', 64), 'sky', 'sky old', 'https://example.invalid/sky-old', :at, 'https://e2.365dm.com/old.jpg'), "
          "(repeat('c', 64), 'bbc', 'bbc odd', 'https://example.invalid/bbc-odd', :at, 'https://e0.365dm.com/odd.jpg')",
          at=NOW - timedelta(days=10))
    bundle = storage.load_raw(store, collected["key"])
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=1))
    result = load(store, connect, key)
    # e2는 Sky 허용 호스트라 그대로, BBC 기사에 붙은 Sky 호스트 사진은 지운다
    assert result["thumbnailsNotAllowed"] == 1
    assert picture_of(query, "sky old") == "https://e2.365dm.com/old.jpg" and picture_of(query, "bbc odd") is None
    assert picture_of(query) == PICTURE
    # Sky를 뺐다면: 그 매체의 저장된 사진만 지운다
    monkeypatch.setitem(news.IMAGE_HOSTS, "sky", ())
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=2))
    result = load(store, connect, key)
    assert result["thumbnailsNotAllowed"] == 1 and picture_of(query, "sky old") is None
    assert picture_of(query) == PICTURE
    # 지울 것이 없으면 키도 없다
    key = storage.save_raw(store, news.SOURCE, bundle, NOW + timedelta(minutes=3))
    assert "thumbnailsNotAllowed" not in load(store, connect, key)


def test_a_wrong_switch_value_stops_the_news_load(store, connect, query, monkeypatch):
    monkeypatch.setenv("NEWS_THUMBNAILS", "maybe")
    collected, _ = collect(store)
    with pytest.raises(ValueError, match="NEWS_THUMBNAILS"):
        load(store, connect, collected["key"])
    assert query("SELECT count(*) FROM news_articles") == [[0]] and runs(query)[0][1] == "failed"


def test_loads_never_touch_click_count(store, connect, query):
    # V10: 조회 수는 백엔드 POST /api/news/{id}/click만 늘린다. 같은 기사를 다시 적재해도 그대로
    collected, _ = collect(store)
    load(store, connect, collected["key"])
    query("UPDATE news_articles SET click_count = 7 WHERE title = :t", t=PREVIEW)
    bundle = storage.load_raw(store, collected["key"])
    reload_with(store, connect, bundle, 1, lambda a: a.update(teamIds=[57]))
    assert query("SELECT click_count, team_ids FROM news_articles WHERE title = :t", t=PREVIEW) == [[7, [57]]]
    reload_with(store, connect, bundle, 2, lambda a: a.update(thumbnailUrl=None))
    assert query("SELECT click_count FROM news_articles WHERE title = :t", t=PREVIEW) == [[7]]
    assert "click_count" not in news.UPSERT


def test_before_v10_only_the_news_load_fails(store, connect, query):
    # 순서를 어겨 새 적재가 V10 전 DB에서 돌 때 (6번 (b)): 뉴스만 실패하고 다른 적재는 V9로 충분하다
    query("ALTER TABLE news_articles RENAME COLUMN thumbnail_url TO thumbnail_url_hidden")
    try:
        collected, _ = collect(store)
        with pytest.raises(pg8000.native.DatabaseError, match="thumbnail_url"):
            load(store, connect, collected["key"])
        key = storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"))
        assert loader.handler({"source": "football-data-matches", "key": key}, None, store=store,
                              connect=connect)["status"] == "success"
    finally:
        query("ALTER TABLE news_articles RENAME COLUMN thumbnail_url_hidden TO thumbnail_url")
    assert loader.REQUIRED_SCHEMA_VERSION == 9


def test_loader_picture_rules_match_the_collector():
    table = rss.load_table()
    assert {s: tuple(table.paths[s]["imageHosts"]) for s in rss.SOURCES} == news.IMAGE_HOSTS
    assert news.MAX_THUMBNAIL_URL == rss.MAX_THUMBNAIL_URL
    assert news.URL_UNSAFE.pattern == rss.IMAGE_UNSAFE.pattern
