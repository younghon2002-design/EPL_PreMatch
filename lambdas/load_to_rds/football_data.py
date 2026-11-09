"""football-data.org 원본(경기·순위)의 파싱과 upsert (PLAN 10-1절 matches·standings).

파싱은 파일 전체를 먼저 끝낸다. 구조가 예상과 다르면 ParseError를 내고, 이때 DB는 건드리지 않는다(PLAN 9절).
teams에 없는 팀(지난 시즌 강등팀 등)이 들어간 행은 실패가 아니라 건너뛰고 건수를 센다(skippedBy.unknownTeam).
값 하나가 이상한 행(status 빈 값 → noStatus, form에 W·D·L 밖 글자 → badForm)은 그 행만 건너뛴다. 모든 행을 건너뛰면 실패.
"""

from dataclasses import dataclass
from datetime import datetime

from load_to_rds.base import ParseError  # noqa: F401  (ParseError는 이 모듈 이름으로도 쓴다)
from load_to_rds.base import LoadResult, Rows, SkipCounter, counters_of, require_some

FORM_RESULTS = frozenset("WDL")


@dataclass(frozen=True)
class MatchRow:
    match_id: int
    season: int
    matchday: int
    kickoff_at: datetime
    home_team_id: int
    away_team_id: int
    status: str
    home_score: int | None
    away_score: int | None

    @property
    def team_ids(self):
        return (self.home_team_id, self.away_team_id)


@dataclass(frozen=True)
class StandingRow:
    season: int
    team_id: int
    position: int
    played: int
    won: int
    draw: int
    lost: int
    goals_for: int
    goals_against: int
    goal_diff: int
    points: int
    form: str | None

    @property
    def team_ids(self):
        return (self.team_id,)


def _int(value, what):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ParseError(f"{what} must be an integer, got {value!r}")
    return value


def _optional_int(value, what):
    return None if value is None else _int(value, what)


def _season(season_obj, what):
    try:
        return int(season_obj["startDate"][:4])
    except (KeyError, TypeError, ValueError) as e:
        raise ParseError(f"{what}: season.startDate missing or not a date") from e


def _kickoff(value, what):
    if not isinstance(value, str):
        raise ParseError(f"{what}: utcDate must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise ParseError(f"{what}: utcDate {value!r} is not ISO 8601") from e
    if parsed.tzinfo is None:
        raise ParseError(f"{what}: utcDate {value!r} has no time zone")
    return parsed


def normalize_form(value):
    """dev-seed·API와 같은 쉼표 구분 형식으로 (예: W,W,D,L,W). 없으면 None."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ParseError(f"form must be a string, got {value!r}")
    results = [c for c in value if c != ","]
    if not results or any(c not in FORM_RESULTS for c in results):
        raise ParseError(f"form {value!r} has results other than W, D, L")
    return ",".join(results)


def parse_matches(payload):
    try:
        matches = payload["matches"]
    except (KeyError, TypeError) as e:
        raise ParseError("payload has no matches list") from e
    if not isinstance(matches, list):
        raise ParseError("matches must be a list")
    rows = []
    skipped = SkipCounter()
    for i, m in enumerate(matches):
        what = f"matches[{i}]"
        try:
            full_time = m["score"]["fullTime"]
            status = m["status"]
            if not isinstance(status, str):
                raise ParseError(f"{what}: status must be a string")
            if not status:
                skipped.add("noStatus")
                continue
            rows.append(MatchRow(
                match_id=_int(m["id"], f"{what}.id"),
                season=_season(m["season"], what),
                matchday=_int(m["matchday"], f"{what}.matchday"),
                kickoff_at=_kickoff(m["utcDate"], what),
                home_team_id=_int(m["homeTeam"]["id"], f"{what}.homeTeam.id"),
                away_team_id=_int(m["awayTeam"]["id"], f"{what}.awayTeam.id"),
                status=status,
                home_score=_optional_int(full_time["home"], f"{what}.score.fullTime.home"),
                away_score=_optional_int(full_time["away"], f"{what}.score.fullTime.away"),
            ))
        except (KeyError, TypeError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
    require_some(rows, skipped, len(matches), "matches")
    return Rows(rows, skipped.counts)


def _form_or_skip(value, skipped):
    """(form, 건너뛸까). 문자열인데 W·D·L 밖 글자가 있으면 그 행을 건너뛴다(badForm). 문자열이 아니면 형식 오류."""
    if isinstance(value, str):
        try:
            return normalize_form(value), False
        except ParseError:
            skipped.add("badForm")
            return None, True
    return normalize_form(value), False


def parse_standings(payload):
    """TOTAL 표만 쓴다 (HOME·AWAY 표는 버린다)."""
    try:
        season = _season(payload["season"], "standings")
        tables = [s for s in payload["standings"] if s["type"] == "TOTAL"]
    except (KeyError, TypeError) as e:
        raise ParseError(f"standings: missing field {e}") from e
    if len(tables) != 1:
        raise ParseError(f"standings: expected one TOTAL table, found {len(tables)}")
    rows = []
    skipped = SkipCounter()
    table = tables[0].get("table") or []
    for i, r in enumerate(table):
        what = f"standings.TOTAL[{i}]"
        try:
            form, skip = _form_or_skip(r.get("form"), skipped)
            if skip:
                continue
            rows.append(StandingRow(
                season=season,
                team_id=_int(r["team"]["id"], f"{what}.team.id"),
                position=_int(r["position"], f"{what}.position"),
                played=_int(r["playedGames"], f"{what}.playedGames"),
                won=_int(r["won"], f"{what}.won"),
                draw=_int(r["draw"], f"{what}.draw"),
                lost=_int(r["lost"], f"{what}.lost"),
                goals_for=_int(r["goalsFor"], f"{what}.goalsFor"),
                goals_against=_int(r["goalsAgainst"], f"{what}.goalsAgainst"),
                goal_diff=_int(r["goalDifference"], f"{what}.goalDifference"),
                points=_int(r["points"], f"{what}.points"),
                form=form,
            ))
        except (KeyError, TypeError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
    if not table:
        raise ParseError("standings: TOTAL table is empty")
    require_some(rows, skipped, len(table), "standings")
    return Rows(rows, skipped.counts)


# fpl_fixture_id, apifootball_fixture_id, home_xg, away_xg, xg_source는 다른 수집이 채우므로 덮어쓰지 않는다
UPSERT_MATCH = """
INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status,
                     home_score, away_score, updated_at)
VALUES (:match_id, :season, :matchday, :kickoff_at, :home_team_id, :away_team_id, :status,
        :home_score, :away_score, now())
ON CONFLICT (match_id) DO UPDATE SET
    season = EXCLUDED.season, matchday = EXCLUDED.matchday, kickoff_at = EXCLUDED.kickoff_at,
    home_team_id = EXCLUDED.home_team_id, away_team_id = EXCLUDED.away_team_id, status = EXCLUDED.status,
    home_score = EXCLUDED.home_score, away_score = EXCLUDED.away_score, updated_at = now()
"""

UPSERT_STANDING = """
INSERT INTO standings (season, team_id, position, played, won, draw, lost, goals_for, goals_against,
                       goal_diff, points, form, updated_at)
VALUES (:season, :team_id, :position, :played, :won, :draw, :lost, :goals_for, :goals_against,
        :goal_diff, :points, :form, now())
ON CONFLICT (season, team_id) DO UPDATE SET
    position = EXCLUDED.position, played = EXCLUDED.played, won = EXCLUDED.won, draw = EXCLUDED.draw,
    lost = EXCLUDED.lost, goals_for = EXCLUDED.goals_for, goals_against = EXCLUDED.goals_against,
    goal_diff = EXCLUDED.goal_diff, points = EXCLUDED.points, form = EXCLUDED.form, updated_at = now()
"""


def _upsert(con, sql, rows):
    known_team_ids = {r[0] for r in con.run("SELECT team_id FROM teams")}
    skipped, warnings = counters_of(rows)
    upserted = 0
    unknown = set()
    for row in rows:
        missing = [t for t in row.team_ids if t not in known_team_ids]
        if missing:
            skipped.add("unknownTeam")
            unknown.update(missing)
            continue
        con.run(sql, **row.__dict__)
        upserted += 1
    return LoadResult(upserted, skipped.counts, warnings.counts, {"unknownTeamIds": sorted(unknown)})


def upsert_matches(con, rows):
    return _upsert(con, UPSERT_MATCH, rows)


def upsert_standings(con, rows):
    return _upsert(con, UPSERT_STANDING, rows)
