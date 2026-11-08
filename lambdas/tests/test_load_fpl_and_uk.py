"""load-to-rds 3-2: FPL(bootstrap·fixtures·history)과 football-data.co.uk CSV. Testcontainers PostgreSQL 16 + V1~V5.

픽스처는 data/의 실제 원본을 줄인 것: 에버턴(FPL 9)·맨시티(FPL 15) 선수, 라운드 1·2·10.
두 팀 사이 이적(Ndiaye 에버턴→맨시티, Grealish 맨시티→에버턴)과 Enzo(첼시→맨시티)가 들어 있다.
더블 게임위크는 이번 시즌 실제 데이터에 없어 테스트 안에서 만든다.
"""

import copy
from datetime import datetime, timedelta, timezone

import pytest

from common import storage
from conftest import fixture_bytes, fixture_json
from load_to_rds import handler as loader
from load_to_rds.base import ParseError

BASE = datetime(2026, 11, 9, 1, 0, tzinfo=timezone.utc)
FPL_TO_TEAM = {9: 62, 15: 65, 6: 61}
NDIAYE, GREALISH, ENZO, DONNARUMMA = 237, 238, 155, 384


def at(minute):
    return BASE + timedelta(minutes=minute)


def bootstrap():
    return fixture_json("bootstrap.json", "fpl")


def fpl_fixtures():
    return fixture_json("fixtures.json", "fpl")


def history_bundle():
    return fixture_json("history.json", "fpl")


def load(store, connect, source, payload, minute):
    key = storage.save_raw(store, source, payload, at(minute))
    return loader.handler({"source": source, "key": key}, None, store=store, connect=connect)


def save_history(store, bundle, minute, *, boot=None, fixtures=None):
    """history 묶음이 가리킬 bootstrap·fixtures를 함께 저장한다 (수집 때와 같은 구조)."""
    bundle = copy.deepcopy(bundle)
    bundle["bootstrapKey"] = storage.save_raw(store, "fpl-bootstrap", boot or bootstrap(), at(minute))
    bundle["fixturesKey"] = storage.save_raw(store, "fpl-fixtures", fixtures or fpl_fixtures(), at(minute))
    return storage.save_raw(store, "fpl-history", bundle, at(minute))


def load_history(store, connect, bundle=None, minute=50, **kwargs):
    key = save_history(store, bundle or history_bundle(), minute, **kwargs)
    return loader.handler({"source": "fpl-history", "key": key}, None, store=store, connect=connect)


@pytest.fixture
def chain(store, connect):
    """적재 순서: football-data 경기 → fpl-bootstrap(players) → fpl-fixtures(fpl_fixture_id)."""
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    load(store, connect, "fpl-bootstrap", bootstrap(), 2)
    load(store, connect, "fpl-fixtures", fpl_fixtures(), 3)


def stats_snapshot(query):
    return query("SELECT player_id, match_id, team_id, started, minutes, goals, assists, own_goals, yellow_cards, "
                 "red_cards, saves, bps, xg, xa FROM player_match_stats ORDER BY player_id, match_id")


def last_run(query):
    return query("SELECT source, status, item_count, error FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0]


# fpl-bootstrap → players

def test_players_from_bootstrap(store, connect, query):
    result = load(store, connect, "fpl-bootstrap", bootstrap(), 1)
    assert (result["upserted"], result["skipped"], result["collector"]) == (58, 0, "collect-fpl")
    row = query("SELECT team_id, web_name, position, status, fpl_code, minutes, xg::text FROM players "
                "WHERE player_id = :id", id=NDIAYE)[0]
    source = next(e for e in bootstrap()["elements"] if e["id"] == NDIAYE)
    position = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}[source["element_type"]]
    assert row == [65, source["web_name"], position, source["status"], source["code"], source["minutes"],
                   f"{float(source['expected_goals']):.2f}"]
    assert {r[0] for r in query("SELECT DISTINCT position FROM players")} <= {"GKP", "DEF", "MID", "FWD"}
    assert last_run(query)[:3] == ["collect-fpl", "success", 58]


def test_players_reload_keeps_aliases_and_skips_unknown_team(store, connect, query):
    load(store, connect, "fpl-bootstrap", bootstrap(), 1)
    query("UPDATE players SET aliases = '{은디아예}' WHERE player_id = :id", id=NDIAYE)
    changed = bootstrap()
    changed["elements"][0]["team"] = 99  # teams.fpl_id에 없는 팀
    result = load(store, connect, "fpl-bootstrap", changed, 2)
    assert (result["upserted"], result["skipped"], result["unknownFplTeamIds"]) == (57, 1, [99])
    assert query("SELECT aliases FROM players WHERE player_id = :id", id=NDIAYE)[0][0] == ["은디아예"]


@pytest.mark.parametrize(("field", "value"), [("element_type", 5), ("status", "x"),
                                              ("chance_of_playing_next_round", 33), ("expected_goals", "abc")])
def test_bootstrap_bad_values_fail_without_touching_players(store, connect, query, field, value):
    load(store, connect, "fpl-bootstrap", bootstrap(), 1)
    before = query("SELECT * FROM players ORDER BY player_id")
    broken = bootstrap()
    broken["elements"][-1][field] = value
    with pytest.raises(ParseError):
        load(store, connect, "fpl-bootstrap", broken, 2)
    assert query("SELECT * FROM players ORDER BY player_id") == before
    assert last_run(query)[:2] == ["collect-fpl", "failed"]


# fpl-fixtures → matches.fpl_fixture_id

def test_fixture_ids_matched_by_team_pair_and_nothing_else_changes(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    before = query("SELECT match_id, status, home_score, away_score, kickoff_at, updated_at FROM matches "
                   "ORDER BY match_id")
    moved = fpl_fixtures()
    moved[0]["kickoff_time"] = "2026-12-30T20:00:00Z"  # 연기로 킥오프가 달라도 팀 쌍으로 맞는다
    result = load(store, connect, "fpl-fixtures", moved, 2)
    assert (result["upserted"], result["skipped"]) == (30, 0)
    assert query("SELECT match_id, status, home_score, away_score, kickoff_at, updated_at FROM matches "
                 "ORDER BY match_id") == before
    # FPL 1번 경기 = 아스널(FPL 1)-코번트리(FPL 7) = football-data 560542
    assert query("SELECT fpl_fixture_id FROM matches WHERE match_id = 560542")[0][0] == 1
    assert query("SELECT count(fpl_fixture_id) FROM matches")[0][0] == 30


def test_fixtures_loaded_before_matches_are_skipped_not_failed(store, connect, query):
    result = load(store, connect, "fpl-fixtures", fpl_fixtures(), 1)
    assert (result["upserted"], result["skipped"], result["skippedBy"]) == (0, 30, {"matchNotFound": 30})
    assert last_run(query)[:2] == ["collect-fpl", "success"]


# fpl-history → player_match_stats

def test_history_splits_live_totals_per_match_with_team_at_the_time(chain, store, connect, query):
    result = load_history(store, connect)
    assert (result["upserted"], result["skipped"], result["collector"]) == (92, 0, "collect-fpl-history")

    by_fixture = query("SELECT s.player_id, m.fpl_fixture_id, s.team_id FROM player_match_stats s "
                       "JOIN matches m USING (match_id) WHERE s.player_id IN (:a, :b, :c) ORDER BY 1, 2",
                       a=NDIAYE, b=GREALISH, c=ENZO)
    assert by_fixture == [
        [ENZO, 10, FPL_TO_TEAM[6]], [ENZO, 99, FPL_TO_TEAM[15]],                  # 첼시 → 맨시티
        [NDIAYE, 3, FPL_TO_TEAM[9]], [NDIAYE, 12, FPL_TO_TEAM[9]], [NDIAYE, 99, FPL_TO_TEAM[15]],  # 에버턴 → 맨시티
        [GREALISH, 8, FPL_TO_TEAM[15]],                                          # 이적 전 맨시티 경기
    ]
    # 경기·팀마다 선발 11명, 0분 기록은 저장하지 않는다
    starters = query("SELECT count(*) FROM player_match_stats WHERE started GROUP BY match_id, team_id")
    assert sorted(r[0] for r in starters) == [11] * 6
    assert query("SELECT min(minutes) FROM player_match_stats")[0][0] > 0
    assert last_run(query)[:3] == ["collect-fpl-history", "success", 92]


def test_history_is_idempotent(chain, store, connect, query):
    load_history(store, connect, minute=50)
    first = stats_snapshot(query)
    load_history(store, connect, minute=51)
    assert stats_snapshot(query) == first


def test_double_round_uses_element_summary_per_fixture(chain, store, connect, query):
    # Donnarumma(맨시티)의 라운드 2를 fixture 11과 8 두 경기로 만든다. live 합계 180분은 나눌 수 없다
    bundle = history_bundle()
    r2 = next(e for e in bundle["live"]["2"]["elements"] if e["id"] == DONNARUMMA)
    r2["explain"] = [{"fixture": 11}, {"fixture": 8}]
    r2["stats"]["minutes"] = 180
    base_row = {"opponent_team": 0, "starts": 1, "goals_scored": 0, "assists": 0, "own_goals": 0,
                "yellow_cards": 0, "red_cards": 0, "saves": 2, "bps": 20, "expected_goals": "0.00",
                "expected_assists": "0.00"}
    summary = {"history": [
        {**base_row, "fixture": 11, "round": 2, "was_home": False, "minutes": 90},  # 11: 8 vs 15(맨시티 원정)
        {**base_row, "fixture": 8, "round": 2, "was_home": True, "minutes": 70},    # 8: 15(맨시티 홈) vs 3
    ]}

    without = copy.deepcopy(bundle)
    result = load_history(store, connect, without, minute=50)
    assert result["skippedBy"] == {"unsplittable": 1}  # element-summary가 없으면 나누지 않고 건너뛴다

    bundle["elementSummaries"][str(DONNARUMMA)] = summary
    result = load_history(store, connect, bundle, minute=51)
    rows = query("SELECT m.fpl_fixture_id, s.team_id, s.minutes FROM player_match_stats s JOIN matches m "
                 "USING (match_id) WHERE s.player_id = :id ORDER BY 1", id=DONNARUMMA)
    # 라운드 1 live(fixture 8, 90분)는 쓰지 않고 element-summary의 경기별 값이 들어간다
    assert [r for r in rows if r[0] in (8, 11)] == [[8, 65, 70], [11, 65, 90]]
    assert "unsplittable" not in result["skippedBy"]


def test_history_skips_unknown_player_unfinished_match_and_missing_match(chain, store, connect, query):
    load_history(store, connect, minute=50)

    def rows_for_fixture(fixture_id):
        return query("SELECT count(*) FROM player_match_stats s JOIN matches m USING (match_id) "
                     "WHERE m.fpl_fixture_id = :f", f=fixture_id)[0][0]

    # 세 경우가 겹치지 않게 고른다: fixture 94·3은 에버턴 경기, Donnarumma는 맨시티 선수
    rows_94, rows_3 = rows_for_fixture(94), rows_for_fixture(3)
    rows_donnarumma = query("SELECT count(*) FROM player_match_stats WHERE player_id = :id", id=DONNARUMMA)[0][0]
    assert min(rows_94, rows_3, rows_donnarumma) > 0
    query("TRUNCATE player_match_stats")
    query("DELETE FROM players WHERE player_id = :id", id=DONNARUMMA)          # 모르는 선수
    query("UPDATE matches SET fpl_fixture_id = NULL WHERE fpl_fixture_id = 3")  # 연결 안 된 경기
    unfinished = fpl_fixtures()
    for f in unfinished:
        if f["id"] == 94:
            f["finished"] = f["finished_provisional"] = False                     # 아직 안 끝난 경기

    result = load_history(store, connect, minute=51, fixtures=unfinished)
    assert result["skippedBy"] == {"notFinished": rows_94, "matchNotFound": rows_3,
                                   "unknownPlayer": rows_donnarumma}
    assert result["upserted"] == 92 - rows_94 - rows_3 - rows_donnarumma


def test_history_before_fixture_ids_is_all_match_not_found(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    load(store, connect, "fpl-bootstrap", bootstrap(), 2)
    result = load_history(store, connect)
    assert (result["upserted"], result["skippedBy"]) == (0, {"matchNotFound": 92})
    assert last_run(query)[:2] == ["collect-fpl-history", "success"]


def test_history_parse_failure_keeps_db(chain, store, connect, query):
    load_history(store, connect, minute=50)
    before = stats_snapshot(query)
    broken = history_bundle()
    broken["live"]["10"]["elements"][0]["stats"]["minutes"] = 90
    del broken["live"]["10"]["elements"][0]["stats"]["starts"]
    with pytest.raises(ParseError):
        load_history(store, connect, broken, minute=51)
    assert stats_snapshot(query) == before
    run = last_run(query)
    assert run[:2] == ["collect-fpl-history", "failed"] and "starts" in run[3]


def test_history_bundle_pointing_to_missing_bootstrap_fails(chain, store, connect, query):
    bundle = history_bundle()
    bundle["bootstrapKey"] = "raw/fpl-bootstrap/2026-01-01/0000.json"
    bundle["fixturesKey"] = "raw/fpl-fixtures/2026-01-01/0000.json"
    key = storage.save_raw(store, "fpl-history", bundle, at(50))
    with pytest.raises(storage.StorageError):
        loader.handler({"source": "fpl-history", "key": key}, None, store=store, connect=connect)
    assert last_run(query)[:2] == ["collect-fpl-history", "failed"]
    assert query("SELECT count(*) FROM player_match_stats")[0][0] == 0


# football-data.co.uk CSV → matches.home_xg·away_xg

CSV = fixture_bytes("football-data-uk/E0_first20.csv")


def load_csv(store, connect, body, minute):
    key = storage.save_raw_bytes(store, "football-data-uk-e0", body, "csv", at(minute))
    return loader.handler({"source": "football-data-uk-e0", "key": key}, None, store=store, connect=connect)


def edit_csv(transform):
    return b"\xef\xbb\xbf" + transform(CSV.decode("utf-8-sig")).encode("utf-8")


def test_csv_xg_for_all_20_real_team_names(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    before = query("SELECT match_id, status, home_score, away_score, updated_at FROM matches ORDER BY match_id")
    result = load_csv(store, connect, CSV, 2)

    names = {line.split(",")[i] for line in CSV.decode("utf-8-sig").splitlines()[1:] for i in (3, 4)}
    assert len(names) == 20  # 실제 CSV의 팀 이름 20개가 모두 teams.fduk_name으로 매핑된다
    assert (result["upserted"], result["skipped"], result["unknownTeamNames"]) == (20, 0, [])
    assert query("SELECT home_xg::text, away_xg::text, xg_source FROM matches WHERE match_id = 560542")[0] == \
        ["1.88", "0.20", "football-data-uk"]
    assert query("SELECT match_id, status, home_score, away_score, updated_at FROM matches ORDER BY match_id") == before
    assert last_run(query)[:3] == ["collect-football-data-uk", "success", 20]


def test_csv_reload_is_idempotent_and_blank_xg_rows_are_left_alone(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    load_csv(store, connect, CSV, 2)
    first = query("SELECT match_id, home_xg, away_xg, xg_source FROM matches ORDER BY match_id")
    # 아스널-코번트리 행의 HxG·AxG를 비우면 그 경기는 건드리지 않는다(이전 값 유지)
    blank = edit_csv(lambda t: t.replace(",Arsenal,Coventry,3,0,H,1.88,0.2,", ",Arsenal,Coventry,3,0,H,,,"))
    assert blank != CSV
    result = load_csv(store, connect, blank, 3)
    assert (result["upserted"], result["skippedBy"]) == (19, {"noXg": 1})
    assert query("SELECT match_id, home_xg, away_xg, xg_source FROM matches ORDER BY match_id") == first


def test_csv_unknown_team_name_and_missing_matches_are_skipped(store, connect, query):
    result = load_csv(store, connect, CSV, 1)  # 경기 적재 전
    assert (result["upserted"], result["skippedBy"]) == (0, {"matchNotFound": 20})
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 2)
    renamed = edit_csv(lambda t: t.replace(",Arsenal,", ",Arsenal FC,"))
    result = load_csv(store, connect, renamed, 3)
    assert result["unknownTeamNames"] == ["Arsenal FC"]
    assert result["upserted"] + result["skippedBy"]["unknownTeamName"] == 20


def test_csv_without_xg_columns_fails_and_keeps_db(store, connect, query):
    load(store, connect, "football-data-matches", fixture_json("matches_2026_r1_r2_r10.json"), 1)
    load_csv(store, connect, CSV, 2)
    before = query("SELECT match_id, home_xg, away_xg FROM matches ORDER BY match_id")
    no_xg = edit_csv(lambda t: t.replace(",HxG,AxG,", ",Hx,Ax,"))
    with pytest.raises(ParseError, match="HxG"):
        load_csv(store, connect, no_xg, 3)
    assert query("SELECT match_id, home_xg, away_xg FROM matches ORDER BY match_id") == before
    assert last_run(query)[:2] == ["collect-football-data-uk", "failed"]
