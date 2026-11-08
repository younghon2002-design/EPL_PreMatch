"""API-Football 원본 묶음(api-football-fixtures) → matches.apifootball_fixture_id, match_stats, lineups(kind=actual).

- 경기는 시즌 안의 (홈, 원정) 쌍으로 찾는다(teams.apifootball_id). matches는 apifootball_fixture_id만 바꾼다
- match_stats.home_stats·away_stats는 statistics의 팀별 [{type, value}] 배열 원본 그대로 (xG는 matches에 쓰지 않는다)
- lineups.players는 backend Lineup.Slot 형식 {player_id, line, order, badge} 그대로다. line은 pos(G/D/M/F),
  order는 그 줄 안에서 grid(행, 열) 순 = 뒤에서 앞, 왼쪽에서 오른쪽. 교체 선수는 넣지 않는다.
  원래 자리 "grid" 키는 넣지 않는다: backend가 jsonb를 읽을 때 모르는 키가 있으면 실패한다(Hibernate의 Jackson 3 매퍼,
  UnrecognizedPropertyException, 3-3a 확인). grid는 원본에 남아 있다
- 선발 매핑: players.apifootball_id가 있으면 그것, 없으면 그 경기·그 팀의 FPL 선발(player_match_stats.started) 안에서
  이름(악센트·대소문자 무시) → 포지션 → '남은 후보가 하나씩'이면 짝. 찾은 짝은 players.apifootball_id에 저장한다.
  서로 다른 API 선수가 같은 FPL 선수에 붙으면 저장하지 않고 conflicts로 보고, 못 찾은 선발은 player_id null로 남긴다
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from common import api_football as af
from common import storage
from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, as_int, as_utc

METHOD = "api-football"
LINES = {"G": "GKP", "D": "DEF", "M": "MID", "F": "FWD"}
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


def _fetched_at(bundle, fixture_id, key):
    value = (bundle.get("fetchedAt") or {}).get(str(fixture_id))
    if value:
        return as_utc(value, f"fetchedAt[{fixture_id}]")
    # 수집 함수 묶음은 저장 시각(키의 날짜·분, UTC)을 쓴다
    m = re.match(r"^raw/[^/]+/(\d{4}-\d{2}-\d{2})/(\d{2})(\d{2})\.json$", key)
    return datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:{m.group(3)}:00+00:00")


def read_bundle(store, key):
    return {"key": key, "bundle": storage.load_raw(store, key)}


def _starters(lineup, what):
    start = lineup.get("startXI")
    if not isinstance(start, list):
        raise ParseError(f"{what}: startXI missing")
    starters = []
    for i, entry in enumerate(start):
        p = entry["player"]
        pos = p.get("pos")
        if pos not in LINES:
            raise ParseError(f"{what}.startXI[{i}]: unknown pos {pos!r}")
        grid = p.get("grid")
        if grid is not None and not re.fullmatch(r"\d+:\d+", str(grid)):
            raise ParseError(f"{what}.startXI[{i}]: grid {grid!r} is not row:col")
        starters.append(Starter(p.get("id"), p.get("name") or "", pos, grid, i))
    return tuple(starters)


def parse_bundle(payload):
    bundle, key = payload["bundle"], payload["key"]
    try:
        fixtures = bundle["fixtures"]
    except (KeyError, TypeError) as e:
        raise ParseError("bundle has no fixtures") from e
    rows = []
    skipped = SkipCounter()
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
            if not af.is_finished(f):
                skipped.add("notFinished")
                continue
            fixture_id = as_int(f["fixture"]["id"], f"{what}.fixture.id")
            home, away = as_int(f["teams"]["home"]["id"], what), as_int(f["teams"]["away"]["id"], what)
            stats = {s["team"]["id"]: s["statistics"] for s in f.get("statistics") or []}
            for team_stats in stats.values():
                if not isinstance(team_stats, list):
                    raise ParseError(f"{what}: statistics must be a list of {{type, value}}")
            lineups = tuple(TeamLineup(as_int(lu["team"]["id"], what), lu.get("formation"),
                                       _starters(lu, f"{what}.lineups[{j}]"))
                            for j, lu in enumerate(f.get("lineups") or []))
            rows.append(FixtureRow(fixture_id, as_int(f["league"]["season"], f"{what}.league.season"), home, away,
                                   _fetched_at(bundle, fixture_id, key), stats.get(home), stats.get(away), lineups))
        except (KeyError, TypeError, IndexError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
    return Rows(rows, skipped.counts)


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


def match_starters(starters, candidates, players):
    """API 선발(아직 매핑 안 된 것)과 FPL 선발 후보를 짝짓는다. {api_id: player_id}."""
    pairs = {}
    left_api = [s for s in starters if s.api_id is not None]
    left_fpl = set(candidates)
    for tier in range(4):
        proposals = {}
        for s in left_api:
            keys = _api_keys(s.name)
            hits = [p for p in left_fpl if _name_tier(keys, _fpl_keys(players[p])) == tier]
            if len(hits) > 1:
                same_pos = [p for p in hits if players[p]["position"] == LINES[s.pos]]
                hits = same_pos if len(same_pos) == 1 else hits
            if len(hits) == 1:
                proposals.setdefault(hits[0], []).append(s)
        for player_id, wanted_by in proposals.items():
            if len(wanted_by) == 1:  # 같은 후보를 두 API 선수가 원하면 이 단계에서는 짓지 않는다
                pairs[wanted_by[0].api_id] = player_id
        left_api = [s for s in left_api if s.api_id not in pairs]
        left_fpl -= set(pairs.values())
    if len(left_api) == 1 and len(left_fpl) == 1:
        pairs[left_api[0].api_id] = next(iter(left_fpl))
    return pairs


def slots(team, mapped):
    """Lineup.Slot 형식. 줄마다 grid(행, 열) 순으로 order 1, 2, ... (grid가 없으면 API 순서)"""
    by_line = {}
    for s in team.starters:
        by_line.setdefault(LINES[s.pos], []).append(s)
    result = []
    for line in ("GKP", "DEF", "MID", "FWD"):
        group = sorted(by_line.get(line, []),
                       key=lambda s: tuple(int(x) for x in s.grid.split(":")) if s.grid else (99, s.index))
        for order, s in enumerate(group, start=1):
            result.append({"player_id": mapped.get(s.api_id), "line": line, "order": order, "badge": None})
    return result


UPSERT_STATS = """
INSERT INTO match_stats (match_id, home_stats, away_stats, fetched_at)
VALUES (:match_id, CAST(:home AS jsonb), CAST(:away AS jsonb), :fetched_at)
ON CONFLICT (match_id) DO UPDATE SET home_stats = EXCLUDED.home_stats, away_stats = EXCLUDED.away_stats,
    fetched_at = EXCLUDED.fetched_at
"""

UPSERT_LINEUP = """
INSERT INTO lineups (match_id, team_id, kind, formation, players, method, hit_count)
VALUES (:match_id, :team_id, 'actual', :formation, CAST(:players AS jsonb), :method, NULL)
ON CONFLICT (match_id, team_id, kind) DO UPDATE SET formation = EXCLUDED.formation, players = EXCLUDED.players,
    method = EXCLUDED.method, hit_count = NULL
"""


def upsert_bundle(con, rows):
    skipped = SkipCounter(getattr(rows, "skipped", {}))
    teams = {r[0]: r[1] for r in con.run("SELECT apifootball_id, team_id FROM teams WHERE apifootball_id IS NOT NULL")}
    players = {r[0]: {"first_name": r[1] or "", "second_name": r[2] or "", "web_name": r[3], "position": r[4],
                      "apifootball_id": r[5]}
               for r in con.run("SELECT player_id, first_name, second_name, web_name, position, apifootball_id "
                                "FROM players")}
    api_to_player = {p["apifootball_id"]: pid for pid, p in players.items() if p["apifootball_id"] is not None}
    new_links = {}
    conflicts, unmapped, differences = [], [], []
    totals = {"starters": 0, "mapped": 0, "agreeWithFpl": 0}
    upserted = 0

    resolved = []
    for row in sorted(rows, key=lambda r: r.fetched_at):
        home, away = teams.get(row.api_home), teams.get(row.api_away)
        if home is None or away is None:
            skipped.add("unknownTeam")
            continue
        found = con.run("SELECT match_id FROM matches WHERE season = :s AND home_team_id = :h AND away_team_id = :a",
                        s=row.season, h=home, a=away)
        if not found:
            skipped.add("matchNotFound")
            continue
        resolved.append((row, found[0][0], home, away))
    match_ids = [m for _, m, _, _ in resolved]
    fpl_starters = {}
    if match_ids:
        for match_id, team_id, player_id in con.run(
                "SELECT match_id, team_id, player_id FROM player_match_stats "
                "WHERE started AND match_id = ANY(CAST(:ids AS integer[]))", ids=match_ids):
            fpl_starters.setdefault((match_id, team_id), set()).add(player_id)

    for row, match_id, home, away in resolved:
        con.run("UPDATE matches SET apifootball_fixture_id = :af WHERE match_id = :m "
                "AND apifootball_fixture_id IS DISTINCT FROM :af", af=row.api_fixture_id, m=match_id)
        if row.home_stats is not None and row.away_stats is not None:
            con.run(UPSERT_STATS, match_id=match_id, home=json.dumps(row.home_stats, ensure_ascii=False),
                    away=json.dumps(row.away_stats, ensure_ascii=False), fetched_at=row.fetched_at)
        else:
            skipped.add("noStatistics")
        for team in row.lineups:
            team_id = {row.api_home: home, row.api_away: away}.get(team.api_team_id)
            if team_id is None:
                skipped.add("lineupTeamNotInMatch")
                continue
            candidates = fpl_starters.get((match_id, team_id), set())
            mapped = {s.api_id: api_to_player[s.api_id] for s in team.starters if s.api_id in api_to_player}
            open_starters = [s for s in team.starters if s.api_id not in mapped]
            # 이미 다른 API 선수와 이어진 FPL 선수는 후보에서 뺀다
            open_candidates = {p for p in candidates if p not in mapped.values()
                               and players[p]["apifootball_id"] is None and p not in new_links.values()}
            for api_id, player_id in match_starters(open_starters, open_candidates, players).items():
                mapped[api_id] = player_id
                new_links[api_id] = player_id
                api_to_player[api_id] = player_id
            # 이름으로는 맞는데 그 FPL 선수가 이미 다른 API 선수와 이어진 경우 = 충돌 (저장하지 않음)
            taken = {p for p in candidates if p not in open_candidates and p not in mapped.values()}
            for s in team.starters:
                if s.api_id in mapped:
                    continue
                keys = _api_keys(s.name)
                clash = [p for p in taken if _name_tier(keys, _fpl_keys(players[p])) in (0, 1)]
                if clash:
                    conflicts.append({"apiFootballId": s.api_id, "name": s.name, "fplPlayerId": clash[0],
                                      "fixture": row.api_fixture_id})
                else:
                    unmapped.append({"apiFootballId": s.api_id, "name": s.name, "fixture": row.api_fixture_id})
            agree = sum(1 for s in team.starters if mapped.get(s.api_id) in candidates)
            totals["starters"] += len(team.starters)
            totals["mapped"] += sum(1 for s in team.starters if s.api_id in mapped)
            totals["agreeWithFpl"] += agree
            if agree != len(team.starters):
                differences.append({"fixture": row.api_fixture_id, "teamId": team_id, "agree": agree,
                                     "starters": len(team.starters), "fplStarters": len(candidates)})
            con.run(UPSERT_LINEUP, match_id=match_id, team_id=team_id, formation=team.formation,
                    players=json.dumps(slots(team, mapped), ensure_ascii=False), method=METHOD)
        upserted += 1

    for api_id, player_id in new_links.items():
        con.run("UPDATE players SET apifootball_id = :a WHERE player_id = :p AND apifootball_id IS NULL",
                a=api_id, p=player_id)
    rate = (totals["mapped"] / totals["starters"]) if totals["starters"] else None
    return LoadResult(upserted, skipped.total, {
        "skippedBy": skipped.counts,
        "lineupCheck": {**totals, "mappingRate": rate, "newPlayerLinks": len(new_links),
                        "teamLineupsDifferentFromFpl": len(differences)},
        "differences": differences,
        "unmapped": unmapped,
        "conflicts": conflicts,
    })
