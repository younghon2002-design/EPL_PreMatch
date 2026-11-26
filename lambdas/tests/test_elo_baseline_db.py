"""Elo 기준선을 DB에 쓰기 (load_to_rds/elo_baseline.py). Testcontainers PostgreSQL + V1~V9.

계수는 테스트 픽스처(tests/fixtures/elo/coefficients.json, 학습값 아님)를 쓴다. 과거 표는 tests/fduk_history_data.py.
"""

import json
import logging
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

import fduk_history_data as data
from common import storage
from conftest import FIXTURES_DIR, LambdaContext, fixture_json, migration_files, split_sql
from load_to_rds import elo, elo_baseline
from load_to_rds import football_data_uk_history as fh
from load_to_rds import handler as loader

pytestmark = pytest.mark.elo

NOW = datetime.now(timezone.utc).replace(microsecond=0)
BST_KICKOFF = datetime(2026, 8, 15, 23, 30, tzinfo=timezone.utc)   # 영국 시각 8월 16일 00:30 (BST)


@pytest.fixture(autouse=True)
def test_coefficients(monkeypatch):
    monkeypatch.setattr(elo, "COEFFICIENTS_FILE", FIXTURES_DIR / "elo" / "coefficients.json")


def seed_history(query):
    rows = fh.parse_history(data.bundle())
    query("INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score) "
          "SELECT * FROM unnest(CAST(:s AS smallint[]), CAST(:d AS date[]), CAST(:h AS text[]), CAST(:a AS text[]), "
          "CAST(:hs AS smallint[]), CAST(:as_ AS smallint[]))",
          s=[r.season for r in rows], d=[r.match_date for r in rows], h=[r.home_name for r in rows],
          a=[r.away_name for r in rows], hs=[r.home_score for r in rows], as_=[r.away_score for r in rows])


def team_ids(query):
    return dict(query("SELECT fduk_name, team_id FROM teams WHERE fduk_name IS NOT NULL"))


def seed_matches(query, finished=40):
    """2026 시즌 38라운드 380경기(라운드마다 모든 팀 한 경기, 라운드는 하루). 앞 finished경기(라운드 단위)는 지난 FINISHED,
    나머지는 앞으로의 SCHEDULED·TIMED. 지난 경기가 있으면 첫 경기(1000)는 BST_KICKOFF. {match_id: (홈 이름, 원정 이름)}."""
    assert finished % 10 == 0
    ids = team_ids(query)
    rng = random.Random(2026)
    done_rounds = finished // 10
    out, rows = {}, []
    for r, rnd in enumerate(data.round_robin(sorted(ids), rng)):
        day = NOW + timedelta(days=(r - done_rounds - 1) if r < done_rounds else (r - done_rounds + 1))
        for j, (h, a) in enumerate(rnd):
            i = r * 10 + j
            mid = 1000 + i
            kickoff = BST_KICKOFF if i == 0 and done_rounds else day + timedelta(minutes=10 * j)
            if r < done_rounds:
                status, hs, as_ = "FINISHED", rng.choice((0, 1, 2, 3)), rng.choice((0, 1, 2))
            else:
                status, hs, as_ = ("TIMED" if i % 2 else "SCHEDULED"), None, None
            rows.append((mid, r + 1, kickoff, ids[h], ids[a], status, hs, as_))
            out[mid] = (h, a)
    # 한 문장으로 넣는다 (query는 문장마다 새 연결이라 380번이면 느리다)
    query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, "
          "home_score, away_score) SELECT m, 2026, md, k, h, a, st, hs, as_ FROM unnest(CAST(:m AS integer[]), "
          "CAST(:md AS smallint[]), CAST(:k AS timestamptz[]), CAST(:h AS integer[]), CAST(:a AS integer[]), "
          "CAST(:st AS text[]), CAST(:hs AS smallint[]), CAST(:as_ AS smallint[])) AS v (m, md, k, h, a, st, hs, as_)",
          **{name: [r[i] for r in rows] for i, name in enumerate(("m", "md", "k", "h", "a", "st", "hs", "as_"))})
    return out


@pytest.fixture
def seeded(query):
    seed_history(query)
    return seed_matches(query)


def run_elo(connect):
    return loader.handler({"mode": "elo"}, None, connect=connect)


def pending(store, connect, context=None):
    return loader.handler({"mode": "pending", "days": 1}, context, store=store, connect=connect)


def predictions(query):
    return {r[0]: r[1:] for r in query("SELECT match_id, p_home, p_draw, p_away, predicted_at, features "
                                       "FROM predictions WHERE model_version = 'elo-baseline-v1'")}


def history(query):
    """Elo 기준선 이력 {(match_id, predicted_at): (p_home, p_draw, p_away, features)}."""
    return {(r[0], r[1]): tuple(r[2:]) for r in query(
        "SELECT match_id, predicted_at, p_home, p_draw, p_away, features FROM prediction_history "
        "WHERE model_version = 'elo-baseline-v1'")}


def missing_history(query):
    """같은 (경기, 모델, predicted_at)·같은 값의 이력 행이 없는 predictions 행 수 (불변식: 0)."""
    return query("SELECT count(*) FROM predictions p WHERE NOT EXISTS (SELECT 1 FROM prediction_history h "
                 "WHERE h.match_id = p.match_id AND h.model_version = p.model_version AND h.predicted_at = p.predicted_at "
                 "AND (h.p_home, h.p_draw, h.p_away, h.features) IS NOT DISTINCT FROM "
                 "(p.p_home, p.p_draw, p.p_away, p.features))")[0][0]


def elo_runs(query):
    return query("SELECT status, item_count, details->>'trigger' FROM collection_runs WHERE source = 'elo-baseline' "
                 "ORDER BY run_id")


def open_future_ids(query):
    return {r[0] for r in query("SELECT match_id FROM matches WHERE status IN ('SCHEDULED', 'TIMED') "
                                "AND kickoff_at > now()")}


def add_run(query, source, status, minutes_ago, *, key=None, item_count=0):
    """DB 시계 기준 minutes_ago분 전에 시작한 실행 (끝난 실행은 1초 뒤 끝남)."""
    details = {"key": key, "skippedBy": {}} if key else {"trigger": "test"}
    query("INSERT INTO collection_runs (source, started_at, finished_at, status, item_count, details) "
          "VALUES (:src, now() - make_interval(mins => :m), "
          "CASE WHEN :status = 'running' THEN NULL ELSE now() - make_interval(mins => :m) + interval '1 second' END, "
          ":status, :n, CAST(:d AS jsonb))", src=source, m=minutes_ago, status=status, n=item_count,
          d=json.dumps(details))


def results_load(query, minutes_ago):
    add_run(query, "collect-football-data", "success", minutes_ago,
            key="raw/football-data-matches/2026-11-19/0900.json", item_count=380)


# 쓰는 행

def test_manual_run_writes_every_open_future_match(seeded, connect, query):
    result = run_elo(connect)
    assert result["mode"] == "elo" and result["status"] == "success" and result["trigger"] == "manual"
    rows = predictions(query)
    assert set(rows) == open_future_ids(query) and len(rows) == 340
    assert result["predictions"] == {"written": 340, "unchanged": 0, "notWritten": 0}
    for p_home, p_draw, p_away, predicted_at, features in rows.values():
        assert Decimal("0.999") <= p_home + p_draw + p_away <= Decimal("1.001")
        assert set(json.loads(features) if isinstance(features, str) else features) == {"eloHome", "eloAway", "eloDiff"}
    assert query("SELECT count(*) FROM predictions p JOIN matches m USING (match_id) "
                 "WHERE p.predicted_at >= m.kickoff_at")[0][0] == 0
    assert elo_runs(query) == [["success", 340, "manual"]]
    # 쓴 행마다 같은 값·같은 predicted_at의 이력 행 (불변식)
    assert {(m, r[3]): (r[0], r[1], r[2], r[4]) for m, r in rows.items()} == history(query)
    assert missing_history(query) == 0


def test_started_and_postponed_matches_are_never_written_or_overwritten(seeded, connect, query):
    old = NOW - timedelta(days=3)
    # 1000: 지난 경기(FINISHED)에 예전 행 / 1001: 지난 경기인데 상태가 아직 TIMED(늦은 원본), 행 없음
    # 1002: 경기 중 / 1050: 미래 kickoff인데 연기, 예전 행 / 1051: 미래 연기, 행 없음
    query("UPDATE matches SET status = 'TIMED', home_score = NULL, away_score = NULL WHERE match_id = 1001")
    query("UPDATE matches SET status = 'IN_PLAY', kickoff_at = :k WHERE match_id = 1002", k=NOW - timedelta(minutes=30))
    query("UPDATE matches SET status = 'POSTPONED' WHERE match_id IN (1050, 1051)")
    for mid in (1000, 1050):
        query("INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features) "
              "VALUES (:m, 'elo-baseline-v1', 0.5, 0.3, 0.2, :t, '{\"old\": true}')", m=mid, t=old)
    run_elo(connect)
    rows = predictions(query)
    for mid in (1000, 1050):
        p_home, p_draw, p_away, predicted_at, features = rows[mid]
        assert (p_home, p_draw, p_away, predicted_at) == (Decimal("0.5000"), Decimal("0.3000"), Decimal("0.2000"), old)
    assert not {1001, 1002, 1051} & set(rows)
    assert not {1000, 1001, 1002, 1050, 1051} & {m for m, _ in history(query)}


def test_same_inputs_change_nothing(seeded, connect, query):
    run_elo(connect)
    before, before_history = predictions(query), history(query)
    second = run_elo(connect)
    assert second["predictions"] == {"written": 0, "unchanged": 340, "notWritten": 0}
    assert predictions(query) == before                       # predicted_at도 그대로
    assert history(query) == before_history                   # 같은 값이면 이력도 늘지 않는다
    assert elo_runs(query)[-1] == ["success", 0, "manual"]


def v9_rename():
    """V9 파일의 키 이름 변경 문장 그대로 (테스트가 SQL을 따로 적지 않게)."""
    path = next(p for p in migration_files() if p.name.startswith("V9__"))
    [statement] = [s for s in split_sql(path.read_text(encoding="utf-8")) if s.startswith("UPDATE predictions")]
    return statement


def test_after_the_v9_rename_the_first_run_writes_nothing(seeded, connect, query):
    """V9 전에 쓴 행(homeElo·awayElo)을 V9가 바꾼 뒤 새 코드가 계산하면 값이 같아 한 행도 다시 쓰지 않는다 (predicted_at 그대로)."""
    run_elo(connect)
    query("UPDATE predictions SET features = (features - 'eloHome' - 'eloAway') || jsonb_build_object("
          "'homeElo', features -> 'eloHome', 'awayElo', features -> 'eloAway') WHERE model_version = 'elo-baseline-v1'")
    query(v9_rename())
    before = predictions(query)
    result = run_elo(connect)
    assert result["predictions"] == {"written": 0, "unchanged": 340, "notWritten": 0}
    assert predictions(query) == before


def test_a_new_result_rewrites_only_the_matches_of_those_teams(seeded, connect, query):
    run_elo(connect)
    before, before_history = predictions(query), history(query)
    first_open = min(open_future_ids(query))
    home, away = seeded[first_open]
    query("UPDATE matches SET status = 'FINISHED', home_score = 3, away_score = 0, kickoff_at = :k WHERE match_id = :m",
          k=NOW - timedelta(minutes=1), m=first_open)
    result = run_elo(connect)
    after = predictions(query)
    changed = {m for m in after if after[m] != before.get(m)}
    involved = {m for m, (h, a) in seeded.items() if m in after and m != first_open and {h, a} & {home, away}}
    assert changed == involved and result["predictions"]["written"] == len(involved)
    # 이력: 예전 행은 그대로 남고, 바뀐 경기만 새 predicted_at의 행이 하나씩 더해진다
    after_history = history(query)
    added = set(after_history) - set(before_history)
    assert set(before_history) <= set(after_history) and sorted(m for m, _ in added) == sorted(involved)
    assert missing_history(query) == 0


def test_promoted_teams_start_from_the_same_elo(query, connect):
    seed_history(query)
    matches = seed_matches(query, finished=0)
    run_elo(connect)
    rows = predictions(query)
    first = {}
    for mid in sorted(matches):
        home, away = matches[mid]
        features = rows[mid][4]
        features = json.loads(features) if isinstance(features, str) else features
        first.setdefault(home, features["eloHome"])
        first.setdefault(away, features["eloAway"])
    promoted = {first[t] for t in data.PROMOTED_2026}
    assert len(promoted) == 1
    assert promoted.pop() not in {first[t] for t in first if t not in data.PROMOTED_2026}


# team_elo

def test_team_elo_is_the_rating_after_the_matches_of_that_uk_date(seeded, connect, query):
    run_elo(connect)
    home, away = seeded[1000]                     # BST_KICKOFF = 영국 8월 16일
    ids = team_ids(query)
    rows = query("SELECT team_id, rating_date, elo FROM team_elo WHERE team_id IN (:h, :a) AND rating_date "
                 "BETWEEN '2026-08-15' AND '2026-08-16' ORDER BY team_id", h=ids[home], a=ids[away])
    assert [r[1] for r in rows] == [date(2026, 8, 16)] * 2
    con = connect()
    try:
        inputs = elo_baseline.read_inputs(con, 2011)
    finally:
        con.close()
    post = elo.run_elo(inputs.games, 30, 60, 1500).post[1000]
    expected = {ids[home]: post[0], ids[away]: post[1]}
    assert {r[0]: r[2] for r in rows} == {t: Decimal(v).quantize(Decimal("0.01")) for t, v in expected.items()}
    # teams에 없는 팀(과거 표의 강등팀)은 행이 없고, teams 팀은 2011년부터 이력이 있다
    assert query("SELECT count(*) FROM team_elo WHERE team_id NOT IN (SELECT team_id FROM teams)")[0][0] == 0
    assert query("SELECT min(rating_date) FROM team_elo")[0][0].year == 2011


# 멈추는 경우

def test_a_current_team_without_fduk_name_fails_and_writes_nothing(seeded, connect, query, caplog):
    query("UPDATE teams SET fduk_name = NULL WHERE team_id = 57")
    try:
        with caplog.at_level(logging.INFO):
            result = run_elo(connect)
    finally:
        query("UPDATE teams SET fduk_name = 'Arsenal' WHERE team_id = 57")
    assert result["status"] == "failed" and "fduk_name is empty for team_id [57]" in result["error"]
    assert predictions(query) == {} and query("SELECT count(*) FROM team_elo")[0][0] == 0
    assert elo_runs(query) == [["failed", 0, "manual"]]
    assert [r.levelname for r in caplog.records if "elo_baseline failed" in r.getMessage()] == ["ERROR"]


def test_an_incomplete_past_season_fails(seeded, connect, query):
    query("DELETE FROM fduk_results WHERE ctid IN (SELECT ctid FROM fduk_results WHERE season = 2019 LIMIT 1)")
    result = run_elo(connect)
    assert result["status"] == "failed" and "season(s) [2019] do not have 380" in result["error"]


def test_an_empty_past_table_fails(query, connect):
    seed_matches(query)
    result = run_elo(connect)
    assert result["status"] == "failed" and "load football-data-uk-history first" in result["error"]


def test_a_name_that_differs_between_the_sources_fails(seeded, connect, query):
    # teams.fduk_name이 과거 표의 표기와 다르면 그 팀이 2026 승격팀처럼 보인다 → 새 팀 4
    query("UPDATE teams SET fduk_name = 'Manchester United' WHERE team_id = 66")
    try:
        result = run_elo(connect)
    finally:
        query("UPDATE teams SET fduk_name = 'Man United' WHERE team_id = 66")
    assert result["status"] == "failed" and "season 2026: 4 team(s)" in result["error"]


def test_missing_coefficients_fail(seeded, connect, query, monkeypatch, tmp_path):
    monkeypatch.setattr(elo, "COEFFICIENTS_FILE", tmp_path / "elo_baseline_v1.json")
    result = run_elo(connect)
    assert result["status"] == "failed" and "coefficients file missing" in result["error"]


def test_elo_event_takes_no_other_fields(connect):
    with pytest.raises(loader.LoadError, match="Unknown elo event field"):
        loader.handler({"mode": "elo", "days": 1}, None, connect=connect)


# Elo가 실패해도 적재는 남는다

def test_a_failing_elo_keeps_the_load(seeded, store, connect, query, monkeypatch, caplog):
    def boom(inputs, coef):
        raise RuntimeError("elo exploded")

    monkeypatch.setattr(elo_baseline, "compute", boom)
    query("TRUNCATE matches CASCADE")
    key = storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"), NOW)
    with caplog.at_level(logging.INFO):
        result = loader.handler({"source": "football-data-matches", "key": key}, None, store=store, connect=connect)
    assert result["status"] == "success" and result["upserted"] > 0
    assert result["elo"]["status"] == "failed" and "elo exploded" in result["elo"]["error"]
    assert query("SELECT count(*) FROM matches")[0][0] == result["upserted"]
    statuses = query("SELECT source, status FROM collection_runs ORDER BY run_id")
    assert statuses == [["collect-football-data", "success"], ["elo-baseline", "failed"]]
    assert predictions(query) == {}
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("elo_baseline failed" in m and "elo exploded" in m for m in errors)


def test_a_state_check_that_raises_keeps_the_load(seeded, store, connect, query, monkeypatch, caplog):
    # 계산을 시작하기 전(상태 확인)의 예외도 적재 결과를 바꾸지 않는다 (handler.after_load)
    def boom(con):
        raise RuntimeError("state exploded")

    monkeypatch.setattr(elo_baseline, "read_state", boom)
    with caplog.at_level(logging.INFO):
        result = pending(store, connect)
    assert result["status"] == "success"
    assert result["elo"] == {"status": "failed", "error": "RuntimeError: state exploded"}
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert "elo_baseline failed before it started: RuntimeError: state exploded" in errors


# 언제 계산하나

def test_nothing_new_means_no_elo_run(seeded, store, connect, query):
    run_elo(connect)
    result = pending(store, connect)
    assert "elo" not in result and len(elo_runs(query)) == 1


def test_a_results_load_after_the_last_run_triggers_it(seeded, store, connect, query):
    run_elo(connect)
    results_load(query, minutes_ago=-1)          # 마지막 계산보다 늦게 끝난 적재
    result = pending(store, connect)
    assert result["elo"]["status"] == "success" and result["elo"]["trigger"] == "newResults"


def test_a_missing_prediction_triggers_it(seeded, store, connect, query):
    run_elo(connect)
    query("DELETE FROM predictions WHERE match_id = (SELECT min(match_id) FROM predictions)")
    result = pending(store, connect)
    assert result["elo"]["trigger"] == "missingPredictions" and result["elo"]["predictions"]["written"] == 1


def test_too_little_lambda_time_defers_to_the_next_run(seeded, store, connect, query, caplog):
    with caplog.at_level(logging.WARNING):
        first = pending(store, connect, LambdaContext(30))
    assert first["elo"] == {"status": "skipped", "reason": "timeLeft"} and elo_runs(query) == []
    assert any("elo_baseline not started" in r.getMessage() for r in caplog.records)
    assert pending(store, connect)["elo"]["status"] == "success"


# 실패 반복 억제 (1-4의 3)

def test_a_recent_failure_without_new_results_is_not_retried(seeded, store, connect, query, caplog):
    add_run(query, "elo-baseline", "failed", 10)
    with caplog.at_level(logging.INFO):
        result = pending(store, connect)
    assert result["elo"] == {"status": "skipped", "reason": "recentFailure"}
    assert elo_runs(query) == [["failed", 0, "test"]]
    assert not [r for r in caplog.records if r.levelno == logging.ERROR]


def test_a_failure_older_than_an_hour_is_retried(seeded, store, connect, query):
    add_run(query, "elo-baseline", "failed", 61)
    assert pending(store, connect)["elo"]["status"] == "success"


def test_new_results_after_a_recent_failure_retry_at_once(seeded, store, connect, query):
    add_run(query, "elo-baseline", "failed", 10)
    results_load(query, minutes_ago=5)
    result = pending(store, connect)
    assert result["elo"]["status"] == "success" and result["elo"]["trigger"] == "newResults"


def test_manual_mode_ignores_a_recent_failure(seeded, connect, query):
    add_run(query, "elo-baseline", "failed", 10)
    assert run_elo(connect)["status"] == "success"


@pytest.mark.parametrize(("minutes_ago", "reason"), [(20, "recentFailure"), (5, "inProgress")],
                         ids=["stale-running-counts-as-failed", "recent-running-is-in-progress"])
def test_running_rows(seeded, store, connect, query, minutes_ago, reason):
    add_run(query, "elo-baseline", "running", minutes_ago)
    assert pending(store, connect)["elo"] == {"status": "skipped", "reason": reason}


def test_decide_without_any_runs():
    state = elo_baseline.State(None, None, None, missing=False)
    assert elo_baseline.decide(state) == (None, None)
    assert elo_baseline.decide(elo_baseline.State(None, None, None, missing=True)) == ("missingPredictions", None)
