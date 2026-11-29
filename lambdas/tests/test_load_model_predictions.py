"""팀원 모델 예측 CSV(model-predictions) → prediction_history, predictions (load_to_rds/model_predictions.py, 9-a).

픽스처 tests/fixtures/model/predictions_20261120T010203Z.csv는 팀원 predictions.csv 열 순서에 요청한 팀 ID 두 열을
붙인 합성 파일이다(경기·팀 ID는 실제 26/27 팀, 확률·피처는 가짜). 파싱 검사는 DB 없이, 적재는 Testcontainers PostgreSQL.
"""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from common import storage
from conftest import fixture_bytes
from load_to_rds import handler as loader
from load_to_rds import model_predictions as mp
from load_to_rds.base import ParseError

FIXTURE = "model/predictions_20261120T010203Z.csv"
T1 = datetime(2026, 11, 20, 1, 2, 3, tzinfo=timezone.utc)
MCI_FUL, ARS_CHE, LIV_SUN = 700001, 700002, 700003
MATCHES = {   # match_id: (킥오프, 홈 team_id, 원정 team_id, API-Football fixture_id)
    MCI_FUL: (datetime(2026, 11, 21, 12, 30, tzinfo=timezone.utc), 65, 63, 1557471),
    ARS_CHE: (datetime(2026, 11, 22, 16, 30, tzinfo=timezone.utc), 57, 61, 1557472),
    LIV_SUN: (datetime(2026, 11, 23, 20, 0, tzinfo=timezone.utc), 64, 71, 1557473),
}
FEATURE_KEYS = {"xgHome", "xgAway", "likelyScore", "pOver25", "eloHome", "eloAway", "attHome", "dfnHome", "attAway",
                "dfnAway"}


def fixture_text():
    return fixture_bytes(FIXTURE).decode("utf-8").replace("\r\n", "\n")   # 체크아웃 줄바꿈과 관계없게


def with_time(text, when):
    """같은 파일을 다른 계산 시각으로 (predicted_at 열을 바꾼다)."""
    return text.replace("2026-11-20T01:02:03Z", when.strftime("%Y-%m-%dT%H:%M:%SZ"))


def with_probs(text, fixture_id, probs):
    lines = text.splitlines()
    head = lines[0].split(",")
    out = [lines[0]]
    for line in lines[1:]:
        cells = line.split(",")
        if cells[head.index("fixture_id")] == str(fixture_id):
            for name, value in zip(("p_home", "p_draw", "p_away"), probs):
                cells[head.index(name)] = value
        out.append(",".join(cells))
    return "\n".join(out) + "\n"


def as_match_ids(text):
    """같은 파일을 예측 배치 Lambda(MODEL_SOURCE=rds) 모양으로: fixture_id 열 대신 우리 match_id (9-b)."""
    text = text.replace(",fixture_id,", ",match_id,", 1)
    for match_id, (*_, fixture_id) in MATCHES.items():
        text = text.replace(f",{fixture_id},", f",{match_id},")
    return text


def parse(text, key="raw/model-predictions/2026-11-20/010203.csv"):
    return mp.parse({"key": key, "text": text})


@pytest.fixture
def seeded(query):
    for match_id, (kickoff, home, away, _) in MATCHES.items():
        query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
              "VALUES (:m, 2026, 12, :k, :h, :a, 'TIMED')", m=match_id, k=kickoff, h=home, a=away)
    return MATCHES


def load(store, connect, text, when=None):
    """원본 키의 분은 predicted_at의 분 (업로드 도구와 같다)."""
    when = when or T1
    key = storage.save_raw_bytes(store, mp.SOURCE, text.encode("utf-8"), "csv", when)
    return loader.handler({"source": mp.SOURCE, "key": key}, None, store=store, connect=connect)


def history(query):
    return {(r[0], r[1]): tuple(r[2:]) for r in query(
        "SELECT match_id, predicted_at, p_home, p_draw, p_away, features, fixture_id, source_key "
        "FROM prediction_history WHERE model_version = 'xg-poisson-v1' ORDER BY 1, 2")}


def display(query):
    return {r[0]: tuple(r[1:]) for r in query(
        "SELECT match_id, predicted_at, p_home, p_draw, p_away, features FROM predictions "
        "WHERE model_version = 'xg-poisson-v1' ORDER BY 1")}


def tables(query):
    """실패한 적재 뒤에도 그대로여야 하는 네 테이블 (loaded_at 제외)."""
    return (query("SELECT * FROM matches ORDER BY match_id"),
            query("SELECT * FROM predictions ORDER BY match_id, model_version"),
            query("SELECT match_id, model_version, predicted_at, p_home, p_draw, p_away, features, fixture_id, source_key "
                  "FROM prediction_history ORDER BY 1, 2, 3"),
            query("SELECT kind, model_version, generated_at, payload FROM model_results ORDER BY 1, 2, 3"))


def runs(query):
    return query("SELECT source, status, item_count FROM collection_runs ORDER BY run_id")


# 파싱 (DB 없음)

def test_the_fixture_file_parses_into_rows_with_camel_case_features():
    rows = parse(fixture_text())
    assert len(rows) == 3 and rows.model_version == "xg-poisson-v1" and rows.predicted_at == T1
    assert rows.ignored_columns == []
    first = rows[0]
    assert (first.fixture_id, first.season, first.api_home, first.api_away) == (1557471, 2026, 50, 36)
    assert (first.p_home, first.p_draw, first.p_away) == (Decimal("0.6123"), Decimal("0.2235"), Decimal("0.1642"))
    features = json.loads(first.features)
    assert set(features) == FEATURE_KEYS
    assert features["eloHome"] == 1793.2 and features["likelyScore"] == "2-0" and features["xgHome"] == 2.1034567890123
    assert not any(k.startswith("odds") for k in features)


def test_bom_crlf_old_files_and_unknown_columns(store):
    # 11-19 이력 사본처럼 feature 열이 없는 파일: 키는 모두 null. BOM은 read_csv가 벗긴다
    text = ("predicted_at,model_version,fixture_id,kickoff_utc,p_home,p_draw,p_away,home_apifootball_id,"
            "away_apifootball_id,new_column\r\n"
            "2026-11-19T01:00:00Z,xg-poisson-v1,1557471.0,2026-11-21T12:30:00Z,0.5,0.3,0.2,50,36,x\r\n")
    key = storage.save_raw_bytes(store, mp.SOURCE, ("﻿" + text).encode("utf-8"), "csv",
                                 datetime(2026, 11, 19, 1, 0, tzinfo=timezone.utc))
    rows = mp.parse(mp.read_csv(store, key))
    assert rows[0].fixture_id == 1557471 and rows.ignored_columns == ["new_column"]
    assert json.loads(rows[0].features) == dict.fromkeys(FEATURE_KEYS)


def test_an_empty_feature_cell_is_null():
    text = fixture_text().replace(",2-0,0.5512345678901,", ",,0.5512345678901,")
    assert json.loads(parse(text)[0].features)["likelyScore"] is None


@pytest.mark.parametrize(("change", "message"), [
    (lambda t: t.replace("predicted_at,", "computed_at,", 1), "missing columns"),
    (lambda t: t.replace(",home_apifootball_id,away_apifootball_id", ",home_id,away_id", 1), "missing columns"),
    (lambda t: t.replace("2026-11-20T01:02:03Z", "2026-11-20T02:00:00Z", 1), "same predicted_at"),
    (lambda t: t.replace("xg-poisson-v1", "xg-poisson-v9"), "unknown model_version"),
    (lambda t: with_probs(t, 1557471, ("0.5", "0.3", "0.3")), "do not sum to 1"),
    (lambda t: with_probs(t, 1557471, ("nan", "0.3", "0.3")), "finite number"),
    (lambda t: with_probs(t, 1557471, ("", "0.3", "0.3")), "must be a number"),
    (lambda t: with_probs(t, 1557471, ("1.2", "-0.1", "-0.1")), "between 0 and 1"),
    (lambda t: t.replace(",40,746", ",50,36"), "the same match appears twice"),
    (lambda t: t.replace("1557473", "1557471"), "the same match appears twice"),
    (lambda t: t.replace(",50,36", ",50,50"), "the same team"),
    (lambda t: t.replace("2026-11-21T12:30:00Z", "2026-11-21T12:30:00"), "has no time zone"),
    (lambda t: t.replace(",1793.2,", ",high,"), "must be a number"),
    (lambda t: t.splitlines()[0] + "\n", "no prediction rows"),
], ids=["no-predicted_at", "old-team-columns", "two-times", "unknown-version", "bad-sum", "nan", "empty-prob",
        "out-of-range", "duplicate-pair", "duplicate-fixture", "same-team", "naive-kickoff", "bad-feature", "no-rows"])
def test_bad_files_fail_in_parse(change, message):
    with pytest.raises(ParseError, match=message):
        parse(change(fixture_text()))


def test_a_match_id_file_parses_with_our_match_ids():
    rows = parse(as_match_ids(fixture_text()))
    assert rows.key_column == "match_id" and rows.ignored_columns == []
    assert [(r.match_id, r.fixture_id) for r in rows] == [(MCI_FUL, None), (ARS_CHE, None), (LIV_SUN, None)]
    assert parse(fixture_text()).key_column == "fixture_id" and parse(fixture_text())[0].match_id is None


def both_keys(text):
    text = text.replace(",fixture_id,", ",fixture_id,match_id,", 1)
    for match_id, (*_, fixture_id) in MATCHES.items():
        text = text.replace(f",{fixture_id},", f",{fixture_id},{match_id},")
    return text


@pytest.mark.parametrize(("change", "message"), [
    (lambda t: t.replace(",fixture_id,", ",fixture,", 1), "exactly one match key column.*got none"),
    (both_keys, r"exactly one match key column.*\['fixture_id', 'match_id'\]"),
    (lambda t: as_match_ids(t).replace(",700003,", ",700001,"), "the same match appears twice"),
    (lambda t: as_match_ids(t).replace(",700003,", ",abc,"), "match_id must be an integer"),
], ids=["no-key", "both-keys", "duplicate-match-id", "bad-match-id"])
def test_bad_match_keys_fail_in_parse(change, message):
    with pytest.raises(ParseError, match=message):
        parse(change(fixture_text()))


def test_a_season_column_must_match_the_kickoff():
    text = fixture_text().replace("predicted_at,", "season,predicted_at,", 1)
    lines = text.splitlines()
    good = "\n".join([lines[0]] + ["2026," + line for line in lines[1:]]) + "\n"
    assert len(parse(good)) == 3
    with pytest.raises(ParseError, match="does not match kickoff_utc"):
        parse("\n".join([lines[0]] + ["2025," + line for line in lines[1:]]) + "\n")


# 적재

def test_a_file_writes_history_and_display_rows(seeded, store, connect, query):
    result = load(store, connect, fixture_text())
    assert result["status"] == "success" and result["collector"] == "model-batch" and result["upserted"] == 3
    assert result["history"] == {"inserted": 3, "unchanged": 0} and result["predictions"] == {"written": 3}
    rows = history(query)
    assert set(rows) == {(m, T1) for m in MATCHES}
    assert {m: (r[4], r[5]) for (m, _), r in rows.items()} == {
        m: (MATCHES[m][3], "raw/model-predictions/2026-11-20/010203.csv") for m in MATCHES}
    shown = display(query)
    assert shown[MCI_FUL][:4] == (T1, Decimal("0.6123"), Decimal("0.2235"), Decimal("0.1642"))
    assert set(shown[MCI_FUL][4]) == FEATURE_KEYS
    assert runs(query) == [["model-batch", "success", 3]]


def test_a_match_id_file_writes_history_without_fixture_ids(seeded, store, connect, query):
    query("UPDATE matches SET apifootball_fixture_id = 999 WHERE match_id = :m", m=MCI_FUL)
    result = load(store, connect, as_match_ids(fixture_text()))
    # fixture_id가 없으니 fixtureIdMismatch도 없다 (matches의 API-Football ID와 비교할 값이 없음)
    assert result["status"] == "success" and result["warnings"] == {} and result["upserted"] == 3
    assert {m: r[4] for (m, _), r in history(query).items()} == dict.fromkeys(MATCHES)
    assert display(query)[MCI_FUL][:4] == (T1, Decimal("0.6123"), Decimal("0.2235"), Decimal("0.1642"))
    assert runs(query) == [["model-batch", "success", 3]]


def test_a_match_id_that_is_not_the_team_pair_fails_the_whole_file(seeded, store, connect, query):
    lines = as_match_ids(fixture_text()).splitlines()
    lines[2] = lines[2].replace(",700002,", ",700003,")       # 아스널-첼시 줄에 리버풀-선덜랜드 경기 ID
    lines[3] = lines[3].replace(",700003,", ",700002,")
    before = tables(query)
    with pytest.raises(ParseError, match=r"match_id is not the match of its season and team pair.*700003 -> 700002"):
        load(store, connect, "\n".join(lines) + "\n")
    assert tables(query) == before and runs(query) == [["model-batch", "failed", 0]]


def test_matching_uses_the_team_pair_even_without_a_fixture_id(seeded, store, connect, query):
    assert query("SELECT count(*) FROM matches WHERE apifootball_fixture_id IS NOT NULL")[0][0] == 0
    load(store, connect, fixture_text())
    assert set(display(query)) == set(MATCHES)
    assert query("SELECT count(*) FROM matches WHERE apifootball_fixture_id IS NOT NULL")[0][0] == 0   # matches는 안 고친다


@pytest.mark.parametrize(("setup", "message"), [
    (lambda q: None, "are not in teams.apifootball_id"),
    (lambda q: q("DELETE FROM matches WHERE match_id = :m", m=LIV_SUN), "no match for line"),
    (lambda q: q("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status) "
                 "VALUES (700009, 2026, 30, now(), 65, 63, 'TIMED')"), "more than one match"),
], ids=["unknown-team", "no-match", "two-matches"])
def test_mapping_failures_fail_the_whole_file_and_change_nothing(seeded, store, connect, query, setup, message):
    text = fixture_text().replace(",40,746", ",40,99999") if "teams" in message else fixture_text()
    setup(query)
    before = tables(query)
    with pytest.raises(ParseError, match=message):
        load(store, connect, text)
    assert tables(query) == before
    assert runs(query) == [["model-batch", "failed", 0]]


def test_rows_computed_after_kickoff_are_not_written(seeded, store, connect, query):
    # 경기 1: 킥오프가 계산 시각보다 이름, 경기 2: 킥오프 = 계산 시각 (경계도 '킥오프 뒤'). CSV 킥오프도 같게 둔다
    query("UPDATE matches SET kickoff_at = :k, status = 'FINISHED' WHERE match_id = :m", k=T1 - timedelta(hours=1),
          m=MCI_FUL)
    query("UPDATE matches SET kickoff_at = :k WHERE match_id = :m", k=T1, m=ARS_CHE)
    text = (fixture_text().replace("2026-11-21T12:30:00Z", "2026-11-20T00:02:03Z")
            .replace("1557472,2026-11-22T16:30:00Z", "1557472,2026-11-20T01:02:03Z"))
    result = load(store, connect, text)
    assert result["status"] == "success" and result["skippedBy"] == {"afterKickoff": 2} and result["warnings"] == {}
    assert set(display(query)) == {LIV_SUN} and {m for m, _ in history(query)} == {LIV_SUN}
    # 킥오프가 DB와 다르게 적힌 줄이면 경고(partial)이고, 규칙은 DB 킥오프로 판단한다
    query("UPDATE matches SET kickoff_at = :k WHERE match_id = :m", k=T1 - timedelta(minutes=5), m=LIV_SUN)
    later = T1 + timedelta(hours=1)
    second = load(store, connect, with_time(fixture_text(), later), later)
    assert second["status"] == "partial" and second["skippedBy"] == {"afterKickoff": 3}
    assert second["warnings"] == {"kickoffDiffers": 3}


def test_a_late_file_computed_before_kickoff_counts_even_after_the_match(seeded, store, connect, query):
    load(store, connect, fixture_text())
    later = T1 + timedelta(hours=20)                 # 킥오프(11-21 12:30) 전 계산, 경기가 끝난 뒤에 적재
    query("UPDATE matches SET status = 'FINISHED', home_score = 2, away_score = 0 WHERE match_id = :m", m=MCI_FUL)
    load(store, connect, with_probs(with_time(fixture_text(), later), 1557471, ("0.5", "0.3", "0.2")), later)
    assert display(query)[MCI_FUL][:4] == (later, Decimal("0.5000"), Decimal("0.3000"), Decimal("0.2000"))


def test_an_older_late_file_only_adds_history(seeded, store, connect, query):
    load(store, connect, fixture_text())
    before = display(query)
    older = T1 - timedelta(days=1)
    result = load(store, connect, with_probs(with_time(fixture_text(), older), 1557471, ("0.5", "0.3", "0.2")), older)
    assert result["history"] == {"inserted": 3, "unchanged": 0} and result["predictions"] == {"written": 0}
    assert display(query) == before and len(history(query)) == 6


def test_the_same_file_twice_gives_the_same_tables(seeded, store, connect, query):
    load(store, connect, fixture_text())
    before = tables(query)
    key = "raw/model-predictions/2026-11-20/010203.csv"
    second = loader.handler({"source": mp.SOURCE, "key": key}, None, store=store, connect=connect)
    assert second["status"] == "success" and second["upserted"] == 0
    assert second["history"] == {"inserted": 0, "unchanged": 3} and second["predictions"] == {"written": 0}
    assert tables(query) == before


def test_load_order_does_not_matter(seeded, store, connect, query):
    a, b = fixture_text(), with_probs(with_time(fixture_text(), T1 + timedelta(hours=6)), 1557472, ("0.4", "0.3", "0.3"))
    load(store, connect, a)
    load(store, connect, b, T1 + timedelta(hours=6))
    first = tables(query)
    query("TRUNCATE prediction_history")
    query("DELETE FROM predictions")
    other = storage.LocalStorage(store.root / "other")
    load(other, connect, b, T1 + timedelta(hours=6))
    load(other, connect, a)
    assert tables(query)[:3] == first[:3]


def test_a_kickoff_moved_earlier_falls_back_to_the_earlier_valid_row(seeded, store, connect, query):
    later = T1 + timedelta(hours=20)
    load(store, connect, fixture_text())
    load(store, connect, with_probs(with_time(fixture_text(), later), 1557471, ("0.5", "0.3", "0.2")), later)
    assert display(query)[MCI_FUL][0] == later
    # 킥오프가 두 계산 사이로 바뀌었다 (경기는 시작해서 팀원 파일에는 다시 나오지 않는다)
    query("UPDATE matches SET kickoff_at = :k WHERE match_id = :m", k=T1 + timedelta(hours=10), m=MCI_FUL)
    third = T1 + timedelta(days=2)
    without_mci = fixture_text().replace(fixture_text().splitlines()[1] + "\n", "")   # MCI_FUL 줄이 없는 다음 배치
    load(store, connect, with_time(without_mci, third), third)
    assert display(query)[MCI_FUL][:2] == (T1, Decimal("0.6123"))


def test_different_values_for_a_stored_computation_fail(seeded, store, connect, query):
    # 키가 predicted_at(초까지)과 같아 정상 경로로는 생기지 않는다(같은 키에 다른 바이트는 업로드 conflict).
    # 그래도 이력에 같은 계산 시각의 다른 값이 있으면 덮지 않고 파일 전체가 실패한다
    query("INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away) "
          "VALUES (:m, 'xg-poisson-v1', :t, 0.4, 0.3, 0.3)", m=ARS_CHE, t=T1)
    before = tables(query)
    with pytest.raises(ParseError, match=r"already holds different values for match\(es\) \[700002\]"):
        load(store, connect, fixture_text())
    assert tables(query) == before


@pytest.mark.parametrize("seconds", [0, 4])
def test_predicted_at_must_be_the_key_time(seconds):
    key = storage.raw_key(mp.SOURCE, T1.replace(second=seconds), "csv")
    with pytest.raises(ParseError, match="predicted_at 2026-11-20T01:02:03\\+00:00 does not match the file time"):
        parse(fixture_text(), key)


def test_a_fixture_id_or_kickoff_that_differs_is_a_warning(seeded, store, connect, query):
    query("UPDATE matches SET apifootball_fixture_id = 999 WHERE match_id = :m", m=MCI_FUL)
    query("UPDATE matches SET kickoff_at = kickoff_at + interval '15 minutes' WHERE match_id = :m", m=ARS_CHE)
    result = load(store, connect, fixture_text())
    assert result["status"] == "partial" and result["warnings"] == {"kickoffDiffers": 1, "fixtureIdMismatch": 1}
    assert set(display(query)) == set(MATCHES)
    assert query("SELECT apifootball_fixture_id FROM matches WHERE match_id = :m", m=MCI_FUL) == [[999]]


def test_elo_rows_are_left_alone(seeded, store, connect, query):
    query("INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features) "
          "VALUES (:m, 'elo-baseline-v1', 0.5, 0.3, 0.2, :t, '{\"eloHome\": 1}')", m=MCI_FUL, t=T1 - timedelta(days=1))
    before = query("SELECT * FROM predictions WHERE model_version = 'elo-baseline-v1'")
    load(store, connect, fixture_text())
    assert query("SELECT * FROM predictions WHERE model_version = 'elo-baseline-v1'") == before


def test_every_display_row_has_its_history_row(seeded, store, connect, query):
    load(store, connect, fixture_text())
    load(store, connect, with_time(fixture_text(), T1 + timedelta(hours=3)), T1 + timedelta(hours=3))
    assert query("SELECT count(*) FROM predictions p WHERE NOT EXISTS (SELECT 1 FROM prediction_history h "
                 "WHERE (h.match_id, h.model_version, h.predicted_at) = (p.match_id, p.model_version, p.predicted_at) "
                 "AND (h.p_home, h.p_draw, h.p_away, h.features) IS NOT DISTINCT FROM "
                 "(p.p_home, p.p_draw, p.p_away, p.features))")[0][0] == 0


def test_pending_loads_every_model_prediction_key(seeded, store, connect, query):
    storage.save_raw_bytes(store, mp.SOURCE, fixture_text().encode(), "csv", T1)
    later = T1 + timedelta(hours=6)
    storage.save_raw_bytes(store, mp.SOURCE, with_time(fixture_text(), later).encode(), "csv", later)
    result = loader.handler({"mode": "pending", "days": 3, "sources": [mp.SOURCE]}, None, store=store,
                            connect=connect, now=T1 + timedelta(days=1))
    assert result["loaded"] == 2 and result["success"] == 2
    assert {r[0] for r in display(query).values()} == {later}
