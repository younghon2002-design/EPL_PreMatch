"""팀원 모델 결과 JSON(model-ratings·model-simulation·model-performance) → model_results (load_to_rds/model_results.py, 9-a).

픽스처 tests/fixtures/model/{ratings,simulation,performance}_20261120T010203Z.json은 팀원 mock(frontend/src/api/mock)
모양을 줄인 합성 파일이다. 요청한 대로 최상위 modelVersion이 있고 경기는 fixtureId로 적었다.
"""

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from common import storage
from conftest import fixture_bytes
from load_to_rds import handler as loader
from load_to_rds import model_results as mr
from load_to_rds.base import ParseError

T1 = datetime(2026, 11, 20, 1, 2, 3, tzinfo=timezone.utc)
KEY_TIME = datetime(2026, 11, 20, 1, 2, tzinfo=timezone.utc)
ARS = {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널",
       "crestUrl": "https://crests.football-data.org/57.png"}


def fixture(kind):
    return json.loads(fixture_bytes(f"model/{kind}_20261120T010203Z.json").decode("utf-8"))


def key_of(kind, when=T1):
    return storage.raw_key(f"model-{kind}", when)


def parse(kind, payload, when=T1):
    return mr.parse({"key": key_of(kind, when), "payload": payload})


def load(store, connect, kind, payload, when=T1):
    key = storage.save_raw(store, f"model-{kind}", payload, when)
    return loader.handler({"source": f"model-{kind}", "key": key}, None, store=store, connect=connect)


def stored(query, kind):
    return query("SELECT model_version, generated_at, payload, source_key FROM model_results WHERE kind = :k "
                 "ORDER BY generated_at", k=kind)


def runs(query):
    return query("SELECT source, status, item_count FROM collection_runs ORDER BY run_id")


@pytest.fixture
def matches(query):
    """성적 파일의 끝난 경기(1557461, fixture id 있음)와 예측 CSV로만 아는 예정 경기(1557471·1557472)."""
    rows = [(700010, datetime(2026, 11, 8, 15, 0, tzinfo=timezone.utc), 57, 61, "FINISHED", 1557461),
            (700001, datetime(2026, 11, 21, 12, 30, tzinfo=timezone.utc), 65, 63, "TIMED", None),
            (700002, datetime(2026, 11, 22, 16, 30, tzinfo=timezone.utc), 57, 61, "TIMED", None)]
    for match_id, kickoff, home, away, status, fixture_id in rows:
        query("INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status, "
              "apifootball_fixture_id) VALUES (:m, 2026, 11, :k, :h, :a, :s, :f)", m=match_id, k=kickoff, h=home,
              a=away, s=status, f=fixture_id)
    for match_id, fixture_id in ((700001, 1557471), (700002, 1557472)):
        query("INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, "
              "fixture_id) VALUES (:m, 'xg-poisson-v1', :t, 0.5, 0.3, 0.2, :f)", m=match_id, t=T1, f=fixture_id)


# 파싱 (DB 없음)

@pytest.mark.parametrize("kind", ["ratings", "simulation", "performance"])
def test_the_fixture_files_parse(kind):
    [result] = parse(kind, fixture(kind))
    assert (result.kind, result.model_version, result.generated_at) == (kind, "xg-poisson-v1", KEY_TIME)


@pytest.mark.parametrize(("kind", "change", "message"), [
    ("ratings", lambda p: p.pop("modelVersion"), "missing or unknown"),
    ("simulation", lambda p: p.update(modelVersion="elo-baseline-v1"), "missing or unknown"),
    ("ratings", lambda p: p.update(generatedAt="2026-11-20T00:00:00Z"), "added by the server"),
    ("performance", lambda p: p.update(basis="replay"), "added by the server"),
    ("ratings", lambda p: p.update(items=[]), "non-empty list"),
    ("simulation", lambda p: p["items"][0].pop("team"), "non-empty list"),
    ("ratings", lambda p: p["items"][0]["team"].pop("id"), "integer id"),
    ("simulation", lambda p: p["keyMatch"].update(team="ARS"), "integer id"),
    ("simulation", lambda p: p["keyMatch"].update(matchId=1557472), "refer to matches by fixtureId"),
    ("performance", lambda p: p["rounds"]["11"]["matches"][0].update(fixtureId="1557461"), "must be an integer"),
], ids=["no-version", "baseline-version", "generatedAt", "basis", "empty-items", "item-without-team", "team-without-id",
        "team-not-object", "matchId", "string-fixtureId"])
def test_bad_files_fail_in_parse(kind, change, message):
    payload = fixture(kind)
    change(payload)
    with pytest.raises(ParseError, match=message):
        parse(kind, payload)


def test_a_top_level_list_fails():
    with pytest.raises(ParseError, match="must be an object"):
        parse("ratings", [fixture("ratings")])


# 적재

def test_ratings_are_stored_as_they_are(store, connect, query):
    payload = fixture("ratings")
    result = load(store, connect, "ratings", payload)
    assert result["status"] == "success" and result["collector"] == "model-batch" and result["upserted"] == 1
    assert (result["kind"], result["generatedAt"]) == ("ratings", KEY_TIME.isoformat())
    [[version, generated_at, saved, source_key]] = stored(query, "ratings")
    assert (version, generated_at, source_key) == ("xg-poisson-v1", KEY_TIME, key_of("ratings"))
    assert saved == payload
    assert runs(query) == [["model-batch", "success", 1]]


def test_team_objects_are_replaced_by_our_teams_rows(store, connect, query):
    payload = fixture("ratings")
    payload["items"][0]["team"] = {"id": 57, "nameKo": "아스날", "extra": 1}        # 틀린 값, 빠진 키, 남는 키
    result = load(store, connect, "ratings", payload)
    assert result["status"] == "partial" and result["warnings"] == {"teamReplaced": 1}
    assert stored(query, "ratings")[0][2]["items"][0]["team"] == ARS


def test_an_unknown_team_id_fails_and_stores_nothing(store, connect, query):
    payload = fixture("simulation")
    payload["keyMatch"]["team"] = {"id": 9999}
    with pytest.raises(ParseError, match=r"\$\.keyMatch\.team id 9999 is not in teams"):
        load(store, connect, "simulation", payload)
    assert stored(query, "simulation") == [] and runs(query) == [["model-batch", "failed", 0]]


def test_title_trend_tlas_must_be_one_team_each(store, connect, query, matches):
    payload = fixture("simulation")
    payload["titleTrend"][1]["title"]["XYZ"] = 0.01
    with pytest.raises(ParseError, match=r"titleTrend\[1\]\.title has TLA\(s\) \['XYZ'\]"):
        load(store, connect, "simulation", payload)
    assert stored(query, "simulation") == []


def test_fixture_ids_get_our_match_ids(store, connect, query, matches):
    result = load(store, connect, "simulation", fixture("simulation"))
    assert result["status"] == "success" and result["matchIds"] == 1
    assert stored(query, "simulation")[0][2]["keyMatch"] == {**fixture("simulation")["keyMatch"], "matchId": 700002}
    perf = load(store, connect, "performance", fixture("performance"))
    matches_ = stored(query, "performance")[0][2]["rounds"]["11"]["matches"]
    # 끝난 경기는 matches.apifootball_fixture_id로, 예정 경기는 예측 이력의 fixture_id로 찾는다
    assert [(m["fixtureId"], m["matchId"]) for m in matches_] == [(1557461, 700010), (1557471, 700001)]
    assert perf["status"] == "success"


def test_an_unknown_or_ambiguous_fixture_is_null_with_a_warning(store, connect, query, matches):
    payload = fixture("performance")
    payload["rounds"]["11"]["matches"].append({"fixtureId": 1550000, "hit": True})
    query("INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, fixture_id) "
          "VALUES (700010, 'xg-poisson-v1', :t, 0.5, 0.3, 0.2, 1557471)", t=T1 - timedelta(days=30))
    result = load(store, connect, "performance", payload)
    assert result["status"] == "partial" and result["warnings"] == {"unknownFixture": 1, "ambiguousFixture": 1}
    ids = [m["matchId"] for m in stored(query, "performance")[0][2]["rounds"]["11"]["matches"]]
    assert ids == [700010, None, None]


def test_the_same_file_twice_changes_nothing(store, connect, query, matches):
    load(store, connect, "simulation", fixture("simulation"))
    before = query("SELECT kind, model_version, generated_at, payload, source_key, loaded_at FROM model_results")
    again = loader.handler({"source": "model-simulation", "key": key_of("simulation")}, None, store=store,
                           connect=connect)
    assert again["status"] == "success" and again["upserted"] == 0
    assert query("SELECT kind, model_version, generated_at, payload, source_key, loaded_at FROM model_results") == before


def test_reloading_after_a_teams_change_refreshes_the_payload(store, connect, query):
    load(store, connect, "ratings", fixture("ratings"))
    query("UPDATE teams SET name_ko = '아스날' WHERE team_id = 57")
    try:
        again = loader.handler({"source": "model-ratings", "key": key_of("ratings")}, None, store=store,
                               connect=connect)
        assert again["upserted"] == 1 and again["warnings"] == {"teamReplaced": 1}   # 원본 파일의 '아스널'이 이제 다르다
        assert stored(query, "ratings")[0][2]["items"][0]["team"]["nameKo"] == "아스날"
    finally:
        query("UPDATE teams SET name_ko = '아스널' WHERE team_id = 57")


def test_pending_loads_only_the_newest_result_of_each_kind(store, connect, query, matches):
    older, newer = T1, T1 + timedelta(hours=6)
    storage.save_raw(store, "model-ratings", fixture("ratings"), older)
    newest = copy.deepcopy(fixture("ratings"))
    newest["asOf"] = "2026-11-20T07:00:00Z"
    storage.save_raw(store, "model-ratings", newest, newer)
    result = loader.handler({"mode": "pending", "days": 2, "sources": ["model-ratings"]}, None, store=store,
                            connect=connect, now=newer)
    assert result["loaded"] == 1
    assert [(r[1], r[2]["asOf"]) for r in stored(query, "ratings")] == [(newer.replace(second=0),
                                                                          "2026-11-20T07:00:00Z")]
