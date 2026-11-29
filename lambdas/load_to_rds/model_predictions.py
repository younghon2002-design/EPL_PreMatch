"""팀원 모델 예측 CSV(model-predictions) → prediction_history, predictions (9-a, docs/intent/stage-9a-model-link.md).

원본 하나 = 팀원 배치의 계산 한 번(predictions_YYYYMMDDTHHMMSSZ.csv). 전용 브랜치 model-outputs의 파일을 업로드 도구
(tools/upload_model_outputs.py)가 raw/model-predictions/{계산 날짜}/{계산 시각 HHmmss}.csv로 올린다(lambdas/README '팀원 모델 결과').

파싱 (DB 없이. 업로드 도구도 올리기 전에 같은 함수로 검사한다)
    필수 열 REQUIRED + 경기 키 열 KEY_COLUMNS 중 정확히 하나(9-b):
      fixture_id = API-Football 경기 ID (팀원 PC 배치, MODEL_SOURCE=csv)
      match_id   = 우리 matches.match_id (예측 배치 Lambda, MODEL_SOURCE=rds. 예정 경기에는 fixture_id가 없다)
    파일 안 모든 줄의 predicted_at(UTC, 팀원 배치가 실제로 계산한 시각)이 같아야 하고, 그 값이
    키 시각(= 파일 이름 시각, 초까지)과 같아야 한다.
    model_version은 ALLOWED_MODEL_VERSIONS 안. 확률은 4자리 반올림 뒤 각각 0~1, 합 0.999~1.001(predictions_sum_check).
    시즌은 줄마다 kickoff_utc로 정한다(7월 기준, base.season_of). season 열이 있으면 같아야 한다.
    features = FEATURES의 10열을 camelCase로(끝에 Home/Away, 없으면 접미사 없음). 열이 없거나 빈칸이면 null.
    odds_*·date·home·away는 쓰지 않는다. 모르는 열은 결과 ignoredColumns에 남긴다.
    파일 안에 같은 경기(시즌·홈·원정)나 같은 경기 키가 두 줄이면 실패.

적재 (한 트랜잭션)
    1. 경기 찾기: (시즌, 홈·원정 API-Football 팀 ID) → teams.apifootball_id → matches(season, home, away).
       matches.apifootball_fixture_id는 예정 경기에 비어 있어 fixture_id로는 못 찾는다.
       팀 ID가 teams에 없음 / 경기가 없음 / 같은 쌍이 둘 이상 → 파일 전체 실패(DB 그대로).
       matches.apifootball_fixture_id가 있는데 CSV fixture_id와 다름 → warnings.fixtureIdMismatch(matches는 고치지 않는다).
       match_id 파일이면 팀 쌍으로 찾은 경기가 그 match_id여야 한다(다르면 파일 전체 실패). 이력의 fixture_id는 NULL.
       CSV kickoff_utc ≠ matches.kickoff_at → warnings.kickoffDiffers. 아래 규칙은 DB의 kickoff_at으로 판단한다.
    2. 킥오프 전 규칙: kickoff_at <= predicted_at인 줄은 쓰지 않는다(skippedBy.afterKickoff, 이 적재의 예상된 건너뛰기).
       늦게 올라와도 킥오프 전에 계산한 줄이면 인정한다.
    3. prediction_history에 넣는다. 같은 (경기, 모델, predicted_at)에 다른 값이 이미 있으면 파일 전체 실패,
       같은 값이면 그대로(같은 파일을 다시 적재해도 결과가 같다).
    4. 표시 행(predictions): 그 모델의 이번 파일 시즌 모든 경기마다, 이력 중 predicted_at < kickoff_at인 가장 늦은 행.
       값·predicted_at·features가 같으면 덮지 않는다. 만진 경기만이 아니라 시즌 전체를 다시 고르므로 킥오프가 앞당겨져
       표시 행이 무효가 된 경기도 그 전의 유효한 행으로 바뀐다(이미 시작한 경기는 팀원 파일에 다시 나오지 않는다).
       적재 사용자는 DELETE 권한이 없어 무효가 된 행은 지우지 않는다(백엔드가 predicted_at < kickoff_at으로 거른다).
"""

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from common import storage
from load_to_rds import elo
from load_to_rds.base import LoadResult, ParseError, Rows, as_utc, season_of

SOURCE = "model-predictions"
COLLECTOR = "model-batch"                     # collection_runs.source (팀원 모델 배치)
ALLOWED_MODEL_VERSIONS = frozenset({"xg-poisson-v1"})

# 팀원에게 요청한 열 이름 (11-20, 답이 오면 여기만 바꾼다)
HOME_TEAM, AWAY_TEAM = "home_apifootball_id", "away_apifootball_id"
REQUIRED = ("predicted_at", "model_version", "kickoff_utc", "p_home", "p_draw", "p_away", HOME_TEAM, AWAY_TEAM)
KEY_COLUMNS = ("fixture_id", "match_id")      # 둘 중 정확히 하나 (모듈 설명)
FEATURES = {"xg_home": "xgHome", "xg_away": "xgAway", "likely_score": "likelyScore", "p_over25": "pOver25",
            "elo_home": "eloHome", "elo_away": "eloAway", "att_home": "attHome", "dfn_home": "dfnHome",
            "att_away": "attAway", "dfn_away": "dfnAway"}
TEXT_FEATURES = frozenset({"likely_score"})
UNUSED = frozenset({"season", "date", "home", "away", "odds_home", "odds_draw", "odds_away"})
MAX_FEATURE_ABS = Decimal("100000")


@dataclass(frozen=True)
class PredictionRow:
    line: int                                 # CSV 줄 번호 (머리줄 = 1)
    fixture_id: int | None                    # fixture_id 파일만
    match_id: int | None                      # match_id 파일만
    season: int
    kickoff: datetime                         # CSV kickoff_utc
    api_home: int
    api_away: int
    p_home: Decimal
    p_draw: Decimal
    p_away: Decimal
    features: str                             # JSON 문자열


def read_csv(store, key):
    try:
        return {"key": key, "text": storage.load_raw_bytes(store, key).decode("utf-8-sig")}
    except UnicodeDecodeError as e:
        raise ParseError(f"{key} is not UTF-8") from e


def _integer(value, what):
    """'1557475'와 pandas가 NaN 섞인 열에 쓰는 '1557475.0'을 받는다."""
    try:
        number = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ParseError(f"{what} must be an integer, got {value!r}") from None
    if not number.is_finite() or number != number.to_integral_value():
        raise ParseError(f"{what} must be an integer, got {value!r}")
    return int(number)


def _number(value, what):
    try:
        number = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ParseError(f"{what} must be a number, got {value!r}") from None
    if not number.is_finite():
        raise ParseError(f"{what} must be a finite number, got {value!r}")
    return number


def round_probs(values, what):
    """4자리 반올림한 (홈, 무, 원정). 각각 0~1이고 합이 predictions_sum_check 범위(elo.PROB_SUM_RANGE) 안이어야 한다."""
    out = tuple(_number(v, f"{what} {name}").quantize(elo.PROB_PLACES, ROUND_HALF_UP)
                for v, name in zip(values, ("p_home", "p_draw", "p_away")))
    if any(not Decimal(0) <= p <= Decimal(1) for p in out):
        raise ParseError(f"{what}: probabilities {out} are not between 0 and 1")
    if not elo.PROB_SUM_RANGE[0] <= sum(out) <= elo.PROB_SUM_RANGE[1]:
        raise ParseError(f"{what}: rounded probabilities {out} do not sum to 1")
    return out


def _features(record, columns, what):
    out = {}
    for column, name in FEATURES.items():
        value = record.get(column) if column in columns else None
        if value is None or value.strip() == "":
            out[name] = None
        elif column in TEXT_FEATURES:
            out[name] = value
        else:
            number = _number(value, f"{what} {column}")
            if abs(number) > MAX_FEATURE_ABS:
                raise ParseError(f"{what} {column} out of range: {value!r}")
            out[name] = float(number)
    return json.dumps(out, sort_keys=True)


def parse(raw):
    """{"key", "text"} → Rows(PredictionRow). rows.key·predicted_at·model_version·ignored_columns를 함께 둔다."""
    key, text = raw["key"], raw["text"]
    reader = csv.DictReader(io.StringIO(text))
    columns = reader.fieldnames or []
    if len(set(columns)) != len(columns):
        raise ParseError(f"{key}: duplicate column names")
    missing = [c for c in REQUIRED if c not in columns]
    if missing:
        raise ParseError(f"{key}: missing columns {missing}")
    keys = [c for c in KEY_COLUMNS if c in columns]
    if len(keys) != 1:
        raise ParseError(f"{key}: needs exactly one match key column, fixture_id (API-Football) or match_id "
                         f"(our matches), got {keys or 'none'}")
    [key_column] = keys
    predicted, versions, rows, seen_pairs, seen_keys = set(), set(), [], set(), set()
    for line, record in enumerate(reader, start=2):
        what = f"{key} line {line}"
        if None in record:
            raise ParseError(f"{what}: more fields than columns")
        predicted.add(record["predicted_at"])
        versions.add(record["model_version"])
        kickoff = as_utc(record["kickoff_utc"] or None, f"{what} kickoff_utc")
        if kickoff is None:
            raise ParseError(f"{what}: kickoff_utc is empty")
        season = season_of([kickoff])
        if "season" in columns and (record["season"] or "").strip():
            if _integer(record["season"], f"{what} season") != season:
                raise ParseError(f"{what}: season {record['season']} does not match kickoff_utc {record['kickoff_utc']}")
        match_key = _integer(record[key_column], f"{what} {key_column}")
        row = PredictionRow(line, match_key if key_column == "fixture_id" else None,
                            match_key if key_column == "match_id" else None, season, kickoff,
                            _integer(record[HOME_TEAM], f"{what} {HOME_TEAM}"),
                            _integer(record[AWAY_TEAM], f"{what} {AWAY_TEAM}"),
                            *round_probs((record["p_home"], record["p_draw"], record["p_away"]), what),
                            _features(record, columns, what))
        if row.api_home == row.api_away:
            raise ParseError(f"{what}: home and away are the same team {row.api_home}")
        pair = (row.season, row.api_home, row.api_away)
        if pair in seen_pairs or match_key in seen_keys:
            raise ParseError(f"{what}: the same match appears twice ({key_column} {match_key}, teams {pair[1:]})")
        seen_pairs.add(pair)
        seen_keys.add(match_key)
        rows.append(row)
    if not rows:
        raise ParseError(f"{key}: no prediction rows")
    if len(predicted) != 1:
        raise ParseError(f"{key}: every row must have the same predicted_at, got {sorted(predicted)}")
    if len(versions) != 1:
        raise ParseError(f"{key}: every row must have the same model_version, got {sorted(versions)}")
    [version] = versions
    if version not in ALLOWED_MODEL_VERSIONS:
        raise ParseError(f"{key}: unknown model_version {version!r} (allowed: {', '.join(sorted(ALLOWED_MODEL_VERSIONS))})")
    out = Rows(rows)
    out.key = key
    out.predicted_at = as_utc(predicted.pop(), f"{key} predicted_at")
    if out.predicted_at != storage.key_time(key):
        raise ParseError(f"{key}: predicted_at {out.predicted_at.isoformat()} does not match the file time "
                         f"{storage.key_time(key).isoformat()}")
    out.model_version = version
    out.key_column = key_column
    out.ignored_columns = sorted(set(columns) - set(REQUIRED) - {key_column} - set(FEATURES) - UNUSED)
    return out


FIND_MATCHES = """
SELECT v.i, m.match_id, m.kickoff_at, m.apifootball_fixture_id
FROM unnest(CAST(:seasons AS smallint[]), CAST(:homes AS integer[]), CAST(:aways AS integer[]))
     WITH ORDINALITY AS v (season, home, away, i)
JOIN matches m ON m.season = v.season AND m.home_team_id = v.home AND m.away_team_id = v.away
"""

CONFLICTS = """
SELECT v.match_id FROM unnest(CAST(:ids AS integer[]), CAST(:p_home AS numeric[]), CAST(:p_draw AS numeric[]),
                              CAST(:p_away AS numeric[]), CAST(:features AS text[]))
     AS v (match_id, p_home, p_draw, p_away, features)
JOIN prediction_history h ON h.match_id = v.match_id AND h.model_version = :version AND h.predicted_at = :predicted_at
WHERE (h.p_home, h.p_draw, h.p_away, h.features)
      IS DISTINCT FROM (v.p_home, v.p_draw, v.p_away, CAST(v.features AS jsonb))
ORDER BY v.match_id
"""

INSERT_HISTORY = """
INSERT INTO prediction_history (match_id, model_version, predicted_at, p_home, p_draw, p_away, features, fixture_id,
                                source_key)
SELECT v.match_id, :version, :predicted_at, v.p_home, v.p_draw, v.p_away, CAST(v.features AS jsonb), v.fixture_id, :key
FROM unnest(CAST(:ids AS integer[]), CAST(:p_home AS numeric[]), CAST(:p_draw AS numeric[]),
            CAST(:p_away AS numeric[]), CAST(:features AS text[]), CAST(:fixtures AS integer[]))
     AS v (match_id, p_home, p_draw, p_away, features, fixture_id)
ON CONFLICT (match_id, model_version, predicted_at) DO NOTHING
RETURNING match_id
"""

# 시즌 전체를 다시 고른다 (모듈 설명 4). predicted_at도 비교해 적재 순서와 관계없이 같은 행이 남는다
CHOOSE_DISPLAY = """
INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at, features)
SELECT DISTINCT ON (h.match_id) h.match_id, h.model_version, h.p_home, h.p_draw, h.p_away, h.predicted_at, h.features
FROM prediction_history h JOIN matches m ON m.match_id = h.match_id
WHERE h.model_version = :version AND m.season = ANY(CAST(:seasons AS smallint[])) AND h.predicted_at < m.kickoff_at
ORDER BY h.match_id, h.predicted_at DESC
ON CONFLICT (match_id, model_version) DO UPDATE SET
    p_home = EXCLUDED.p_home, p_draw = EXCLUDED.p_draw, p_away = EXCLUDED.p_away,
    predicted_at = EXCLUDED.predicted_at, features = EXCLUDED.features
WHERE (predictions.p_home, predictions.p_draw, predictions.p_away, predictions.predicted_at, predictions.features)
      IS DISTINCT FROM (EXCLUDED.p_home, EXCLUDED.p_draw, EXCLUDED.p_away, EXCLUDED.predicted_at, EXCLUDED.features)
RETURNING match_id
"""


def _resolve(con, rows):
    """줄마다 (match_id, kickoff_at, apifootball_fixture_id). 못 찾으면 ParseError (파일 전체 실패)."""
    teams = {r[0]: r[1] for r in con.run("SELECT apifootball_id, team_id FROM teams WHERE apifootball_id IS NOT NULL")}
    unknown = sorted({t for r in rows for t in (r.api_home, r.api_away) if t not in teams})
    if unknown:
        raise ParseError(f"{rows.key}: API-Football team id(s) {unknown} are not in teams.apifootball_id")
    found = {}
    for i, match_id, kickoff_at, fixture_id in con.run(
            FIND_MATCHES, seasons=[r.season for r in rows], homes=[teams[r.api_home] for r in rows],
            aways=[teams[r.api_away] for r in rows]):
        found.setdefault(i, []).append((match_id, kickoff_at, fixture_id))
    missing = [r for i, r in enumerate(rows, start=1) if i not in found]
    if missing:
        raise ParseError(f"{rows.key}: no match for line(s) {[r.line for r in missing]} "
                         f"(season, home, away API-Football ids {[(r.season, r.api_home, r.api_away) for r in missing]})")
    ambiguous = [rows[i - 1].line for i, ms in found.items() if len(ms) > 1]
    if ambiguous:
        raise ParseError(f"{rows.key}: more than one match for line(s) {sorted(ambiguous)}")
    return [found[i][0] for i in range(1, len(rows) + 1)]


def upsert(con, rows):
    resolved = _resolve(con, rows)
    skipped = {"afterKickoff": 0}
    wrong = [(r.line, r.match_id, m) for r, (m, _, _) in zip(rows, resolved) if r.match_id is not None and r.match_id != m]
    if wrong:
        raise ParseError(f"{rows.key}: match_id is not the match of its season and team pair for line(s) "
                         f"{[(line, f'{given} -> {found}') for line, given, found in wrong]}")
    warnings = {"kickoffDiffers": 0, "fixtureIdMismatch": 0}
    keep = []
    for row, (match_id, kickoff_at, fixture_id) in zip(rows, resolved):
        if kickoff_at != row.kickoff:
            warnings["kickoffDiffers"] += 1
        if fixture_id is not None and row.fixture_id is not None and fixture_id != row.fixture_id:
            warnings["fixtureIdMismatch"] += 1
        if kickoff_at <= rows.predicted_at:
            skipped["afterKickoff"] += 1
            continue
        keep.append((row, match_id))
    params = {"version": rows.model_version, "predicted_at": rows.predicted_at, "ids": [m for _, m in keep],
              "p_home": [r.p_home for r, _ in keep], "p_draw": [r.p_draw for r, _ in keep],
              "p_away": [r.p_away for r, _ in keep], "features": [r.features for r, _ in keep]}
    inserted = 0
    if keep:
        conflicts = [r[0] for r in con.run(CONFLICTS, **params)]
        if conflicts:
            raise ParseError(f"{rows.key}: prediction_history already holds different values for match(es) {conflicts} "
                             f"at {rows.predicted_at.isoformat()}")
        inserted = len(con.run(INSERT_HISTORY, key=rows.key, fixtures=[r.fixture_id for r, _ in keep], **params))
    display = len(con.run(CHOOSE_DISPLAY, version=rows.model_version, seasons=sorted({r.season for r in rows})))
    return LoadResult(inserted, {k: v for k, v in skipped.items() if v}, {k: v for k, v in warnings.items() if v},
                      {"modelVersion": rows.model_version, "predictedAt": rows.predicted_at.isoformat(),
                       "history": {"inserted": inserted, "unchanged": len(keep) - inserted},
                       "predictions": {"written": display}, "ignoredColumns": rows.ignored_columns})
