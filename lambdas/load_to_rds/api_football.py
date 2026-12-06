"""API-Football 원본 묶음 → matches.apifootball_fixture_id, match_stats, lineups(actual·official), players.apifootball_id.

api-football-fixtures (collect-match-stats, 끝난 경기) → apifootball_fixture_id, match_stats, lineups(kind=actual),
                                                        match_player_ratings (선수 평점, load_to_rds/player_ratings.py)
api-football-lineups  (collect-lineups, 킥오프 전)     → apifootball_fixture_id, lineups(kind=official)

- 경기는 시즌 안의 (홈, 원정) 쌍으로 찾는다(teams.apifootball_id). matches는 apifootball_fixture_id만 바꾼다
- match_stats.home_stats·away_stats는 statistics의 팀별 [{type, value}] 배열 원본 그대로 (xG는 matches에 쓰지 않는다)
- lineups.players는 backend Lineup.Slot 형식 {player_id, line, order, badge, grid} + 매핑 흔적
  {apifootball_id, apifootball_name, mapped_by}(backend는 모르는 키를 무시). line은 pos(G/D/M/F),
  order는 그 줄 안에서 grid(행, 열) 순 = 뒤에서 앞, 왼쪽에서 오른쪽, grid는 API 값 "행:열" 그대로. 교체 선수는 넣지 않는다.
  badge는 이 적재가 정하는 값이다(지금은 null, 이전 값을 이어받지 않는다). mapped_by = saved | strong | weak | leftover,
  못 찾았으면 null
- 다시 적재해도 lineups.hit_count는 지우지 않는다(계산하는 쪽이 쓴다)
- 오래된 원본이 새 데이터를 덮지 않게 match_stats·lineups는 기준 시각(경기별 fetchedAt, 없으면 원본 키의 저장 시각)이
  저장된 값보다 새롭거나 같을 때만 덮는다(lineups.fetched_at은 V7, NULL이면 시각 모름 → 덮는다).
  통계·라인업이 모두 막힌 경기는 skippedBy olderThanStored, 막힌 쓰기 수는 결과의 stale
- 수집 쪽 af.missing_parts와 같은 기준으로, 빠진 부분은 쓰지 않고 저장된 값을 그대로 둔다(다시 받은 응답이 더 나빠도 덮지 않게):
  두 팀 통계가 다 비어 있지 않을 때만 match_stats, 선발(startXI)이 11명인 팀만 lineups.
  warnings noStatistics(두 팀 다 없음)·incompleteStatistics(한 팀만)·incompleteTeamLineup(11명 아님)·noTeamLineup(그 팀 라인업 없음)
- actual과 official은 kind가 달라 서로 덮어쓰지 않는다. official은 시작 전(NS)에 받은 원본만 넣는다(시작·종료된 원본은 거부)
- 선발 매핑: players.apifootball_id가 있으면 그것(saved). 없으면 후보 안에서 이름(악센트·대소문자 무시) → 포지션으로 짝을 찾는다.
    actual   후보 = 그 경기·그 팀의 FPL 선발(player_match_stats.started). 남은 후보가 하나씩이면 그 둘도 짝(leftover)
    official 후보 = 그 팀 지금 소속 선수(players.team_id, status가 u·n이 아님). 후보가 많아 더 엄격하게:
             포지션이 맞지 않는 후보는 빼고(골키퍼↔필드 등. 여러 단어 전체 이름이 그대로 같으면 빼지 않는다),
             약한 이름 단계(마지막 단어·겹치는 단어)는 포지션이 같아야 하며, '남은 한 쌍' 규칙은 쓰지 않는다
  짝의 단계: strong = 여러 단어 전체 이름 일치(포지션 무관), 한 단어 이름 = web_name + 같은 포지션,
                      또는 성 일치 + COMPATIBLE 포지션 + API 이름 첫 글자(이니셜이든 다 적힌 이름이든) = FPL first_name 첫 글자.
             weak = 그 밖의 이름 일치(한 단어 이름인데 포지션이 다름, 성 일치인데 포지션·첫 글자가 다름, 마지막 단어,
                    겹치는 단어). leftover = 남은 한 쌍
  strong만 players.apifootball_id에 저장한다. weak·leftover는 그 라인업에만 쓰고 저장하지 않는다(다음 적재에서 다시 찾는다).
  성만 같고 이름 첫 글자와 포지션이 둘 다 다르면(D. Henderson GK ↔ Jordan Henderson MID) 어느 단계에서도 짝이 아니다.
  서로 다른 API 선수가 같은 선수에 strong으로 붙으면 저장하지 않고 conflicts로 보고,
  못 찾은 선발은 player_id null로 남기고 unmapped로 보고한다
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from common import api_football as af
from common import storage
from load_to_rds import player_ratings
from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, as_int, as_utc, counters_of

METHOD = "api-football"
LINES = {"G": "GKP", "D": "DEF", "M": "MID", "F": "FWD"}
# 공식 선발 매핑(스쿼드 후보)에서 API pos와 함께 볼 수 있는 FPL 포지션. FPL은 윙어·풀백을 MID로 두는 경우가 많다
COMPATIBLE = {"G": {"GKP"}, "D": {"DEF", "MID"}, "M": {"DEF", "MID", "FWD"}, "F": {"MID", "FWD"}}
# NFKD로 나뉘지 않는 글자
TRANSLIT = str.maketrans({"ø": "o", "æ": "ae", "ß": "ss", "đ": "d", "ł": "l", "ı": "i", "œ": "oe", "þ": "th",
                          "ð": "d"})


@dataclass(frozen=True)
class Starter:
    api_id: int | None
    name: str
    pos: str
    grid: str | None
    index: int


@dataclass(frozen=True)
class TeamLineup:
    api_team_id: int
    formation: str | None
    starters: tuple
    complete: bool = True  # API startXI가 11명 (수집 쪽 af.lineup_state와 같은 기준. pos가 이상해 뺀 선수와는 따로)


@dataclass(frozen=True)
class FixtureRow:
    api_fixture_id: int
    season: int
    api_home: int
    api_away: int
    fetched_at: datetime
    home_stats: list | None
    away_stats: list | None
    lineups: tuple = field(default=())
    # 선수 평점 (api-football-fixtures만 읽는다. 킥오프 전 원본에는 없다)
    ratings: player_ratings.FixtureRatings = player_ratings.NO_RATINGS


def _fetched_at(bundle, fixture_id, key):
    value = (bundle.get("fetchedAt") or {}).get(str(fixture_id))
    if value:
        return as_utc(value, f"fetchedAt[{fixture_id}]")
    # fetchedAt이 없는 예전 묶음은 저장 시각(키의 날짜·분, UTC)을 쓴다
    return storage.key_time(key)


def read_bundle(store, key):
    return {"key": key, "bundle": storage.load_raw(store, key)}


def _starters(lineup, what, warnings):
    """선발 목록. pos가 없거나 모르는 값인 선수는 빼고(warnings noPosition·unknownPosition),
    grid가 "행:열"이 아니면 그 선수의 grid만 None으로 둔다(warnings badGrid)."""
    start = lineup.get("startXI")
    if not isinstance(start, list):
        raise ParseError(f"{what}: startXI missing")
    starters = []
    for i, entry in enumerate(start):
        p = entry["player"]
        pos = p.get("pos")
        if pos is None:
            warnings.add("noPosition")
            continue
        if pos not in LINES:
            warnings.add("unknownPosition")
            continue
        grid = p.get("grid")
        if grid is not None and not re.fullmatch(r"\d+:\d+", str(grid)):
            warnings.add("badGrid")
            grid = None
        starters.append(Starter(p.get("id"), p.get("name") or "", pos, None if grid is None else str(grid), i))
    return tuple(starters)


def _parse(payload, reject, with_ratings=False):
    """reject(경기)가 이유(문자열)를 돌려주면 그 경기는 skippedBy에 세고 건너뛴다. with_ratings면 선수 평점도 읽는다."""
    bundle, key = payload["bundle"], payload["key"]
    try:
        fixtures = bundle["fixtures"]
    except (KeyError, TypeError) as e:
        raise ParseError("bundle has no fixtures") from e
    if not isinstance(fixtures, dict):
        raise ParseError(f"bundle fixtures must be an object, got {type(fixtures).__name__}")
    rows = []
    skipped, warnings = SkipCounter(), SkipCounter()
    for fixture_key, envelope in fixtures.items():
        what = f"fixtures[{fixture_key}]"
        try:
            f = af.fixture_of(envelope)
            if f is None:
                skipped.add("emptyResponse")
                continue
            if f["league"]["id"] != af.EPL_LEAGUE_ID:
                skipped.add("notEpl")
                continue
            reason = reject(f)
            if reason:
                skipped.add(reason)
                continue
            fixture_id = as_int(f["fixture"]["id"], f"{what}.fixture.id")
            home, away = as_int(f["teams"]["home"]["id"], what), as_int(f["teams"]["away"]["id"], what)
            stats = {s["team"]["id"]: s["statistics"] for s in f.get("statistics") or []}
            for team_stats in stats.values():
                if not isinstance(team_stats, list):
                    raise ParseError(f"{what}: statistics must be a list of {{type, value}}")
            lineups = tuple(TeamLineup(as_int(lu["team"]["id"], what), lu.get("formation"),
                                       _starters(lu, f"{what}.lineups[{j}]", warnings),
                                       len(lu["startXI"]) == af.STARTERS)
                            for j, lu in enumerate(f.get("lineups") or []))
            ratings = player_ratings.parse_fixture(f) if with_ratings else player_ratings.NO_RATINGS
            rows.append(FixtureRow(fixture_id, as_int(f["league"]["season"], f"{what}.league.season"), home, away,
                                   _fetched_at(bundle, fixture_id, key), stats.get(home), stats.get(away), lineups,
                                   ratings))
        except (KeyError, TypeError, IndexError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
        except AttributeError as e:
            # 객체가 올 자리에 null·목록 등이 오면 .get이 AttributeError를 낸다. 다른 모양 오류처럼 ParseError로
            raise ParseError(f"{what}: not an object ({e})") from e
    run, backfill = bundle.get("run"), bundle.get("backfill")
    return Rows(rows, skipped.counts, warnings.counts, collector_run=run if isinstance(run, dict) else None,
                collector_backfill=backfill if isinstance(backfill, dict) else None)


def parse_bundle(payload):
    """api-football-fixtures: 끝난 경기만. 선수 평점도 읽는다."""
    return _parse(payload, lambda f: None if af.is_finished(f) else "notFinished", with_ratings=True)


def _not_official(f):
    status = f["fixture"]["status"]["short"]
    if status != af.NOT_STARTED:
        return "alreadyStarted" if status in af.STARTED else "notScheduled"
    if af.lineup_state(f) != "complete":
        return "incompleteLineup"
    return None


def parse_official(payload):
    """api-football-lineups: 시작 전(NS)에 받았고 두 팀 선발 11명씩이 다 있는 경기만."""
    return _parse(payload, _not_official)


# 이름 매핑

def normalize(name):
    text = unicodedata.normalize("NFKD", (name or "").lower().translate(TRANSLIT))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _api_keys(name):
    """API 이름의 비교 키: 전체, 성(첫 이니셜·첫 이름을 뗀 나머지), 마지막 단어."""
    full = normalize(name)
    tokens = full.split()
    keys = {"full": full}
    if len(tokens) > 1:
        keys["surname"] = " ".join(tokens[1:])
        keys["last"] = tokens[-1]
    else:
        keys["surname"] = keys["last"] = full
    return keys


def _fpl_keys(player):
    first, second, web = normalize(player["first_name"]), normalize(player["second_name"]), normalize(player["web_name"])
    tokens = set(f"{first} {second} {web}".split())
    return {"full": {f"{first} {second}".strip(), web}, "surname": {second, web}, "last": {second.split()[-1] if second
                                                                                            else "", web.split()[-1] if web else ""},
            "tokens": tokens}


def _name_tier(api, fpl):
    """0 = 전체 이름 일치, 1 = 성 일치, 2 = 마지막 단어 일치, 3 = 4글자 이상 단어 겹침, None = 안 맞음."""
    if api["full"] in fpl["full"]:
        return 0
    if api["surname"] in fpl["surname"] or api["full"] in fpl["surname"]:
        return 1
    if api["last"] and api["last"] in fpl["last"]:
        return 2
    if any(len(t) >= 4 and t in fpl["tokens"] for t in api["full"].split()):
        return 3
    return None


def _first_letter(name):
    """API 이름의 첫 단어 첫 글자. 'D. Henderson'·'Dean Henderson' → 'd'. 한 단어 이름은 None."""
    tokens = normalize(name).split()
    return tokens[0][0] if len(tokens) > 1 else None


def _fpl_first_letter(player):
    first = normalize(player["first_name"])
    return first[0] if first else None


def is_full_name(starter):
    """API 이름이 여러 단어인가 ('Martin Ødegaard', 'B. Fernandes'). 한 단어('Gabriel', 'Rodri')는 web_name과만 맞는다."""
    return len(normalize(starter.name).split()) > 1


def is_strong(starter, player, tier):
    """저장해도 되는 짝인가.

    tier 0  여러 단어 이름이 그대로 같으면 포지션과 관계없이 strong. 한 단어 이름(= web_name)은 포지션이 같을 때만.
            COMPATIBLE은 M ↔ DEF를 허용해 'Gabriel'(M)이 DEF 'Gabriel'에 붙으므로, 다른 단서가 없는 한 단어 이름은 더 엄격하게 본다
    tier 1  성 일치 + COMPATIBLE 포지션 + API 이름의 첫 글자(이니셜 'D.'이든 다 적힌 'Dean'이든)가 FPL first_name 첫 글자와 같음.
            API 이름이 성 한 단어뿐이면 첫 글자를 볼 수 없어 포지션만 본다
    그 밖은 weak
    """
    if tier == 0:
        return is_full_name(starter) or player["position"] == LINES[starter.pos]
    compatible = player["position"] in COMPATIBLE[starter.pos]
    if tier != 1 or not compatible:
        return False
    first = _first_letter(starter.name)
    return first is None or first == _fpl_first_letter(player)


def contradicts(starter, player, tier):
    """성만 같고 이름 첫 글자와 포지션이 둘 다 다르면 다른 선수다 (D. Henderson GK ↔ Jordan Henderson MID)."""
    if tier not in (1, 2):
        return False
    first = _first_letter(starter.name)
    fpl_first = _fpl_first_letter(player)
    return (first is not None and fpl_first is not None and first != fpl_first
            and player["position"] != LINES[starter.pos])


def match_starters(starters, candidates, players, squad=False):
    """API 선발(아직 매핑 안 된 것)과 후보를 짝짓는다. {api_id: (player_id, 단계)}, 단계 = strong | weak | leftover.

    squad=False: 후보 = 그 경기 FPL 선발. 포지션은 동점일 때만 보고, 마지막에 하나씩 남으면 짝을 짓는다
    squad=True:  후보 = 그 팀 스쿼드. 포지션이 맞지 않는 후보는 빼고, 약한 단계(2·3)는 포지션이 같아야 하며, 남은 한 쌍 규칙은 없다
    어느 경우든 contradicts인 후보와는 짝을 짓지 않는다
    """
    pairs = {}
    left_api = [s for s in starters if s.api_id is not None]
    left_fpl = set(candidates)

    def tier_of(s, p):
        return _name_tier(_api_keys(s.name), _fpl_keys(players[p]))

    for tier in range(4):
        proposals = {}
        for s in left_api:
            hits = [p for p in left_fpl if tier_of(s, p) == tier and not contradicts(s, players[p], tier)]
            if squad and not (tier == 0 and is_full_name(s)):  # 여러 단어 전체 이름이 같으면 포지션으로 빼지 않는다
                allowed = {LINES[s.pos]} if tier >= 2 else COMPATIBLE[s.pos]
                hits = [p for p in hits if players[p]["position"] in allowed]
            if len(hits) > 1:
                same_pos = [p for p in hits if players[p]["position"] == LINES[s.pos]]
                hits = same_pos if len(same_pos) == 1 else hits
            if len(hits) == 1:
                proposals.setdefault(hits[0], []).append(s)
        for player_id, wanted_by in proposals.items():
            if len(wanted_by) == 1:  # 같은 후보를 두 API 선수가 원하면 이 단계에서는 짓지 않는다
                s = wanted_by[0]
                pairs[s.api_id] = (player_id, "strong" if is_strong(s, players[player_id], tier) else "weak")
        left_api = [s for s in left_api if s.api_id not in pairs]
        left_fpl -= {p for p, _ in pairs.values()}
    if not squad and len(left_api) == 1 and len(left_fpl) == 1:
        s, p = left_api[0], next(iter(left_fpl))
        if not contradicts(s, players[p], tier_of(s, p)):
            pairs[s.api_id] = (p, "leftover")
    return pairs


def slots(team, mapped, stages=None):
    """Lineup.Slot 형식 + 매핑 흔적. 줄마다 grid(행, 열) 순으로 order 1, 2, ... (grid가 없으면 API 순서)"""
    stages = stages or {}
    by_line = {}
    for s in team.starters:
        by_line.setdefault(LINES[s.pos], []).append(s)
    result = []
    for line in ("GKP", "DEF", "MID", "FWD"):
        group = sorted(by_line.get(line, []),
                       key=lambda s: tuple(int(x) for x in s.grid.split(":")) if s.grid else (99, s.index))
        for order, s in enumerate(group, start=1):
            result.append({"player_id": mapped.get(s.api_id), "line": line, "order": order, "badge": None,
                           "grid": s.grid, "apifootball_id": s.api_id, "apifootball_name": s.name or None,
                           "mapped_by": stages.get(s.api_id)})
    return result


# 더 새롭거나 같은 원본일 때만 덮는다. 돌려받은 행이 없으면 오래된 원본이라 막힌 것
UPSERT_STATS = """
INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at)
VALUES (:match_id, CAST(:home AS jsonb), CAST(:away AS jsonb), :fetched_at)
ON CONFLICT (match_id) DO UPDATE SET home_stats = EXCLUDED.home_stats, away_stats = EXCLUDED.away_stats,
    fetched_at = EXCLUDED.fetched_at
WHERE match_stats.fetched_at <= EXCLUDED.fetched_at
RETURNING match_id
"""

# hit_count는 덮지 않는다 (새 행만 NULL). fetched_at이 NULL인 예전 행(V7 전)은 언제나 덮는다
UPSERT_LINEUP = """
INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count, fetched_at)
VALUES (:match_id, :team_id, :kind, :formation, CAST(:players AS jsonb), :method, NULL, :fetched_at)
ON CONFLICT (match_id, team_id, kind) DO UPDATE SET formation = EXCLUDED.formation, players = EXCLUDED.players,
    method = EXCLUDED.method, fetched_at = EXCLUDED.fetched_at
WHERE lineups.fetched_at IS NULL OR lineups.fetched_at <= EXCLUDED.fetched_at
RETURNING match_id
"""


STAGES = ("saved", "strong", "weak", "leftover")


class _Linker:
    """이번 적재의 선수 매핑 상태: 저장된 짝, 새로 찾은(strong) 짝, 충돌·못 찾은 선수.

    saved = 적재 전 DB에 있던 짝 + 이번 적재 앞 경기에서 strong으로 찾은 짝. weak·leftover는 그 라인업에만 쓴다.
    """

    def __init__(self, con):
        self.players = {r[0]: {"first_name": r[1] or "", "second_name": r[2] or "", "web_name": r[3],
                               "position": r[4], "apifootball_id": r[5]}
                        for r in con.run("SELECT player_id, first_name, second_name, web_name, position, "
                                         "apifootball_id FROM players")}
        self.api_to_player = {p["apifootball_id"]: pid for pid, p in self.players.items()
                              if p["apifootball_id"] is not None}
        self.new_links, self.conflicts, self.unmapped = {}, [], []

    def map_team(self, team, candidates, fixture_id, squad):
        """({api_id: player_id}, {api_id: 단계}). 단계 = saved | strong | weak | leftover."""
        players = self.players
        mapped = {s.api_id: self.api_to_player[s.api_id] for s in team.starters if s.api_id in self.api_to_player}
        stages = dict.fromkeys(mapped, "saved")
        open_starters = [s for s in team.starters if s.api_id not in mapped]
        # 이미 다른 API 선수와 이어진 선수는 후보에서 뺀다
        open_candidates = {p for p in candidates if p not in mapped.values()
                           and players[p]["apifootball_id"] is None and p not in self.new_links.values()}
        for api_id, (player_id, stage) in match_starters(open_starters, open_candidates, players, squad).items():
            mapped[api_id] = player_id
            stages[api_id] = stage
            if stage == "strong":
                self.new_links[api_id] = player_id
                self.api_to_player[api_id] = player_id
        # 이름으로 strong인데 그 선수가 이미 다른 API 선수와 이어진 경우 = 충돌 (저장하지 않음)
        taken = {p for p in candidates if p not in open_candidates and p not in mapped.values()}
        for s in team.starters:
            if s.api_id in mapped:
                continue
            keys = _api_keys(s.name)
            clash = [p for p in taken if is_strong(s, players[p], _name_tier(keys, _fpl_keys(players[p])))]
            if clash:
                self.conflicts.append({"apiFootballId": s.api_id, "name": s.name, "fplPlayerId": clash[0],
                                       "fixture": fixture_id})
            else:
                self.unmapped.append({"apiFootballId": s.api_id, "name": s.name, "fixture": fixture_id})
        return mapped, stages

    def warn(self, warnings):
        """못 찾은 선발(players에 아직 없는 새 선수 포함)과 충돌을 warnings에 센다."""
        if self.unmapped:
            warnings.add("unmappedStarters", len(self.unmapped))
        if self.conflicts:
            warnings.add("linkConflicts", len(self.conflicts))

    def save_links(self, con):
        for api_id, player_id in self.new_links.items():
            con.run("UPDATE players SET apifootball_id = :a WHERE player_id = :p AND apifootball_id IS NULL",
                    a=api_id, p=player_id)


def team_map(con):
    """{API-Football 팀 id: team_id}."""
    return {r[0]: r[1] for r in con.run("SELECT apifootball_id, team_id FROM teams WHERE apifootball_id IS NOT NULL")}


def find_match(con, row, teams, skipped):
    """(match_id, 홈 team_id, 원정 team_id, 저장된 apifootball_fixture_id). 못 찾으면 이유를 skipped에 세고 None.
    읽기만 한다 (평점 백필 모드도 쓴다)."""
    home, away = teams.get(row.api_home), teams.get(row.api_away)
    if home is None or away is None:
        skipped.add("unknownTeam")
        return None
    found = con.run("SELECT match_id, apifootball_fixture_id FROM matches "
                    "WHERE season = :s AND home_team_id = :h AND away_team_id = :a",
                    s=row.season, h=home, a=away)
    if not found:
        skipped.add("matchNotFound")
        return None
    match_id, current = found[0]
    return match_id, home, away, current


def _resolve(con, rows, skipped):
    """[(행, match_id, 홈 team_id, 원정 team_id)]와 바뀐 경기 ID 목록. 받은 시각 순이라 같은 경기가 두 번이면 나중 것이 이긴다.
    찾은 경기의 matches.apifootball_fixture_id를 이 원본 값으로 잇는다."""
    teams = team_map(con)
    resolved, changed = [], []
    for row in sorted(rows, key=lambda r: r.fetched_at):
        found = find_match(con, row, teams, skipped)
        if found is None:
            continue
        match_id, home, away, current = found
        if current is not None and current != row.api_fixture_id:
            changed.append({"matchId": match_id, "from": current, "to": row.api_fixture_id})
        con.run("UPDATE matches SET apifootball_fixture_id = :af WHERE match_id = :m "
                "AND apifootball_fixture_id IS DISTINCT FROM :af", af=row.api_fixture_id, m=match_id)
        resolved.append((row, match_id, home, away))
    return resolved, changed


def _upsert_lineup(con, kind, row, match_id, team_id, team, mapped, stages):
    """썼으면 True, 저장된 라인업이 더 새로워 막혔으면 False."""
    return bool(con.run(UPSERT_LINEUP, match_id=match_id, team_id=team_id, kind=kind, formation=team.formation,
                        players=json.dumps(slots(team, mapped, stages), ensure_ascii=False), method=METHOD,
                        fetched_at=row.fetched_at))


class _Writes:
    """경기별 쓰기 결과: 막힌 쓰기 수(stale)와, 쓰려던 것이 모두 막힌 경기(olderThanStored)."""

    def __init__(self):
        self.stale = {"stats": 0, "lineups": 0}
        self.written = self.blocked = 0

    def start(self):
        self.written = self.blocked = 0

    def record(self, what, ok):
        if ok:
            self.written += 1
        else:
            self.blocked += 1
            self.stale[what] += 1

    def fixture_done(self, skipped):
        """쓴 것이 하나라도 있으면 1(upserted). 쓰려던 것이 모두 막혔으면 olderThanStored로 세고 0."""
        if self.written == 0 and self.blocked > 0:
            skipped.add("olderThanStored")
            return 0
        return 1


def upsert_bundle(con, rows):
    """api-football-fixtures → apifootball_fixture_id, match_stats, lineups(actual), match_player_ratings."""
    skipped, warnings = counters_of(rows)
    linker = _Linker(con)
    differences = []
    totals = {"starters": 0, "mapped": 0, "agreeWithFpl": 0}
    by_stage = {stage: {"mapped": 0, "agreeWithFpl": 0} for stage in STAGES}
    upserted = 0

    resolved, changed = _resolve(con, rows, skipped)
    match_ids = [m for _, m, _, _ in resolved]
    fpl_starters = {}
    if match_ids:
        for match_id, team_id, player_id in con.run(
                "SELECT match_id, team_id, player_id FROM player_match_stats "
                "WHERE started AND match_id = ANY(CAST(:ids AS integer[]))", ids=match_ids):
            fpl_starters.setdefault((match_id, team_id), set()).add(player_id)

    writes = _Writes()
    for row, match_id, home, away in resolved:
        writes.start()
        # 빠진 것은 쓰지 않고(저장된 값을 그대로 둔다) warnings에 센다. 경기는 넣었으므로 skippedBy가 아니다
        filled = sum(1 for s in (row.home_stats, row.away_stats) if s)
        if filled == 2:
            writes.record("stats", con.run(UPSERT_STATS, match_id=match_id,
                                           home=json.dumps(row.home_stats, ensure_ascii=False),
                                           away=json.dumps(row.away_stats, ensure_ascii=False),
                                           fetched_at=row.fetched_at))
        else:
            warnings.add("noStatistics" if filled == 0 else "incompleteStatistics")
        seen = set()
        for team in row.lineups:
            team_id = {row.api_home: home, row.api_away: away}.get(team.api_team_id)
            if team_id is None:
                warnings.add("lineupTeamNotInMatch")
                continue
            seen.add(team_id)
            if not team.complete:
                warnings.add("incompleteTeamLineup")
                continue
            candidates = fpl_starters.get((match_id, team_id), set())
            if not candidates:
                warnings.add("noFplStarters")  # fpl-history를 아직 적재하지 않았거나 그 경기 기록이 없다 (적재 순서)
            mapped, stages = linker.map_team(team, candidates, row.api_fixture_id, squad=False)
            agree = sum(1 for s in team.starters if mapped.get(s.api_id) in candidates)
            for api_id, stage in stages.items():
                by_stage[stage]["mapped"] += 1
                by_stage[stage]["agreeWithFpl"] += mapped[api_id] in candidates
            totals["starters"] += len(team.starters)
            totals["mapped"] += sum(1 for s in team.starters if s.api_id in mapped)
            totals["agreeWithFpl"] += agree
            if agree != len(team.starters):
                differences.append({"fixture": row.api_fixture_id, "teamId": team_id, "agree": agree,
                                     "starters": len(team.starters), "fplStarters": len(candidates)})
            writes.record("lineups", _upsert_lineup(con, "actual", row, match_id, team_id, team, mapped, stages))
        for _ in {home, away} - seen:
            warnings.add("noTeamLineup")
        upserted += writes.fixture_done(skipped)

    linker.save_links(con)
    linker.warn(warnings)
    # 평점은 SAVEPOINT 안에서: 평점 쓰기 오류는 평점만 되돌리고 통계·라인업은 그대로 둔다 (ratingsFailed, partial)
    rating_check, rating_error = player_ratings.write(con, resolved, warnings)
    rate = (totals["mapped"] / totals["starters"]) if totals["starters"] else None
    return LoadResult(upserted, skipped.counts, warnings.counts, {
        "lineupCheck": {**totals, "mappingRate": rate, "newPlayerLinks": len(linker.new_links),
                        "teamLineupsDifferentFromFpl": len(differences), "byStage": by_stage},
        "differences": differences,
        "unmapped": linker.unmapped,
        "conflicts": linker.conflicts,
        "fixtureIdChanged": changed,
        "stale": writes.stale,
        "ratingCheck": rating_check,
        **({"ratingsError": rating_error} if rating_error else {}),
    })


def upsert_official(con, rows):
    """api-football-lineups → apifootball_fixture_id, lineups(official). actual 행은 건드리지 않는다."""
    skipped, warnings = counters_of(rows)
    linker = _Linker(con)
    totals = {"starters": 0, "mapped": 0}
    by_stage = {stage: {"mapped": 0} for stage in STAGES}
    squads = {}
    for player_id, team_id in con.run("SELECT player_id, team_id FROM players "
                                      "WHERE status IS NULL OR status NOT IN ('u', 'n')"):
        squads.setdefault(team_id, set()).add(player_id)
    upserted = 0

    resolved, changed = _resolve(con, rows, skipped)
    writes = _Writes()
    for row, match_id, home, away in resolved:
        writes.start()
        for team in row.lineups:
            team_id = {row.api_home: home, row.api_away: away}.get(team.api_team_id)
            if team_id is None:
                warnings.add("lineupTeamNotInMatch")
                continue
            if not squads.get(team_id):
                warnings.add("noSquad")  # fpl-bootstrap을 아직 적재하지 않았다 (적재 순서)
            mapped, stages = linker.map_team(team, squads.get(team_id, set()), row.api_fixture_id, squad=True)
            totals["starters"] += len(team.starters)
            totals["mapped"] += sum(1 for s in team.starters if s.api_id in mapped)
            for stage in stages.values():
                by_stage[stage]["mapped"] += 1
            writes.record("lineups", _upsert_lineup(con, "official", row, match_id, team_id, team, mapped, stages))
        upserted += writes.fixture_done(skipped)

    linker.save_links(con)
    linker.warn(warnings)
    rate = (totals["mapped"] / totals["starters"]) if totals["starters"] else None
    return LoadResult(upserted, skipped.counts, warnings.counts, {
        "lineupCheck": {**totals, "mappingRate": rate, "newPlayerLinks": len(linker.new_links), "byStage": by_stage},
        "unmapped": linker.unmapped,
        "conflicts": linker.conflicts,
        "fixtureIdChanged": changed,
        "stale": writes.stale,
    })
