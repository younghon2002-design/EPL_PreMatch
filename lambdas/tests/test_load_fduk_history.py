"""football-data-uk-history 원본 → fduk_results (V8). 파싱 검사는 DB 없이, 적재는 Testcontainers PostgreSQL."""

import copy
from datetime import date, datetime, timedelta, timezone

import pytest

import fduk_history_data as data
from collect_football_data_uk import handler as uk
from common import storage
from load_to_rds import football_data_uk_history as fh
from load_to_rds import handler as loader
from load_to_rds import pending
from load_to_rds.base import ParseError

BASE = datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc)


def at(minute):
    return BASE + timedelta(minutes=minute)


def with_text(season, text):
    return data.bundle({season: text})


def matches_of(season):
    return data.season_matches(season, data.season_teams()[season])


# 파싱 (DB 없음)

def test_expected_seasons_match_the_collector():
    assert [fh.season_from_label(s) for s in uk.HISTORY_SEASONS] == list(fh.EXPECTED_SEASONS)
    assert fh.SOURCE == uk.HISTORY_SOURCE


def test_parse_the_full_bundle():
    rows = fh.parse_history(data.bundle())
    assert len(rows) == 15 * 380
    assert rows.skipped == {"blankLine": 2}  # 2011 CSV 끝의 쉼표만 있는 줄
    first = rows[0]
    m = matches_of(2011)[0]
    assert (first.season, first.match_date, first.home_name, first.away_name, first.home_score, first.away_score) == \
        (2011, m[0], m[1], m[2], m[3], m[4])


@pytest.mark.parametrize("two_digit", [True, False], ids=["dd/mm/yy", "dd/mm/yyyy"])
def test_both_date_formats(two_digit):
    text = data.csv_text(2018, matches_of(2018), two_digit_year=two_digit)
    rows = [r for r in fh.parse_history(with_text(2018, text)) if r.season == 2018]
    assert rows[0].match_date == matches_of(2018)[0][0] and rows[0].match_date.year == 2018


def test_bom_and_latin1_files():
    b = data.bundle()
    text = data.csv_text(2012, matches_of(2012))
    b["files"][1] = data.file_entry(2012, "﻿" + text)
    b["files"][2] = data.file_entry(2013, data.csv_text(2013, matches_of(2013)), encoding="latin-1")
    assert len(fh.parse_history(b)) == 15 * 380


def broken(change):
    b = data.bundle()
    change(b)
    return b


def drop_line(season, index):
    m = matches_of(season)
    return data.csv_text(season, m[:index] + m[index + 1:])


def rename(season, old, new):
    m = [(d, new if h == old else h, new if a == old else a, hs, as_) for d, h, a, hs, as_ in matches_of(season)]
    return data.csv_text(season, m)


@pytest.mark.parametrize(("bundle", "message"), [
    (broken(lambda b: b["files"].pop()), r"missing \[2025\]"),
    (broken(lambda b: b["files"].append(copy.deepcopy(b["files"][0]))), "appears twice"),
    (broken(lambda b: b["files"][3].update(sha256="0" * 64)), "sha256"),
    (broken(lambda b: b["files"][3].update(encoding="cp949")), "encoding"),
    (broken(lambda b: b["files"][3].update(season="1416")), "bad season label"),
    (with_text(2014, drop_line(2014, 5)), "379 matches"),
    (with_text(2014, data.csv_text(2014, matches_of(2014)).replace("FTHG", "HG")), "missing column"),
    (with_text(2014, data.csv_text(2014, matches_of(2014)).replace(",1,", ",x,", 1)), "non-negative integer"),
    (with_text(2014, data.csv_text(2014, matches_of(2014)).replace("/08/14,", "/13/14,", 1)), "bad Date"),
    # 같은 팀이 시즌 중간에 다른 이름: 21팀이 된다
    (with_text(2014, data.csv_text(2014, matches_of(2014)[:190] + [
        (d, "Renamed FC" if h == data.season_teams()[2014][0] else h,
         "Renamed FC" if a == data.season_teams()[2014][0] else a, hs, as_)
        for d, h, a, hs, as_ in matches_of(2014)[190:]])), "21 teams"),
    # 시즌 전체에서 표기가 바뀜: 새 팀이 4팀
    (with_text(2020, rename(2020, data.season_teams()[2020][0], "Renamed FC")), "4 new team name"),
    (with_text(2015, data.csv_text(2015, [(d.replace(year=d.year + 1), h, a, hs, as_)
                                          for d, h, a, hs, as_ in matches_of(2015)])), "belong to season 2016"),
], ids=["season-missing", "season-twice", "sha256", "encoding", "label", "379-matches", "column", "score", "date",
        "renamed-mid-season", "renamed-season", "dates-of-another-season"])
def test_bad_bundles_fail_before_the_db(bundle, message):
    with pytest.raises(ParseError, match=message):
        fh.parse_history(bundle)


def test_history_is_a_snapshot_source_loaded_after_the_current_season_csv():
    assert "football-data-uk-history" in pending.SNAPSHOT_SOURCES
    order = pending.LOAD_ORDER
    assert order.index("football-data-uk-e0") + 1 == order.index("football-data-uk-history")
    assert loader.LOADERS["football-data-uk-history"].collector == "collect-football-data-uk"


# 적재 (DB)

def load(store, connect, payload, minute=0):
    key = storage.save_raw(store, fh.SOURCE, payload, at(minute))
    return key, loader.handler({"source": fh.SOURCE, "key": key}, None, store=store, connect=connect)


def test_load_writes_5700_results_and_a_run(store, connect, query):
    key, result = load(store, connect, data.bundle())
    assert result["status"] == "success" and result["upserted"] == 5700
    assert result["skippedBy"] == {"blankLine": 2} and result["seasons"] == list(range(2011, 2026))
    counts = query("SELECT season, count(*) FROM fduk_results GROUP BY season ORDER BY season")
    assert counts == [[s, 380] for s in range(2011, 2026)]
    m = matches_of(2016)[0]
    assert query("SELECT match_date, home_score, away_score FROM fduk_results WHERE season = 2016 AND home_name = :h "
                 "AND away_name = :a", h=m[1], a=m[2]) == [[m[0], m[3], m[4]]]
    run = query("SELECT source, status, item_count, details->>'key' FROM collection_runs")
    assert run == [["collect-football-data-uk", "success", 5700, key]]


def test_loading_twice_keeps_5700_rows(store, connect, query):
    load(store, connect, data.bundle(), 0)
    load(store, connect, data.bundle(), 1)
    assert query("SELECT count(*) FROM fduk_results")[0][0] == 5700


def test_a_bad_bundle_writes_nothing(store, connect, query):
    with pytest.raises(ParseError):
        load(store, connect, with_text(2014, drop_line(2014, 0)))
    assert query("SELECT count(*) FROM fduk_results")[0][0] == 0
    assert query("SELECT status FROM collection_runs") == [["failed"]]


def test_source_event_loads_the_newest_bundle(store, connect, query):
    storage.save_raw(store, fh.SOURCE, with_text(2014, drop_line(2014, 0)), at(0))   # 오래된 망가진 묶음
    newest = storage.save_raw(store, fh.SOURCE, data.bundle(), at(5))
    result = loader.handler({"source": fh.SOURCE}, None, store=store, connect=connect)
    assert result["key"] == newest and result["upserted"] == 5700


def test_pending_loads_only_the_newest_bundle(store, connect, query):
    storage.save_raw(store, fh.SOURCE, with_text(2014, drop_line(2014, 0)), at(0))
    newest = storage.save_raw(store, fh.SOURCE, data.bundle(), at(5))
    result = loader.handler({"mode": "pending", "days": 1}, None, store=store, connect=connect, now=at(10))
    history = [r for r in result["results"] if r["source"] == fh.SOURCE]
    assert [r["key"] for r in history] == [newest] and result["failed"] == 0
    assert query("SELECT count(*) FROM fduk_results")[0][0] == 5700


def test_v8_table_rejects_bad_rows(query):
    with pytest.raises(Exception, match="check"):
        query("INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score) "
              "VALUES (2011, :d, 'A', 'A', 0, 0)", d=date(2011, 8, 13))
