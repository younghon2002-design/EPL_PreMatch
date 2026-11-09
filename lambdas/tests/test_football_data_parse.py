"""football-data 파서 (DB 없음). 픽스처는 data/의 실제 응답을 줄인 것: 2026은 11-03 샘플, 2025는 11-08 수집분."""

import copy
from datetime import datetime, timezone

import pytest

from conftest import fixture_json, split_sql
from load_to_rds.football_data import ParseError, normalize_form, parse_matches, parse_standings


def test_parse_matches_2026():
    rows = parse_matches(fixture_json("matches_2026.json"))
    assert len(rows) == 6
    first = rows[0]
    assert (first.match_id, first.season, first.matchday) == (560542, 2026, 1)
    assert first.kickoff_at == datetime(2026, 8, 21, 19, 0, tzinfo=timezone.utc)
    assert (first.home_team_id, first.away_team_id) == (57, 1076)
    assert (first.status, first.home_score, first.away_score) == ("FINISHED", 3, 0)
    timed = [r for r in rows if r.status == "TIMED"]
    assert len(timed) == 3
    assert all(r.home_score is None and r.away_score is None for r in timed)


def test_parse_standings_uses_total_table_only():
    payload = fixture_json("standings_2026.json")
    rows = parse_standings(payload)
    total = next(t for t in payload["standings"] if t["type"] == "TOTAL")["table"]
    assert len(rows) == 4
    assert [(r.team_id, r.points) for r in rows] == [(t["team"]["id"], t["points"]) for t in total]
    arsenal = rows[0]
    assert (arsenal.season, arsenal.position, arsenal.played, arsenal.won, arsenal.goal_diff) == (2026, 1, 9, 8, 9)
    assert arsenal.form == "W,W,W,W,L"


def test_parse_2025_season_from_start_date():
    assert {r.season for r in parse_matches(fixture_json("matches_2025.json"))} == {2025}
    assert {r.season for r in parse_standings(fixture_json("standings_2025.json"))} == {2025}


@pytest.mark.parametrize(("raw", "expected"), [
    ("W,W,D,L,W", "W,W,D,L,W"), ("WWDLW", "W,W,D,L,W"), ("W", "W"), (None, None), ("", None),
])
def test_normalize_form(raw, expected):
    assert normalize_form(raw) == expected


@pytest.mark.parametrize("raw", ["W,X,D", ",,", "w,d", 5])
def test_normalize_form_rejects_unknown_results(raw):
    with pytest.raises(ParseError):
        normalize_form(raw)


def _broken(mutate):
    payload = copy.deepcopy(fixture_json("matches_2026.json"))
    mutate(payload)
    return payload


@pytest.mark.parametrize("mutate", [
    lambda p: p.pop("matches"),
    lambda p: p["matches"][1].pop("utcDate"),
    lambda p: p["matches"][1].__setitem__("utcDate", "yesterday"),
    lambda p: p["matches"][1].__setitem__("utcDate", "2026-08-22T14:00:00"),
    lambda p: p["matches"][2]["homeTeam"].__setitem__("id", "57"),
    lambda p: p["matches"][2].__setitem__("matchday", None),
    lambda p: p["matches"][0]["score"].pop("fullTime"),
    lambda p: p["matches"][0].__setitem__("status", 5),
    lambda p: [m.__setitem__("status", "") for m in p["matches"]],  # 모든 행을 건너뛰면 형식이 바뀐 것
])
def test_parse_matches_rejects_bad_structure(mutate):
    with pytest.raises(ParseError):
        parse_matches(_broken(mutate))


def test_a_match_with_empty_status_is_skipped_not_failed():
    rows = parse_matches(_broken(lambda p: p["matches"][0].__setitem__("status", "")))
    assert (len(rows), rows.skipped) == (5, {"noStatus": 1})


def test_a_standing_with_bad_form_is_skipped_not_failed():
    payload = copy.deepcopy(fixture_json("standings_2026.json"))
    next(t for t in payload["standings"] if t["type"] == "TOTAL")["table"][1]["form"] = "W,X,D"
    rows = parse_standings(payload)
    assert (len(rows), rows.skipped) == (3, {"badForm": 1})
    for row in next(t for t in payload["standings"] if t["type"] == "TOTAL")["table"]:
        row["form"] = "?"
    with pytest.raises(ParseError, match="every row"):
        parse_standings(payload)


def test_parse_standings_rejects_missing_total():
    payload = copy.deepcopy(fixture_json("standings_2026.json"))
    payload["standings"] = [s for s in payload["standings"] if s["type"] != "TOTAL"]
    with pytest.raises(ParseError, match="TOTAL"):
        parse_standings(payload)


def test_split_sql_keeps_semicolons_in_strings_and_comments():
    sql = "-- a; comment\nINSERT INTO t VALUES ('x;y', 'it''s');\nSELECT 1; -- tail;\n"
    assert split_sql(sql) == ["INSERT INTO t VALUES ('x;y', 'it''s')", "SELECT 1"]
