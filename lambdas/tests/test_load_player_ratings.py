"""선수 평점 (load_to_rds/player_ratings.py, V17 match_player_ratings): api-football-fixtures 적재가 같이 쓴다.

test_load_api_football의 실제 원본 축소본(아스널-코번트리, 헐-맨유)에 players[]를 붙여 쓴다. 모양은 실제 원본 그대로:
{team: {id, name}, players: [{player: {id, name, photo}, statistics: [{games: {minutes, rating, substitute, ...}}]}]}.
"""

import copy
import json
import logging
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from common import api_football as af
from common import storage
from load_to_rds import api_football, player_ratings
from load_to_rds import handler as loader
from test_load_api_football import (ARS_COV, BASE, FX_ARS_COV, FX_HUL_MUN, HUL_MUN, bundle, load,  # noqa: F401
                                    seeded)

COUNT_KEYS = player_ratings.COUNTS


def entry(api_id, name, minutes, rating, substitute=False):
    photo = f"https://media.api-sports.io/football/players/{api_id}.png"
    return {"player": {"id": api_id, "name": name, "photo": photo},
            "statistics": [{"games": {"minutes": minutes, "number": 1, "position": "M", "rating": rating,
                                      "captain": False, "substitute": substitute}, "goals": {"total": 0}}]}


def team_block(lineup, rating="7.0", changes=None):
    """선발 11명 90분 + 교체 2명(한 명은 20분 뛰고 평점 null, 한 명은 미출전 "0"/0분). changes[api_id] = (분, 평점)."""
    changes = changes or {}
    out = []
    for p in (x["player"] for x in lineup["startXI"]):
        minutes, value = changes.get(p["id"], (90, rating))
        out.append(entry(p["id"], p["name"], minutes, value))
    subs = [x["player"] for x in lineup["substitutes"]]
    out.append(entry(subs[0]["id"], subs[0]["name"], *changes.get(subs[0]["id"], (20, None)), substitute=True))
    out.append(entry(subs[1]["id"], subs[1]["name"], *changes.get(subs[1]["id"], (0, "0")), substitute=True))
    return {"team": {"id": lineup["team"]["id"], "name": lineup["team"]["name"]}, "players": out}


def fixture(payload, key):
    return af.fixture_of(payload["fixtures"][key])


def rated(payload=None, rating="7.0", changes=None, fetched_shift=None):
    """두 경기 네 팀 모두 players[]가 있는 묶음. fetched_shift(분)를 주면 경기별 fetchedAt을 그만큼 옮긴다."""
    payload = copy.deepcopy(payload or bundle())
    for key in (FX_ARS_COV, FX_HUL_MUN):
        f = fixture(payload, key)
        f["players"] = [team_block(lineup, rating, changes) for lineup in f["lineups"]]
    if fetched_shift is not None:
        payload["fetchedAt"] = {k: (datetime.fromisoformat(v) + timedelta(minutes=fetched_shift)).isoformat()
                                for k, v in payload["fetchedAt"].items()}
    return payload


def lineup_of(payload, key, index):
    return fixture(payload, key)["lineups"][index]


def starter(payload, key=FX_ARS_COV, index=0, n=0):
    return lineup_of(payload, key, index)["startXI"][n]["player"]


def sub(payload, key=FX_ARS_COV, index=0, n=0):
    return lineup_of(payload, key, index)["substitutes"][n]["player"]


def rating_of(query, api_id, view=True):
    table = "current_match_player_ratings" if view else "match_player_ratings"
    rows = query(f"SELECT rating, minutes, apifootball_name FROM {table} WHERE apifootball_player_id = :a", a=api_id)
    return rows[0] if rows else None


def counts(check):
    return {k: check[k] for k in COUNT_KEYS}


@pytest.mark.parametrize("value, expected", [
    (None, (None, False, False)), ("7", (Decimal("7.00"), False, False)), ("6.85", (Decimal("6.85"), False, False)),
    ("7.9", (Decimal("7.90"), False, False)), (7.9, (Decimal("7.90"), False, False)),
    (8, (Decimal("8.00"), False, False)),
    ("6.855", (Decimal("6.86"), False, False)), ("10", (Decimal("10.00"), False, False)),
    ("0", (None, True, False)), (0, (None, True, False)), ("0.00", (None, True, False)),
    ("abc", (None, False, True)), ("", (None, False, True)), ("10.5", (None, False, True)),
    ("-1", (None, False, True)), ("NaN", (None, False, True)), ("0.001", (None, False, True)),
    (True, (None, False, True)), ([7], (None, False, True)),
    # 범위는 반올림 전에 본다: 아주 큰 수는 반올림(quantize)에서 InvalidOperation이 났다
    ("1e26", (None, False, True)), (10**30, (None, False, True)), ("9" * 40, (None, False, True)),
    ("10.004", (None, False, True)), ("-0.5", (None, False, True)), ("9.999", (Decimal("10.00"), False, False)),
])
def test_parse_rating(value, expected):
    assert player_ratings.parse_rating(value) == expected


def test_ratings_are_stored_for_players_who_played(seeded, store, connect, query):
    payload = rated()
    raya = starter(payload)
    fixture(payload, FX_ARS_COV)["players"][0]["players"][0]["statistics"][0]["games"]["rating"] = "6.85"
    result = load(store, connect, payload)

    assert result["status"] == "success" and "ratingsFailed" not in result["warnings"]
    check = result["ratingCheck"]
    # 팀마다 선발 11 + 20분 뛴 교체 1 = 12행, 미출전 교체 1명은 행 없음. 짝은 이 적재가 저장한 strong 짝 43명
    assert counts(check) == {"teams": 4, "rows": 48, "rated": 44, "nullRating": 4, "zeroRating": 0, "badRating": 0,
                             "notPlayed": 4, "paired": 43, "unpaired": 5, "stale": 0}
    assert check["issues"] == {}
    assert query("SELECT count(*), count(rating) FROM match_player_ratings")[0] == [48, 44]
    assert rating_of(query, raya["id"]) == [Decimal("6.85"), 90, raya["name"]]
    assert rating_of(query, starter(payload, n=1)["id"])[0] == Decimal("7.00")
    assert rating_of(query, sub(payload, n=1)["id"]) is None   # 미출전 교체
    assert query("SELECT DISTINCT team_id FROM match_player_ratings WHERE match_id = :m ORDER BY 1",
                 m=ARS_COV) == [[57], [1076]]
    details = query("SELECT details->'ratingCheck' FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0][0]
    assert details == check


def test_an_unpaired_player_keeps_a_row_with_the_api_name(seeded, store, connect, query):
    payload = rated()
    load(store, connect, payload)
    unused_link = sub(payload)   # 20분 뛴 교체: FPL 선발이 아니라 짝이 없다
    assert query("SELECT r.apifootball_name, r.minutes, p.player_id FROM current_match_player_ratings r "
                 "LEFT JOIN players p ON p.apifootball_id = r.apifootball_player_id "
                 "WHERE r.apifootball_player_id = :a", a=unused_link["id"]) == [[unused_link["name"], 20, None]]


def test_zero_rating_with_minutes_is_null_and_a_rating_without_minutes_is_not_stored(seeded, store, connect, query):
    # 선발 11명은 평점이 있게 두고(아니면 fewRatings로 팀을 쓰지 않는다) 교체 선수로 본다
    payload = bundle()
    one_minute, unused = sub(payload, n=0), sub(payload, n=1)
    payload = rated(payload, changes={one_minute["id"]: (1, "0"), unused["id"]: (0, "6.5")})
    fixture(payload, FX_ARS_COV)["players"][0]["players"].append(entry(999002, "no minutes", None, None))
    result = load(store, connect, payload)
    assert rating_of(query, one_minute["id"])[:2] == [None, 1]
    assert rating_of(query, unused["id"]) is None and rating_of(query, 999002) is None
    check = result["ratingCheck"]
    assert check["zeroRating"] == 1 and check["issues"] == {"ratingWithoutMinutes": 1}
    assert result["status"] == "success"


def test_odd_entries_are_left_out_without_failing_the_load(seeded, store, connect, query, caplog):
    payload = rated()
    home = fixture(payload, FX_ARS_COV)["players"][0]["players"]
    home.append({"player": {"id": "x", "name": "no id"}, "statistics": []})
    home.append(entry(999001, "string minutes", "90", "7"))
    home.append(copy.deepcopy(home[1]))                                 # 같은 선수가 두 번
    home[11]["statistics"][0]["games"]["rating"] = "great"              # 20분 뛴 교체
    fixture(payload, FX_HUL_MUN)["players"].append({"team": None, "players": []})
    with caplog.at_level(logging.WARNING):
        result = load(store, connect, payload)
    check = result["ratingCheck"]
    assert check["issues"] == {"badPlayerEntry": 3, "duplicatePlayer": 1}
    assert check["badRating"] == 1 and rating_of(query, sub(payload)["id"])[:2] == [None, 20]
    assert result["status"] == "success" and result["warnings"] == {}
    assert any("stored as NULL" in r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)


def test_an_older_raw_does_not_overwrite_a_newer_one(seeded, store, connect, query):
    raya = starter(bundle())
    load(store, connect, rated(rating="8.0", fetched_shift=60), minute=10)
    older = load(store, connect, rated(rating="6.0", fetched_shift=0), minute=20)
    assert rating_of(query, raya["id"])[0] == Decimal("8.00")
    assert older["ratingCheck"]["stale"] == 48
    newer = load(store, connect, rated(rating="9.0", fetched_shift=120), minute=30)
    assert rating_of(query, raya["id"])[0] == Decimal("9.00") and newer["ratingCheck"]["stale"] == 0


def test_a_player_left_out_of_the_newer_raw_is_hidden_by_the_view(seeded, store, connect, query):
    first = rated()
    late_sub = sub(first)
    load(store, connect, first)
    newer = rated(fetched_shift=60)
    home = fixture(newer, FX_ARS_COV)["players"][0]["players"]
    home[:] = [e for e in home if e["player"]["id"] != late_sub["id"]]
    load(store, connect, newer, minute=10)
    assert rating_of(query, late_sub["id"], view=False) is not None   # 지울 수 없어 표에는 남는다
    assert rating_of(query, late_sub["id"]) is None                   # 뷰는 그 팀의 가장 새 원본 행만
    assert query("SELECT count(*) FROM current_match_player_ratings WHERE match_id = :m", m=ARS_COV)[0][0] == 23


def test_a_raw_with_one_team_only_keeps_the_other_team(seeded, store, connect, query):
    load(store, connect, rated(rating="7.0"))
    newer = rated(rating="8.0", fetched_shift=60)
    fixture(newer, FX_ARS_COV)["players"].pop(1)                      # 원정 코번트리가 빠진 응답
    result = load(store, connect, newer, minute=10)
    away_starter, home_starter = starter(newer, index=1), starter(newer, index=0)
    assert rating_of(query, home_starter["id"])[0] == Decimal("8.00")
    assert rating_of(query, away_starter["id"])[0] == Decimal("7.00")
    assert result["ratingCheck"]["issues"] == {"noTeam": 1} and result["status"] == "success"


def test_a_team_with_fewer_than_eleven_who_played_is_not_written(seeded, store, connect, query):
    load(store, connect, rated(rating="7.0"))
    newer = rated(rating="8.0", fetched_shift=60)
    home = fixture(newer, FX_ARS_COV)["players"][0]["players"]
    for e in home[:3]:
        e["statistics"][0]["games"].update(minutes=0, rating=None)   # 덜 채워진 응답: 뛴 선수 9명
    result = load(store, connect, newer, minute=10)
    assert result["ratingCheck"]["issues"] == {"incompleteTeam": 1}
    assert rating_of(query, starter(newer, n=5)["id"])[0] == Decimal("7.00")      # 그 팀은 저장된 값 그대로
    assert rating_of(query, starter(newer, index=1)["id"])[0] == Decimal("8.00")  # 다른 팀은 새 값


@pytest.mark.parametrize("change", [
    lambda games: games.update(rating=None),       # 평점 null (뛴 선수는 12명 그대로)
    lambda games: games.update(rating="0"),        # 뛰었는데 "0"
    lambda games: games.update(rating="great"),    # 숫자가 아님
], ids=["null", "zero", "bad"])
def test_a_team_with_fewer_than_eleven_ratings_is_not_written(seeded, store, connect, query, change):
    # 통계·라인업처럼 덜 채워진 응답은 저장된 값을 덮지 않는다. 선발 둘이 평점을 잃으면 평점 있는 선수는 9명
    # (20분 뛴 교체는 평점 null). 뛴 선수가 11명 미만인 경우(incompleteTeam)는 위 테스트
    load(store, connect, rated(rating="7.0"))
    newer = rated(rating="8.0", fetched_shift=60)
    for e in fixture(newer, FX_ARS_COV)["players"][0]["players"][:2]:
        change(e["statistics"][0]["games"])
    result = load(store, connect, newer, minute=10)
    assert result["ratingCheck"]["issues"] == {"fewRatings": 1} and result["status"] == "success"
    assert result["ratingCheck"]["teams"] == 3
    assert rating_of(query, starter(newer, n=0)["id"])[0] == Decimal("7.00")      # 그 팀은 저장된 값 그대로
    assert rating_of(query, starter(newer, n=5)["id"])[0] == Decimal("7.00")
    assert rating_of(query, starter(newer, index=1)["id"])[0] == Decimal("8.00")  # 다른 팀은 새 값


def test_eleven_ratings_are_enough(seeded, store, connect, query):
    # 선발 하나가 평점 null이어도 20분 뛴 교체가 평점이 있으면 11명이다
    payload = rated()
    home = fixture(payload, FX_ARS_COV)["players"][0]["players"]
    home[0]["statistics"][0]["games"]["rating"] = None
    home[11]["statistics"][0]["games"]["rating"] = "6.5"
    result = load(store, connect, payload)
    assert result["ratingCheck"]["issues"] == {} and result["ratingCheck"]["teams"] == 4
    assert rating_of(query, starter(payload)["id"])[:2] == [None, 90]
    assert rating_of(query, sub(payload)["id"])[0] == Decimal("6.50")


OUT_OF_RANGE = [entry(0, "id zero", 90, "7"), entry(-5, "negative id", 90, "7"), entry(2**31, "id too big", 90, "7"),
                entry(999003, "minutes too big", 2**15, "7"), entry(999004, "nul\x00name", 90, "7"),
                entry(999005, "lone \ud800 surrogate", 90, "7")]


def test_entries_the_db_columns_cannot_hold_are_left_out_when_parsing():
    payload = rated()
    f = fixture(payload, FX_ARS_COV)
    f["players"][0]["players"].extend(copy.deepcopy(OUT_OF_RANGE))
    # 실제 원본에 있는 모양: 미출전 선수의 id 0 항목은 행이 될 항목이 아니라 notPlayed로만 센다
    f["players"][0]["players"].append(entry(0, "Younes Ibrahim", 0, 0, substitute=True))
    ratings = player_ratings.parse_fixture(f)
    assert dict(ratings.issues) == {"outOfRange": 6}
    assert [len(t.players) for t in ratings.teams] == [12, 12]
    assert [t.not_played for t in ratings.teams] == [2, 1]
    # 이름은 100자로 자른 뒤 본다 (잘린 뒤 남은 부분만 넣는다)
    f["players"][0]["players"] = [entry(999006, "x" * 100 + "\x00", 90, "7")]
    assert player_ratings.parse_fixture(f).teams[0].players[0].name == "x" * 100


def test_entries_the_db_columns_cannot_hold_do_not_fail_the_ratings(seeded, store, connect, query):
    # 빼지 않으면: integer·smallint 범위 밖과 NUL은 DB 오류(ratingsFailed), 짝 없는 서로게이트는 pg8000 인코딩 예외.
    # 서로게이트는 ensure_ascii 원본(\ud800 이스케이프)으로만 들어올 수 있어 그렇게 저장한다
    payload = rated()
    fixture(payload, FX_ARS_COV)["players"][0]["players"].extend(copy.deepcopy(OUT_OF_RANGE))
    key = storage.raw_key(af.SOURCE, BASE)
    store.put(key, json.dumps(payload, ensure_ascii=True).encode("ascii"))
    result = loader.handler({"source": af.SOURCE, "key": key}, None, store=store, connect=connect)
    assert result["status"] == "success" and "ratingsFailed" not in result["warnings"]
    assert result["ratingCheck"]["issues"] == {"outOfRange": 6} and result["ratingCheck"]["rows"] == 48


def test_empty_players_keep_the_stored_ratings(seeded, store, connect, query):
    load(store, connect, rated(rating="7.0"))
    newer = rated(fetched_shift=60)
    fixture(newer, FX_ARS_COV)["players"] = []
    del fixture(newer, FX_HUL_MUN)["players"]
    result = load(store, connect, newer, minute=10)
    assert result["ratingCheck"]["issues"] == {"noPlayers": 2} and result["ratingCheck"]["rows"] == 0
    assert query("SELECT count(*) FROM current_match_player_ratings")[0][0] == 48
    assert result["status"] == "success"


def test_a_ratings_write_error_rolls_back_only_the_ratings(seeded, store, connect, query, monkeypatch):
    # V17 전 DB에 새 코드가 먼저 배포된 경우(표 없음): 통계·라인업은 적재되고 평점만 빠진다
    monkeypatch.setattr(player_ratings, "UPSERT_RATING",
                        "INSERT INTO no_such_ratings SELECT :match_id, :api_id, :team_id, :name, :minutes, :rating, "
                        ":fetched_at RETURNING 1")
    result = load(store, connect, rated())
    assert result["status"] == "partial" and result["warnings"] == {"ratingsFailed": 1}
    assert "42P01" in result["ratingsError"] and result["ratingCheck"]["rows"] == 0
    assert query("SELECT count(*) FROM match_stats")[0][0] == 2
    assert query("SELECT count(*) FROM lineups WHERE kind = 'actual'")[0][0] == 4
    assert query("SELECT count(*) FROM match_player_ratings")[0][0] == 0
    status, error, details = query("SELECT status, error, details FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0]
    assert status == "partial" and "ratingsFailed" in error and "42P01" in details["ratingsError"]


def test_a_paired_count_error_also_rolls_back_only_the_ratings(seeded, store, connect, query, monkeypatch):
    # 짝 수 조회도 SAVEPOINT 안이다: 실패해도 트랜잭션이 깨지지 않아 통계·라인업은 커밋된다
    monkeypatch.setattr(player_ratings, "PAIRED",
                        "SELECT apifootball_id FROM no_such_players WHERE apifootball_id = ANY(CAST(:ids AS integer[]))")
    result = load(store, connect, rated())
    assert result["status"] == "partial" and result["warnings"] == {"ratingsFailed": 1}
    assert "42P01" in result["ratingsError"] and result["ratingCheck"]["rows"] == 0
    assert query("SELECT count(*) FROM match_stats")[0][0] == 2
    assert query("SELECT count(*) FROM match_player_ratings")[0][0] == 0


def test_official_lineups_do_not_read_ratings():
    payload = rated()
    for key in (FX_ARS_COV, FX_HUL_MUN):
        fixture(payload, key)["fixture"]["status"]["short"] = af.NOT_STARTED
    rows = api_football.parse_official({"key": "raw/api-football-lineups/2026-11-09/0100.json", "bundle": payload})
    assert rows and all(row.ratings is player_ratings.NO_RATINGS for row in rows)
    finished = api_football.parse_bundle({"key": "raw/api-football-fixtures/2026-11-09/0100.json", "bundle": rated()})
    assert all(row.ratings.present and len(row.ratings.teams) == 2 for row in finished)
