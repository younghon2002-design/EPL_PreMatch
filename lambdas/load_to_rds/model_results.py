"""팀원 모델 결과 JSON(model-ratings·model-simulation·model-performance) → model_results (9-a).

원본 하나 = 팀원 배치가 만든 레이팅·시즌 시뮬레이션·재현 성적 파일 하나(브랜치 model-outputs의 실제 파일 모양.
팀원 README는 frontend/API_PROPOSAL.md 6절을 가리킨다).
업로드 도구가 raw/model-{종류}/{계산 날짜}/{계산 시각 HHmmss}.json으로 올린다. generated_at = 키 시각(파일 이름의 계산 시각, 초까지).
백엔드 GET /api/ratings·/api/simulation·/api/predictions/performance가 종류마다 generated_at이 가장 늦은 행을 준다.

파싱 (DB 없이. 업로드 도구도 올리기 전에 같은 함수로 검사한다)
    최상위는 객체이고 modelVersion이 허용 목록(model_predictions.ALLOWED_MODEL_VERSIONS) 안. 서버가 응답에 정하는 키
    (RESERVED: generatedAt·basis)는 파일에 있으면 서버가 넣을 값과 같아야 한다(SERVER_VALUES): performance의
    basis "replay"(팀원 파일이 스스로 재현 성적임을 밝힌다)만 받고, 다른 값·다른 종류의 basis·generatedAt은 실패.
    응답 값은 그래도 서버가 정한다(backend ModelResultController.REPLAY). 경기 키는 한 파일 안에서 한 종류만 쓴다(9-b):
    fixtureId(API-Football 경기 ID, 팀원 PC 배치) 또는 matchId(우리 matches.match_id, 예측 배치 Lambda의 MODEL_SOURCE=rds).
    둘이 섞인 파일·한 객체에 둘 다 있는 파일은 실패(뜻이 섞이지 않게). 값은 정수.
    ratings·simulation은 items 목록(항목마다 team 객체)이 있어야 한다.
    'team' 키의 객체는 팀원 형식 {apifootballId, name}이다: 정수 apifootballId(API-Football 팀 ID)가 있어야 한다.
    팀원 배치는 API-Football 데이터만 써서 우리 teams.team_id(football-data 팀 ID)를 모른다. name 등 다른 키는 보지 않는다.
    simulation titleTrend는 [{afterRound, items: [{team, p}]}] (라운드마다 팀별 우승 확률).
    asOf(팀원 배치의 계산 시각, UTC)는 필수이고 키 시각(= 파일 이름 시각, 초까지)과 같아야 한다. 그래서 응답의
    generatedAt(서버가 키 시각으로 더함)과 asOf(파일 그대로)가 같다. modelVersion은 model_results.model_version 열이 된다.

적재 (한 트랜잭션)
    팀 정보의 기준은 우리 DB: 'team' 객체(모든 깊이: items[].team, titleTrend[].items[].team, keyMatch.team)를
    teams.apifootball_id로 찾아(없으면 파일 전체 실패) 우리 teams 행으로 통째로 바꾼다
    {id, name, shortName, tla, nameKo, crestUrl}(backend TeamSummary와 같은 열, 응답 모양). 바꾼 객체 수는 details.teams.
    파일 형식이 응답 형식과 늘 달라 바꾸는 것이 정상이므로 경고로 남기지 않는다.
    fixtureId 파일: fixtureId가 있는 모든 객체에 우리 matchId를 붙인다: matches.apifootball_fixture_id → 없으면
    prediction_history.fixture_id(팀원 예측 CSV에서 팀 쌍으로 찾은 경기). 못 찾으면 null + warnings.unknownFixture,
    이력이 두 경기를 가리키면 null + warnings.ambiguousFixture.
    matchId 파일: 모든 matchId가 matches에 있어야 한다(없으면 파일 전체 실패: 우리 DB에서 읽은 값이라 없으면 잘못된 파일).
    응답 모양이 같게 옆에 fixtureId(= matches.apifootball_fixture_id, 예정 경기 등 없으면 null)를 붙인다.
    (종류, 모델, generated_at)이 같으면 payload가 다를 때만 덮는다: 같은 원본을 다시 적재하면 그대로이고,
    그사이 teams 값이 바뀌었거나 경기 ID가 더 풀렸으면 갱신된다.
"""

import json
from dataclasses import dataclass
from datetime import datetime

from common import storage
from load_to_rds.base import LoadResult, ParseError, Rows, as_utc
from load_to_rds.model_predictions import ALLOWED_MODEL_VERSIONS, COLLECTOR

SOURCES = {"model-ratings": "ratings", "model-simulation": "simulation", "model-performance": "performance"}
RESERVED = frozenset({"generatedAt", "basis"})
# 서버가 정하는 키 중 파일에 있어도 되는 것: (종류, 키) → 서버가 넣을 값 (backend ModelResultController.REPLAY와 같다)
SERVER_VALUES = {("performance", "basis"): "replay"}
_NOT_ALLOWED = object()                         # SERVER_VALUES에 없는 (종류, 키): 어떤 값도 같지 않다
WITH_ITEMS = frozenset({"ratings", "simulation"})
MATCH_KEYS = ("fixtureId", "matchId")


@dataclass
class ResultFile:
    key: str
    kind: str
    model_version: str
    generated_at: datetime
    payload: dict
    match_key: str | None = None              # "fixtureId" | "matchId" | None(경기 키 없음)


def read_json(store, key):
    try:
        return {"key": key, "payload": storage.load_raw(store, key)}
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ParseError(f"{key} is not UTF-8 JSON: {e}") from e


def _walk(node, path="$"):
    """(경로, 객체) 모두. 목록·객체 안으로 들어간다."""
    if isinstance(node, dict):
        yield path, node
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse(raw):
    key, payload = raw["key"], raw["payload"]
    kind = SOURCES[storage.source_of(key)]
    if not isinstance(payload, dict):
        raise ParseError(f"{key}: top level must be an object")
    version = payload.get("modelVersion")
    if version not in ALLOWED_MODEL_VERSIONS:
        raise ParseError(f"{key}: modelVersion {version!r} is missing or unknown "
                         f"(allowed: {', '.join(sorted(ALLOWED_MODEL_VERSIONS))})")
    reserved = sorted(k for k in RESERVED & set(payload) if payload[k] != SERVER_VALUES.get((kind, k), _NOT_ALLOWED))
    if reserved:
        raise ParseError(f"{key}: {reserved} are added by the server; the file must not have them "
                         f"(only performance may carry basis \"replay\")")
    if kind in WITH_ITEMS:
        items = payload.get("items")
        if not isinstance(items, list) or not items or not all(isinstance(i, dict) and "team" in i for i in items):
            raise ParseError(f"{key}: items must be a non-empty list of objects with a team")
    used = set()
    for path, node in _walk(payload):
        here = [k for k in MATCH_KEYS if k in node]
        if len(here) > 1:
            raise ParseError(f"{key}: {path} has both fixtureId and matchId; a file uses one match key")
        for k in here:
            if not _is_int(node[k]):
                raise ParseError(f"{key}: {path}.{k} must be an integer, got {node[k]!r}")
            used.add(k)
        if "team" in node and not (isinstance(node["team"], dict) and _is_int(node["team"].get("apifootballId"))):
            raise ParseError(f"{key}: {path}.team must be an object with an integer apifootballId (API-Football team id)")
    if len(used) > 1:
        raise ParseError(f"{key}: mixes fixtureId (API-Football) and matchId (our matches); a file uses one match key")
    if kind == "simulation":
        _check_title_trend(key, payload.get("titleTrend"))
    generated_at = storage.key_time(key)
    as_of = as_utc(payload.get("asOf"), f"{key}: asOf")
    if as_of is None:
        raise ParseError(f"{key}: asOf (the computation time, same as the file name time) is missing")
    if as_of != generated_at:
        raise ParseError(f"{key}: asOf {payload['asOf']} does not match the file time {generated_at.isoformat()}")
    return Rows([ResultFile(key, kind, version, generated_at, payload, next(iter(used), None))])


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_title_trend(key, trend):
    """[{afterRound: 정수, items: [{team, p}] (비지 않음)}]. 옛 모양 {afterRound, title: {TLA: p}}는 실패."""
    if not isinstance(trend, list):
        raise ParseError(f"{key}: $.titleTrend must be a list of {{afterRound, items}}")
    for i, point in enumerate(trend):
        items = point.get("items") if isinstance(point, dict) else None
        if not (isinstance(point, dict) and _is_int(point.get("afterRound")) and isinstance(items, list) and items
                and all(isinstance(it, dict) and "team" in it and _is_number(it.get("p")) for it in items)):
            raise ParseError(f"{key}: $.titleTrend[{i}] must be {{afterRound: integer, items: [{{team, p}}] (non-empty)}}")


def _team_summaries(con):
    """API-Football 팀 ID → 우리 팀 요약."""
    return {r[0]: {"id": r[1], "name": r[2], "shortName": r[3], "tla": r[4], "nameKo": r[5], "crestUrl": r[6]}
            for r in con.run("SELECT apifootball_id, team_id, name, short_name, tla, name_ko, crest_url FROM teams "
                             "WHERE apifootball_id IS NOT NULL")}


def _replace_teams(payload, teams, key):
    """'team' 객체(팀원 형식)를 우리 teams 행으로 바꾼다. 바꾼 객체 수."""
    replaced = 0
    for path, node in list(_walk(payload)):
        team = node.get("team")
        if not isinstance(team, dict):
            continue
        summary = teams.get(team["apifootballId"])
        if summary is None:
            raise ParseError(f"{key}: {path}.team apifootballId {team['apifootballId']} is not in teams")
        node["team"] = dict(summary)
        replaced += 1
    return replaced


def _attach_match_ids(con, payload):
    """fixtureId 옆에 우리 matchId. (붙인 수, 못 찾은 수, 모호한 수)."""
    nodes = [node for _, node in _walk(payload) if "fixtureId" in node]
    fixtures = sorted({node["fixtureId"] for node in nodes})
    if not fixtures:
        return 0, 0, 0
    by_matches = {f: m for f, m in con.run(
        "SELECT apifootball_fixture_id, match_id FROM matches WHERE apifootball_fixture_id = ANY(CAST(:f AS integer[]))",
        f=fixtures)}
    by_history = {}
    for f, m in con.run("SELECT DISTINCT fixture_id, match_id FROM prediction_history "
                        "WHERE fixture_id = ANY(CAST(:f AS integer[]))", f=fixtures):
        by_history.setdefault(f, set()).add(m)
    resolved = unknown = ambiguous = 0
    for node in nodes:
        f = node["fixtureId"]
        match_id = by_matches.get(f)
        if match_id is None and len(by_history.get(f, ())) == 1:
            [match_id] = by_history[f]
        node["matchId"] = match_id
        if match_id is not None:
            resolved += 1
        elif len(by_history.get(f, ())) > 1:
            ambiguous += 1
        else:
            unknown += 1
    return resolved, unknown, ambiguous


def _attach_fixture_ids(con, payload, key):
    """matchId 파일: 모든 matchId가 matches에 있는지 보고 옆에 fixtureId(없으면 null). 붙인 수."""
    nodes = [node for _, node in _walk(payload) if "matchId" in node]
    ids = sorted({node["matchId"] for node in nodes})
    if not ids:
        return 0
    fixtures = {m: f for m, f in con.run(
        "SELECT match_id, apifootball_fixture_id FROM matches WHERE match_id = ANY(CAST(:m AS integer[]))", m=ids)}
    unknown = [m for m in ids if m not in fixtures]
    if unknown:
        raise ParseError(f"{key}: matchId(s) {unknown} are not in matches")
    for node in nodes:
        node["fixtureId"] = fixtures[node["matchId"]]
    return len(nodes)


UPSERT = """
INSERT INTO model_results (kind, model_version, generated_at, payload, source_key)
VALUES (:kind, :version, :generated_at, CAST(:payload AS jsonb), :key)
ON CONFLICT (kind, model_version, generated_at) DO UPDATE SET payload = EXCLUDED.payload, source_key = EXCLUDED.source_key
WHERE model_results.payload IS DISTINCT FROM EXCLUDED.payload
RETURNING kind
"""


def upsert(con, rows):
    [result] = rows
    payload = json.loads(json.dumps(result.payload))          # 파싱 결과를 고치지 않게 복사
    teams = _team_summaries(con)
    replaced = _replace_teams(payload, teams, result.key)
    if result.match_key == "matchId":
        resolved, unknown, ambiguous = _attach_fixture_ids(con, payload, result.key), 0, 0
    else:
        resolved, unknown, ambiguous = _attach_match_ids(con, payload)
    written = len(con.run(UPSERT, kind=result.kind, version=result.model_version, generated_at=result.generated_at,
                          payload=json.dumps(payload, ensure_ascii=False), key=result.key))
    warnings = {k: v for k, v in (("unknownFixture", unknown), ("ambiguousFixture", ambiguous)) if v}
    return LoadResult(written, {}, warnings,
                      {"kind": result.kind, "modelVersion": result.model_version,
                       "generatedAt": result.generated_at.isoformat(), "teams": replaced, "matchIds": resolved})
