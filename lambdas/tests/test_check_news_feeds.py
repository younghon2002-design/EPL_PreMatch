"""scripts/check_news_feeds.py를 가짜 응답으로 돌린다 (네트워크 없음): 세 명령이 끝까지 돌고, '붙여 줄 부분'이 나오고,
키가 화면·결과 파일 어디에도 없는지. 실제 확인은 영훈이 PC에서 한다."""

import argparse
import importlib.util
import json
from datetime import datetime, timezone

import pytest

from collect_news import rss
from conftest import LAMBDAS_DIR, fixture_bytes
from test_collect_news_summarize import FakeGemini, quota_error

KEY = "fake-gemini-key-for-script"
SCRIPT = LAMBDAS_DIR.parent / "scripts" / "check_news_feeds.py"
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)  # 픽스처 기준 시각


@pytest.fixture
def script(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("check_news_feeds", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "INTERVAL_SECONDS", 0)
    monkeypatch.setattr(module, "OUT", tmp_path / "news-check")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "load_dotenv", lambda path: 0)  # 실제 .env를 읽지 않는다
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    monkeypatch.setattr(module, "utc_now", lambda: NOW)
    return module


def fake_get(responses, calls):
    def get(url, headers=None):
        calls.append((url, headers))
        answer = responses(url)
        if isinstance(answer, bytes):
            return 200, answer, {}, None
        return answer, None, {}, None
    return get


def saved_text(tmp_path):
    return "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "news-check").glob("*.json"))


def test_feeds_command(script, monkeypatch, capsys, tmp_path):
    table = rss.load_table()
    urls = {f.id: f.url for f in table.feeds}
    by_url = {urls["bbc-pl"]: fixture_bytes("news/bbc_pl.xml"), urls["sky-pl"]: fixture_bytes("news/sky_pl.xml"),
              urls["athletic-57"]: fixture_bytes("news/athletic_arsenal.xml"),
              urls["athletic-61"]: fixture_bytes("news/athletic_chelsea.xml"),
              urls["sky-66"]: fixture_bytes("news/sky_arsenal.xml"),
              script.ATHLETIC.format("brighton-hove-albion"): fixture_bytes("news/athletic_arsenal.xml"),
              urls["bbc-64"]: b"<html>not rss</html>"}
    calls = []
    monkeypatch.setattr(script, "get", fake_get(lambda u: by_url.get(u, 200 if "/football/news/13600" in u else 404),
                                               calls))
    script.command_feeds(argparse.Namespace(only=None))
    out = capsys.readouterr().out
    paste = out.split("===== 붙여 줄 부분 (feeds) =====")[1]
    assert "bbc-pl" in paste and "desc=" in paste and "72h=" in paste
    assert "athletic-397" in paste and "대안 https://www.nytimes.com/athletic/rss/football/brighton-hove-albion/" in paste
    assert "bbc-64" in paste and "not an RSS" in paste
    assert "Sky 정규화 200 /football/news/13600001/" in paste
    assert f"정상 6/{len(table.feeds)}" in paste  # bbc-pl·sky-pl·athletic-57·61·397(대안)·sky-66
    report = json.loads(saved_text(tmp_path))
    assert report["summary"]["inSeveralFeeds"] >= 1  # Saka 기사(sky-pl, sky-66)와 순위 기사(Athletic 두 곳)
    assert all(h is None or "User-Agent" not in h for _, h in calls)  # 기본 헤더는 get 안에서 붙인다


def plain_sky_channel(titles):
    """채널 이름이 그냥 SkySports인 피드 (11-25 확인에서 많았던 모양)."""
    items = "".join(f"<item><title><![CDATA[{title}]]></title><link>https://www.skysports.com/football/news/11690/"
                    f"1360{n:04d}/x</link><pubDate>{date}</pubDate></item>" for n, (title, date) in enumerate(titles))
    return (f"<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel><title>SkySports</title>"
            f"<link>http://www.skysports.com</link><description></description>{items}</channel></rss>").encode()


def test_probe_sky_command(script, monkeypatch, capsys, tmp_path):
    recent, stale = "Wed, 25 Nov 2026 08:00:00 GMT", "Mon, 02 Mar 2026 08:00:00 GMT"
    brentford = plain_sky_channel([("Made-up: Brentford sign a striker", recent), ("Made-up: Brentford win", recent),
                                   ("Made-up: Brentford and Chelsea draw", stale)])
    calls = []
    monkeypatch.setattr(script, "get", fake_get(
        lambda u: fixture_bytes("news/sky_arsenal.xml") if u.endswith("/11670")
        else brentford if u.endswith("/11690") else 404, calls))
    script.command_probe_sky(argparse.Namespace(start=11668, end=11690))
    out = capsys.readouterr().out
    assert [u for u, _ in calls] == [script.SKY.format(n) for n in range(11668, 11691)]
    paste = out.split("===== 붙여 줄 부분 (probe-sky) =====")[1]
    assert "팀 → 번호: {57: [11670]}" in paste and "[Arsenal News] teams=[57]" in paste
    assert "11690 items=3 72h=2 new=4.0h [SkySports] teams=[] 제목 후보=[[402, 3], [61, 1]]" in paste
    assert "(번호, 제목 횟수, 72시간 안 항목): {1044: []," in paste and " 402: [(11690, 3, 2)]," in paste
    report = json.loads(saved_text(tmp_path))
    assert report["missingByTitle"]["402"] == [[11690, 3, 2]]


def models_body():
    return json.dumps({"models": [
        {"name": "models/gemini-test-flash", "displayName": "Test Flash", "inputTokenLimit": 1000,
         "outputTokenLimit": 100, "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-test-pro", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/embedding-flash", "supportedGenerationMethods": ["embedContent"]}]}).encode()


def gemini_get(script, monkeypatch, calls):
    table = rss.load_table()
    urls = {f.id: f.url for f in table.feeds}
    by_url = {urls["bbc-pl"]: fixture_bytes("news/bbc_pl.xml"), urls["sky-pl"]: fixture_bytes("news/sky_pl.xml")}
    monkeypatch.setattr(script, "get", fake_get(lambda u: models_body() if "/models?" in u else by_url.get(u, 404),
                                               calls))


def test_gemini_command(script, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    calls, fake = [], FakeGemini()
    gemini_get(script, monkeypatch, calls)
    monkeypatch.setattr(script.http, "post_json", fake)
    script.command_gemini(argparse.Namespace(model=["gemini-test-flash", "gemini-test-lite"]))
    out = capsys.readouterr().out
    assert calls[0][1] == {"x-goog-api-key": KEY} and "key=" not in calls[0][0]
    assert [c["url"].rsplit("/", 1)[1] for c in fake.calls] == ["gemini-test-flash:generateContent",
                                                                 "gemini-test-lite:generateContent"]
    assert all(c["headers"] == {"x-goog-api-key": KEY} for c in fake.calls)
    sent = json.loads(fake.calls[0]["payload"]["contents"][0]["parts"][0]["text"])["articles"]
    assert len(sent) == 3 and sent[2]["description"] is None  # BBC 2건 + 요약문 없는 Sky 1건
    paste = out.split("===== 붙여 줄 부분 (gemini) =====")[1]
    assert "flash 모델: models/gemini-test-flash" in paste and "[번역] 기사 1" in paste
    assert KEY not in out and KEY not in saved_text(tmp_path)


def test_gemini_command_shows_the_429_body(script, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    gemini_get(script, monkeypatch, [])
    monkeypatch.setattr(script.http, "post_json", FakeGemini(quota_error()))
    script.command_gemini(argparse.Namespace(model=None))
    out = capsys.readouterr().out
    assert "RateLimited" in out and "kind=day retryAfter=21.0" in out and "RESOURCE_EXHAUSTED" in out
    assert KEY not in out and KEY not in saved_text(tmp_path)


def test_gemini_command_needs_the_key(script, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        script.command_gemini(argparse.Namespace(model=None))


# --images (11-26 썸네일): 피드의 사진 호스트·비율을 영훈이 PC에서 확인한다

def test_image_stats_count_candidates_hosts_kinds_widths_and_length(script):
    table = rss.load_table()
    item = ('<item><title>{t}</title><link>https://www.skysports.com/football/news/1/{t}</link>'
            '<pubDate>{d}</pubDate>{img}</item>')
    when = NOW.strftime("%a, %d %b %Y %H:%M:%S GMT")
    body = ('<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>'
            + item.format(t="a", d=when, img='<enclosure url="https://e0.365dm.com/a.jpg" type="image/jpeg"/>')
            + item.format(t="b", d=when, img='<media:content url="https://cdn.other.example/b.jpg" medium="image" width="1200"/>')
            + item.format(t="c", d=when, img="")
            + item.format(t="old", d="Mon, 01 Jan 2024 00:00:00 GMT", img='<enclosure url="https://e0.365dm.com/o.jpg" type="image/png"/>')
            + "</channel></rss>").encode()
    stats = script.image_stats("sky", rss.parse_feed(body).items, table, NOW)
    assert (stats["items72h"], stats["withCandidates"], stats["chosen"]) == (3, 2, 1)
    assert stats["hosts"] == {"e0.365dm.com": 1, "cdn.other.example": 1}
    assert stats["outsideAllowList"] == {"cdn.other.example": 1}
    assert stats["kinds"] == {"enclosure": 1, "content": 1} and stats["widths"] == {"?": 1, "1200": 1}
    assert stats["longestUrl"] == len("https://cdn.other.example/b.jpg")
    total = script.add_image_stats({}, stats)
    total = script.add_image_stats(total, stats)
    assert total["items72h"] == 6 and total["hosts"]["e0.365dm.com"] == 2 and total["longestUrl"] == stats["longestUrl"]
    assert "고름 1(33%)" in script.image_line("sky-pl", stats)


def test_feeds_command_with_images(script, monkeypatch, capsys, tmp_path):
    table = rss.load_table()
    urls = {f.id: f.url for f in table.feeds}
    by_url = {urls["bbc-pl"]: fixture_bytes("news/bbc_pl.xml"), urls["sky-pl"]: fixture_bytes("news/sky_pl.xml")}
    monkeypatch.setattr(script, "get", fake_get(lambda u: by_url.get(u, 404), []))
    script.command_feeds(argparse.Namespace(only=["bbc-pl", "sky-pl"], images=True))
    out = capsys.readouterr().out
    assert "사진 (허용 목록" in out and "주소 상한 500자" in out
    assert "ichef.bbci.co.uk" in out and "example.invalid" in out  # Sky 픽스처 사진은 허용 목록 밖
    saved = json.loads(next((tmp_path / "news-check").glob("*-feeds.json")).read_text(encoding="utf-8"))
    by_source = saved["summary"]["images"]["bySource"]
    assert by_source["bbc"]["chosen"] == 1 and by_source["sky"]["outsideAllowList"] == {"example.invalid": 1}
    assert saved["summary"]["images"]["maxThumbnailUrl"] == rss.MAX_THUMBNAIL_URL
