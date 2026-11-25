"""collect_match_stats 7일 백필 (가짜 API·저장소, DB 없음).

NOW는 11-23 12:00 UTC: 11-21(토) 경기를 기본 날짜 조회(11-22·11-23)가 잡지 못하는 때다.
12라운드 경기 ID 블록 = 1557477~1557486 (1557367 + 10 × 11).
"""

import copy
import csv
import logging
from datetime import datetime, timedelta, timezone

import pytest

from collect_match_stats import backfill
from collect_match_stats import handler as collector
from common import api_football as af
from common import http, storage, teams
from conftest import LAMBDAS_DIR, LambdaContext
from test_collect_match_stats import REAL_LINEUPS, FakeApi, envelope, quota_headers

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
SAT = datetime(2026, 11, 21, 15, 0, tzinfo=timezone.utc)
R12 = list(backfill.block(12))
# football-data 팀 ID → API-Football 팀 ID (common/teams.py)
ARS, COV, MCI, CHE, LIV, TOT = (57, 42), (1076, 1346), (65, 50), (61, 49), (64, 40), (73, 47)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("APIFOOTBALL_KEY", "test-key")


def fd_match(match_id, home, away, kickoff=SAT, status="FINISHED", matchday=12):
    return {"id": match_id, "utcDate": kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"), "status": status,
            "matchday": matchday, "homeTeam": {"id": home[0]}, "awayTeam": {"id": away[0]}}


def save_fd(store, *matches, at=NOW - timedelta(hours=1), season=2026):
    return storage.save_raw(store, backfill.FOOTBALL_DATA_SOURCE,
                            {"filters": {"season": season}, "matches": list(matches)}, at)


def api_fixture(fid, home, away, kickoff=SAT, status="FT", round_=12, league=39, season=2026):
    """다 온 경기 응답(두 팀 통계·선발 11명). home·away는 (football-data ID, API-Football ID)."""
    lineups = copy.deepcopy(REAL_LINEUPS)
    lineups[0]["team"]["id"], lineups[1]["team"]["id"] = home[1], away[1]
    return {"fixture": {"id": fid, "date": kickoff.isoformat(), "status": {"short": status}},
            "league": {"id": league, "season": season, "round": f"Regular Season - {round_}"},
            "teams": {"home": {"id": home[1]}, "away": {"id": away[1]}}, "lineups": lineups,
            "statistics": [{"team": {"id": t[1]}, "statistics": [{"type": "Shots on Goal", "value": 3}]}
                           for t in (home, away)]}


def run(api, store, event=None, now=NOW):
    return collector.handler(event or {}, None, fetch=api, sleep=lambda s: None, store=store, now=now)


def paths(api):
    return [u.removeprefix(af.BASE_URL) for u, _ in api.calls]


DATE_QUERIES = ["/fixtures?date=2026-11-22", "/fixtures?date=2026-11-23"]


# 팀 대응

def test_team_map_matches_the_backend_seed():
    seed = LAMBDAS_DIR.parent / "backend/src/main/resources/seed/teams.csv"
    with seed.open(encoding="utf-8") as f:
        expected = {int(r["team_id"]): int(r["apifootball_id"]) for r in csv.DictReader(f)}
    assert teams.FOOTBALL_DATA_TO_API_FOOTBALL == expected


# 놓친 경기 판단 (football-data 원본)

def test_targets_window_status_and_staleness():
    week_ago = NOW - timedelta(days=7)
    payload = {"matches": [
        fd_match(1, ARS, COV, kickoff=week_ago - timedelta(minutes=1)),              # 7일 밖
        fd_match(2, MCI, CHE, kickoff=week_ago + timedelta(minutes=1)),              # 안
        fd_match(3, LIV, TOT, kickoff=NOW - timedelta(minutes=149)),                 # 아직 안 끝났을 수 있음
        fd_match(4, CHE, ARS, kickoff=NOW - timedelta(minutes=151)),                 # 안
        fd_match(5, COV, MCI, status="POSTPONED"),
        fd_match(6, TOT, LIV, status="CANCELLED"),
        fd_match(7, ARS, MCI, status="SUSPENDED"),
        fd_match(8, COV, TOT, status="TIMED"),                                       # 원본이 오래돼 아직 TIMED
        fd_match(9, (999, None), ARS),                                               # seed에 없는 팀
    ]}
    found, unknown = backfill.targets(payload, NOW, 7)
    assert sorted(t.match_id for t in found) == [2, 4, 8]
    assert unknown == [9]
    assert {t.match_id: t.pair for t in found}[2] == (50, 49)


def test_bad_football_data_shape_is_a_backfill_error():
    with pytest.raises(backfill.BackfillError):
        backfill.targets({"matches": [{"id": 1}]}, NOW, 7)


# ID를 저장된 원본에서 찾기

def test_id_from_a_stored_date_query_needs_no_estimate(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.LINEUPS_SOURCE, {"dateQueries": {"2026-11-21": [
        {"id": 1557480, "status": "NS", "kickoff": SAT.isoformat(), "home": 42, "away": 1346}]}},
                     SAT - timedelta(hours=2))
    api = FakeApi(by_id={1557480: envelope(api_fixture(1557480, ARS, COV))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + ["/fixtures?id=1557480"]
    assert result["saved"] == [1557480] and result["status"] == "success"
    assert result["backfill"]["fetching"] == [1557480] and result["backfill"]["estimateCalls"] == 0


def test_id_from_lineups_fixture_updates(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.LINEUPS_SOURCE, {"fixtureUpdates": {"1557483": {
        "id": 1557483, "status": "NS", "kickoff": SAT.isoformat(), "home": 42, "away": 1346,
        "at": SAT.isoformat()}}}, SAT - timedelta(hours=3))
    api = FakeApi(by_id={1557483: envelope(api_fixture(1557483, ARS, COV))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + ["/fixtures?id=1557483"] and result["saved"] == [1557483]


def test_already_complete_match_is_not_called(key, tmp_path):
    # 킥오프 7시간 뒤에 다 받은 경기: 24시간 뒤 다시 받기(6시간 안에 받은 경기만) 대상도 아니다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1557480": envelope(api_fixture(1557480, ARS, COV))}},
                     SAT + timedelta(hours=7))
    api = FakeApi()
    result = run(api, store)
    assert paths(api) == DATE_QUERIES
    assert result["backfill"]["stored"] == [1557480] and result["key"] is None


def test_backfill_refetches_a_match_stored_within_6h_once_24h_have_passed(key, tmp_path):
    # 세션이 꺼져 있어 날짜 조회(11-22·11-23)가 11-21 경기를 잡지 못해도 백필이 24시간 뒤 다시 받기를 한다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1557480": envelope(api_fixture(1557480, ARS, COV))}},
                     SAT + timedelta(hours=3))
    api = FakeApi(by_id={1557480: envelope(api_fixture(1557480, ARS, COV))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + ["/fixtures?id=1557480"]
    assert result["saved"] == [1557480] and result["refetchedLate"] == [1557480] and result["status"] == "success"
    assert result["backfill"]["stored"] == [1557480]
    assert storage.load_raw(store, result["key"])["refetchedLate"] == [1557480]
    api = FakeApi()
    result = run(api, store, now=NOW + timedelta(hours=2))  # 다시 받았으니 더 부르지 않는다
    assert paths(api) == ["/fixtures?date=2026-11-22", "/fixtures?date=2026-11-23"]
    assert result["refetchedLate"] == []


def test_late_refetch_waits_for_the_estimates(key, tmp_path):
    # 7-1 리뷰 L2: 남은 호출은 놓친 경기 찾기(번호 추정)가 먼저 쓰고, 늦은 재수집은 그 뒤 (모자라면 다음 실행으로)
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), fd_match(560701, MCI, CHE))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1557480": envelope(api_fixture(1557480, ARS, COV))}},
                     SAT + timedelta(hours=3))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], MCI, CHE)),
                         1557480: envelope(api_fixture(1557480, ARS, COV))})
    result = run(api, store, {"limit": 3})  # 날짜 조회 2번 + 1번
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[0]}"]
    assert result["saved"] == [R12[0]] and result["backfill"]["found"] == [R12[0]]
    assert result["skipped"]["overLimit"] == [1557480] and result["refetchedLate"] == []
    api = FakeApi(by_id={1557480: envelope(api_fixture(1557480, ARS, COV))})
    result = run(api, store, {"limit": 3}, now=NOW + timedelta(hours=2))  # 다음 실행이 이어 받는다
    assert result["refetchedLate"] == [1557480]


# 이번 실행의 날짜 조회·받기 결과도 백필이 안다

SAT18 = datetime(2026, 11, 21, 18, 0, tzinfo=timezone.utc)
SUN = SAT + timedelta(days=1)


def date_row(fid, home, away, kickoff=SAT, status="FT"):
    """날짜 조회 응답의 경기 하나 (라인업·통계 없음)."""
    return {"fixture": {"id": fid, "date": kickoff.isoformat(), "status": {"short": status}},
            "league": {"id": 39, "season": 2026, "round": "Regular Season - 12"},
            "teams": {"home": {"id": home[1]}, "away": {"id": away[1]}}}


def test_match_day_run_calls_only_the_date_queries_and_the_finished_matches(key, tmp_path):
    # 토 18:00 '경기 종료 후 1회', 그 라운드 원본이 아직 없다. 15:00 세 경기는 이번 날짜 조회가 찾으므로 추정하지 않는다
    # (리뷰 재현: 추정 10회를 더 불러 15회, 이미 받은 세 경기를 다시 불렀다)
    store = storage.LocalStorage(tmp_path)
    sat = [(R12[7], ARS, COV), (R12[8], MCI, CHE), (R12[9], LIV, TOT)]
    save_fd(store, *[fd_match(100 + i, h, a) for i, (_, h, a) in enumerate(sat)],
            fd_match(200, COV, ARS, kickoff=SAT + timedelta(hours=2, minutes=30), status="IN_PLAY"),
            at=SAT18 - timedelta(minutes=30))
    api = FakeApi(by_date={"2026-11-21": envelope(*[date_row(fid, h, a) for fid, h, a in sat])},
                  by_id={fid: envelope(api_fixture(fid, h, a)) for fid, h, a in sat})
    result = run(api, store, now=SAT18)
    assert paths(api) == ["/fixtures?date=2026-11-20", "/fixtures?date=2026-11-21"] + [
        f"/fixtures?id={fid}" for fid, _, _ in sat]
    assert result["calls"] == 5 and result["backfill"]["estimateCalls"] == 0
    assert result["saved"] == [R12[7], R12[8], R12[9]] and result["status"] == "success"


def test_match_found_by_this_runs_date_query_is_not_estimated_again(key, tmp_path):
    # 며칠 만의 실행: 일요일 경기는 이번 날짜 조회가 찾고, 토요일 경기만 추정한다 (리뷰 재현: 일요일 ID를 두 번 불렀다)
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), fd_match(560701, MCI, CHE, kickoff=SUN))
    api = FakeApi(by_date={"2026-11-22": envelope(date_row(R12[0], MCI, CHE, SUN))},
                  by_id={R12[0]: envelope(api_fixture(R12[0], MCI, CHE, kickoff=SUN)),
                         R12[1]: envelope(api_fixture(R12[1], ARS, COV))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[0]}", f"/fixtures?id={R12[1]}"]
    assert result["saved"] == [R12[0], R12[1]] and result["backfill"]["estimateCalls"] == 1
    info = result["backfill"]
    assert (info["fetching"], info["found"], info["missing"]) == ([R12[0]], [R12[1]], [])


def test_failed_call_for_a_date_query_match_is_not_repeated_in_the_same_run(key, tmp_path):
    # 날짜 조회로 찾은 경기가 HTTP 500: 같은 실행에서 다시 부르지 않고 시도 1번으로 센다
    # (리뷰 재현: 추정이 바로 다시 불러 시도 2번 → 다음 실행에서 한 번 더 실패하면 3번으로 포기)
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560701, MCI, CHE, kickoff=SUN))
    by_date = {"2026-11-22": envelope(date_row(R12[0], MCI, CHE, SUN))}
    api = FakeApi(by_date=by_date, by_id={R12[0]: server_error(R12[0])})
    result = run(api, store)
    assert calls_to(api, R12[0]) == 1 and [f["id"] for f in result["failed"]] == [R12[0]]
    assert result["backfill"]["estimateCalls"] == 0
    again = FakeApi(by_date=by_date, by_id={R12[0]: server_error(R12[0])})
    run(again, store, now=NOW + timedelta(hours=1, minutes=1))
    later = FakeApi(by_date=by_date, by_id={R12[0]: envelope(api_fixture(R12[0], MCI, CHE, kickoff=SUN))})
    result = run(later, store, now=NOW + timedelta(hours=2, minutes=2))
    assert calls_to(later, R12[0]) == 1 and result["saved"] == [R12[0]]  # 세 번째 시도로 받는다


# 받은 것이 없어도 새 경기 ID가 있는 날짜 조회는 남긴다

def test_date_query_with_new_ids_is_saved_even_if_nothing_was_fetched(key, tmp_path):
    # 리뷰 재현: 토요일 오전 실행은 받은 것이 없어 날짜 조회를 버렸고, 이틀 뒤 백필이 그 경기를 추정해야 했다
    store = storage.LocalStorage(tmp_path)
    morning = SAT - timedelta(hours=5)
    save_fd(store, fd_match(560700, ARS, COV, status="TIMED"), at=morning - timedelta(hours=1))
    by_date = {"2026-11-21": envelope(date_row(R12[0], ARS, COV, status="NS"))}
    first = run(FakeApi(by_date=by_date), store, now=morning)
    assert first["key"] is not None and first["saved"] == [] and first["status"] == "success"
    assert storage.load_raw(store, first["key"])["dateQueries"]["2026-11-21"][0]["id"] == R12[0]
    assert run(FakeApi(by_date=by_date), store, now=morning + timedelta(hours=1))["key"] is None  # 새 ID 없음
    later = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(later, store)
    assert paths(later) == DATE_QUERIES + [f"/fixtures?id={R12[0]}"] and result["backfill"]["estimateCalls"] == 0


def test_date_query_is_not_kept_without_backfill(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    by_date = {"2026-11-21": envelope(date_row(R12[0], ARS, COV, status="NS"))}
    result = run(FakeApi(by_date=by_date), store, {"backfillDays": 0}, now=SAT - timedelta(hours=5))
    assert result["key"] is None


# 백필 보고 값: fetching = 실제로 부른 경기, found = 추정으로 찾은 경기, missing = 저장된 응답이 없는 대상

def test_match_saved_from_this_runs_date_query_is_not_reported_missing(key, tmp_path):
    # 리뷰 재현: 날짜 조회로 받은 경기가 추정 상한(estimateLimit)에 걸린 것으로 missing에 함께 나왔다
    store = storage.LocalStorage(tmp_path)
    today = NOW - timedelta(hours=4)
    save_fd(store, fd_match(560700, ARS, COV, kickoff=today))
    api = FakeApi(by_date={"2026-11-23": envelope(date_row(R12[9], ARS, COV, today))},
                  by_id={R12[9]: envelope(api_fixture(R12[9], ARS, COV, kickoff=today))})
    result = run(api, store, {"estimateLimit": 0})
    assert result["saved"] == [R12[9]] and result["backfill"]["missing"] == []


def test_fetching_lists_only_ids_called_in_this_run(key, tmp_path):
    # 모자란 응답을 받은 지 1시간이 안 된 경기는 부르지 않는다: fetching에도, missing에도 없다(응답은 있다)
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    partial = api_fixture(R12[0], ARS, COV)
    partial["statistics"] = []
    storage.save_raw(store, af.SOURCE, {"fixtures": {str(R12[0]): envelope(partial)},
                                        "fetchedAt": {str(R12[0]): (NOW - timedelta(minutes=10)).isoformat()}},
                     NOW - timedelta(minutes=10))
    api = FakeApi()
    result = run(api, store)
    assert paths(api) == DATE_QUERIES and result["skipped"] == {"incompleteWaiting": [R12[0]]}
    assert result["backfill"]["fetching"] == [] and result["backfill"]["missing"] == []


def test_known_id_without_a_stored_response_is_missing_with_the_reason(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560701, MCI, CHE, kickoff=SUN))
    by_date = {"2026-11-22": envelope(date_row(R12[0], MCI, CHE, SUN))}
    first = run(FakeApi(by_date=by_date, by_id={R12[0]: server_error(R12[0])}), store)
    assert first["backfill"]["fetching"] == [R12[0]]
    assert [m["reason"] for m in first["backfill"]["missing"]] == ["fetchFailed"]
    soon = FakeApi(by_date=by_date)
    second = run(soon, store, now=NOW + timedelta(minutes=30))
    assert calls_to(soon, R12[0]) == 0 and second["backfill"]["fetching"] == []
    assert [m["reason"] for m in second["backfill"]["missing"]] == ["fetchWaiting"]


RECOVER = f"--set fixtureIds=[{R12[0]}] --set refetch=true"


def test_known_id_given_up_without_a_response_fails_and_says_how_to_recover(key, tmp_path):
    # 리뷰 재현: 저장된 응답 없이 3번 실패해 포기한 경기가 다음 실행부터 success(incompleteGaveUp)로 조용히 빠졌다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560701, MCI, CHE, kickoff=SUN))
    by_date = {"2026-11-22": envelope(date_row(R12[0], MCI, CHE, SUN))}
    for n in range(3):
        run(FakeApi(by_date=by_date, by_id={R12[0]: server_error(R12[0])}), store,
            now=NOW + timedelta(hours=n, minutes=n))
    after = FakeApi(by_date=by_date)
    result = run(after, store, now=NOW + timedelta(hours=3, minutes=3))
    missing = result["backfill"]["missing"]
    assert calls_to(after, R12[0]) == 0 and result["status"] == "failed" and result["failed"] == []
    assert [(m["reason"], m["fixtures"], m["recover"]) for m in missing] == [("fetchGaveUp", [R12[0]], RECOVER)]
    # 복구: fixtureIds만으로는 포기한 ID를 부르지 않고, refetch=true를 함께 주면 부른다
    manual = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], MCI, CHE, kickoff=SUN))})
    result = run(manual, store, {"fixtureIds": [R12[0]]}, now=NOW + timedelta(hours=3, minutes=4))
    assert calls_to(manual, R12[0]) == 0 and result["skipped"] == {"incompleteGaveUp": [R12[0]]}
    result = run(manual, store, {"fixtureIds": [R12[0]], "refetch": True}, now=NOW + timedelta(hours=3, minutes=5))
    assert calls_to(manual, R12[0]) == 1 and result["saved"] == [R12[0]]


# 번호 추정

def test_estimate_finds_the_match_in_its_round_block(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], MCI, CHE)),   # 같은 라운드의 다른 경기
                         R12[1]: envelope(api_fixture(R12[1], ARS, COV))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[0]}", f"/fixtures?id={R12[1]}"]
    assert result["status"] == "success" and result["saved"] == [R12[1]]
    assert result["skipped"] == {"estimateOther": [R12[0]]}
    info = result["backfill"]
    assert (info["estimateCalls"], info["found"], info["missing"], info["problems"]) == (2, [R12[1]], [], [])
    bundle = storage.load_raw(store, result["key"])
    assert sorted(bundle["fixtures"]) == [str(R12[1])]          # 다른 경기 응답은 저장하지 않는다
    assert bundle["estimates"][str(R12[0])] == {"id": R12[0], "status": "FT", "kickoff": SAT.isoformat(),
                                                 "home": 50, "away": 49, "round": 12}
    assert bundle["run"]["status"] == "success" and bundle["backfill"]["found"] == [R12[1]]

    # 다음 실행은 estimates로 두 ID를 알아 다시 부르지 않는다
    again = FakeApi()
    result = run(again, store, now=NOW + timedelta(minutes=5))
    assert paths(again) == DATE_QUERIES
    assert result["backfill"]["stored"] == [R12[1]] and result["backfill"]["estimateCalls"] == 0


def test_estimate_skips_ids_already_known(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.LINEUPS_SOURCE, {"dateQueries": {"2026-11-22": [
        {"id": R12[0], "status": "FT", "kickoff": SAT.isoformat(), "home": 50, "away": 49}]}}, NOW - timedelta(days=1))
    api = FakeApi(by_id={R12[1]: envelope(api_fixture(R12[1], ARS, COV))})
    run(api, store)
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[1]}"]


@pytest.mark.parametrize("change", [{"league": 140}, {"season": 2025}, {"round_": 13}])
def test_other_league_season_or_round_breaks_the_rule_and_stops_estimating(key, tmp_path, change):
    # 11라운드가 먼저(오래된 라운드부터): 그 블록 첫 ID에서 깨지면 12라운드도 부르지 않는다
    store = storage.LocalStorage(tmp_path)
    tue = SAT - timedelta(days=4)
    save_fd(store, fd_match(560700, ARS, COV), fd_match(560800, LIV, TOT, kickoff=tue, matchday=11))
    r11 = list(backfill.block(11))
    change = {"round_": 11, **change} if "round_" not in change else change
    api = FakeApi(by_id={r11[0]: envelope(api_fixture(r11[0], LIV, TOT, kickoff=tue, **change))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={r11[0]}"]
    assert result["status"] == "failed" and result["saved"] == []
    assert result["skipped"] == {"estimateBroken": [r11[0]]}
    assert [m["reason"] for m in result["backfill"]["missing"]] == ["estimateBroken"] * 2
    bundle = storage.load_raw(store, result["key"])
    assert bundle["fixtures"] == {} and "estimates" not in bundle and bundle["run"]["status"] == "failed"


def test_same_pair_but_kickoff_far_from_football_data_is_not_saved(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV, kickoff=SAT + timedelta(days=2)))})
    result = run(api, store)
    assert result["status"] == "failed" and result["saved"] == []
    assert result["skipped"] == {"estimateMismatch": [R12[0]]}
    assert result["backfill"]["problems"] == [{"reason": "estimateMismatch", "fixture": R12[0], "match": 560700}]
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[0]}"]  # 짝은 시즌에 하나라 더 찾지 않는다
    assert "estimates" not in storage.load_raw(store, result["key"])  # 확인을 통과하지 못한 응답은 '아는 경기'가 아니다


def test_mismatched_id_is_not_saved_without_the_check_and_is_checked_again_after_an_hour(key, tmp_path):
    # 리뷰 재현: 불일치 요약이 estimates에 남아 10분 뒤 실행이 확인 없이 저장했다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    moved = SAT - timedelta(days=3)
    response = envelope(api_fixture(R12[0], ARS, COV, kickoff=moved))
    first = run(FakeApi(by_id={R12[0]: response}), store)
    assert first["status"] == "failed"
    assert storage.load_raw(store, first["key"])["unsaved"][0]["result"] == af.ESTIMATE_MISMATCH
    soon = FakeApi(by_id={R12[0]: response, **others(R12, 1)})
    result = run(soon, store, now=NOW + timedelta(minutes=10))
    assert paths(soon) == DATE_QUERIES and result["saved"] == [] and result["status"] == "success"
    assert [m["reason"] for m in result["backfill"]["missing"]] == ["estimateMismatchWaiting"]
    # 1시간 뒤 그 ID만 같은 확인으로 다시 본다. football-data를 새로 받아 킥오프가 맞으면 저장한다
    save_fd(store, fd_match(560700, ARS, COV, kickoff=moved), at=NOW + timedelta(hours=1))
    later = FakeApi(by_id={R12[0]: response, **others(R12, 1)})
    result = run(later, store, now=NOW + timedelta(hours=1, minutes=5))
    assert paths(later) == DATE_QUERIES + [f"/fixtures?id={R12[0]}"]
    assert result["saved"] == [R12[0]] and result["status"] == "success"


def test_mismatch_three_times_is_a_failure(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    response = envelope(api_fixture(R12[0], ARS, COV, kickoff=SAT - timedelta(days=3)))
    for n in range(3):
        result = run(FakeApi(by_id={R12[0]: response}), store, now=NOW + timedelta(hours=n, minutes=n))
        assert result["status"] == "failed" and result["skipped"]["estimateMismatch"] == [R12[0]]
    last = FakeApi(by_id={R12[0]: response})
    result = run(last, store, now=NOW + timedelta(hours=3, minutes=3))
    assert calls_to(last, R12[0]) == 0 and result["status"] == "failed"
    assert [(m["reason"], m["recover"]) for m in result["backfill"]["missing"]] == [("estimateMismatchGaveUp",
                                                                                      RECOVER)]


def test_kickoff_within_a_day_is_the_same_match(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV, kickoff=SAT + timedelta(hours=23)))})
    assert run(api, store)["saved"] == [R12[0]]


def test_unfinished_estimated_match_is_not_saved_but_remembered(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV, status="NS"))})
    result = run(api, store)
    assert result["saved"] == [] and result["status"] == "success"
    assert result["skipped"] == {"notFinished": [R12[0]]}
    info = result["backfill"]  # ID는 찾았지만(found) 저장된 응답은 없다(missing)
    assert info["found"] == [R12[0]] and [m["reason"] for m in info["missing"]] == ["notFinished"]
    bundle = storage.load_raw(store, result["key"])
    assert bundle["fixtures"] == {} and bundle["estimates"][str(R12[0])]["status"] == "NS"
    # 다음 실행은 알려진 ID로 부른다 (추정 아님)
    later = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(later, store, now=NOW + timedelta(hours=2))
    assert paths(later) == DATE_QUERIES + [f"/fixtures?id={R12[0]}"]
    assert result["saved"] == [R12[0]] and result["backfill"]["estimateCalls"] == 0


def others(round_ids, start=0):
    """블록의 모든 ID가 '다른 경기'를 돌려주는 응답 (두 팀이 대상과 다름)."""
    pairs = [(MCI, CHE), (CHE, MCI), (LIV, TOT), (TOT, LIV), (MCI, LIV), (LIV, MCI), (CHE, TOT), (TOT, CHE),
             (MCI, TOT), (TOT, MCI)]
    return {fid: envelope(api_fixture(fid, *pairs[i])) for i, fid in enumerate(round_ids[start:])}


def test_rounds_are_estimated_from_the_oldest_kickoff_not_the_round_number(key, tmp_path):
    # 리뷰 재현: 이번 주에 열린 5라운드 연기 경기가 추정 상한 10회를 먼저 써서, 6일 23시간 전 11라운드 경기를 영영 놓쳤다
    store = storage.LocalStorage(tmp_path)
    edge, yesterday = NOW - timedelta(days=6, hours=23), NOW - timedelta(days=1)
    save_fd(store, fd_match(1, ARS, COV, kickoff=yesterday, matchday=5), fd_match(2, LIV, TOT, kickoff=edge, matchday=11))
    r5, r11 = list(backfill.block(5)), list(backfill.block(11))
    pairs = [(MCI, CHE), (CHE, MCI), (LIV, MCI), (MCI, LIV), (CHE, TOT), (TOT, CHE), (MCI, TOT), (TOT, MCI), (CHE, LIV)]
    by_id = {fid: envelope(api_fixture(fid, *pairs[i], kickoff=yesterday, round_=5)) for i, fid in enumerate(r5[:9])}
    by_id[r5[9]] = envelope(api_fixture(r5[9], ARS, COV, kickoff=yesterday, round_=5))
    by_id[r11[0]] = envelope(api_fixture(r11[0], LIV, TOT, kickoff=edge, round_=11))
    api = FakeApi(by_id=by_id)
    result = run(api, store)
    # 11라운드(더 이른 킥오프)부터: 1회로 찾고, 남은 9회로 5라운드 블록을 본다
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={fid}" for fid in [r11[0]] + r5[:9]]
    assert result["saved"] == [r11[0]]
    assert [(m["match"], m["reason"]) for m in result["backfill"]["missing"]] == [(1, "estimateOverLimit")]
    assert result["status"] == "success"  # 5라운드 경기는 창 끝이 멀다: 다음 실행이 이어 본다


@pytest.mark.parametrize(("age", "status"), [(timedelta(days=6, hours=1), "failed"), (timedelta(days=5), "success")])
def test_target_about_to_leave_the_window_fails_the_run_if_not_received(key, tmp_path, age, status):
    # 창 끝까지 24시간이 안 남은 대상은 다음 실행 때 창 밖이다: 상한으로 못 받아도 실패로 드러낸다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV, kickoff=NOW - age))
    result = run(FakeApi(), store, {"estimateLimit": 0})
    assert result["backfill"]["missing"][0]["reason"] == "estimateOverLimit" and result["status"] == status
    assert [p["reason"] for p in result["backfill"]["problems"]] == (["expiresSoon"] if status == "failed" else [])


def test_estimate_limit_caps_unconfirmed_calls(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), fd_match(560701, COV, ARS))
    api = FakeApi(by_id=others(R12))
    result = run(api, store, {"estimateLimit": 3})
    assert result["backfill"]["estimateCalls"] == 3 and len(paths(api)) == 2 + 3
    assert [m["reason"] for m in result["backfill"]["missing"]] == ["estimateOverLimit"] * 2
    assert result["status"] == "success"  # 상한은 실패가 아니다(다음 실행이 이어 본다)


def test_estimate_limit_zero_turns_estimating_off(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi()
    result = run(api, store, {"estimateLimit": 0})
    assert paths(api) == DATE_QUERIES and result["backfill"]["missing"][0]["reason"] == "estimateOverLimit"


def test_run_limit_and_daily_quota_stop_estimating_first(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    result = run(FakeApi(by_id=others(R12)), store, {"limit": 3})
    assert result["backfill"]["estimateCalls"] == 1 and result["calls"] == 3
    assert result["backfill"]["missing"][0]["reason"] == "overLimit" and result["status"] == "success"

    store2 = storage.LocalStorage(tmp_path / "quota")
    save_fd(store2, fd_match(560700, ARS, COV))
    # 응답마다 남은 수 3, 2, 1, 0 → 날짜 조회 2회 + 추정 2회 뒤 멈춤
    result = run(FakeApi(by_id=others(R12), day_remaining=3), store2)
    assert result["calls"] == 4 and result["backfill"]["estimateCalls"] == 2
    assert result["backfill"]["missing"][0]["reason"] == "overQuota"


class HeaderlessErrors(FakeApi):
    """날짜 조회는 남은 호출 수 헤더를 주고, 경기 ID 조회는 헤더 없는 plan 오류를 준다 (11-11 실제 응답 모양)."""

    def __init__(self, date_headers):
        super().__init__()
        self.date_headers = date_headers

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if "date=" in url:
            return envelope(), quota_headers(50) if self.date_headers else {}
        return envelope(errors={"plan": "Free plans do not have access to the Last parameter."}), {}


@pytest.mark.parametrize("date_headers", [True, False])
def test_error_responses_without_quota_headers_still_stop_at_the_estimate_limit(key, tmp_path, date_headers):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = HeaderlessErrors(date_headers)
    result = run(api, store, {"estimateLimit": 3})
    assert result["backfill"]["estimateCalls"] == 3 and len(api.calls) == 5
    assert result["quota"]["dayRemaining"] == (50 if date_headers else None)  # 헤더 없는 응답이 지우지 않는다
    assert len(result["failed"]) == 3 and result["status"] == "failed"
    assert result["backfill"]["missing"][0]["reason"] == "estimateOverLimit"


def test_failed_probes_are_tried_again_next_run(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = HeaderlessErrors(True)
    result = run(api, store, {"estimateLimit": 10})
    assert result["backfill"]["missing"][0]["reason"] == "probeFailed"
    again = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(again, store, now=NOW + timedelta(hours=2))
    assert result["saved"] == [R12[0]]


def server_error(fid):
    return http.HttpError(f"{af.BASE_URL}/fixtures?id={fid}", 500, "boom")  # 그 경기만 실패 (실행은 계속)


def calls_to(api, fid):
    return paths(api).count(f"/fixtures?id={fid}")


def test_failed_probe_waits_an_hour_before_it_is_called_again(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    run(FakeApi(by_id={**others(R12, 1), R12[0]: server_error(R12[0])}), store)   # 나머지 9개는 '다른 경기'로 앎
    soon = FakeApi(by_id={R12[0]: server_error(R12[0])})
    result = run(soon, store, now=NOW + timedelta(minutes=30))
    assert calls_to(soon, R12[0]) == 0 and result["backfill"]["estimateCalls"] == 0
    assert result["skipped"] == {"estimateWaiting": [R12[0]]}
    assert result["backfill"]["missing"][0]["reason"] == "probeWaiting" and result["status"] == "success"
    later = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(later, store, now=NOW + timedelta(minutes=61))
    assert calls_to(later, R12[0]) == 1 and result["saved"] == [R12[0]]


def test_failed_probe_stops_after_three_attempts(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    run(FakeApi(by_id={**others(R12, 1), R12[0]: server_error(R12[0])}), store)
    for hours in (1, 2):
        api = FakeApi(by_id={R12[0]: server_error(R12[0])})
        run(api, store, now=NOW + timedelta(hours=hours))
        assert calls_to(api, R12[0]) == 1
    last = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(last, store, now=NOW + timedelta(hours=3))
    assert calls_to(last, R12[0]) == 0
    assert result["skipped"] == {"estimateGaveUp": [R12[0]]}
    assert result["backfill"]["missing"][0]["reason"] == "probeGaveUp" and result["status"] == "failed"
    assert result["backfill"]["missing"][0]["recover"] == RECOVER


def test_failure_that_stopped_the_run_is_not_counted_for_a_probe(key, tmp_path):
    # 하루 한도 오류는 그 ID 탓이 아니라 시도로 세지 않는다 → 1시간을 기다리지 않고 다음 실행이 다시 부른다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    limit_hit = FakeApi(by_id={R12[0]: envelope(errors={"requests": "You have reached the request limit"})})
    result = run(limit_hit, store)
    assert result["stoppedBy"] is not None and result["failed"][0]["stoppedRun"] is True
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(api, store, now=NOW + timedelta(minutes=5))
    assert calls_to(api, R12[0]) == 1 and result["saved"] == [R12[0]]


def test_hourly_runs_for_a_day_call_a_failing_probe_three_times(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    total = 0
    for hour in range(24):
        api = FakeApi(by_id={**others(R12, 1), R12[0]: server_error(R12[0])})
        result = run(api, store, now=NOW + timedelta(hours=hour))
        total += calls_to(api, R12[0])
    assert total == 3
    assert result["backfill"]["missing"][0]["reason"] == "probeGaveUp"


def test_waiting_probe_is_skipped_and_the_next_candidate_is_called_without_counting_it(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    run(FakeApi(by_id={R12[0]: server_error(R12[0])}), store, {"estimateLimit": 1})
    api = FakeApi(by_id={R12[0]: server_error(R12[0]), R12[1]: envelope(api_fixture(R12[1], ARS, COV))})
    result = run(api, store, {"estimateLimit": 1}, now=NOW + timedelta(minutes=30))
    assert paths(api) == DATE_QUERIES + [f"/fixtures?id={R12[1]}"]
    assert result["backfill"]["estimateCalls"] == 1 and result["saved"] == [R12[1]]
    assert result["skipped"] == {"estimateWaiting": [R12[0]]} and result["status"] == "success"


# 받았지만 저장하지 않은 응답(빈 응답·끝나지 않음·번호 규칙이 깨짐)도 시도로 센다: 같은 ID는 최대 3번

def hourly_calls(store, make_api, fid, hours=24, start=NOW):
    """매시간 실행해 그 ID를 부른 횟수와 마지막 결과."""
    total, result = 0, None
    for hour in range(hours):
        api = make_api()
        result = run(api, store, now=start + timedelta(hours=hour))
        total += calls_to(api, fid)
    return total, result


def stored_date_query(store, fid=R12[0], home=ARS, away=COV, kickoff=SAT):
    """collect_lineups가 저장한 날짜 조회 (그 경기의 ID를 안다)."""
    storage.save_raw(store, af.LINEUPS_SOURCE, {"dateQueries": {kickoff.date().isoformat(): [
        {"id": fid, "status": "NS", "kickoff": kickoff.isoformat(), "home": home[1], "away": away[1]}]}},
                     kickoff - timedelta(hours=2))


def test_broken_estimate_id_is_called_at_most_three_times_and_keeps_estimating_off(key, tmp_path):
    # 리뷰 재현: estimateBroken 응답을 기억하지 않아 실행마다 같은 ID를 불렀다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    broken = envelope(api_fixture(R12[0], ARS, COV, round_=13))
    first = run(FakeApi(by_id={R12[0]: broken}), store)
    assert storage.load_raw(store, first["key"])["unsaved"][0]["result"] == af.ESTIMATE_BROKEN
    soon = FakeApi(by_id={R12[0]: broken})
    result = run(soon, store, now=NOW + timedelta(minutes=30))
    assert paths(soon) == DATE_QUERIES and result["status"] == "failed"  # 1시간 전: 부르지 않고 이번에도 멈춘다
    assert [m["reason"] for m in result["backfill"]["missing"]] == ["estimateBroken"]
    total, result = hourly_calls(store, lambda: FakeApi(by_id={R12[0]: broken}), R12[0], start=NOW + timedelta(hours=1))
    assert total == 2 and result["status"] == "failed"  # 처음 1번 + 2번 = 3번, 다른 후보는 부르지 않는다


def test_empty_estimate_response_is_called_at_most_three_times(key, tmp_path):
    # 리뷰 재현: 빈 응답(notFound) 추정 ID를 실행마다 다시 불렀다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    total, result = hourly_calls(store, lambda: FakeApi(by_id=others(R12, 1)), R12[0])
    assert total == 3 and result["backfill"]["missing"][0]["reason"] == "probeGaveUp"


def test_postponed_match_with_a_known_id_is_called_at_most_three_times(key, tmp_path):
    # football-data 원본이 오래돼 TIMED로 남은 연기 경기(API-Football PST). 리뷰 재현: 6시간마다 8번 실행에 8번 불렀다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV, status="TIMED"), at=NOW - timedelta(days=3))
    stored_date_query(store)
    pst = envelope(api_fixture(R12[0], ARS, COV, status="PST"))
    total = 0
    for hour in range(0, 48, 6):
        api = FakeApi(by_id={R12[0]: pst})
        result = run(api, store, now=NOW + timedelta(hours=hour))
        total += calls_to(api, R12[0])
    assert total == 3
    # 3번 모두 끝나지 않음: 저장된 응답 없이 포기한 것이라 실패로 드러낸다 (football-data를 새로 받으면 연기 경기는 빠진다)
    assert result["status"] == "failed"
    assert [(m["reason"], m["recover"]) for m in result["backfill"]["missing"]] == [("fetchGaveUp", RECOVER)]


def test_run_with_only_an_unfinished_response_saves_the_attempt(key, tmp_path):
    # 끝나지 않은 응답만 받은 실행도 묶음(unsaved)을 남긴다. 남기지 않으면 다음 실행이 같은 ID를 바로 다시 부른다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV, status="TIMED"), at=NOW - timedelta(days=1))
    stored_date_query(store)
    pst = envelope(api_fixture(R12[0], ARS, COV, status="PST"))
    first = run(FakeApi(by_id={R12[0]: pst}), store)
    bundle = storage.load_raw(store, first["key"])
    assert bundle["fixtures"] == {} and [(u["id"], u["result"]) for u in bundle["unsaved"]] == [(R12[0], "notFinished")]
    soon = FakeApi(by_id={R12[0]: pst})
    run(soon, store, now=NOW + timedelta(minutes=30))
    assert calls_to(soon, R12[0]) == 0


def test_whole_block_without_the_match_is_a_failure(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    result = run(FakeApi(by_id=others(R12)), store, {"limit": 20})
    assert result["backfill"]["estimateCalls"] == 10
    assert result["backfill"]["missing"][0]["reason"] == "notInBlock" and result["status"] == "failed"


def test_stored_fixture_outside_its_block_turns_estimating_off(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1557400": envelope(api_fixture(1557400, MCI, CHE))}},
                     NOW - timedelta(days=2))
    api = FakeApi()
    result = run(api, store)
    assert paths(api) == DATE_QUERIES and result["status"] == "failed"
    assert result["backfill"]["problems"] == [{"reason": "estimateDisabled", "fixtures": [1557400]}]
    assert result["backfill"]["missing"][0]["reason"] == "estimateDisabled"


def test_fixture_fetched_in_this_run_outside_its_block_turns_estimating_off(key, tmp_path):
    # 이번 실행의 날짜 조회로 받은 경기가 자기 라운드 블록 밖이면 이번 실행부터 추정하지 않는다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), fd_match(560701, MCI, CHE, kickoff=SUN))
    api = FakeApi(by_date={"2026-11-22": envelope(date_row(1557400, MCI, CHE, SUN))},
                  by_id={1557400: envelope(api_fixture(1557400, MCI, CHE, kickoff=SUN))})
    result = run(api, store)
    assert paths(api) == DATE_QUERIES + ["/fixtures?id=1557400"] and result["saved"] == [1557400]
    assert result["backfill"]["problems"] == [{"reason": "estimateDisabled", "fixtures": [1557400]}]


def test_outside_block_with_nothing_to_estimate_only_warns(key, tmp_path, caplog):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, MCI, CHE))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"1557400": envelope(api_fixture(1557400, MCI, CHE))}},
                     NOW - timedelta(days=2))
    with caplog.at_level(logging.WARNING):
        result = run(FakeApi(), store)
    assert result["status"] == "success" and result["backfill"]["outsideBlocks"] == [1557400]
    assert "outside their round's ID block" in caplog.text


@pytest.mark.parametrize("change", [{"league": 140}, {"season": 2025}])
def test_stored_fixture_of_another_league_or_season_does_not_turn_estimating_off(key, tmp_path, change):
    # 다른 리그·지난 시즌 경기도 'Regular Season - N'을 쓴다: 번호 규칙 검사(블록 밖)에 넣으면 추정을 잘못 끈다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    storage.save_raw(store, af.SOURCE, {"fixtures": {"999999": envelope(api_fixture(999999, MCI, CHE, **change))}},
                     NOW - timedelta(days=2))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(api, store)
    assert "outsideBlocks" not in result["backfill"] and result["saved"] == [R12[0]]


# 이미 있는 동작을 고정 (리뷰 변형 실험에서 테스트가 잡지 못한 조건)

def test_known_id_with_only_an_incomplete_response_is_fetched_again_after_an_hour(key, tmp_path):
    # 모자란 응답은 '이미 받음'(stored)이 아니다: 1시간이 지나면 다시 부른다
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    partial = api_fixture(R12[0], ARS, COV)
    partial["statistics"] = []
    storage.save_raw(store, af.SOURCE, {"fixtures": {str(R12[0]): envelope(partial)},
                                        "fetchedAt": {str(R12[0]): (NOW - timedelta(hours=2)).isoformat()}},
                     NOW - timedelta(hours=2))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    result = run(api, store)
    assert calls_to(api, R12[0]) == 1 and result["saved"] == [R12[0]] and result["incomplete"] == {}
    assert result["backfill"]["stored"] == [] and result["backfill"]["fetching"] == [R12[0]]


def test_running_out_of_lambda_time_while_estimating_fails_the_run(key, tmp_path):
    # 호출마다 40초: 165초 → 날짜 조회 2번(75·81.5초 필요) → 추정 1번(85초 남음) → 남은 45초로는 못 부른다(overTime, 실패)
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    context = LambdaContext(165)
    api = FakeApi(by_id=others(R12))
    result = collector.handler({}, context, fetch=context.timed(api, 40), sleep=lambda s: None, store=store, now=NOW)
    assert result["backfill"]["estimateCalls"] == 1 and result["status"] == "failed"
    assert [m["reason"] for m in result["backfill"]["missing"]] == ["overTime"]


def test_unknown_team_in_football_data_is_a_failure(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, (999, None), COV))
    result = run(FakeApi(), store)
    assert result["status"] == "failed"
    assert result["backfill"]["problems"] == [{"reason": "unknownTeam", "match": 560700}]


# football-data 원본 고르기

def test_no_football_data_fails_the_backfill(key, tmp_path):
    # 예전에는 success로 건너뛰어, 며칠 만에 collect_football_data를 먼저 돌리지 않으면 백필이 꺼진 채 정상처럼 보였다
    store = storage.LocalStorage(tmp_path)
    api = FakeApi()
    result = run(api, store)
    assert paths(api) == DATE_QUERIES and result["status"] == "failed"
    assert result["backfill"]["skipped"] == "noFootballData"
    assert result["backfill"]["problems"] == [{"reason": "noFootballData"}]


def test_football_data_older_than_the_read_window_is_not_used(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), at=NOW - timedelta(days=collector.STORED_DAYS_BACK + 1))
    result = run(FakeApi(), store)
    assert result["backfill"]["skipped"] == "noFootballData" and result["status"] == "failed"


def test_season_is_over_after_its_last_day(key, tmp_path):
    # SEASON=2026 고정: 시즌이 끝나면 백필이 조용히 꺼지지 않고 실패한다(SEASON·첫 경기 ID·팀 대응을 고친다)
    store = storage.LocalStorage(tmp_path)
    after = datetime.combine(backfill.SEASON_LAST_DAY + timedelta(days=1), datetime.min.time(), timezone.utc)
    save_fd(store, at=after - timedelta(hours=1))
    result = run(FakeApi(), store, now=after + timedelta(hours=12))
    assert result["status"] == "failed" and result["backfill"]["skipped"] == "seasonChanged"
    assert result["backfill"]["problems"][0]["reason"] == "seasonChanged"
    on_last_day = run(FakeApi(), storage.LocalStorage(tmp_path / "ok"),
                      now=after - timedelta(hours=1))
    assert on_last_day["backfill"]["skipped"] == "noFootballData"  # 마지막 날까지는 시즌 안이다


def test_newer_season_football_data_means_the_season_changed(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV), at=NOW - timedelta(hours=3))
    save_fd(store, at=NOW - timedelta(hours=1), season=2027)  # 2026 뒤에 받은 새 시즌 원본
    result = run(FakeApi(), store)
    assert result["status"] == "failed" and result["backfill"]["skipped"] == "seasonChanged"
    assert result["backfill"]["problems"][0]["newerSeason"] == 2027


def test_latest_this_season_football_data_is_used(key, tmp_path):
    # collect_football_data는 지난 시즌(최근 맞대결용)도 받는다: 가장 최근 것이 2025여도 2026을 쓴다
    store = storage.LocalStorage(tmp_path)
    fd2026 = save_fd(store, fd_match(560700, ARS, COV), at=NOW - timedelta(hours=3))
    save_fd(store, fd_match(1, MCI, CHE), at=NOW - timedelta(hours=1), season=2025)
    result = run(FakeApi(by_id=others(R12)), store, {"estimateLimit": 1})
    assert result["backfill"]["footballDataKey"] == fd2026 and result["backfill"]["targets"] == 1
    assert result["backfill"]["missing"][0]["match"] == 560700


def test_stale_football_data_is_used_with_a_warning(key, tmp_path, caplog):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV, status="TIMED"), at=NOW - timedelta(hours=30))
    api = FakeApi(by_id={R12[0]: envelope(api_fixture(R12[0], ARS, COV))})
    with caplog.at_level(logging.WARNING):
        result = run(api, store)
    assert result["saved"] == [R12[0]] and result["backfill"]["footballDataAgeHours"] == 30.0
    assert "hours old" in caplog.text


# 백필 끄기

@pytest.mark.parametrize("event", [{"backfillDays": 0}, {"fixtureIds": [5]}, {"refetch": True}])
def test_backfill_is_off_for_zero_days_and_manual_runs(key, tmp_path, event):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))
    api = FakeApi()
    result = run(api, store, event)
    assert result["backfill"] is None
    assert all("id=15574" not in p for p in paths(api))


def test_backfill_days_narrow_the_window(key, tmp_path):
    store = storage.LocalStorage(tmp_path)
    save_fd(store, fd_match(560700, ARS, COV))  # 11-21 15:00 = 1.875일 전
    assert run(FakeApi(), store, {"backfillDays": 1, "estimateLimit": 0})["backfill"]["targets"] == 0


@pytest.mark.parametrize("event", [{"backfillDays": 8}, {"backfillDays": -1}, {"backfillDays": "7"},
                                   {"estimateLimit": 31}, {"estimateLimit": True}, {"estimateLimit": -1}])
def test_bad_backfill_events(event):
    with pytest.raises(ValueError):
        collector.parse_backfill(event)


def test_block_numbers_match_the_observed_rounds():
    assert list(backfill.block(1))[0] == 1557367 and list(backfill.block(10))[-1] == 1557466
    assert R12 == list(range(1557477, 1557487))
