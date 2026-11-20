"""collect_football_data_uk의 과거 시즌 모드 {"mode": "history"} (가짜 fetch, 네트워크·DB 없음)."""

import hashlib
import logging
from datetime import datetime, timezone

import pytest

from collect_football_data_uk import handler as uk
from common import http, storage
from common.http import HttpError
from conftest import LambdaContext

AT = datetime(2026, 11, 19, 9, 30, tzinfo=timezone.utc)
URLS = [f"https://football-data.co.uk/mmz4281/{s}/E0.csv" for s in uk.HISTORY_SEASONS]


def csv_for(url):
    season = url.split("/")[-2]
    return f"Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\nE0,13/08/{season[:2]},Arsenal,Chelsea,1,0\n".encode()


class Fetch:

    def __init__(self, body=csv_for, fail_at=None, error=None):
        self.calls = []
        self.body = body
        self.fail_at = fail_at
        self.error = error

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if url == self.fail_at:
            if self.error is not None:
                raise self.error
            return b""
        return self.body(url)


def test_history_seasons_are_2011_to_2025():
    assert uk.HISTORY_SEASONS[0] == "1112" and uk.HISTORY_SEASONS[-1] == "2526" and len(uk.HISTORY_SEASONS) == 15


def test_history_fetches_15_seasons_and_saves_one_bundle(tmp_path):
    st = storage.LocalStorage(tmp_path)
    fetch = Fetch()
    result = uk.handler({"mode": "history"}, None, fetch=fetch, store=st, now=AT)
    assert [u for u, _ in fetch.calls] == URLS
    assert all(h == {"User-Agent": uk.USER_AGENT} for _, h in fetch.calls)
    assert result["status"] == "success" and result["seasons"] == 15
    assert result["key"] == "raw/football-data-uk-history/2026-11-19/0930.json"
    assert storage.keys_of(st, uk.HISTORY_SOURCE) == [result["key"]]
    assert storage.keys_of(st, uk.SOURCE) == []  # 이번 시즌 원본 종류와 섞이지 않는다
    bundle = storage.load_raw(st, result["key"])
    assert bundle["fetchedAt"] == AT.isoformat()
    assert [f["season"] for f in bundle["files"]] == list(uk.HISTORY_SEASONS)
    for f, url in zip(bundle["files"], URLS):
        body = csv_for(url)
        assert (f["url"], f["bytes"], f["encoding"]) == (url, len(body), "utf-8")
        assert f["text"].encode("utf-8") == body and f["sha256"] == hashlib.sha256(body).hexdigest()
    assert result["bytes"] == sum(f["bytes"] for f in bundle["files"])
    assert list(tmp_path.rglob("*.lock")) == []


def test_history_keeps_non_utf8_bytes_recoverable(tmp_path):
    raw = "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\nE0,13/08/11,Caf\xe9,Chelsea,1,0\n".encode("latin-1")
    bom = b"\xef\xbb\xbf" + csv_for(URLS[1])
    bodies = {URLS[0]: raw, URLS[1]: bom}
    st = storage.LocalStorage(tmp_path)
    result = uk.handler({"mode": "history"}, None, fetch=Fetch(lambda u: bodies.get(u) or csv_for(u)), store=st,
                        now=AT)
    files = storage.load_raw(st, result["key"])["files"]
    assert files[0]["encoding"] == "latin-1" and files[0]["text"].encode("latin-1") == raw
    assert hashlib.sha256(files[0]["text"].encode("latin-1")).hexdigest() == files[0]["sha256"]
    assert files[1]["encoding"] == "utf-8" and files[1]["text"].encode("utf-8") == bom  # BOM도 그대로


@pytest.mark.parametrize("error", [HttpError(URLS[4], 404, "Not Found"), None], ids=["http-404", "empty-csv"])
def test_history_one_failed_season_saves_nothing(tmp_path, caplog, error):
    st = storage.LocalStorage(tmp_path)
    fetch = Fetch(fail_at=URLS[4], error=error)
    with caplog.at_level(logging.INFO):
        result = uk.handler({"mode": "history"}, None, fetch=fetch, store=st, now=AT)
    assert len(fetch.calls) == 5  # 실패한 시즌에서 멈춘다
    assert (result["status"], result["key"], result["bytes"], result["seasons"]) == ("failed", None, 0, 0)
    assert [(f["source"], f["season"]) for f in result["failed"]] == [(uk.HISTORY_SOURCE, "1516")]
    assert len(result["failed"][0]["error"]) <= http.MAX_FAILURE_TEXT
    assert storage.keys_of(st, uk.HISTORY_SOURCE) == [] and list(tmp_path.rglob("*.lock")) == []
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


def test_history_too_little_time_saves_nothing(tmp_path, caplog):
    # 호출마다 20초: 저장 여유 45초 + HTTP 30초 = 75초가 남아야 다음 호출을 한다
    context = LambdaContext(120)
    fetch = Fetch()
    st = storage.LocalStorage(tmp_path)
    with caplog.at_level(logging.INFO):
        result = uk.handler({"mode": "history"}, context, fetch=context.timed(fetch, 20), store=st, now=AT)
    assert len(fetch.calls) == 3  # 120 → 100 → 80 → 60(멈춤)
    assert result["status"] == "failed" and result["skipped"] == {"overTime": list(uk.HISTORY_SEASONS[3:])}
    assert storage.keys_of(st, uk.HISTORY_SOURCE) == []
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


@pytest.mark.parametrize("event", [{"mode": "history", "season": "2526"}, {"mode": "all"}, {"mode": ""}])
def test_history_bad_event(tmp_path, event):
    fetch = Fetch()
    with pytest.raises(ValueError):
        uk.handler(event, None, fetch=fetch, store=storage.LocalStorage(tmp_path), now=AT)
    assert fetch.calls == []


def test_the_current_season_event_is_unchanged(tmp_path):
    st = storage.LocalStorage(tmp_path)
    fetch = Fetch(lambda u: b"Div,Date\n")
    result = uk.handler({}, None, fetch=fetch, store=st, now=AT)
    assert [u for u, _ in fetch.calls] == ["https://football-data.co.uk/mmz4281/2627/E0.csv"]
    assert result["key"] == "raw/football-data-uk-e0/2026-11-19/0930.csv" and "mode" not in result
