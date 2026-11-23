"""팀원 모델 결과 JSON(model-ratings·model-simulation·model-performance) → model_results (9-a).

원본 하나 = 팀원 배치가 만든 레이팅·시즌 시뮬레이션·재현 성적 파일 하나(모양은 frontend/API_PROPOSAL.md 3절).
업로드 도구가 raw/model-{종류}/{계산 날짜}/{계산 시각 HHmmss}.json으로 올린다. generated_at = 키 시각(파일 이름의 계산 시각, 초까지).
백엔드 GET /api/ratings·/api/simulation·/api/predictions/performance가 종류마다 generated_at이 가장 늦은 행을 준다.

파싱 (DB 없이. 업로드 도구도 올리기 전에 같은 함수로 검사한다)
    최상위는 객체이고 modelVersion이 허용 목록(model_predictions.ALLOWED_MODEL_VERSIONS) 안. 서버가 응답에 더하는 키
    (RESERVED: generatedAt·basis)가 있으면 실패. 경기는 fixtureId(API-Football 경기 ID)로 적는다: matchId 키가 어디든
    있으면 실패(우리 경기 ID와 뜻이 섞이지 않게). ratings·simulation은 items 목록(항목마다 team 객체)이 있어야 한다.
    'team' 키의 객체는 정수 id가 있어야 한다.

적재 (한 트랜잭션)
    팀 정보의 기준은 우리 DB: 'team' 객체는 id가 teams에 있는지만 보고(없으면 실패) 우리 teams 행으로 통째로 덮는다
    {id, name, shortName, tla, nameKo, crestUrl}(backend TeamSummary와 같은 열). 원래 값이 달랐으면 warnings.teamReplaced.
    simulation titleTrend의 TLA 키는 덮을 수 없어 teams에서 정확히 한 팀이어야 한다(아니면 실패).
    fixtureId가 있는 모든 객체에 우리 matchId를 붙인다: matches.apifootball_fixture_id → 없으면 prediction_history.fixture_id
    (팀원 예측 CSV에서 팀 쌍으로 찾은 경기). 못 찾으면 null + warnings.unknownFixture, 이력이 두 경기를 가리키면
    null + warnings.ambiguousFixture.
    (종류, 모델, generated_at)이 같으면 payload가 다를 때만 덮는다: 같은 원본을 다시 적재하면 그대로이고,
    그사이 teams 값이 바뀌었거나 경기 ID가 더 풀렸으면 갱신된다.
"""

import json
from dataclasses import dataclass
from datetime import datetime

from common import storage
from load_to_rds.base import LoadResult, ParseError, Rows
from load_to_rds.model_predictions import ALLOWED_MODEL_VERSIONS, COLLECTOR

SOURCES = {"model-ratings": "ratings", "model-simulation": "simulation", "model-performance": "performance"}
RESERVED = frozenset({"generatedAt", "basis"})
WITH_ITEMS = frozenset({"ratings", "simulation"})


@dataclass
class ResultFile:
    key: str
    kind: str
    model_version: str
    generated_at: datetime
    payload: dict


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
    reserved = sorted(RESERVED & set(payload))
    if reserved:
        raise ParseError(f"{key}: {reserved} are added by the server; the file must not have them")
    if kind in WITH_ITEMS:
        items = payload.get("items")
        if not isinstance(items, list) or not items or not all(isinstance(i, dict) and "team" in i for i in items):
            raise ParseError(f"{key}: items must be a non-empty list of objects with a team")
    for path, node in _walk(payload):
        if "matchId" in node:
            raise ParseError(f"{key}: {path} has matchId; files refer to matches by fixtureId (API-Football)")
        if "fixtureId" in node and not _is_int(node["fixtureId"]):
            raise ParseError(f"{key}: {path}.fixtureId must be an integer, got {node['fixtureId']!r}")
        if "team" in node and not (isinstance(node["team"], dict) and _is_int(node["team"].get("id"))):
            raise ParseError(f"{key}: {path}.team must be an object with an integer id")
    return Rows([ResultFile(key, kind, version, storage.key_time(key), payload)])


def _team_summaries(con):
    return {r[0]: {"id": r[0], "name": r[1], "shortName": r[2], "tla": r[3], "nameKo": r[4], "crestUrl": r[5]}
            for r in con.run("SELECT team_id, name, short_name, tla, name_ko, crest_url FROM teams")}


def _replace_teams(payload, teams, key):
    """'team' 객체를 우리 teams 행으로 덮는다. 원래 값이 달랐던 객체 수."""
    replaced = 0
    for path, node in list(_walk(payload)):
        team = node.get("team")
        if not isinstance(team, dict):
            continue
        summary = teams.get(team["id"])
        if summary is None:
            raise ParseError(f"{key}: {path}.team id {team['id']} is not in teams")
        if team != summary:
            replaced += 1
        node["team"] = dict(summary)
    return replaced


def _check_tlas(payload, teams, key):
    by_tla = {}
    for summary in teams.values():
        by_tla.setdefault((summary["tla"] or "").strip(), []).append(summary["id"])
    for i, point in enumerate(payload.get("titleTrend") or []):
        title = point.get("title") if isinstance(point, dict) else None
        if not isinstance(title, dict):
            raise ParseError(f"{key}: $.titleTrend[{i}].title must be an object of TLA → probability")
        bad = sorted(t for t in title if len(by_tla.get(t, [])) != 1)
        if bad:
            raise ParseError(f"{key}: $.titleTrend[{i}].title has TLA(s) {bad} that are not exactly one team")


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
    if result.kind == "simulation":
        _check_tlas(payload, teams, result.key)
    resolved, unknown, ambiguous = _attach_match_ids(con, payload)
    written = len(con.run(UPSERT, kind=result.kind, version=result.model_version, generated_at=result.generated_at,
                          payload=json.dumps(payload, ensure_ascii=False), key=result.key))
    warnings = {k: v for k, v in (("teamReplaced", replaced), ("unknownFixture", unknown),
                                  ("ambiguousFixture", ambiguous)) if v}
    return LoadResult(written, {}, warnings,
                      {"kind": result.kind, "modelVersion": result.model_version,
                       "generatedAt": result.generated_at.isoformat(), "matchIds": resolved})
