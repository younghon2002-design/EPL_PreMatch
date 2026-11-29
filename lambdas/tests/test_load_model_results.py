"""팀원 모델 결과 JSON(model-ratings·model-simulation·model-performance) → model_results (load_to_rds/model_results.py, 9-a).

픽스처 tests/fixtures/model/{ratings,simulation,performance}_20261120T010203Z.json은 팀원 브랜치 model-outputs의
실제 파일 모양을 줄인 합성 파일이다: 최상위 modelVersion, 팀은 {apifootballId, name}, 경기는 fixtureId,
simulation titleTrend는 [{afterRound, items: [{team, p}]}].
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
KEY_TIME = T1                                     # model-* 키는 초까지 (파일 이름의 계산 시각 그대로)
ARS = {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널",
       "crestUrl": "https://crests.football-data.org/57.png"}
MCI = {"id": 65, "name": "Manchester City FC", "shortName": "Man City", "tla": "MCI", "nameKo": "맨체스터 시티",
       "crestUrl": "https://crests.football-data.org/65.png"}
OURS = {42: ARS, 50: MCI}                         # 팀원 파일의 apifootballId → 우리 팀 요약 (V2 시드)


def ours(node):
    """팀원 형식 팀 객체를 모두 우리 요약으로 바꾼 사본 (적재가 저장해야 하는 모양)."""
    if isinstance(node, dict):
        return {k: (OURS[v["apifootballId"]] if k == "team" else ours(v)) for k, v in node.items()}
    if isinstance(node, list):
        return [ours(v) for v in node]
    return node


def fixture(kind):
    return json.loads(fixture_bytes(f"model/{kind}_20261120T010203Z.json").decode("utf-8"))


def key_of(kind, when=T1):
    return storage.raw_key(f"model-{kind}", when)


MATCH_OF = {1557461: 700010, 1557471: 700001, 1557472: 700002}    # matches 픽스처의 fixture → match


def with_match_ids(node):
    """같은 파일을 예측 배치 Lambda(MODEL_SOURCE=rds) 모양으로: fixtureId 대신 우리 matchId (9-b)."""
    if isinstance(node, dict):
        return {("matchId" if k == "fixtureId" else k): (MATCH_OF[v] if k == "fixtureId" else with_match_ids(v))
                for k, v in node.items()}
    if isinstance(node, list):
        return [with_match_ids(v) for v in node]
    return node


def mix_keys(payload):
    match = payload["rounds"]["11"]["matches"][1]
    match["matchId"] = MATCH_OF[match.pop("fixtureId")]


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
    ("performance", lambda p: p.update(basis="live"), "added by the server"),
    ("ratings", lambda p: p.update(basis="replay"), "added by the server"),
    ("performance", lambda p: p.update(generatedAt="2026-11-20T01:02:03Z"), "added by the server"),
    ("ratings", lambda p: p.update(items=[]), "non-empty list"),
    ("simulation", lambda p: p["items"][0].pop("team"), "non-empty list"),
    ("ratings", lambda p: p["items"][0]["team"].pop("apifootballId"), "integer apifootballId"),
    ("ratings", lambda p: p["items"][0].update(team={"id": 57, "name": "Arsenal FC"}), "integer apifootballId"),
    ("ratings", lambda p: p["items"][0]["team"].update(apifootballId="42"), "integer apifootballId"),
    ("simulation", lambda p: p["keyMatch"].update(team="ARS"), "integer apifootballId"),
    ("simulation", lambda p: p["titleTrend"][1]["items"][0]["team"].pop("apifootballId"), "integer apifootballId"),
    ("simulation", lambda p: p.update(titleTrend=[{"afterRound": 10, "title": {"ARS": 0.75}}]),
     r"titleTrend\[0\] must be"),
    ("simulation", lambda p: p["titleTrend"][0].update(items=[]), r"titleTrend\[0\] must be"),
    ("simulation", lambda p: p["titleTrend"][1]["items"][0].pop("p"), r"titleTrend\[1\] must be"),
    ("simulation", lambda p: p.pop("titleTrend"), "titleTrend must be a list"),
    ("simulation", lambda p: p["keyMatch"].update(matchId=700002), "has both fixtureId and matchId"),
    ("performance", mix_keys, "mixes fixtureId"),
    ("performance", lambda p: p["rounds"]["11"]["matches"][0].update(fixtureId="1557461"), "must be an integer"),
], ids=["no-version", "baseline-version", "generatedAt", "basis-live", "basis-on-ratings", "generatedAt-on-performance",
        "empty-items", "item-without-team",
        "team-without-apifootballId", "old-team-with-our-id", "string-apifootballId", "team-not-object",
        "trend-team-without-apifootballId", "old-title-trend", "trend-without-items", "trend-item-without-p",
        "no-title-trend", "both-keys", "mixed-keys", "string-fixtureId"])
def test_bad_files_fail_in_parse(kind, change, message):
    payload = fixture(kind)
    change(payload)
    with pytest.raises(ParseError, match=message):
        parse(kind, payload)


@pytest.mark.parametrize("kind", ["simulation", "performance"])
def test_a_match_id_file_parses(kind):
    [result] = parse(kind, with_match_ids(fixture(kind)))
    assert result.match_key == "matchId" and parse(kind, fixture(kind))[0].match_key == "fixtureId"
    assert parse("ratings", fixture("ratings"))[0].match_key is None


def test_a_string_match_id_fails():
    payload = with_match_ids(fixture("simulation"))
    payload["keyMatch"]["matchId"] = "700002"
    with pytest.raises(ParseError, match=r"keyMatch\.matchId must be an integer"):
        parse("simulation", payload)


def test_performance_may_say_it_is_a_replay():
    payload = fixture("performance")
    assert payload["basis"] == "replay"                           # 팀원 파일처럼
    [result] = parse("performance", payload)
    assert result.payload["basis"] == "replay"
    del payload["basis"]
    parse("performance", payload)                                 # 없어도 된다 (응답 값은 서버가 정한다)


def test_a_top_level_list_fails():
    with pytest.raises(ParseError, match="must be an object"):
        parse("ratings", [fixture("ratings")])


# 적재

def test_ratings_are_stored_with_our_team_objects(store, connect, query):
    payload = fixture("ratings")
    result = load(store, connect, "ratings", payload)
    assert result["status"] == "success" and result["collector"] == "model-batch" and result["upserted"] == 1
    assert (result["kind"], result["generatedAt"]) == ("ratings", KEY_TIME.isoformat())
    assert result["warnings"] == {} and result["teams"] == 2      # 바꾸는 것이 정상이라 경고가 아니다
    [[version, generated_at, saved, source_key]] = stored(query, "ratings")
    assert (version, generated_at, source_key) == ("xg-poisson-v1", KEY_TIME, key_of("ratings"))
    assert saved == ours(payload)                                 # 팀 객체만 바뀌고 나머지는 그대로
    assert runs(query) == [["model-batch", "success", 1]]


def test_team_objects_at_every_depth_become_our_teams_rows(store, connect, query, matches):
    result = load(store, connect, "simulation", fixture("simulation"))
    assert result["status"] == "success" and result["warnings"] == {}
    saved = stored(query, "simulation")[0][2]
    assert [i["team"] for i in saved["items"]] == [ARS, MCI]
    assert [[i["team"] for i in point["items"]] for point in saved["titleTrend"]] == [[ARS, MCI], [ARS, MCI]]
    assert saved["keyMatch"]["team"] == ARS
    assert result["teams"] == 2 + 4 + 1                           # items, titleTrend 두 라운드 × 2팀, keyMatch


@pytest.mark.parametrize(("place", "path"), [
    (lambda p: p["keyMatch"], r"\$\.keyMatch"),
    (lambda p: p["titleTrend"][1]["items"][1], r"\$\.titleTrend\[1\]\.items\[1\]"),
], ids=["keyMatch", "titleTrend"])
def test_an_unknown_api_football_team_fails_and_stores_nothing(store, connect, query, place, path):
    payload = fixture("simulation")
    place(payload)["team"] = {"apifootballId": 9999, "name": "Somewhere FC"}
    with pytest.raises(ParseError, match=path + r"\.team apifootballId 9999 is not in teams"):
        load(store, connect, "simulation", payload)
    assert stored(query, "simulation") == [] and runs(query) == [["model-batch", "failed", 0]]


def test_fixture_ids_get_our_match_ids(store, connect, query, matches):
    result = load(store, connect, "simulation", fixture("simulation"))
    assert result["status"] == "success" and result["matchIds"] == 1
    assert stored(query, "simulation")[0][2]["keyMatch"] == {**fixture("simulation")["keyMatch"], "team": ARS,
                                                             "matchId": 700002}
    perf = load(store, connect, "performance", fixture("performance"))
    matches_ = stored(query, "performance")[0][2]["rounds"]["11"]["matches"]
    # 끝난 경기는 matches.apifootball_fixture_id로, 예정 경기는 예측 이력의 fixture_id로 찾는다
    assert [(m["fixtureId"], m["matchId"]) for m in matches_] == [(1557461, 700010), (1557471, 700001)]
    assert perf["status"] == "success"


def test_match_ids_get_their_fixture_ids_next_to_them(store, connect, query, matches):
    sim = load(store, connect, "simulation", with_match_ids(fixture("simulation")))
    assert sim["status"] == "success" and sim["warnings"] == {} and sim["matchIds"] == 1
    # 응답 모양이 fixtureId 파일과 같다: 예정 경기라 matches.apifootball_fixture_id가 없으면 fixtureId는 null
    assert stored(query, "simulation")[0][2]["keyMatch"] == {**fixture("simulation")["keyMatch"], "team": ARS,
                                                             "matchId": 700002, "fixtureId": None}
    load(store, connect, "performance", with_match_ids(fixture("performance")))
    matches_ = stored(query, "performance")[0][2]["rounds"]["11"]["matches"]
    assert [(m["fixtureId"], m["matchId"]) for m in matches_] == [(1557461, 700010), (None, 700001)]


def test_an_unknown_match_id_fails_and_stores_nothing(store, connect, query, matches):
    payload = with_match_ids(fixture("performance"))
    payload["rounds"]["11"]["matches"][1]["matchId"] = 799999
    with pytest.raises(ParseError, match=r"matchId\(s\) \[799999\] are not in matches"):
        load(store, connect, "performance", payload)
    assert stored(query, "performance") == [] and runs(query) == [["model-batch", "failed", 0]]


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
        assert again["upserted"] == 1 and again["warnings"] == {}   # 같은 원본이어도 우리 teams 값을 다시 넣는다
        assert stored(query, "ratings")[0][2]["items"][0]["team"]["nameKo"] == "아스날"
    finally:
        query("UPDATE teams SET name_ko = '아스널' WHERE team_id = 57")


def test_pending_loads_only_the_newest_result_of_each_kind(store, connect, query, matches):
    older, newer = T1, T1 + timedelta(hours=6)
    storage.save_raw(store, "model-ratings", fixture("ratings"), older)
    newest = copy.deepcopy(fixture("ratings"))
    newest["asOf"] = "2026-11-20T07:02:03Z"
    storage.save_raw(store, "model-ratings", newest, newer)
    result = loader.handler({"mode": "pending", "days": 2, "sources": ["model-ratings"]}, None, store=store,
                            connect=connect, now=newer)
    assert result["loaded"] == 1
    assert [(r[1], r[2]["asOf"]) for r in stored(query, "ratings")] == [(newer, "2026-11-20T07:02:03Z")]


# asOf = 파일 이름 시각 = 키 시각 (4)

@pytest.mark.parametrize("as_of", ["2026-11-20T01:02:03Z", "2026-11-20T01:02:03+00:00", "2026-11-20T10:02:03+09:00"])
def test_as_of_is_the_key_time(as_of):
    payload = fixture("ratings")
    payload["asOf"] = as_of
    [result] = parse("ratings", payload)
    assert result.generated_at == T1 == datetime.fromisoformat(as_of.replace("Z", "+00:00"))


@pytest.mark.parametrize(("as_of", "message"), [
    ("2026-11-20T01:02:04Z", "does not match the file time 2026-11-20T01:02:03"),
    ("2026-11-20T01:02:00Z", "does not match the file time"),         # 분까지만 같다
    ("2026-11-20T01:02:03.5Z", "does not match the file time"),
    (None, "asOf .* is missing"),
    ("yesterday", "not ISO 8601"),
    ("2026-11-20T01:02:03", "no time zone"),
    (1763600523, "must be an ISO 8601 string"),
], ids=["one-second-off", "minute-only", "fraction", "missing", "not-a-time", "no-zone", "number"])
@pytest.mark.parametrize("kind", ["ratings", "simulation", "performance"])
def test_as_of_must_be_the_file_time(kind, as_of, message):
    payload = fixture(kind)
    if as_of is None:
        del payload["asOf"]
    else:
        payload["asOf"] = as_of
    with pytest.raises(ParseError, match=message):
        parse(kind, payload)
