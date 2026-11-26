"""collect_news/rss.py: 피드 표, RSS 파싱, 주소 정규화, 팀 태깅 (합성 픽스처 tests/fixtures/news, 네트워크 없음)."""

import csv
import dataclasses
import hashlib
import json
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import quoteattr

import pytest

from collect_news import rss
from conftest import LAMBDAS_DIR, fixture_bytes

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
TABLE = rss.load_table()
ARS, CHE, MUN, TOT, LIV, EVE, FUL, LEE = 57, 61, 66, 73, 64, 62, 63, 341


def feed(feed_id, source, team_id=None):
    return rss.Feed(feed_id, source, f"https://example.invalid/{feed_id}", team_id)


def articles(name, f):
    found, skipped = rss.articles_of(f, rss.parse_feed(fixture_bytes(f"news/{name}")), TABLE, NOW)
    return {a.title: a for a in found}, skipped


# 피드 표

def test_feed_table_matches_the_backend_team_seed():
    seed = LAMBDAS_DIR.parent / "backend/src/main/resources/seed/teams.csv"
    with seed.open(encoding="utf-8") as f:
        expected = {int(r["team_id"]): r["name_ko"] for r in csv.DictReader(f)}
    assert {t.team_id: t.name_ko for t in TABLE.teams} == expected  # 20팀, 한국어 표기는 화면 팀 카드와 같다


def test_feed_table_shape():
    ids = [f.id for f in TABLE.feeds]
    assert len(ids) == len(set(ids))
    assert TABLE.common_ids == {"bbc-pl", "sky-pl"} and ids[:2] == ["bbc-pl", "sky-pl"]
    assert all(f.url.startswith("https://") and f.source in rss.SOURCES for f in TABLE.feeds)
    assert all(f.id == f"{f.source}-{f.team_id}" for f in TABLE.feeds if f.team_id is not None)
    for team in TABLE.teams:  # 공통 단어 단독 별칭은 없다
        assert not {"United", "City", "Manchester"} & set(team.aliases)
    # 11-25 확인으로 20팀 모두 BBC·Sky·Athletic 구단 피드가 있다 (공통 2개 + 60개)
    assert len(TABLE.feeds) == 62
    for team in TABLE.teams:
        assert {f.source for f in TABLE.feeds if f.team_id == team.team_id} == set(rss.SOURCES)
    sky = [f.url.rsplit("/", 1)[1] for f in TABLE.feeds if f.source == "sky"]
    assert len(sky) == len(set(sky)) == 21  # 공통 11661 + 구단 20, 번호가 겹치지 않는다
    # 기사 링크 호스트 (7-1 리뷰 M3, 11-03·11-25 실제 피드의 링크는 이 세 호스트뿐이었다)
    assert {s: TABLE.paths[s]["hosts"] for s in rss.SOURCES} == {
        "bbc": ["www.bbc.co.uk", "www.bbc.com"], "sky": ["www.skysports.com"], "athletic": ["www.nytimes.com"]}


@pytest.mark.parametrize("change, message", [
    (lambda d: d["common"].append(dict(d["common"][0])), "duplicate feed id"),
    (lambda d: d["common"][0].update(source="guardian"), "unknown source"),
    (lambda d: d["teams"][0]["feeds"].update(bbc="http://insecure.invalid/rss"), "https://"),
    (lambda d: d["teams"][1].update(teamId=d["teams"][0]["teamId"]), "duplicate teamId"),
    (lambda d: d["teams"][0].update(aliases=[]), "aliases"),
    (lambda d: d["paths"]["sky"].pop("hosts"), "paths.sky.hosts"),
    (lambda d: d["paths"]["bbc"].update(hosts=[]), "paths.bbc.hosts"),
    (lambda d: d["paths"]["athletic"].update(hosts=["WWW.NYTIMES.COM"]), "lower-case"),
    (lambda d: d["paths"]["athletic"].update(hosts=["nytimes"]), "host names"),
])
def test_bad_feed_table_is_a_value_error(tmp_path, change, message):
    data = json.loads(rss.FEEDS_FILE.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "feeds.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        rss.load_table(path)


# 파싱

def test_parse_bbc_feed():
    parsed = rss.parse_feed(fixture_bytes("news/bbc_pl.xml"))
    assert parsed.description == "BBC Sport - Premier League" and len(parsed.items) == 7
    first = parsed.items[0]
    assert first.title == "Arsenal and Chelsea meet in a test of nerve"
    assert first.link.endswith("?at_medium=RSS&at_campaign=rss")
    assert first.published == datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
    assert parsed.items[-1].published is None


def test_parse_sky_feed_strips_html_and_keeps_empty_descriptions():
    parsed = rss.parse_feed(fixture_bytes("news/sky_pl.xml"))
    assert parsed.description == "Premier League News"
    assert parsed.items[0].description == ("Made-up text: Arsenal expect their winger back for Super Sunday & "
                                           "the trip to Chelsea.")
    assert parsed.items[4].description == ""


@pytest.mark.parametrize("body, message", [
    (fixture_bytes("news/doctype.xml"), "DOCTYPE"),
    (fixture_bytes("news/broken.xml"), "not XML"),
    (b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>', "not an RSS"),
    (b"<rss><channel>" + b" " * rss.MAX_FEED_BYTES + b"</channel></rss>", "too large"),
])
def test_unusable_feeds_are_feed_errors(body, message):
    with pytest.raises(rss.FeedError, match=message):
        rss.parse_feed(body)


AMPLIFY = ('<!ENTITY a "' + "A" * 1000 + '"><!ENTITY b "' + "&a;" * 100 + '"><!ENTITY c "' + "&b;" * 100 + '">')


@pytest.mark.parametrize("xml, encoding", [
    ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE rss [<!ENTITY a "AAAA">]><rss><channel><title>&a;</title>'
     '</channel></rss>', "utf-16"),
    # 1.2MB 안팎에서 1천만 자로 펼쳐지던 입력 (11-25 리뷰 실험): 펼치기 전에 멈춘다
    (f'<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE rss [{AMPLIFY}]><rss><channel><description>&c;</description>'
     f'</channel></rss>', "utf-16"),
    (f'<?xml version="1.0" encoding="UTF-16LE"?><!DOCTYPE rss [{AMPLIFY}]><rss/>', "utf-16-le"),
    ('<!DOCTYPE rss SYSTEM "http://example.invalid/x.dtd"><rss/>', "utf-8"),
    ('<!DOCTYPE rss><rss/>', "utf-8"),
])
def test_declarations_are_refused_in_any_encoding(xml, encoding):
    # 7-1 리뷰 M1: 바이트 정규식은 UTF-16 피드의 DOCTYPE을 보지 못했다
    with pytest.raises(rss.FeedError, match="DOCTYPE or ENTITY"):
        rss.parse_feed(xml.encode(encoding))


def test_entity_text_inside_cdata_is_not_a_declaration():
    body = (b'<rss><channel><title>t</title><item><title>How &lt;!ENTITY works</title><description><![CDATA[<!ENTITY '
            b'and <!DOCTYPE are just words here]]></description></item></channel></rss>')
    parsed = rss.parse_feed(body)  # 옛 바이트 정규식은 이 피드 전체를 거부했다
    assert len(parsed.items) == 1 and parsed.items[0].title == "How"  # 그다음은 clean_text가 HTML 선언으로 보고 벗긴다


@pytest.mark.parametrize("encoding, message", [
    ("EUC-KR", "multi-byte encodings are not supported"), ("utf-32", "multi-byte"), ("Shift_JIS", "multi-byte"),
    ("x-bogus", "LookupError: unknown encoding"),
])
def test_unreadable_declared_encoding_is_a_feed_error(encoding, message):
    # 7-1 리뷰 H2: pyexpat의 ValueError·LookupError가 FeedError가 아니어서 실행 전체가 끝났다
    body = f'<?xml version="1.0" encoding="{encoding}"?><rss><channel><title>t</title></channel></rss>'.encode("ascii")
    with pytest.raises(rss.FeedError, match=f"encoding is not readable: .*{message}"):
        rss.parse_feed(body)


def test_single_byte_declared_encoding_still_parses():
    body = '<?xml version="1.0" encoding="windows-1252"?><rss><channel><title>Café</title></channel></rss>'
    assert rss.parse_feed(body.encode("cp1252")).title == "Café"


def test_any_error_while_reading_items_is_a_feed_error(monkeypatch):
    def boom(value, limit):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(rss, "clean_text", boom)
    with pytest.raises(rss.FeedError, match="items are not readable: RuntimeError: unexpected"):
        rss.parse_feed(fixture_bytes("news/bbc_pl.xml"))


def test_out_of_range_publish_time_is_no_date():
    # 7-1 리뷰 H2: UTC로 옮기면 10000년이 되는 시각은 OverflowError였다 → 그 항목만 noDate
    body = (b'<rss><channel><title>t</title><item><title>x</title><link>https://www.bbc.co.uk/sport/football/'
            b'articles/x</link><pubDate>Fri, 31 Dec 9999 23:59:00 -0100</pubDate></item></channel></rss>')
    parsed = rss.parse_feed(body)
    assert parsed.items[0].published is None
    assert rss.articles_of(feed("bbc-pl", "bbc"), parsed, TABLE, NOW)[1] == {"noDate": 1}


def test_long_text_is_cut():
    long = "word " * 400
    body = (f'<rss version="2.0"><channel><item><title>{long}</title><description>{long}</description>'
            f'<link>https://www.bbc.co.uk/sport/football/articles/x</link></item></channel></rss>').encode()
    item = rss.parse_feed(body).items[0]
    assert len(item.title) == rss.MAX_TITLE and len(item.description) == rss.MAX_SUMMARY_SRC


@pytest.mark.parametrize("value, expected", [
    ("Wed, 25 Nov 2026 09:00:00 GMT", datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)),
    ("Wed, 25 Nov 2026 10:00:00 +0100", datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)),
    ("Wed, 25 Nov 2026 09:00:00 -0000", datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)),
    ("not a date", None), ("", None), (None, None),
    ("Fri, 31 Dec 9999 23:59:00 -0100", None),  # UTC로 옮기면 범위 밖 (OverflowError)
    ("Mon, 01 Jan 99999 00:00:00 +0000", None), ("Wed, 25 Nov 2026 09:00:00 +9999", None),
])
def test_parse_date(value, expected):
    assert rss.parse_date(value) == expected


# 주소

@pytest.mark.parametrize("link, expected", [
    ("https://www.bbc.co.uk/sport/football/articles/c0000000001o?at_medium=RSS&at_campaign=rss",
     "https://www.bbc.co.uk/sport/football/articles/c0000000001o"),
    ("https://www.skysports.com/football/news/11661/13600001/slug",
     "https://www.skysports.com/football/news/13600001/slug"),
    ("https://www.skysports.com/football/news/11670/13600001/slug",
     "https://www.skysports.com/football/news/13600001/slug"),
    # 11-25 확인한 301 Location 모양 (이미 정규화된 주소는 그대로)
    ("https://www.skysports.com/football/news/13600001/slug", "https://www.skysports.com/football/news/13600001/slug"),
    ("https://www.skysports.com/football/news/13600001/2026-slug-with-numbers",
     "https://www.skysports.com/football/news/13600001/2026-slug-with-numbers"),
    ("http://WWW.NYTIMES.com/athletic/7700001/2026/11/25/x/#comments",
     "https://www.nytimes.com/athletic/7700001/2026/11/25/x/"),
    ("https://www.skysports.com/watch/video/13600003/x", "https://www.skysports.com/watch/video/13600003/x"),
    ("ftp://example.invalid/x", None), ("not a url", None), ("", None),
    # 7-1 리뷰 M3: javascript:·data: 같은 주소는 기사가 아니다. 경로의 따옴표·<>·공백은 %XX
    ("javascript:alert(1)", None), ("JaVaScRiPt:alert(1)", None), (" javascript:alert(1)", None),
    ("data:text/html,x", None),
    ('https://www.bbc.co.uk/sport/"><script>x</script>', "https://www.bbc.co.uk/sport/%22%3E%3Cscript%3Ex%3C/script%3E"),
    ("https://www.bbc.co.uk/sport/a b'c`d", "https://www.bbc.co.uk/sport/a%20b%27c%60d"),
    ("https://www.bbc.co.uk/sport/already%20encoded", "https://www.bbc.co.uk/sport/already%20encoded"),
    ("https://user:pw@www.bbc.co.uk:8443/sport/x", "https://www.bbc.co.uk/sport/x"),
])
def test_normalize_url(link, expected):
    assert rss.normalize_url(link) == expected


@pytest.mark.parametrize("source, link, reason", [
    ("bbc", "https://www.bbc.co.uk/sport/football/articles/x", None),
    ("bbc", "https://www.bbc.com/sport/football/articles/x", None),
    ("bbc", "https://evil.example/sport/football/articles/x", "badHost"),
    ("bbc", "https://www.bbc.co.uk.evil.example/sport/football/articles/x", "badHost"),
    ("bbc", "http://user:pw@www.bbc.co.uk@evil.example/x", "badHost"),       # userinfo 뒤가 진짜 호스트
    ("bbc", r"https://www.bbc.co.uk\@evil.example/sport/x", "badHost"),
    ("bbc", "https://www.skysports.com/football/news/1/x", "badHost"),        # 다른 매체 호스트
    ("sky", "https://skysports.com/football/news/1/x", "badHost"),            # 정확한 이름만
    ("sky", "https://www.skysports.com/football/news/1/x", None),
    ("athletic", "https://www.nytimes.com/athletic/7700001/2026/11/25/x/", None),
    ("athletic", "https://www.nytimes.com/2026/11/25/world/x.html", "skippedPath"),  # NYT 기사는 Athletic이 아니다
    ("athletic", "https://www.nytimes.com/athletic/live-blogs/x/", "skippedPath"),
    ("bbc", "javascript:alert(1)", "badUrl"),
])
def test_only_the_source_hosts_are_kept(source, link, reason):
    body = (f'<rss><channel><title>t</title><item><title>t</title><link><![CDATA[{link}]]></link>'
            f'<pubDate>Wed, 25 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>').encode()
    found, skipped = rss.articles_of(feed(f"{source}-pl", source), rss.parse_feed(body), TABLE, NOW)
    assert (skipped, len(found)) == (({reason: 1}, 0) if reason else ({}, 1))


def test_article_id_is_the_sha256_of_the_stored_url():
    url = rss.normalize_url("https://www.bbc.co.uk/sport/football/articles/c0000000001o?at_medium=RSS")
    assert rss.article_id(url) == hashlib.sha256(url.encode()).hexdigest() and len(rss.article_id(url)) == 64


# 기사

def test_common_bbc_feed_articles_and_skips():
    found, skipped = articles("bbc_pl.xml", feed("bbc-pl", "bbc"))
    assert set(found) == {"Arsenal and Chelsea meet in a test of nerve", "Arsenal Women extend their unbeaten run",
                          "Referees to explain decisions after every round",
                          "Spurs, Liverpool, Everton, Fulham and Leeds all fined"}
    assert skipped == {"skippedPath": 1, "old": 1, "noDate": 1}
    assert found["Arsenal and Chelsea meet in a test of nerve"].team_ids == [ARS, CHE]
    assert found["Arsenal and Chelsea meet in a test of nerve"].url == \
        "https://www.bbc.co.uk/sport/football/articles/c0000000001o"
    assert found["Arsenal Women extend their unbeaten run"].team_ids == []      # 여자 팀
    assert found["Referees to explain decisions after every round"].team_ids == []  # 리그 전체
    five = found["Spurs, Liverpool, Everton, Fulham and Leeds all fined"]
    assert five.alias_team_ids == {TOT, LIV, EVE, FUL, LEE} and five.team_ids == []  # 5팀 이상 → 리그 전체


def test_sky_feed_keeps_news_only():
    found, skipped = articles("sky_pl.xml", feed("sky-pl", "sky"))
    assert set(found) == {"Made-up: Saka fitness boost before Chelsea clash",
                          "Made-up: Man Utd confirm coaching change"}
    assert skipped == {"skippedPath": 3, "future": 1}  # 라이브 블로그·영상·경기 페이지, 하루 뒤 기사
    assert found["Made-up: Man Utd confirm coaching change"].team_ids == [MUN]
    assert found["Made-up: Man Utd confirm coaching change"].summary_src == ""


def test_same_sky_article_from_two_feeds_is_one_article():
    common, _ = articles("sky_pl.xml", feed("sky-pl", "sky"))
    club, _ = articles("sky_arsenal.xml", feed("sky-57", "sky", ARS))
    merged = rss.merge_all([list(common.values()), list(club.values())])
    saka = [a for a in merged.values() if "Saka" in a.title]
    assert len(saka) == 1
    saka = saka[0]
    assert saka.url == "https://www.skysports.com/football/news/13600001/made-up-saka-fitness-boost-before-chelsea-clash"
    assert saka.feed_ids == {"sky-pl", "sky-57"} and saka.feed_team_ids == {ARS}
    assert saka.team_ids == [ARS, CHE]          # 구단 피드 + 공통 피드 요약문의 별칭
    assert saka.summary_src.startswith("Made-up text")  # 요약문이 있는 쪽을 쓴다
    assert len(merged) == 3


def test_club_feed_articles_get_the_feed_team_only():
    found, skipped = articles("athletic_arsenal.xml", feed("athletic-57", "athletic", ARS))
    assert skipped == {"skippedPath": 1}  # 라이브 블로그
    ranking = found["Made-up: Premier League power rankings, week 13"]
    assert ranking.team_ids == [ARS] and ranking.alias_team_ids == frozenset()


def test_article_in_five_club_feeds_is_league_wide():
    parsed = rss.parse_feed(fixture_bytes("news/athletic_arsenal.xml"))
    groups = [rss.articles_of(feed(f"athletic-{t}", "athletic", t), parsed, TABLE, NOW)[0]
              for t in (ARS, CHE, MUN, TOT)]
    merged = rss.merge_all(groups)
    ranking = next(a for a in merged.values() if "power rankings" in a.title)
    assert ranking.team_ids == [ARS, CHE, MUN, TOT]
    groups.append(rss.articles_of(feed("athletic-64", "athletic", LIV), parsed, TABLE, NOW)[0])
    ranking = next(a for a in rss.merge_all(groups).values() if "power rankings" in a.title)
    assert ranking.team_ids == [] and len(ranking.feed_team_ids) == 5


def test_window_edges():
    def at(published):
        body = (f'<rss version="2.0"><channel><item><title>t</title><link>https://www.bbc.co.uk/sport/football/'
                f'articles/x</link><pubDate>{published.strftime("%a, %d %b %Y %H:%M:%S GMT")}</pubDate></item>'
                f'</channel></rss>').encode()
        return rss.articles_of(feed("bbc-pl", "bbc"), rss.parse_feed(body), TABLE, NOW)
    assert len(at(NOW - rss.WINDOW)[0]) == 1
    assert at(NOW - rss.WINDOW - timedelta(seconds=1))[1] == {"old": 1}
    assert len(at(NOW + rss.FUTURE_TOLERANCE)[0]) == 1
    assert at(NOW + rss.FUTURE_TOLERANCE + timedelta(seconds=1))[1] == {"future": 1}


@pytest.mark.parametrize("text, expected", [
    ("Arsenal beat Chelsea", {ARS, CHE}),
    ("arsenal in lower case", set()),                      # 대소문자 구분
    ("Arsenals of weapons", set()),                        # 단어 경계
    ("Man Utd and Manchester United and Red Devils", {MUN}),
    ("Spurs win", {TOT}),
    ("United and City fans", set()),                       # 단독 단어는 안 쓴다
    ("Chelsea Women and Arsenal WFC", set()),
    ("Villarreal coach", set()), ("Aston Villa win", {58}),
    ("Crystal Palace and Palace fans", {354}),
    # 7-1 리뷰 M10: 긴 별칭이 Women에서 떨어지면 정규식이 짧은 별칭으로 되돌아가 맞췄다
    ("Newcastle United Women beat Leeds United Women", set()),
    ("Tottenham Hotspur Women 2-1 Chelsea FC Women", set()),
    ("Hull City Women draw", set()), ("Manchester United Women and Man Utd Women", set()),
    ("Brighton Ladies lose", set()), ("Brighton & Hove Albion Women host Spurs", {73}),
    ("Newcastle United Ladies win", set()), ("Leeds United WFC draw", set()),
    ("Arsenal AFC Women", set()),
    ("Newcastle United Women and Newcastle men both win", {67}),       # 남자 팀도 나오면 그 팀
    ("Chelsea Women coach joins Chelsea", {61}),
    # 다른 뜻으로도 흔한 단어 별칭은 뺐다 (Forest Green·버킹엄 궁·비야레알)
    ("Forest Green Rovers win", set()), ("Buckingham Palace visit", set()), ("Villarreal face Palace", set()),
    ("Nottingham Forest sack manager", {351}), ("Crystal Palace beat Forest", {354}),
])
def test_teams_in(text, expected):
    assert rss.teams_in(text, TABLE.teams) == expected


def test_common_word_aliases_are_not_in_the_table():
    common_words = {"Forest", "Palace", "United", "City", "Manchester"}
    for team in TABLE.teams:
        assert not common_words & set(team.aliases), team.name
        assert team.name in team.aliases or any(team.name in a for a in team.aliases)  # 전체 이름으로는 찾는다


def test_dropping_the_common_word_aliases_does_not_change_the_common_feed_fixtures():
    # 공통 피드 두 픽스처의 기사별 별칭 태그 (Forest·Palace를 빼기 전과 같다, 11-25)
    expected = {
        "Arsenal and Chelsea meet in a test of nerve": {57, 61}, "Arsenal Women extend their unbeaten run": set(),
        "Referees to explain decisions after every round": set(),
        "Spurs, Liverpool, Everton, Fulham and Leeds all fined": {62, 63, 64, 73, 341},
        "Made-up: Saka fitness boost before Chelsea clash": {57, 61},
        "Made-up: Man Utd confirm coaching change": {66},
    }
    found = {}
    for name, f in (("bbc_pl.xml", feed("bbc-pl", "bbc")), ("sky_pl.xml", feed("sky-pl", "sky"))):
        found.update({title: set(a.alias_team_ids) for title, a in articles(name, f)[0].items()})
    assert found == expected


def test_every_team_also_has_its_own_club_feeds():
    # 공통 피드의 별칭을 줄여도 그 팀 기사는 구단 피드(BBC·Sky·Athletic)로 잡힌다
    for team in TABLE.teams:
        assert {f.source for f in TABLE.feeds if f.team_id == team.team_id} == set(rss.SOURCES)


def test_final_team_ids():
    assert rss.final_team_ids({ARS}, {CHE}) == [ARS, CHE]
    assert rss.final_team_ids(set(), set()) == []
    assert rss.final_team_ids({1, 2, 3}, {4}) == [1, 2, 3, 4]
    assert rss.final_team_ids({1, 2, 3}, {4, 5}) == []


# 썸네일 (11-26): 후보 셋, 주소 검사, 고르기

LINKS = {"bbc": "https://www.bbc.co.uk/sport/football/articles/c1", "sky": "https://www.skysports.com/football/news/1/x",
         "athletic": "https://www.nytimes.com/athletic/1/2026/11/25/x/"}
BBC_IMG = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/a.jpg"
SKY_IMG = "https://e0.365dm.com/26/11/768x432/a.jpg?20261125"
NYT_IMG = "https://static01.nyt.com/athletic/uploads/2026/11/a.jpg"


def thumbnail(source, images_xml):
    body = (f'<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><item><title>t</title>'
            f'<link>{LINKS[source]}</link><pubDate>{NOW.strftime("%a, %d %b %Y %H:%M:%S GMT")}</pubDate>'
            f'{images_xml}</item></channel></rss>').encode("utf-8")
    found, skipped = rss.articles_of(feed(f"{source}-pl", source), rss.parse_feed(body), TABLE, NOW)
    assert len(found) == 1, skipped
    return found[0].thumbnail_url


def media_thumbnail(url, width=None):
    return f'<media:thumbnail url={quoteattr(url)}' + (f' width="{width}"' if width else "") + "/>"


def media_content(url, width=None, medium="image", type_=None):
    attrs = f" url={quoteattr(url)}" + (f' width="{width}"' if width else "") + (f' medium="{medium}"' if medium else "")
    return f"<media:content{attrs}" + (f' type="{type_}"' if type_ else "") + "/>"


def enclosure(url, type_="image/jpeg"):
    return f'<enclosure url={quoteattr(url)} type="{type_}" length="1"/>'


@pytest.mark.parametrize("source, xml, expected", [
    ("bbc", media_thumbnail(BBC_IMG, 240), BBC_IMG),                                  # BBC 모양
    ("sky", enclosure(SKY_IMG), SKY_IMG),                                             # Sky 모양 (쿼리 그대로)
    ("athletic", media_content(NYT_IMG, 1800), NYT_IMG),                               # Athletic 모양
    ("athletic", media_content(NYT_IMG, medium=None, type_="image/jpeg"), NYT_IMG),    # medium 없이 type image/*
    ("athletic", f"<media:group>{media_content(NYT_IMG, 600)}</media:group>", NYT_IMG),  # media:group 안
    ("sky", enclosure(SKY_IMG, "IMAGE/JPG"), SKY_IMG),                                # type 대소문자
])
def test_the_three_picture_forms(source, xml, expected):
    assert thumbnail(source, xml) == expected


def test_no_picture_or_only_video_and_audio_gives_none():
    assert thumbnail("bbc", "") is None
    assert thumbnail("athletic", media_content("https://static01.nyt.com/v.mp4", medium="video", type_="video/mp4")) is None
    assert thumbnail("sky", enclosure("https://e0.365dm.com/a.mp3", "audio/mpeg")) is None
    assert thumbnail("bbc", '<media:thumbnail width="240"/>') is None   # url 없음


@pytest.mark.parametrize("url", [
    "http://ichef.bbci.co.uk/a.jpg",                          # https만
    "https://ichef.bbci.co.uk.evil.example/a.jpg",            # 허용 호스트로 시작하는 다른 호스트
    "https://evil.example/ichef.bbci.co.uk/a.jpg",
    "https://e0.365dm.com/a.jpg",                             # 다른 매체(Sky)의 호스트
    "javascript:alert(1)", "data:image/png;base64,AAAA", "//ichef.bbci.co.uk/a.jpg",
    "https://user@ichef.bbci.co.uk/a.jpg", "https://ichef.bbci.co.uk:8443/a.jpg", "https://ichef.bbci.co.uk:x/a.jpg",
    'https://ichef.bbci.co.uk/a".jpg', "https://ichef.bbci.co.uk/a b.jpg", "https://ichef.bbci.co.uk/a<b>.jpg",
    "https://ichef.bbci.co.uk/a`b.jpg", "https://ichef.bbci.co.uk/a\\b.jpg",
    "https://ichef.bbci.co.uk/" + "a" * (rss.MAX_THUMBNAIL_URL - len("https://ichef.bbci.co.uk/") + 1),  # 501자
])
def test_addresses_that_fail_the_check_give_none(url):
    assert thumbnail("bbc", media_thumbnail(url)) is None


def test_the_length_cap_is_inclusive():
    url = "https://ichef.bbci.co.uk/" + "a" * (rss.MAX_THUMBNAIL_URL - len("https://ichef.bbci.co.uk/"))
    assert len(url) == rss.MAX_THUMBNAIL_URL == 500
    assert thumbnail("bbc", media_thumbnail(url)) == url


def test_a_bad_candidate_does_not_hide_a_good_one():
    xml = media_content("http://static01.nyt.com/a.jpg", 640) + media_content(NYT_IMG, 1800)
    assert thumbnail("athletic", xml) == NYT_IMG


@pytest.mark.parametrize("width", ["\u00b2", "\u0663\u0664\u0660", "9" * 5000, "123456", "640px", "-640", " "])
def test_a_width_that_is_not_a_short_ascii_number_is_unknown_not_a_feed_failure(width):
    # 11-27 리뷰 N1: '²'.isdigit()은 True인데 int('²')는 ValueError, 4300자리 넘는 숫자도 int()가 거절해 피드 전체가 실패했다
    assert thumbnail("sky", media_content(SKY_IMG, width)) == SKY_IMG
    small = "https://e0.365dm.com/small.jpg"
    # 폭을 모르는 후보는 폭을 아는 후보 뒤
    assert thumbnail("sky", media_content(SKY_IMG, width) + media_thumbnail(small, 240)) == small


def test_a_candidate_that_raises_is_dropped_alone(monkeypatch):
    real = rss.image_of

    def flaky(el):
        if el.get("url") == "https://e0.365dm.com/bad.jpg":
            raise RuntimeError("odd candidate")
        return real(el)

    monkeypatch.setattr(rss, "image_of", flaky)
    xml = media_content("https://e0.365dm.com/bad.jpg", 640) + media_content(SKY_IMG, 768)
    assert thumbnail("sky", xml) == SKY_IMG


def test_choice_width_closest_to_640_then_kind_then_document_order():
    small, wide, mid = (f"https://e0.365dm.com/{n}.jpg" for n in ("small", "wide", "mid"))
    # 폭 240·1800·768 → 768이 640에 가장 가깝다 (형식과 순서는 상관없다)
    assert thumbnail("sky", media_thumbnail(small, 240) + media_content(wide, 1800) + media_content(mid, 768)) == mid
    # 폭을 모르는 enclosure는 폭을 아는 것 뒤: 240과 1800 가운데 640에 가까운 240
    assert thumbnail("sky", enclosure(mid) + media_thumbnail(small, 240) + media_content(wide, 1800)) == small
    # 폭을 모르는 후보는 폭을 아는 후보 뒤
    assert thumbnail("sky", enclosure(mid) + media_thumbnail(small, 240)) == small
    # 같은 폭이면 media:content → enclosure → media:thumbnail, 그래도 같으면 문서 순서
    same = [f"https://e0.365dm.com/{n}.jpg" for n in ("t", "c", "c2")]
    assert thumbnail("sky", media_thumbnail(same[0], 640) + media_content(same[1], 640) + media_content(same[2], 640)) == same[1]
    assert thumbnail("sky", enclosure(same[0]) + media_thumbnail(same[1])) == same[0]
    assert thumbnail("sky", media_thumbnail(same[0]) + enclosure(same[1])) == same[1]


def test_merging_keeps_the_first_picture_seen():
    first = rss.articles_of(feed("bbc-pl", "bbc"), rss.parse_feed(fixture_bytes("news/bbc_pl.xml")), TABLE, NOW)[0]
    with_picture = next(a for a in first if a.thumbnail_url)
    without = dataclasses.replace(with_picture, thumbnail_url=None)
    assert rss.merge(without, with_picture).thumbnail_url == with_picture.thumbnail_url
    other = dataclasses.replace(with_picture, thumbnail_url="https://ichef.bbci.co.uk/other.jpg")
    assert rss.merge(with_picture, other).thumbnail_url == with_picture.thumbnail_url


def test_the_bbc_fixture_picture_comes_through():
    found, _ = articles("bbc_pl.xml", feed("bbc-pl", "bbc"))
    assert found["Arsenal and Chelsea meet in a test of nerve"].thumbnail_url == (
        "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/test/made-up-0001.jpg")


def test_feed_table_image_hosts(tmp_path):
    assert {s: TABLE.paths[s]["imageHosts"] for s in rss.SOURCES} == {
        "bbc": ["ichef.bbci.co.uk"], "sky": ["e0.365dm.com", "e1.365dm.com", "e2.365dm.com"], "athletic": ["static01.nyt.com"]}
    data = json.loads(rss.FEEDS_FILE.read_text(encoding="utf-8"))
    data["paths"]["bbc"]["imageHosts"] = ["Ichef.BBCI.co.uk"]
    bad = tmp_path / "feeds.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="imageHosts"):
        rss.load_table(bad)
