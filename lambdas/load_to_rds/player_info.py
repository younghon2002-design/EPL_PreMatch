"""선수 정보 적재 (docs/intent/stage-player-info.md, 12-1): 팀 명단 원본 → players의 V14 열.

football-data-teams (collect-player-info fd-squads, 스냅숏)
    football-data 팀 명단 선수 ↔ FPL 선수를 팀 안에서 1:1로 짝짓는다(load_to_rds/player_match: 정확 → 악센트 →
    성만(생년월일 같음) → 생년월일 단독). 이미 저장된 footballdata_id가 있으면 그 짝을 먼저 쓴다(같은 원본을 다시 넣어도
    같은 결과). 짝마다 footballdata_id·fd_birth_date·nationality(영어 원문)를 쓴다. 바뀐 값만 고친다.
    FPL과 생년월일이 다른 짝은 birthDateConflicts 목록으로 남긴다(어느 값을 보일지는 backend PlayerInfo, 계획 ③).
    이어서 한글 사전(common/names_ko.json)을 모든 선수에 적용한다: players.name_ko(fpl_code로)·nationality_ko(국적
    원문으로). 사전에 없으면 NULL. 사전이 바뀐 배포 뒤 첫 football-data 적재(세션마다)에 반영된다.

api-football-squads (collect-player-info af-squads, 증분)
    API-Football 팀 명단 선수 ↔ 그 팀 FPL 선수(status u·n 제외)를 공식 선발 매핑과 같은 규칙으로 짓는다
    (api_football.match_starters, squad=True). 사진 짝(apifootball_id) 저장 규칙(결정 ①):
        strong            저장 (apifootball_match = 'squad-strong')
        weak              API 나이와 FPL(없으면 football-data) 생년월일로 센 나이가 ±1 안이고 포지션이 같을 때만 저장
                          ('squad-weak'). 아니면 weakRejected
    이미 apifootball_id가 있는 선수와 이미 다른 선수에게 쓰인 API id는 다시 짓지 않는다(빈 칸만 채움, UNIQUE).
    등번호(shirt_number)는 API 선수가 짝(이번 적재 포함)이 있고 그 선수의 지금 팀(players.team_id)이 그 명단의
    팀일 때만 쓴다(1~99가 아니면 쓰지 않는다).

두 적재 모두 짝을 못 찾은 선수는 unmatched 목록(최대 MAX_LIST)과 warnings로 남긴다. 매핑 품질 경고라 status는
바뀌지 않는다(handler.MAPPING_WARNINGS). 목록·단계별 수는 collection_runs.details에도 남는다(handler.RUN_DETAIL_KEYS).
"""

from dataclasses import dataclass
from datetime import date

from load_to_rds.api_football import LINES, Starter, match_starters
from load_to_rds.base import (LoadResult, ParseError, Rows, SkipCounter, as_int, as_optional_date, as_utc,
                              counters_of)
from common import names_ko
from load_to_rds.player_match import Named, match_one_to_one, same_birth_date

COLLECTOR = "collect-player-info"
FD_SOURCE = "football-data-teams"
AF_SOURCE = "api-football-squads"
MAX_LIST = 200
# API-Football 팀 명단 포지션 → 공식 선발 매핑의 pos (G·D·M·F)
AF_POSITIONS = {"Goalkeeper": "G", "Defender": "D", "Midfielder": "M", "Attacker": "F"}
WEAK_AGE_TOLERANCE = 1


def _players(con):
    """{player_id: 선수 dict} (매칭에 쓰는 열)."""
    rows = con.run("SELECT player_id, team_id, first_name, second_name, web_name, known_name, position, status, "
                   "fpl_birth_date, fd_birth_date, footballdata_id, apifootball_id FROM players")
    return {r[0]: {"team_id": r[1], "first_name": r[2] or "", "second_name": r[3] or "", "web_name": r[4],
                   "known_name": r[5] or "", "position": r[6], "status": r[7], "fpl_birth_date": r[8],
                   "fd_birth_date": r[9], "footballdata_id": r[10], "apifootball_id": r[11]} for r in rows}


def _team_tla(con):
    return {r[0]: r[1] for r in con.run("SELECT team_id, tla FROM teams")}


def _capped(items):
    return items[:MAX_LIST]


# football-data-teams

@dataclass(frozen=True)
class FdPlayer:
    fd_id: int
    team_id: int
    name: str
    birth_date: date | None
    nationality: str | None


def parse_fd_teams(payload):
    teams = payload.get("teams") if isinstance(payload, dict) else None
    if not isinstance(teams, list):
        raise ParseError("football-data teams payload has no teams list")
    rows, skipped = [], SkipCounter()
    for i, team in enumerate(teams):
        what = f"teams[{i}]"
        try:
            team_id = as_int(team["id"], f"{what}.id")
            squad = team["squad"]
            if not isinstance(squad, list):
                raise ParseError(f"{what}.squad is not a list")
            for j, p in enumerate(squad):
                pw = f"{what}.squad[{j}]"
                name = p["name"]
                if not isinstance(name, str) or not name.strip():
                    skipped.add("noName")
                    continue
                nationality = p.get("nationality")
                rows.append(FdPlayer(as_int(p["id"], f"{pw}.id"), team_id, name.strip(),
                                     as_optional_date(p.get("dateOfBirth"), f"{pw}.dateOfBirth"),
                                     nationality.strip()[:50] if isinstance(nationality, str) and nationality.strip()
                                     else None))
        except (KeyError, TypeError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
    if teams and not rows:
        raise ParseError(f"football-data teams: no players ({skipped.counts})")
    return Rows(rows, skipped.counts)


UPDATE_FD = """
UPDATE players SET footballdata_id = :fd_id, fd_birth_date = :birth, nationality = :nationality, updated_at = now()
WHERE player_id = :player_id AND (footballdata_id IS NULL OR footballdata_id = :fd_id)
  AND (footballdata_id IS NULL OR fd_birth_date IS DISTINCT FROM :birth OR nationality IS DISTINCT FROM :nationality)
"""


def upsert_fd_teams(con, rows):
    skipped, warnings = counters_of(rows)
    players = _players(con)
    tla = _team_tla(con)
    linked = {p["footballdata_id"]: pid for pid, p in players.items() if p["footballdata_id"] is not None}
    by_fd = {r.fd_id: r for r in rows}
    pairs = {}      # fd_id → (player_id, 단계)
    unmatched = []
    stages = {"saved": 0, "exact": 0, "accent": 0, "surname": 0, "dob": 0}
    by_team = {}
    for r in rows:
        if r.team_id not in tla:
            skipped.add("unknownTeam")
            continue
        if r.fd_id in linked:
            pairs[r.fd_id] = (linked[r.fd_id], "saved")
            continue
        by_team.setdefault(r.team_id, []).append(r)

    def birth(item, player):
        return same_birth_date(item.birth_date, player["fpl_birth_date"])

    for team_id, team_rows in by_team.items():
        taken = {pid for pid, _ in pairs.values()}
        candidates = {pid for pid, p in players.items() if p["team_id"] == team_id
                      and p["footballdata_id"] is None and pid not in taken}
        items = [Named(r.fd_id, r.name, r.birth_date) for r in team_rows]
        found, missing = match_one_to_one(items, candidates, players, evidence=birth, by_birth_date=True)
        pairs.update(found)
        for fd_id, reason in missing.items():
            unmatched.append({"name": by_fd[fd_id].name, "team": tla[team_id], "footballDataId": fd_id,
                              "reason": reason or "noMatch"})

    conflicts, upserted = [], 0
    for fd_id, (player_id, stage) in pairs.items():
        stages[stage] += 1
        r, p = by_fd[fd_id], players[player_id]
        if r.birth_date and p["fpl_birth_date"] and r.birth_date != p["fpl_birth_date"]:
            conflicts.append({"playerId": player_id, "name": r.name, "fpl": p["fpl_birth_date"].isoformat(),
                              "footballData": r.birth_date.isoformat(), "stage": stage})
        con.run(UPDATE_FD, fd_id=fd_id, birth=r.birth_date, nationality=r.nationality, player_id=player_id)
        upserted += 1
    if unmatched:
        warnings.add("unmatchedPlayers", len(unmatched))
    if conflicts:
        warnings.add("birthDateConflicts", len(conflicts))
    return LoadResult(upserted, skipped.counts, warnings.counts, {
        "matchStages": stages, "unmatched": _capped(unmatched), "birthDateConflicts": _capped(conflicts),
        "namesKo": apply_names_ko(con, names_ko.load())})


NAME_KO = """
UPDATE players p SET name_ko = d.ko, updated_at = now()
FROM (SELECT unnest(CAST(:codes AS integer[])) AS code, unnest(CAST(:kos AS text[])) AS ko) d
WHERE p.fpl_code = d.code AND p.name_ko IS DISTINCT FROM d.ko
RETURNING p.player_id
"""
NAME_KO_CLEAR = """
UPDATE players SET name_ko = NULL, updated_at = now()
WHERE name_ko IS NOT NULL AND (fpl_code IS NULL OR NOT fpl_code = ANY(CAST(:codes AS integer[])))
RETURNING player_id
"""
NATIONALITY_KO = """
UPDATE players p SET nationality_ko = d.ko, updated_at = now()
FROM (SELECT unnest(CAST(:names AS text[])) AS name, unnest(CAST(:kos AS text[])) AS ko) d
WHERE p.nationality = d.name AND p.nationality_ko IS DISTINCT FROM d.ko
RETURNING p.player_id
"""
NATIONALITY_KO_CLEAR = """
UPDATE players SET nationality_ko = NULL, updated_at = now()
WHERE nationality_ko IS NOT NULL AND (nationality IS NULL OR NOT nationality = ANY(CAST(:names AS text[])))
RETURNING player_id
"""


def apply_names_ko(con, names):
    """사전을 players에 옮긴다. 바뀐 행 수와 사전에 없는 지금 선수 수(status u 제외)."""
    codes, kos = list(names.players), list(names.players.values())
    nat_names, nat_kos = list(names.nationalities), list(names.nationalities.values())
    changed = {
        "nameKo": len(con.run(NAME_KO, codes=codes, kos=kos)) + len(con.run(NAME_KO_CLEAR, codes=codes)),
        "nationalityKo": (len(con.run(NATIONALITY_KO, names=nat_names, kos=nat_kos))
                          + len(con.run(NATIONALITY_KO_CLEAR, names=nat_names))),
    }
    missing = con.run("SELECT count(*) FROM players WHERE status IS DISTINCT FROM 'u' AND name_ko IS NULL")[0][0]
    unknown = con.run("SELECT DISTINCT nationality FROM players WHERE nationality IS NOT NULL "
                      "AND nationality_ko IS NULL ORDER BY nationality")
    return {"changed": changed, "dictionaryPlayers": len(codes), "playersWithoutNameKo": missing,
            "nationalitiesNotInDictionary": [r[0] for r in unknown]}


# api-football-squads

@dataclass(frozen=True)
class SquadTeam:
    team_id: int            # 우리 team_id (묶음의 키)
    api_team_id: int
    players: tuple          # (Starter, age, number)


def parse_af_squads(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("teams"), dict):
        raise ParseError("api-football-squads bundle has no teams object")
    fetched_at = as_utc(payload.get("fetchedAt"), "fetchedAt")
    if fetched_at is None:
        raise ParseError("api-football-squads bundle has no fetchedAt")
    rows, skipped, warnings = [], SkipCounter(), SkipCounter()
    for key, envelope in payload["teams"].items():
        what = f"teams[{key}]"
        try:
            team_id = as_int(int(key), what)
            squad = envelope["response"][0]
            entries = []
            for i, p in enumerate(squad["players"]):
                pos = AF_POSITIONS.get(p.get("position"))
                if pos is None:
                    warnings.add("unknownPosition")
                    continue
                number = p.get("number")
                entries.append((Starter(as_int(p["id"], f"{what}.players[{i}].id"), p["name"] or "", pos, None, i),
                                p.get("age") if isinstance(p.get("age"), int) else None,
                                number if isinstance(number, int) and not isinstance(number, bool) else None))
            rows.append(SquadTeam(team_id, as_int(squad["team"]["id"], f"{what}.team.id"), tuple(entries)))
        except (KeyError, TypeError, IndexError, ValueError) as e:
            raise ParseError(f"{what}: unexpected squad shape ({type(e).__name__}: {e})") from e
    run = payload.get("run")
    result = Rows(rows, skipped.counts, warnings.counts, collector_run=run if isinstance(run, dict) else None)
    result.fetched_at = fetched_at
    return result


def age_on(birth, day):
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def weak_is_safe(starter, age, player, day):
    """weak 짝을 저장해도 되는가 (결정 ①): 포지션이 같고, 나이가 ±1 안."""
    if player["position"] != LINES[starter.pos] or age is None:
        return False
    birth = player["fpl_birth_date"] or player["fd_birth_date"]
    return birth is not None and abs(age_on(birth, day) - age) <= WEAK_AGE_TOLERANCE


LINK = """
UPDATE players SET apifootball_id = :api_id, apifootball_match = :stage, updated_at = now()
WHERE player_id = :player_id AND apifootball_id IS NULL
"""
NUMBER = """
UPDATE players SET shirt_number = :number, updated_at = now()
WHERE player_id = :player_id AND team_id = :team_id AND shirt_number IS DISTINCT FROM :number
"""


def upsert_af_squads(con, rows):
    skipped, warnings = counters_of(rows)
    players = _players(con)
    tla = _team_tla(con)
    day = rows.fetched_at.date()  # API 나이는 받은 날 기준
    api_to_player = {p["apifootball_id"]: pid for pid, p in players.items() if p["apifootball_id"] is not None}
    stages = {"saved": 0, "strong": 0, "weak": 0, "weakRejected": 0}
    unmatched, new_links, numbers = [], 0, 0
    for team in rows:
        if team.team_id not in tla:
            skipped.add("unknownTeam")
            continue
        entries = {s.api_id: (s, age, number) for s, age, number in team.players}
        stages["saved"] += sum(1 for api_id in entries if api_id in api_to_player)
        open_starters = [s for s, _, _ in team.players if s.api_id not in api_to_player]
        candidates = {pid for pid, p in players.items() if p["team_id"] == team.team_id
                      and p["status"] not in ("u", "n") and p["apifootball_id"] is None
                      and pid not in api_to_player.values()}
        pairs = match_starters(open_starters, candidates, players, squad=True)
        for api_id, (player_id, stage) in pairs.items():
            s, age, _ = entries[api_id]
            if stage == "weak" and not weak_is_safe(s, age, players[player_id], day):
                stages["weakRejected"] += 1
                unmatched.append({"apiFootballId": api_id, "name": s.name, "team": tla[team.team_id],
                                  "reason": "weakRejected", "fplPlayerId": player_id})
                continue
            stages[stage] += 1
            con.run(LINK, api_id=api_id, stage=f"squad-{stage}", player_id=player_id)
            api_to_player[api_id] = player_id
            players[player_id]["apifootball_id"] = api_id
            new_links += 1
        for s, _, _ in team.players:
            if s.api_id not in api_to_player and not any(u.get("apiFootballId") == s.api_id for u in unmatched):
                unmatched.append({"apiFootballId": s.api_id, "name": s.name, "team": tla[team.team_id],
                                  "reason": "noMatch"})
        for api_id, (_, _, number) in entries.items():
            player_id = api_to_player.get(api_id)
            if player_id is not None and number is not None and 1 <= number <= 99:
                numbers += len(con.run(NUMBER + " RETURNING player_id", number=number, player_id=player_id,
                                       team_id=team.team_id))
    if unmatched:
        warnings.add("unmatchedPlayers", len(unmatched))
    if stages["weakRejected"]:
        warnings.add("weakRejected", stages["weakRejected"])
    linked = stages["saved"] + stages["strong"] + stages["weak"]  # 짝이 있는 명단 선수 수 (다시 넣어도 같다)
    return LoadResult(linked, skipped.counts, warnings.counts, {
        "matchStages": stages, "newPhotoLinks": new_links, "shirtNumbersChanged": numbers,
        "unmatched": _capped(unmatched)})
