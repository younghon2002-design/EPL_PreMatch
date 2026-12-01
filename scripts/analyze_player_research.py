"""선수 정보·사진·이적 이력 착수 전 조사 분석: 출처들이 우리 DB와 얼마나 붙는지 숫자로 센다. 외부 호출 없음.

입력: data/research/의 원본(scripts/fetch_player_research.py가 받은 것, 출처마다 가장 새 파일),
      가장 새 data/raw/fpl-bootstrap/<날짜>/<시각>.json, 로컬 개발 DB(teams·players, 세션을 READ ONLY로 묶는다).
리포 루트에서 lambdas 가상환경 파이썬으로 실행한다(DB는 pg8000, API-Football 이름 매칭은 적재 코드 것을 그대로 쓴다):

    lambdas\\.venv\\Scripts\\python.exe scripts\\analyze_player_research.py
    lambdas\\.venv\\Scripts\\python.exe scripts\\analyze_player_research.py --only wikipedia

결과는 화면과 data/research/analysis-<UTC 시각>.txt(화면과 같은 내용), .json(목록 전체). data/는 커밋하지 않는다.

이름 매칭 단계 (football-data·위키백과, 한 팀 안에서. 앞 단계에서 후보가 하나뿐일 때만 짝):
    정확 일치    이름 문자열이 FPL 'first_name second_name'·web_name·known_name 중 하나와 그대로 같음
    악센트 제거  악센트·대소문자·기호를 지운 뒤 같음(적재 코드 normalize). 'second_name first_name' 순서도 본다
    성만         마지막 단어가 FPL second_name·web_name의 마지막 단어와 같거나, 첫 단어를 뗀 나머지가 second_name과 같음
    실패         위에서 못 찾았거나 후보가 둘 이상
  football-data는 팀 명단끼리 1:1로 짓고(한 FPL 선수는 한 번만), 생년월일(FPL birth_date)은 짝의 확인과
  실패끼리의 보조 짝(같은 팀·같은 생년월일이 서로 하나뿐)으로만 쓴다.
API-Football 팀 명단은 공식 선발 적재와 같은 규칙(load_to_rds.api_football.match_starters, squad=True)으로 짝짓는다.
"""

import argparse
import datetime as dt
import difflib
import html
import itertools
import json
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAMBDAS = ROOT / "lambdas"
sys.path.insert(0, str(LAMBDAS))

from common import config, db  # noqa: E402
from load_to_rds import api_football as af  # noqa: E402
from run_local import load_dotenv  # noqa: E402

RESEARCH = ROOT / "data" / "research"
BOOTSTRAP_DIR = ROOT / "data" / "raw" / "fpl-bootstrap"
SECTIONS = ("football-data", "api-squads", "api-transfers", "wikipedia", "api-careers", "wikidata")
SINCE = "2026-06-01"
STAMP_RE = re.compile(r"(\d{8}T\d{6}Z)")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AF_POS = {"Goalkeeper": "G", "Defender": "D", "Midfielder": "M", "Attacker": "F"}
PHOTO_FORMAT = "https://media.api-sports.io/football/players/{}.png"  # backend PlayerPhoto.URL_FORMAT
NAME_STAGES = ("exact", "accent", "surname")
STAGE_KO = {"exact": "정확 일치", "accent": "악센트 제거", "surname": "성만", None: "실패", "ambiguous": "후보 여럿"}
TEAM_COLS = ["team_id", "name", "short_name", "tla", "fpl_id", "apifootball_id", "fduk_name", "clubelo_name", "aliases",
             "active"]
PLAYER_COLS = ["player_id", "team_id", "web_name", "first_name", "second_name", "position", "status", "minutes",
               "apifootball_id"]


class Report:
    """화면에 찍으면서 같은 줄을 모은다. data는 JSON으로 남길 목록."""

    def __init__(self, silent=False):
        self.lines, self.data, self.silent = [], {}, silent

    def __call__(self, text=""):
        if not self.silent:
            print(text)
        self.lines.append(text)


norm = lru_cache(maxsize=None)(af.normalize)  # 위키 행마다 선수 전체를 보므로 정규화 결과를 재사용


def pct(n, d):
    return f"{n}/{d} ({n / d:.1%})" if d else f"{n}/0"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def latest_file(directory, prefix):
    files = sorted(directory.glob(f"{prefix}-*.json"))  # 이름 끝의 UTC 시각 순
    return files[-1] if files else None


def latest_bootstrap():
    files = sorted(BOOTSTRAP_DIR.glob("*/*.json"), key=lambda p: (p.parent.name, p.name))
    return files[-1] if files else None


def stamp_date(path):
    m = STAMP_RE.search(path.name)
    return dt.datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").date() if m else dt.date.today()


def age_on(birth, day):
    b = dt.date.fromisoformat(birth[:10])
    return day.year - b.year - ((day.month, day.day) < (b.month, b.day))


def api_errors(data):
    if not isinstance(data, dict):
        return "JSON 객체가 아님"
    return data.get("errors") or None


# 입력 읽기

def load_db(env_file):
    load_dotenv(env_file)
    con = db.connect(config.db_settings())
    try:
        con.run("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        teams = [dict(zip(TEAM_COLS, r)) for r in con.run(f"SELECT {', '.join(TEAM_COLS)} FROM teams ORDER BY team_id")]
        players = {r[0]: dict(zip(PLAYER_COLS, r)) for r in con.run(f"SELECT {', '.join(PLAYER_COLS)} FROM players")}
    finally:
        db.close_quietly(con)
    return teams, players


def load_fpl(boot, teams, db_players):
    """FPL 원본 선수(이름·팀·상태·생년월일)에 DB의 apifootball_id를 붙인다. 키는 player_id(= FPL element id)."""
    pos = {t["id"]: t["singular_name_short"] for t in boot["element_types"]}
    team_by_fpl = {t["fpl_id"]: t["team_id"] for t in teams if t["fpl_id"] is not None}
    players = {}
    for e in boot["elements"]:
        d = db_players.get(e["id"]) or {}
        players[e["id"]] = {
            "player_id": e["id"], "team_id": team_by_fpl.get(e["team"]), "web_name": e.get("web_name") or "",
            "first_name": e.get("first_name") or "", "second_name": e.get("second_name") or "",
            "known_name": e.get("known_name") or "", "position": pos.get(e["element_type"]), "status": e.get("status"),
            "minutes": e.get("minutes") or 0, "birth_date": e.get("birth_date"),
            "team_join_date": e.get("team_join_date"), "squad_number": e.get("squad_number"),
            "apifootball_id": d.get("apifootball_id"), "in_db": bool(d)}
    return players


def label(p):
    full = f"{p['first_name']} {p['second_name']}".strip()
    return full if af.normalize(full) == af.normalize(p["web_name"]) else f"{full} ({p['web_name']})"


# 이름 매칭

def _last(text):
    tokens = norm(text).split()
    return tokens[-1] if tokens else ""


def name_stage(name, p):
    """이 이름이 FPL 선수 p와 맞는 가장 이른 단계 (exact | accent | surname | None)."""
    full = f"{p['first_name']} {p['second_name']}".strip()
    raw = {full, p["web_name"]} | ({p["known_name"]} if p["known_name"] else set())
    if (name or "").strip() in raw:
        return "exact"
    n = norm(name)
    if not n:
        return None
    if n in {norm(x) for x in raw} | {norm(f"{p['second_name']} {p['first_name']}")}:
        return "accent"
    tokens = n.split()
    surnames = {norm(p["second_name"]), norm(p["web_name"])} - {""}
    lasts = {_last(p["second_name"]), _last(p["web_name"])} - {""}
    if tokens[-1] in lasts or " ".join(tokens[1:]) in surnames:
        return "surname"
    return None


def match_one_to_one(names, candidates, players):
    """names = [(키, 이름)]. 단계마다 서로 하나뿐인 짝만 짓는다. {키: (player_id, 단계)}"""
    pairs, left, open_c = {}, list(names), set(candidates)
    for stage in NAME_STAGES:
        proposals = defaultdict(list)
        for key, name in left:
            hits = [pid for pid in open_c if name_stage(name, players[pid]) == stage]
            if len(hits) == 1:
                proposals[hits[0]].append(key)
        for pid, keys in proposals.items():
            if len(keys) == 1:
                pairs[keys[0]] = (pid, stage)
        left = [(k, n) for k, n in left if k not in pairs]
        open_c -= {pid for pid, _ in pairs.values()}
    return pairs


def lookup(name, candidates, players, stages=NAME_STAGES):
    """가장 이른 단계의 후보가 하나면 (player_id, 단계), 여럿이면 (None, 'ambiguous'), 없으면 (None, None)."""
    by_stage = defaultdict(list)
    for pid in candidates:
        s = name_stage(name, players[pid])
        if s in stages:
            by_stage[s].append(pid)
    for s in stages:
        if len(by_stage[s]) == 1:
            return by_stage[s][0], s
        if by_stage[s]:
            return None, "ambiguous"
    return None, None


# 1. football-data 팀 명단

def analyze_football_data(rep, path, teams, players):
    rep(f"\n## 1. football-data 팀 명단 ({path.name})")
    data = read_json(path)
    if not isinstance(data, dict) or "teams" not in data:
        rep(f"팀 목록이 아님: {data.get('message') if isinstance(data, dict) else '?'}")
        return {}
    fd_teams = data["teams"]
    season = data.get("season") or {}
    rep(f"시즌 {season.get('startDate')} ~ {season.get('endDate')}, 팀 {len(fd_teams)}개")

    ours = {t["team_id"]: t for t in teams}
    active = {t["team_id"] for t in teams if t["active"]}
    paired = [t for t in fd_teams if t["id"] in ours]
    differ = [t for t in paired if (t.get("name"), t.get("tla")) != (ours[t["id"]]["name"], ours[t["id"]]["tla"])]
    missing = sorted(ours[i]["name"] for i in active - {t["id"] for t in fd_teams})
    rep(f"팀 짝짓기: football-data 팀 id = teams.team_id 로 {pct(len(paired), len(fd_teams))}, "
        f"이름·tla까지 같음 {len(paired) - len(differ)}, 우리 활성 팀 중 명단에 없는 팀: {missing or '없음'}")
    for t in differ:
        o = ours[t["id"]]
        rep(f"  이름·tla 다름: {t['id']} '{t.get('name')}'/{t.get('tla')} ↔ 우리 '{o['name']}'/{o['tla']}")

    squad = [(t, p) for t in fd_teams for p in t.get("squad") or []]
    keys = Counter(k for _, p in squad for k in p)
    wanted = ["name", "position", "dateOfBirth", "nationality", "shirtNumber"]
    rep(f"선수 {len(squad)}명 (팀당 {min(len(t.get('squad') or []) for t in fd_teams)}~"
        f"{max(len(t.get('squad') or []) for t in fd_teams)}), 칸이 차 있는 비율:")
    for f in wanted + sorted(set(keys) - set(wanted) - {"id"}):
        n = sum(1 for _, p in squad if p.get(f) not in (None, ""))
        rep(f"  {f}: {pct(n, len(squad))}" + ("" if f in keys else " (칸 자체가 없음)"))
    rep("  position 값: " + ", ".join(f"{k} {v}" for k, v in Counter(p.get("position") for _, p in squad).most_common()))

    stages, dob_check, links, teams_out = Counter(), Counter(), {}, []
    fpl_all, fpl_matched = Counter(), Counter()
    dob_extra_total = 0
    for t in sorted(paired, key=lambda x: ours[x["id"]]["tla"]):
        fd_by_id = {p["id"]: p for p in t.get("squad") or []}
        team_pids = [pid for pid, p in players.items() if p["team_id"] == t["id"]]
        pairs = match_one_to_one([(k, p["name"]) for k, p in fd_by_id.items()], team_pids, players)
        wrong_dob = []
        for fd_id, (pid, stage) in pairs.items():
            stages[stage] += 1
            links[pid] = fd_by_id[fd_id]
            a, b = (fd_by_id[fd_id].get("dateOfBirth") or "")[:10], (players[pid]["birth_date"] or "")[:10]
            verdict = "모름" if not a or not b else ("같음" if a == b else "다름")
            dob_check[(stage, verdict)] += 1
            if verdict == "다름":
                wrong_dob.append(f"{fd_by_id[fd_id]['name']}({a}) ↔ {label(players[pid])}({b}) [{STAGE_KO[stage]}]")
        matched = {pid for pid, _ in pairs.values()}
        fail_fd = [p for k, p in fd_by_id.items() if k not in pairs]
        left_fpl = [pid for pid in team_pids if pid not in matched]
        stages[None] += len(fail_fd)
        for pid in team_pids:
            group = "u" if players[pid]["status"] == "u" else ("played" if players[pid]["minutes"] > 0 else "unplayed")
            fpl_all[group] += 1
            fpl_matched[group] += pid in matched
        # 생년월일 보조 짝: 남은 것끼리 같은 생년월일이 서로 하나뿐
        fd_dob, fpl_dob = defaultdict(list), defaultdict(list)
        for p in fail_fd:
            if p.get("dateOfBirth"):
                fd_dob[p["dateOfBirth"][:10]].append(p)
        for pid in left_fpl:
            if players[pid]["birth_date"]:
                fpl_dob[players[pid]["birth_date"][:10]].append(pid)
        dob_pairs = {fd_dob[d][0]["id"]: fpl_dob[d][0] for d in fd_dob if len(fd_dob[d]) == 1 and len(fpl_dob[d]) == 1}
        dob_extra_total += len(dob_pairs)
        teams_out.append({
            "tla": ours[t["id"]]["tla"], "fdSquad": len(fd_by_id), "fplPlayers": len(team_pids), "matched": len(pairs),
            "stages": dict(Counter(s for _, s in pairs.values())), "dobMismatch": wrong_dob,
            "failedFootballData": [{"name": p["name"], "position": p.get("position"), "dateOfBirth": p.get("dateOfBirth"),
                                    "dobPair": label(players[dob_pairs[p["id"]]]) if p["id"] in dob_pairs else None}
                                   for p in fail_fd],
            "leftFpl": [{"name": label(players[pid]), "status": players[pid]["status"],
                         "minutes": players[pid]["minutes"]} for pid in left_fpl]})

    total = len(squad)
    rep(f"FPL 이름 매칭 (팀 안, 1:1) — football-data 선수 {total}명 기준:")
    for s in (*NAME_STAGES, None):
        rep(f"  {STAGE_KO[s]}: {pct(stages[s], total)}")
    matched_total = total - stages[None]
    rep(f"  누적 짝 {pct(matched_total, total)}")
    rep(f"  FPL 쪽에서 보면: 전체 {pct(sum(fpl_matched.values()), sum(fpl_all.values()))}, "
        f"출전 있음 {pct(fpl_matched['played'], fpl_all['played'])}, "
        f"출전 없음 {pct(fpl_matched['unplayed'], fpl_all['unplayed'])}, status u {pct(fpl_matched['u'], fpl_all['u'])}")
    rep("  짝의 생년월일 확인 (football-data dateOfBirth ↔ FPL birth_date): " + ", ".join(
        f"{STAGE_KO[s]} 같음 {dob_check[(s, '같음')]}·다름 {dob_check[(s, '다름')]}·모름 {dob_check[(s, '모름')]}"
        for s in NAME_STAGES))
    rep(f"  실패 중 생년월일로 더 짝지을 수 있는 수(같은 팀·같은 생년월일이 서로 하나뿐): {dob_extra_total}")
    rep("실패 목록 (football-data 쪽, '→'는 생년월일 보조 짝 후보):")
    for t in teams_out:
        if t["failedFootballData"]:
            names = ", ".join(f"{p['name']}" + (f" → {p['dobPair']}" if p["dobPair"] else "")
                              for p in t["failedFootballData"])
            rep(f"  {t['tla']} ({len(t['failedFootballData'])}/{t['fdSquad']}): {names}")
    played_left = [(t["tla"], p) for t in teams_out for p in t["leftFpl"] if p["minutes"] > 0]
    rep(f"FPL 쪽 남은 선수 중 출전 있는 선수 {len(played_left)}명: "
        + ", ".join(f"{tla} {p['name']}({p['minutes']}분)" for tla, p in played_left))
    mismatches = [m for t in teams_out for m in t["dobMismatch"]]
    if mismatches:
        rep(f"이름으로 짝지었는데 생년월일이 다른 짝 {len(mismatches)}: " + "; ".join(mismatches))
    rep.data["footballData"] = {"teams": teams_out, "stages": {STAGE_KO[k]: v for k, v in stages.items()}}
    return links


# 2. API-Football 팀 명단 (아스널)

def match_squad(squad, team, players, db_players):
    """아직 id가 없는 그 팀 FPL 선수 ↔ 아직 안 쓰인 API 명단 선수를 공식 선발 적재 규칙(squad=True)으로.
    (안 쓰인 API 선수, 후보 FPL 선수, {api_id: (player_id, strong | weak)})"""
    linked_ids = {p["apifootball_id"] for p in db_players.values() if p["apifootball_id"] is not None}
    open_api = [p for p in squad if p["id"] not in linked_ids]
    starters = [af.Starter(p["id"], p.get("name") or "", AF_POS[p["position"]], None, i)
                for i, p in enumerate(open_api) if p.get("position") in AF_POS]
    candidates = {pid for pid, p in players.items() if p["team_id"] == team["team_id"] and p["apifootball_id"] is None}
    return open_api, candidates, af.match_starters(starters, candidates, players, squad=True)


def analyze_squads(rep, path, teams, players, db_players, fd_links):
    rep(f"\n## 2. API-Football 팀 명단 ({path.name})")
    data = read_json(path)
    if api_errors(data):
        rep(f"오류 응답: {api_errors(data)}")
        return
    resp = data.get("response") or []
    if not resp:
        rep("response가 비어 있음")
        return
    api_team, squad = resp[0]["team"], resp[0].get("players") or []
    team = next((t for t in teams if t["apifootball_id"] == api_team["id"]), None)
    if team is None:
        rep(f"API 팀 {api_team['id']}이 teams.apifootball_id에 없음")
        return
    ref_day = stamp_date(path)
    rep(f"팀 {api_team.get('name')} (API {api_team['id']}) → 우리 {team['name']}, 선수 {len(squad)}명, 기준일 {ref_day}")
    for f in ("id", "name", "age", "number", "position", "photo"):
        rep(f"  {f}: {pct(sum(1 for p in squad if p.get(f) not in (None, '')), len(squad))}")
    same_photo = sum(1 for p in squad if p.get("photo") == PHOTO_FORMAT.format(p.get("id")))
    rep(f"  photo가 우리 사진 주소 형식(PlayerPhoto)과 같음: {pct(same_photo, len(squad))}")
    rep("  position 값: " + ", ".join(f"{k} {v}" for k, v in Counter(p.get("position") for p in squad).most_common()))

    api_to_player = {p["apifootball_id"]: pid for pid, p in db_players.items() if p["apifootball_id"] is not None}
    squad_ids = {p["id"] for p in squad}
    team_pids = [pid for pid, p in players.items() if p["team_id"] == team["team_id"]]
    linked = [pid for pid in team_pids if players[pid]["apifootball_id"] is not None]
    rep(f"우리 {team['tla']} 선수 {len(team_pids)}명 중 지금 apifootball_id 있음 {pct(len(linked), len(team_pids))}")
    already = [p for p in squad if p["id"] in api_to_player]
    elsewhere = [p for p in already if db_players[api_to_player[p["id"]]]["team_id"] != team["team_id"]]
    rep(f"  API 명단 중 이미 우리 선수와 이어진 id {len(already)}명"
        + (f" (그중 우리 쪽 팀이 다른 선수: {', '.join(p['name'] for p in elsewhere)})" if elsewhere else ""))
    gone = [pid for pid in linked if players[pid]["apifootball_id"] not in squad_ids]
    rep(f"  apifootball_id가 있는데 API 명단에 없는 우리 선수 {len(gone)}명: "
        + ", ".join(f"{label(players[pid])}({players[pid]['status']})" for pid in gone))

    open_api, candidates, pairs = match_squad(squad, team, players, db_players)
    api_by_id = {p["id"]: p for p in squad}
    rep(f"아직 짝이 없는 FPL 선수 {len(candidates)}명 ↔ 아직 안 쓰인 API 선수 {len(open_api)}명, "
        f"적재 규칙(공식 선발, squad=True)으로 짝 {len(pairs)}: "
        + ", ".join(f"{k} {v}" for k, v in Counter(stage for _, stage in pairs.values()).most_common()))
    checks, rows = Counter(), []
    for api_id, (pid, stage) in sorted(pairs.items(), key=lambda x: x[1][1]):
        ap, p = api_by_id[api_id], players[pid]
        pos_ok = p["position"] in af.COMPATIBLE[AF_POS[ap["position"]]]
        age = age_on(p["birth_date"], ref_day) if p["birth_date"] else None
        age_note = "나이 모름" if age is None or ap.get("age") is None else (
            "나이 같음" if age == ap["age"] else ("나이 ±1" if abs(age - ap["age"]) == 1 else "나이 다름"))
        fd = fd_links.get(pid) or {}
        num_note = ("번호 비교 불가" if fd.get("shirtNumber") is None or ap.get("number") is None
                    else ("번호 같음" if fd["shirtNumber"] == ap["number"] else "번호 다름"))
        checks[(stage, "포지션 맞음" if pos_ok else "포지션 안 맞음")] += 1
        checks[(stage, age_note)] += 1
        checks[(stage, num_note)] += 1
        rows.append({"stage": stage, "api": f"{ap['name']} ({ap['position']}, #{ap.get('number')}, {ap.get('age')}세)",
                     "fpl": f"{label(p)} ({p['position']}, {age}세, {p['status']}, {p['minutes']}분)",
                     "checks": [age_note, num_note]})
        rep(f"  {stage:6} {rows[-1]['api']} ↔ {rows[-1]['fpl']} [{age_note}, {num_note}]")
    for stage in ("strong", "weak"):
        got = {k[1]: v for k, v in checks.items() if k[0] == stage}
        if got:
            rep(f"  {stage} 확인: " + ", ".join(f"{k} {v}" for k, v in sorted(got.items())))
    left_api = [p for p in open_api if p["id"] not in pairs]
    rep(f"  짝 못 찾은 API 선수 {len(left_api)}명: " + ", ".join(
        f"{p['name']}({p.get('position')}, #{p.get('number')}, {p.get('age')}세)" for p in left_api))
    found = {pid for pid, _ in pairs.values()}
    left_fpl = [pid for pid in candidates if pid not in found]
    rep(f"  그래도 짝이 없는 우리 선수 {len(left_fpl)}명: " + ", ".join(
        f"{label(players[pid])}({players[pid]['status']}, {players[pid]['minutes']}분)"
        for pid in sorted(left_fpl, key=lambda x: -players[x]["minutes"])))
    fd_numbers = sum(1 for p in fd_links.values() if p.get("shirtNumber") is not None)
    fpl_numbers = sum(1 for p in players.values() if p.get("squad_number"))
    rep(f"  등번호: API 명단 {pct(sum(1 for p in squad if p.get('number') is not None), len(squad))}, "
        f"비교할 우리 쪽 번호 = football-data shirtNumber {fd_numbers}명·FPL squad_number {fpl_numbers}명")

    # 사진 비율 (DB 전체, 사진 = apifootball_id가 있는 선수)
    def group(p):
        return "u" if p["status"] == "u" else ("played" if (p["minutes"] or 0) > 0 else "unplayed")

    group_ko = {"played": "출전 있음", "unplayed": "출전 없음", "u": "status u"}
    total, have = len(db_players), sum(1 for p in db_players.values() if p["apifootball_id"] is not None)
    non_u = [p for p in db_players.values() if p["status"] != "u"]
    rep(f"사진 비율 (로컬 DB, apifootball_id 있음): 전체 {pct(have, total)}, status u 제외 "
        f"{pct(sum(1 for p in non_u if p['apifootball_id'] is not None), len(non_u))}")
    strong = {pid for pid, stage in pairs.values() if stage == "strong"}
    weak = {pid for pid, stage in pairs.values() if stage == "weak"}
    team_unlinked = Counter(group(db_players[pid]) for pid in candidates if pid in db_players)
    team_strong = Counter(group(db_players[pid]) for pid in strong if pid in db_players)
    team_any = Counter(group(db_players[pid]) for pid in strong | weak if pid in db_players)
    others = Counter(group(p) for p in db_players.values()
                     if p["apifootball_id"] is None and p["team_id"] != team["team_id"])
    rep(f"  {team['tla']}: {pct(len(linked), len(team_pids))} → strong 저장 시 {pct(len(linked) + len(strong), len(team_pids))}"
        f", weak까지 {pct(len(linked) + len(strong) + len(weak), len(team_pids))}")
    est_strong = est_any = 0.0
    for g in ("played", "unplayed", "u"):
        rate_s = team_strong[g] / team_unlinked[g] if team_unlinked[g] else 0.0
        rate_a = team_any[g] / team_unlinked[g] if team_unlinked[g] else 0.0
        est_strong += others[g] * rate_s
        est_any += others[g] * rate_a
        rep(f"  {group_ko[g]}: {team['tla']} 짝 없던 {team_unlinked[g]}명 중 strong {team_strong[g]}·weak 포함 {team_any[g]}"
            f" / 다른 19팀 짝 없는 선수 {others[g]}명")
    proj_s = have + len(strong) + round(est_strong)
    proj_a = have + len(strong | weak) + round(est_any)
    unlinked_non_u = sum(1 for p in non_u if p["apifootball_id"] is None)
    rep(f"  20팀으로 넓히면 (추정, {team['tla']}의 그룹별 비율을 다른 팀에 그대로 곱함): strong만 {pct(proj_s, total)}, "
        f"weak 포함 {pct(proj_a, total)}. status u가 아닌 선수가 모두 붙는 상한 {pct(have + unlinked_non_u, total)}")
    rep(f"  호출 비용: 팀 명단은 팀당 1회 → 남은 19팀 19회 (한 번 받으면 이적·새 선수 때만 다시)")
    rep.data["apiSquads"] = {"pairs": rows, "leftApi": [p["name"] for p in left_api],
                             "leftFpl": [label(players[pid]) for pid in left_fpl],
                             "projection": {"strongOnly": proj_s, "withWeak": proj_a, "total": total, "now": have}}


# 3. API-Football 이적

NEAR_DAYS = 3
LOAN_RETURNS = {"Return from loan", "Back from Loan"}


def days_between(a, b):
    return (dt.date.fromisoformat(b[:10]) - dt.date.fromisoformat(a[:10])).days


def api_name_lookup(name, candidates, players):
    """API-Football 이름('L. Martin'·'Rodri')으로 FPL 선수를 찾는다. 이적에는 포지션이 없어서 적재 코드의 이름 키 중
    전체 이름(tier 0)이거나, 성·마지막 단어(tier 1·2)이면서 API 이름 첫 글자 = FPL first_name 첫 글자일 때만 짝.
    한 단어 이름은 첫 글자를 볼 수 없어 전체 이름으로만. (player_id | None, full | initial | ambiguous | None)"""
    keys, first = af._api_keys(name), af._first_letter(name)
    hits = defaultdict(list)
    for pid in candidates:
        p = players[pid]
        tier = af._name_tier(keys, af._fpl_keys(p))
        if tier == 0:
            hits["full"].append(pid)
        elif tier in (1, 2) and first is not None and first == af._fpl_first_letter(p):
            hits["initial"].append(pid)
    for stage in ("full", "initial"):
        if len(hits[stage]) == 1:
            return hits[stage][0], stage
        if hits[stage]:
            return None, "ambiguous"
    return None, None


def af_type_kind(value):
    s = str(value or "").strip()
    if not s:
        return "(빈칸)"
    if re.search(r"[€£$]\s*[\d.,]+", s) or re.search(r"\d\s*[MK]\b", s):
        return "금액 (예: € 30M)"
    return s


def analyze_transfers(rep, files, teams, players, db_players):
    rep("\n## 3. API-Football 이적")
    our_by_api = {t["apifootball_id"]: t for t in teams if t["apifootball_id"] is not None}
    api_to_player = {p["apifootball_id"]: pid for pid, p in db_players.items() if p["apifootball_id"] is not None}
    seen_in = defaultdict(set)
    out = {}

    def side(tr, which):
        return ((tr.get("teams") or {}).get(which) or {})

    for api_team, path in files:
        name = our_by_api[api_team]["name"] if api_team in our_by_api else api_team
        rep(f"### team={api_team} {name} ({path.name})")
        data = read_json(path)
        if api_errors(data):
            rep(f"오류 응답: {api_errors(data)}")
            continue
        resp = data.get("response") or []
        entries = [(item.get("player") or {}, tr) for item in resp for tr in item.get("transfers") or []]
        item_keys = Counter(k for item in resp for k in item)
        tr_keys = Counter(k for _, tr in entries for k in tr)
        side_keys = Counter(k for _, tr in entries for w in ("in", "out") for k in side(tr, w))
        rep(f"선수 {len(resp)}명, 이적 {len(entries)}건 (paging {data.get('paging')})")
        rep(f"  칸: 선수 묶음 {dict(item_keys)}, 이적 한 건 {dict(tr_keys)}, teams.in/out {dict(side_keys)}")
        fee_keys = sorted(set(tr_keys) - {"date", "type", "teams"})
        rep("  이적료 칸: " + (f"따로 있음 {fee_keys}" if fee_keys else "따로 없음 (date·type·teams뿐, 금액은 type 문자열에 섞여 옴)"))
        bad = [tr for _, tr in entries if not DATE_RE.match(str(tr.get("date") or ""))]
        since = [(pl, tr) for pl, tr in entries if DATE_RE.match(str(tr.get("date") or "")) and tr["date"] >= SINCE]
        involving = [(pl, tr) for pl, tr in since if api_team in (side(tr, "in").get("id"), side(tr, "out").get("id"))]
        rep(f"  {SINCE} 이후 {len(since)}건, 그중 이 팀이 낀 이적 {len(involving)}건 (날짜 형식이 아닌 건 전체 기간 {len(bad)})")
        if since:
            rep(f"  날짜 범위 {min(tr['date'] for _, tr in since)} ~ {max(tr['date'] for _, tr in since)}")
        rep("  type 값 (전체 기간): " + ", ".join(f"{k} {v}" for k, v in
                                                  Counter(af_type_kind(tr.get('type')) for _, tr in entries).most_common()))
        rep(f"  type 값 ({SINCE} 이후): " + ", ".join(f"{k} {v}" for k, v in
                                                      Counter(af_type_kind(tr.get('type')) for _, tr in since).most_common()))
        rep("    원문 (이후, 금액 포함): " + ", ".join(f"{k} {v}" for k, v in
                                                Counter(str(tr.get('type')) for _, tr in since).most_common(15)))

        def key(pl, tr):
            return (pl.get("id"), tr.get("date"), side(tr, "in").get("id"), side(tr, "out").get("id"))

        for title, rows in (("전체 기간", entries), (f"{SINCE} 이후", since)):
            groups = defaultdict(list)
            for pl, tr in rows:
                groups[key(pl, tr)].append(tr)
            dups = {k: v for k, v in groups.items() if len(v) > 1}
            diff_type = sum(1 for v in dups.values() if len({str(t.get("type")) for t in v}) > 1)
            rep(f"  중복(같은 선수·날짜·들어온 팀·나간 팀) {title}: {len(dups)}묶음, 남는 행 "
                f"{sum(len(v) - 1 for v in dups.values())}건, 그중 type이 서로 다른 묶음 {diff_type}")
        same_day = defaultdict(set)
        for pl, tr in since:
            same_day[(pl.get("id"), tr.get("date"))].add((side(tr, "in").get("id"), side(tr, "out").get("id")))
        rep(f"  같은 선수·같은 날 팀 쌍이 다른 이적 ({SINCE} 이후): {sum(1 for v in same_day.values() if len(v) > 1)}묶음")
        names = {pl.get("id"): pl.get("name") or "" for pl, _ in entries}
        moves = defaultdict(set)
        for pl, tr in since:
            moves[(pl.get("id"), side(tr, "in").get("id"), side(tr, "out").get("id"))].add(tr["date"])
        near = [(k[0], d1, d2) for k, dates in moves.items() for d1, d2 in zip(sorted(dates), sorted(dates)[1:])
                if days_between(d1, d2) <= NEAR_DAYS]
        rep(f"  날짜만 1~{NEAR_DAYS}일 다른 같은 이적(같은 선수·들어온 팀·나간 팀, {SINCE} 이후): {len(near)}쌍 → 합치면 "
            f"{len(since)}건이 {len(since) - len(near)}건. 차이 " + ", ".join(
                f"{k}일 {v}" for k, v in sorted(Counter(days_between(a, b) for _, a, b in near).items()))
            + ". 예: " + ", ".join(f"{names[p]} {a}/{b}" for p, a, b in near[:6]))

        direction = {}
        for pl, tr in since:
            d = ("in" if side(tr, "in").get("id") == api_team else
                 "out" if side(tr, "out").get("id") == api_team else "other")
            direction.setdefault(pl.get("id"), set()).add(d)
        joined = Counter()
        for pid, ds in direction.items():
            for d in ds:
                joined[(d, pid in api_to_player)] += 1
        rep(f"  선수 id가 players.apifootball_id와 붙음 ({SINCE} 이후, 선수 기준): 전체 "
            f"{pct(sum(1 for p in direction if p in api_to_player), len(direction))}, "
            + ", ".join(f"{label_d} {pct(joined[(d, True)], joined[(d, True)] + joined[(d, False)])}"
                        for d, label_d in (("in", "이 팀으로 들어옴"), ("out", "이 팀에서 나감"),
                                           ("other", "이 팀이 안 낀 이적"))))
        team_pids = ([pid for pid, p in players.items() if p["team_id"] == our_by_api[api_team]["team_id"]]
                     if api_team in our_by_api else [])
        how, by_initial = Counter(), []
        for api_pid, ds in direction.items():
            for d in ds - {"other"}:
                if api_pid in api_to_player:
                    how[(d, "id")] += 1
                    continue
                pid, stage = api_name_lookup(names[api_pid], team_pids if d == "in" else list(players), players)
                how[(d, stage)] += 1
                if stage == "initial":
                    by_initial.append(f"{names[api_pid]} → {label(players[pid])}")
        how_ko = {"id": "id", "full": "이름 전체", "initial": "성+첫 글자", "ambiguous": "후보 여럿", None: "못 찾음"}
        for d, label_d, where in (("in", "이 팀으로 들어옴", "이 팀 FPL 선수"), ("out", "이 팀에서 나감", "FPL 전체")):
            total_d = sum(v for k, v in how.items() if k[0] == d)
            rep(f"  {label_d} 선수 {total_d}명을 id, 없으면 이름({where})으로: " + ", ".join(
                f"{how_ko[s]} {how[(d, s)]}" for s in ("id", "full", "initial", "ambiguous", None) if how[(d, s)]))
        if by_initial:
            rep("    성+첫 글자로 붙은 것: " + "; ".join(by_initial))
        others = []
        for pl, tr in involving:
            other = side(tr, "out") if side(tr, "in").get("id") == api_team else side(tr, "in")
            others.append(other)
        unknown = Counter(o.get("name") for o in others if o.get("id") not in our_by_api)
        rep(f"  상대 팀 id가 teams.apifootball_id에 있음 (이 팀이 낀 {len(involving)}건): "
            f"{pct(sum(1 for o in others if o.get('id') in our_by_api), len(others))}. 없는 팀: "
            + ", ".join(f"{k} {v}" for k, v in unknown.most_common(15)))
        join_check = Counter()
        for pl, tr in involving:
            if side(tr, "in").get("id") != api_team or tr.get("type") in LOAN_RETURNS:
                continue
            pid = api_to_player.get(pl.get("id")) or api_name_lookup(pl.get("name"), team_pids, players)[0]
            p = players.get(pid)
            if p is None:
                join_check["못 붙음"] += 1
            elif p["team_id"] != our_by_api[api_team]["team_id"] or not p["team_join_date"]:
                join_check["지금 FPL 팀이 다름"] += 1
            else:
                join_check[f"{days_between(tr['date'], p['team_join_date']):+d}일"] += 1
        if join_check:
            rep("  참고: 들어온 이적(임대 복귀 제외) 날짜 → FPL team_join_date 차이 (id 또는 이름으로 붙은 행): "
                + ", ".join(f"{k} {v}" for k, v in sorted(join_check.items())))
        for pl, tr in since:
            seen_in[key(pl, tr)].add(api_team)
        out[str(api_team)] = {"players": len(resp), "entries": len(entries), "since": len(since),
                              "involving": len(involving), "unknownOpponents": dict(unknown)}
    if len(files) > 1:
        rep(f"두 파일에 함께 나온 {SINCE} 이후 이적(같은 선수·날짜·팀): {sum(1 for v in seen_in.values() if len(v) > 1)}건")
    rep.data["apiTransfers"] = out


# 4. 위키백과

REF_SELF_RE = re.compile(r"<ref[^>]*?/>", re.I)
REF_RE = re.compile(r"<ref[^>]*>.*?</ref\s*>", re.I | re.S)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TPL_RE = re.compile(r"\{\{([^{}]*)\}\}")
LINK_RE = re.compile(r"\[\[([^\[\]|]*)(?:\|([^\[\]]*))?\]\]")
EXT_LINK_RE = re.compile(r"\[https?://[^\s\]]+\s*([^\]]*)\]")
ATTR_RE = re.compile(r"""^\s*([\w-]+\s*=\s*("[^"]*"|'[^']*'|[^\s"'|]+)\s*)+$""")
HEADING_RE = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$")
DROP_TPL = {"efn", "refn", "efn-ua", "efn-lr", "cn", "citation needed", "sfn", "note", "ref label", "hs", "hidden sort",
            "clear", "#tag:ref", "r", "anchor", "nbsp", "ntsh"}  # ntsh = 숨은 정렬 숫자 ({{ntsh|0}}Free)
JOIN_TPL = {"nowrap", "small", "nobold", "center", "ubl", "unbulleted list", "plainlist", "nobr", "big", "bold",
            "nowrap begin", "flatlist", "hlist"}
DATE_TPL = {"dts", "dtsort", "date", "start date", "date table sorting", "sort date"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def split_top(text, sep):
    """[[ ]]·{{ }} 밖에서만 sep으로 나눈다."""
    parts, buf, link, tpl, i = [], [], 0, 0, 0
    while i < len(text):
        two = text[i:i + 2]
        if two in ("[[", "{{", "]]", "}}"):
            if two == "[[":
                link += 1
            elif two == "{{":
                tpl += 1
            elif two == "]]" and link:
                link -= 1
            elif two == "}}" and tpl:
                tpl -= 1
            buf.append(two)
            i += 2
            continue
        if not link and not tpl and text.startswith(sep, i):
            parts.append("".join(buf))
            buf = []
            i += len(sep)
            continue
        buf.append(text[i])
        i += 1
    parts.append("".join(buf))
    return parts


def flatten_templates(text):
    """틀({{ }}) 안의 줄바꿈을 공백으로 바꿔 표의 줄 단위 해석이 틀 안의 '|'에 흔들리지 않게 한다."""
    out, depth, i = [], 0, 0
    while i < len(text):
        two = text[i:i + 2]
        if two == "{{":
            depth += 1
            out.append(two)
            i += 2
            continue
        if two == "}}" and depth:
            depth -= 1
            out.append(two)
            i += 2
            continue
        out.append(" " if text[i] == "\n" and depth else text[i])
        i += 1
    return "".join(out)


def _template(body, unknown):
    parts = split_top(body, "|")
    name = parts[0].strip().lower().replace("_", " ")
    pos = [p.strip() for p in parts[1:] if not re.match(r"^\s*[\w -]+\s*=", p)]
    if name == "flagathlete":
        return pos[0] if pos else ""
    if name.startswith("flag") or name in DROP_TPL:
        return ""
    if name in ("sortname", "sort name"):
        return " ".join(pos[:2])
    if name in DATE_TPL:
        if len(pos) >= 3 and all(x.isdigit() for x in pos[:3]):
            return f"{int(pos[0]):04d}-{int(pos[1]):02d}-{int(pos[2]):02d}"
        return " ".join(pos)
    if name in ("sort", "sortkey", "nts", "sort number"):
        return pos[-1] if pos else ""
    if name in ("abbr", "tooltip", "abbrlink", "abbr link"):  # 줄임말보다 풀어 쓴 쪽(둘째 값)이 분류에 낫다
        return pos[1] if len(pos) > 1 else (pos[0] if pos else "")
    if name in JOIN_TPL:
        return " ".join(pos)
    unknown[name] += 1
    return ""


def clean_cell(text, unknown):
    t = text
    for _ in range(10):  # 안쪽 틀부터
        t, n = TPL_RE.subn(lambda m: _template(m.group(1), unknown), t)
        if not n:
            break
    t = LINK_RE.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), t)
    t = EXT_LINK_RE.sub(lambda m: m.group(1), t)
    t = re.sub(r"<br\s*/?>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t).replace("'''", "").replace("''", "").replace(" ", " ")
    return " ".join(t.split()).strip(" ,;")


def link_texts(text):
    return [x for m in LINK_RE.finditer(text) for x in (m.group(1), m.group(2)) if x]


def _cell(raw):
    parts = split_top(raw, "|")
    if len(parts) > 1 and ATTR_RE.match(parts[0]):
        return parts[0], "|".join(parts[1:])
    return "", raw


def parse_tables(wikitext):
    """표마다 {section, header, rows}. rows의 칸은 raw 문자열(rowspan·colspan을 풀어 놓음)."""
    text = flatten_templates(COMMENT_RE.sub("", REF_RE.sub("", REF_SELF_RE.sub("", wikitext))))
    tables, section, depth, cur, row = [], "", 0, None, None

    def flush():
        if cur is not None and row:
            cur["raw"].append(row)

    for line in text.splitlines():
        s = line.strip()
        m = HEADING_RE.match(s)
        if m and depth == 0:
            section = m.group(2)
            continue
        if s.startswith("{|"):
            depth += 1
            if depth == 1:
                cur, row = {"section": section, "raw": []}, []
            continue
        if depth == 0:
            continue
        if s.startswith("|}"):
            depth -= 1
            if depth == 0:
                flush()
                tables.append(cur)
                cur, row = None, None
            continue
        if depth > 1 or s.startswith("|+"):
            continue
        if s.startswith("|-"):
            flush()
            row = []
            continue
        if s.startswith("!"):
            cells = [c for part in split_top(s[1:], "!!") for c in split_top(part, "||")]
            row.extend(("h", *_cell(c)) for c in cells)
        elif s.startswith("|"):
            row.extend(("d", *_cell(c)) for c in split_top(s[1:], "||"))
        elif row:
            kind, attrs, content = row[-1]
            row[-1] = (kind, attrs, content + "\n" + line)
    for t in tables:
        rows = [r for r in t.pop("raw") if r]
        header_rows = [r for r in rows if all(k == "h" for k, _, _ in r)]
        t["header"] = [c for _, _, c in header_rows[0]] if header_rows else []
        t["rows"] = _expand([r for r in rows if any(k == "d" for k, _, _ in r)])
    return tables


def _expand(rows):
    pending, out = {}, []
    for row in rows:
        queue, result, col = list(row), [], 0
        while queue or (pending and col <= max(pending)):
            if col in pending:
                left, content = pending[col]
                result.append(content)
                if left <= 1:
                    del pending[col]
                else:
                    pending[col] = (left - 1, content)
                col += 1
                continue
            if not queue:
                result.append("")
                col += 1
                continue
            _, attrs, content = queue.pop(0)
            rs = re.search(r"rowspan\s*=\s*\"?(\d+)", attrs)
            cs = re.search(r"colspan\s*=\s*\"?(\d+)", attrs)
            for _ in range(int(cs.group(1)) if cs else 1):
                result.append(content)
                if rs and int(rs.group(1)) > 1:
                    pending[col] = (int(rs.group(1)) - 1, content)
                col += 1
        out.append(result)
    return out


def wiki_columns(header, unknown):
    cols = {}
    for i, h in enumerate(header):
        low = clean_cell(h, unknown).lower()
        if "fee" in low or "price" in low:
            cols.setdefault("fee", i)
        elif "from" in low:
            cols.setdefault("from", i)
        elif re.search(r"\bto\b", low):
            cols.setdefault("to", i)
        elif "date" in low:
            cols.setdefault("date", i)
        elif "player" in low or low == "name":
            cols.setdefault("name", i)
    return cols


def fee_kind(text):
    low = text.lower().strip()
    if not low:
        return "(빈칸)"
    if re.search(r"end of loan|loan return|returned|return from loan", low):
        return "임대 복귀"
    if "loan" in low:
        return "Loan"
    if "undisclosed" in low:
        return "Undisclosed"
    if re.search(r"\bfree\b|released|end of contract|out of contract|free transfer", low):
        return "Free"
    if re.search(r"[£€$]\s*\d|\d\s*(m|million|k|bn)\b", low):
        return "금액"
    if "swap" in low or "exchange" in low:
        return "Swap"
    if "nominal" in low:
        return "Nominal"
    if "tribunal" in low or "compensation" in low:
        return "Compensation"
    return "기타"


def club_key(text):
    t = re.sub(r"\(.*?\)", " ", text or "").replace(".", "").replace("&", " and ")
    t = re.sub(r"\b(fc|afc)\b", " ", af.normalize(t))
    return " ".join(t.split())


def team_index(teams, boot):
    fpl_names = {t["id"]: [t.get("name"), t.get("short_name")] for t in boot.get("teams", [])}
    keys = defaultdict(set)
    for t in teams:
        if not t["active"]:
            continue
        forms = [t["name"], t["short_name"], t["fduk_name"], t["clubelo_name"], *(t["aliases"] or []),
                 *fpl_names.get(t["fpl_id"], [])]
        for f in forms:
            if f and club_key(f):
                keys[club_key(f)].add(t["team_id"])
    return {k: next(iter(v)) for k, v in keys.items() if len(v) == 1}


def find_team(raw, cleaned, index):
    for text in [*link_texts(raw), cleaned]:
        team = index.get(club_key(text))
        if team is not None:
            return team
    return None


def parse_date(text):
    t = text.strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", t) or re.search(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", t)
    if not m:
        return None
    a, b, y = m.groups()
    day, month = (a, b) if a.isdigit() else (b, a)
    mon = MONTHS.get(month.lower())
    return f"{int(y):04d}-{mon:02d}-{int(day):02d}" if mon else None


def analyze_wikipedia(rep, path, search_path, teams, players, boot):
    rep(f"\n## 4. 위키백과 ({path.name})")
    data = read_json(path)
    if "parse" not in data:
        err = data.get("error") or {}
        rep(f"페이지 없음/못 읽음: {err.get('code')} {err.get('info')}")
        if search_path:
            hits = ((read_json(search_path).get("query") or {}).get("search")) or []
            rep("제목 검색 후보: " + ", ".join(h.get("title", "") for h in hits))
        return
    parse = data["parse"]
    wikitext = parse.get("wikitext") or ""
    if isinstance(wikitext, dict):  # formatversion=1 모양
        wikitext = wikitext.get("*", "")
    rep(f"페이지 '{parse.get('title')}', wikitext {len(wikitext):,}자, 넘겨주기 {parse.get('redirects') or '없음'}")
    unknown = Counter()
    tables = parse_tables(wikitext)
    index = team_index(teams, boot)
    rep(f"표 {len(tables)}개:")
    shapes = Counter((t["section"], tuple(clean_cell(h, unknown) for h in t["header"])) for t in tables)
    sizes = defaultdict(int)
    for t in tables:
        sizes[(t["section"], tuple(clean_cell(h, unknown) for h in t["header"]))] += len(t["rows"])
    for (section, header), n in shapes.items():
        rep(f"  [{section or '(머리말)'}] 표 {n}개, 행 {sizes[(section, header)]}: 열 {list(header)}")

    rows, unmatched_clubs = [], Counter()
    for t in tables:
        cols = wiki_columns(t["header"], unknown)
        if not {"name", "from", "to"} <= set(cols):
            continue
        for r in t["rows"]:
            def cell(c):
                i = cols.get(c)
                return r[i] if i is not None and i < len(r) else ""

            name = clean_cell(cell("name"), unknown)
            if not name:
                continue
            frm, to = clean_cell(cell("from"), unknown), clean_cell(cell("to"), unknown)
            from_team, to_team = find_team(cell("from"), frm, index), find_team(cell("to"), to, index)
            for club, team in ((frm, from_team), (to, to_team)):
                if team is None and club:
                    unmatched_clubs[club] += 1
            fee = clean_cell(cell("fee"), unknown) if "fee" in cols else None
            rows.append({"section": t["section"], "name": name, "from": frm, "to": to, "fromTeam": from_team,
                         "toTeam": to_team, "fee": fee, "date": parse_date(clean_cell(cell("date"), unknown))})
    pl = [r for r in rows if r["fromTeam"] or r["toTeam"]]
    rep(f"이적 표 행 {len(rows)} (이름·from·to 열이 있는 표), PL 구단이 낀 행 {pct(len(pl), len(rows))}: "
        f"PL로 들어감 {sum(1 for r in pl if r['toTeam'])}, PL에서 나감 {sum(1 for r in pl if r['fromTeam'])}, "
        f"PL끼리 {sum(1 for r in pl if r['fromTeam'] and r['toTeam'])}")
    dates = [r["date"] for r in rows if r["date"]]
    rep(f"  날짜를 읽은 행 {pct(len(dates), len(rows))}" + (f", 범위 {min(dates)} ~ {max(dates)}" if dates else ""))
    ours = {t["team_id"]: t for t in teams}
    per_team = Counter()
    for r in pl:
        for k in ("fromTeam", "toTeam"):
            if r[k]:
                per_team[r[k]] += 1
    rep("  구단별 행 수 (from+to): " + ", ".join(
        f"{ours[t]['tla']} {per_team[t]}" for t in sorted((t["team_id"] for t in teams if t["active"]),
                                                         key=lambda x: ours[x]["tla"])))
    zero = [ours[t["team_id"]]["tla"] for t in teams if t["active"] and not per_team[t["team_id"]]]
    rep(f"  행이 0인 PL 구단(이름 매칭 실패 의심): {zero or '없음'}")
    rep("  우리 팀과 안 붙은 구단 이름 상위 25: " + ", ".join(f"{k} {v}" for k, v in unmatched_clubs.most_common(25)))

    for title, subset in (("전체 행", rows), ("PL 구단이 낀 행", pl)):
        with_fee = [r for r in subset if r["fee"] is not None]
        kinds = Counter(fee_kind(r["fee"]) for r in with_fee)
        rep(f"  이적료 값 종류 ({title}, 이적료 열이 있는 표 {len(with_fee)}행): "
            + ", ".join(f"{k} {v}" for k, v in kinds.most_common())
            + f" / 이적료 열이 없는 표(임대) {len(subset) - len(with_fee)}행")
    raw_by_kind = defaultdict(Counter)
    for r in pl:
        if r["fee"] is not None:
            raw_by_kind[fee_kind(r["fee"])][r["fee"]] += 1
    for kind, values in raw_by_kind.items():
        rep(f"    {kind} 원문 예: " + ", ".join(f"{k} ({v})" if v > 1 else k for k, v in values.most_common(8)))

    # 선수 이름 → 우리 DB(FPL 원본 + DB의 apifootball_id)
    all_pids = list(players)
    by_team = defaultdict(list)
    for pid, p in players.items():
        by_team[p["team_id"]].append(pid)
    to_rows = [r for r in pl if r["toTeam"]]
    from_only = [r for r in pl if not r["toTeam"]]
    result, fails, join_dates, by_surname = Counter(), [], Counter(), []
    for r in to_rows:
        pid, stage = lookup(r["name"], by_team[r["toTeam"]], players)
        if pid is None and stage is None:
            pid, s2 = lookup(r["name"], all_pids, players, ("exact", "accent"))
            stage = "elsewhere" if pid is not None else ("ambiguous" if s2 == "ambiguous" else None)
        result[stage] += 1
        if pid is None:
            fails.append(f"{r['name']} → {r['to']}" + (" (후보 여럿)" if stage == "ambiguous" else ""))
            continue
        join = players[pid]["team_join_date"]
        diff = days_between(r["date"], join) if r["date"] and join else None
        in_loans = r["fee"] is None
        join_dates[("임대 표" if in_loans else "이적 표", "같음" if diff == 0 else
                    ("모름" if diff is None else ("1~3일" if 0 < abs(diff) <= NEAR_DAYS else "그 밖")))] += 1
        if stage == "surname":
            by_surname.append(f"{r['name']} → {label(players[pid])} [{r['to']}, 날짜 차이 {diff}일]")
    ko = {**STAGE_KO, "elsewhere": "다른 팀에서 찾음(전체 이름)"}
    rep(f"선수 이름 매칭 — PL로 들어간 {len(to_rows)}행 (들어간 팀 선수 안에서, 없으면 전체 선수에서 전체 이름으로):")
    rep("  " + ", ".join(f"{ko[s]} {pct(result[s], len(to_rows))}"
                         for s in ("exact", "accent", "surname", "elsewhere", "ambiguous", None) if result[s]))
    rep(f"  ※ '성만'은 같은 팀 안에서 성이 하나뿐이라는 것만 본 추정. 붙은 비율(추정 포함) "
        f"{pct(sum(result[s] for s in ('exact', 'accent', 'surname', 'elsewhere')), len(to_rows))}")
    if by_surname:
        rep("  성만으로 붙은 것 (확인용): " + "; ".join(by_surname))
    if join_dates:
        rep("  참고: 붙은 행의 위키 날짜 → FPL team_join_date: " + ", ".join(
            f"{table} {verdict} {join_dates[(table, verdict)]}" for table in ("이적 표", "임대 표")
            for verdict in ("같음", "1~3일", "그 밖", "모름") if join_dates[(table, verdict)]))
    rep(f"  실패 {len(fails)}: " + "; ".join(fails[:60]) + (" ..." if len(fails) > 60 else ""))
    gone = Counter()
    for r in from_only:
        pid, stage = lookup(r["name"], all_pids, players, ("exact", "accent"))
        gone[stage if pid is not None else ("ambiguous" if stage == "ambiguous" else None)] += 1
    rep(f"  PL에서만 나간 {len(from_only)}행 (전체 선수에서 전체 이름으로): "
        + (", ".join(f"{STAGE_KO[s]} {v}" for s, v in gone.most_common()) or "없음"))
    if unknown:
        rep("  해석 안 한 틀 (지운 것): " + ", ".join(f"{k} {v}" for k, v in unknown.most_common(15)))
    rep.data["wikipedia"] = {"rows": rows, "failedPlayers": fails, "unmatchedClubs": dict(unmatched_clubs),
                             "unknownTemplates": dict(unknown)}


# 5. API-Football 경력 재구성 (이미 받은 transfers 파일, 추가 호출 없음)

CAREER_TEAMS = (42, 50)
YOUTH_RE = re.compile(r"\b(u ?\d{2}|under ?\d{2}s?|ii|b|reserves?|academy|youth|juniors?|wfc|women|ladies)\b")
ROUND_TRIP_DAYS = 400


def _career_row(i, tr):
    t = tr.get("teams") or {}
    came, left = t.get("in") or {}, t.get("out") or {}
    return {"i": i, "date": str(tr.get("date") or ""), "type": tr.get("type"), "in_id": came.get("id"),
            "in_name": came.get("name") or "", "out_id": left.get("id"), "out_name": left.get("name") or "",
            "flags": []}


def _pseudo_team(team_name, player_name):
    """'R. Nelson' → 'Nelson Reiss'처럼 선수 이름으로 된 팀 (API-Football Free agent 행에서 보임)."""
    surname = _last(player_name)
    tokens = norm(team_name).split()
    return len(surname) > 2 and surname in tokens and len(tokens) <= 3


def _club_stem(name):
    """유스·2군 표시를 뗀 구단 이름 ('Arsenal U21' → 'arsenal')."""
    return " ".join(YOUTH_RE.sub(" ", club_key(name)).split())


def _links(prev_in, seq):
    count, cur = 0, prev_in
    for r in seq:
        count += cur is not None and cur == r["out_id"]
        cur = r["in_id"]
    return count


def _order(rows):
    """날짜순. 같은 날 행이 여럿이면 앞 행과 가장 많이 이어지는 순서로."""
    rows = sorted(rows, key=lambda r: (r["date"], r["out_name"], r["in_name"]))
    out, i = [], 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["date"] == rows[i]["date"]:
            j += 1
        group = rows[i:j]
        if 1 < len(group) <= 5:
            prev = out[-1]["in_id"] if out else None
            group = list(max(itertools.permutations(group), key=lambda g: _links(prev, g)))
        out.extend(group)
        i = j
    return out


def _break_kind(prev, cur):
    if (cur["out_id"], cur["in_id"]) == (prev["out_id"], prev["in_id"]):
        return f"같은 이적이 다시 나옴({NEAR_DAYS + 1}일 이상 차이)"
    if cur["out_id"] == prev["out_id"]:
        return "임대 복귀 행 빠짐" if prev["type"] == "Loan" else "앞 행의 나간 팀에서 다시 나감(임대 표시 없음?)"
    if _club_stem(cur["out_name"]) == _club_stem(prev["in_name"]):
        return "같은 구단 다른 팀(유스·2군)"
    return "그 밖"


def build_career(item, fetched):
    """API 이적 묶음 하나 → 경력. 이상한 행은 빼고, 날짜만 1~3일 다른 같은 이적(팀 쌍이 같음)은 앞 날짜 하나로 합친 뒤
    날짜순으로 이어 본다. raw의 flags에 뺀 이유·합침·끊김을 적는다."""
    name = (item.get("player") or {}).get("name") or ""
    raw = [_career_row(i, tr) for i, tr in enumerate(item.get("transfers") or [])]
    weird, seen, kept = Counter(), set(), []
    for r in raw:
        reasons = []
        if not DATE_RE.match(r["date"]) or r["date"] > fetched:
            reasons.append("날짜 이상")
        if r["in_id"] is None or r["out_id"] is None:
            reasons.append("팀 id 없음")
        elif r["in_id"] == r["out_id"]:
            reasons.append("나간 팀 = 들어온 팀")
        if _pseudo_team(r["in_name"], name) or _pseudo_team(r["out_name"], name):
            reasons.append("선수 이름으로 된 팀")
        key = (r["date"], r["in_id"], r["out_id"])
        if key in seen:
            reasons.append("완전 중복")
        seen.add(key)
        weird.update(reasons)
        r["flags"] += [f"뺌: {x}" for x in reasons]
        if not reasons:
            kept.append(r)
    merged, near, type_diff = [], 0, 0
    for r in sorted(kept, key=lambda r: r["date"]):
        twin = next((m for m in reversed(merged) if (m["in_id"], m["out_id"]) == (r["in_id"], r["out_id"])
                     and 0 < days_between(m["date"], r["date"]) <= NEAR_DAYS), None)
        if twin is not None:
            near += 1
            type_diff += str(twin["type"]) != str(r["type"])
            r["flags"].append(f"합침: {twin['date']} 행과 {days_between(twin['date'], r['date'])}일 차이")
            continue
        merged.append(r)
    rows = _order(merged)
    breaks = []
    for prev, cur in zip(rows, rows[1:]):
        if prev["in_id"] != cur["out_id"]:
            kind = _break_kind(prev, cur)
            breaks.append(kind)
            cur["flags"].append(f"끊김: {kind}")
    loans = [k for k, r in enumerate(rows) if r["type"] == "Loan"]
    returned = sum(1 for k in loans if any(r["type"] in LOAN_RETURNS and (r["out_id"], r["in_id"]) ==
                                           (rows[k]["in_id"], rows[k]["out_id"]) for r in rows[k + 1:]))
    round_trips = sum(1 for a, b in zip(rows, rows[1:]) if a["type"] != "Loan" and b["type"] not in LOAN_RETURNS
                      and (b["out_id"], b["in_id"]) == (a["in_id"], a["out_id"])
                      and days_between(a["date"], b["date"]) <= ROUND_TRIP_DAYS)
    return {"name": name, "raw": raw, "rows": rows, "weird": weird, "near": near, "typeDiff": type_diff,
            "breaks": breaks, "loans": len(loans), "loansReturned": returned,
            "returns": sum(1 for r in rows if r["type"] in LOAN_RETURNS), "roundTrips": round_trips,
            "noType": sum(1 for r in rows if str(r["type"] or "").strip() in ("", "-"))}


def career_table(rep, title, p, career):
    rep(f"\n{title}: {label(p)} ({p['position']}, {p['minutes']}분) — 원본 {len(career['raw'])}행 → "
        f"경력 {len(career['rows'])}행")
    rep("| 날짜 | 나간 팀 → 들어온 팀 | type | 표시 |")
    rep("|---|---|---|---|")
    final = {r["i"] for r in career["rows"]}
    for r in sorted(career["raw"], key=lambda r: (r["date"], r["i"] not in final)):
        marks = list(r["flags"])
        if r["type"] == "Loan":
            marks.append("임대")
        elif r["type"] in LOAN_RETURNS:
            marks.append("임대 복귀")
        rep(f"| {r['date']} | {r['out_name']} → {r['in_name']} | {r['type']} | {', '.join(marks)} |")


def analyze_careers(rep, files, squad_path, teams, players, db_players):
    rep("\n## 5. API-Football 경력 재구성 (지금 아스널·맨시티 선수, 이미 받은 transfers 파일)")
    our_by_api = {t["apifootball_id"]: t for t in teams if t["apifootball_id"] is not None}
    api_to_player = {p["apifootball_id"]: pid for pid, p in db_players.items() if p["apifootball_id"] is not None}
    items = defaultdict(dict)  # API 선수 id → {파일 팀: 묶음}
    fetched = max(stamp_date(path) for _, path in files).isoformat()
    for api_team, path in files:
        resp = read_json(path).get("response") or []
        rows = [tr for item in resp for tr in item.get("transfers") or []]
        outside = sum(1 for tr in rows if api_team not in (((tr.get("teams") or {}).get("in") or {}).get("id"),
                                                           ((tr.get("teams") or {}).get("out") or {}).get("id")))
        rep(f"  team={api_team} 파일: 이 팀이 안 낀 이적 {outside}/{len(rows)}행 → 팀으로 받으면 그 팀을 거친 구간만 온다"
            " (다른 구단끼리의 이적은 선수별 /transfers?player= 로만)")
        for item in resp:
            if (item.get("player") or {}).get("id") is not None:
                items[item["player"]["id"]][api_team] = item
    squad_link = {}
    if squad_path:
        data = read_json(squad_path)
        resp = data.get("response") or []
        if resp and not api_errors(data):
            team = our_by_api.get(resp[0]["team"]["id"])
            if team:
                _, _, pairs = match_squad(resp[0].get("players") or [], team, players, db_players)
                squad_link = {pid: api_id for api_id, (pid, _) in pairs.items()}
    careers, totals, how_all = {}, Counter(), Counter()
    for api_team in CAREER_TEAMS:
        team = our_by_api.get(api_team)
        if team is None or not any(t == api_team for t, _ in files):
            continue
        current = [pid for pid, p in players.items() if p["team_id"] == team["team_id"] and p["status"] != "u"]
        left_u = sum(1 for p in players.values() if p["team_id"] == team["team_id"] and p["status"] == "u")
        used = set(api_to_player) | set(squad_link.values())
        open_pids = {pid for pid in current if players[pid]["apifootball_id"] is None and pid not in squad_link}
        proposals = defaultdict(set)
        for api_id, by_team in items.items():
            if api_team in by_team and api_id not in used:
                pid, _ = api_name_lookup(by_team[api_team]["player"].get("name") or "", open_pids, players)
                if pid is not None:
                    proposals[pid].add(api_id)
        name_link = {pid: next(iter(ids)) for pid, ids in proposals.items() if len(ids) == 1}
        how, missing = Counter(), []
        for pid in current:
            api_id, way = players[pid]["apifootball_id"], "id"
            if api_id is None and pid in squad_link:
                api_id, way = squad_link[pid], "명단 짝"
            if api_id is None and pid in name_link:
                api_id, way = name_link[pid], "이름"
            by_team = items.get(api_id) or {}
            item = by_team.get(api_team) or next(iter(by_team.values()), None)
            if item is None:
                way = "id는 있는데 이적 기록 없음" if api_id is not None else "못 찾음"
                missing.append(f"{label(players[pid])}({players[pid]['minutes']}분, {way})")
                how[way] += 1
                continue
            how[way] += 1
            career = build_career(item, fetched)
            career.update(team=team, api_team=api_team, pid=pid)
            careers[pid] = career
        how_all.update(how)
        mine = [c for c in careers.values() if c["api_team"] == api_team]
        stats = _career_stats(mine)
        totals.update(stats)
        rep(f"### {team['tla']}: FPL 지금 선수 {len(current)}명 (status u {left_u}명 뺌)")
        rep("  경력 찾음 " + ", ".join(f"{k} {v}" for k, v in how.items() if k in ("id", "명단 짝", "이름"))
            + f" = {len(mine)}, 나머지: " + (", ".join(missing) or "없음"))
        _career_lines(rep, stats, mine, api_team)
    if len({c["api_team"] for c in careers.values()}) > 1:
        rep(f"### 두 구단 합계: 선수 {len(careers)}명")
        _career_lines(rep, totals, list(careers.values()), None)

    picks, taken = [], set()

    def pick(title, ok):
        cands = [c for c in careers.values() if c["pid"] not in taken and ok(c)]
        if cands:
            c = max(cands, key=lambda c: players[c["pid"]]["minutes"])
            taken.add(c["pid"])
            picks.append((title, c))

    pick("예시 1 — 주전", lambda c: True)
    pick("예시 2 — 임대 다녀온 선수", lambda c: any(
        r["type"] == "Loan" and r["out_id"] == c["api_team"] for r in c["rows"])
         and c["rows"] and c["rows"][-1]["in_id"] == c["api_team"])
    pick("예시 3 — 이적생", lambda c: c["rows"] and c["rows"][-1]["in_id"] == c["api_team"]
         and c["rows"][-1]["date"] >= SINCE and c["rows"][-1]["type"] not in LOAN_RETURNS | {"Loan"})
    for title, c in picks:
        career_table(rep, title, players[c["pid"]], c)
    rep.data["apiCareers"] = {
        str(pid): {"name": label(players[pid]), "rows": [{k: r[k] for k in ("date", "type", "out_name", "in_name")}
                                                         for r in c["rows"]], "breaks": c["breaks"]}
        for pid, c in careers.items()}
    return careers


def _career_stats(careers):
    s = Counter()
    for c in careers:
        s["players"] += 1
        s["raw"] += len(c["raw"])
        s["weirdRows"] += sum(1 for r in c["raw"] if any(f.startswith("뺌") for f in r["flags"]))
        s["near"] += c["near"]
        s["typeDiff"] += c["typeDiff"]
        s["rows"] += len(c["rows"])
        s["joints"] += max(len(c["rows"]) - 1, 0)
        s["breaks"] += len(c["breaks"])
        s["playersWithBreak"] += bool(c["breaks"])
        s["loans"] += c["loans"]
        s["loansReturned"] += c["loansReturned"]
        s["playersWithLoan"] += bool(c["loans"])
        s["returns"] += c["returns"]
        s["roundTrips"] += c["roundTrips"]
        s["noType"] += c["noType"]
        s["lastIsCurrent"] += bool(c["rows"]) and c["rows"][-1]["in_id"] == c["api_team"]
        for k, v in c["weird"].items():
            s[f"weird:{k}"] += v
        for k in c["breaks"]:
            s[f"break:{k}"] += 1
    return s


def _career_lines(rep, s, careers, api_team):
    counts = [len(c["raw"]) for c in careers]
    if not counts:
        rep("  경력 없음")
        return
    counts.sort()
    dist = Counter("1행" if n == 1 else "2~3행" if n <= 3 else "4~6행" if n <= 6 else "7행 이상" for n in counts)
    rep(f"  선수당 원본 행: 평균 {s['raw'] / s['players']:.1f}, 중앙값 {counts[len(counts) // 2]}, "
        f"범위 {counts[0]}~{counts[-1]} ({', '.join(f'{k} {dist[k]}' for k in ('1행', '2~3행', '4~6행', '7행 이상'))})")
    weird_kinds = ", ".join(f"{k[6:]} {v}" for k, v in s.items() if k.startswith("weird:"))
    rep(f"  이상한 행(경력에서 뺌): {pct(s['weirdRows'], s['raw'])}" + (f" — {weird_kinds}" if weird_kinds else ""))
    rep(f"  날짜만 1~{NEAR_DAYS}일 다른 같은 이적 합침: {s['near']}행 (그중 type이 서로 다름 {s['typeDiff']}) → "
        f"경력 {s['rows']}행, 선수당 평균 {s['rows'] / s['players']:.1f}행")
    break_kinds = ", ".join(f"{k[6:]} {v}" for k, v in s.items() if k.startswith("break:"))
    rep(f"  앞뒤 팀이 안 이어지는 곳 (A→B 다음이 C→D, C≠B): 이음매 {s['joints']}곳 중 {pct(s['breaks'], s['joints'])}, "
        f"끊김 있는 선수 {pct(s['playersWithBreak'], s['players'])}" + (f" — {break_kinds}" if break_kinds else ""))
    rep(f"  임대: 'Loan' 행 {s['loans']} (선수 {s['playersWithLoan']}명), 그중 나중에 복귀 행(Return from loan·Back from Loan)"
        f"이 있는 임대 {pct(s['loansReturned'], s['loans'])}, 복귀 행 전체 {s['returns']}, "
        f"임대 표시 없이 {ROUND_TRIP_DAYS}일 안에 돌아온 왕복(A→B→A) {s['roundTrips']}")
    rep(f"  type이 '-'·빈칸인 행(경력에는 남김) {s['noType']}, 마지막 행의 들어온 팀 = 지금 구단 "
        f"{pct(s['lastIsCurrent'], s['players'])}")


# 6. 위키데이터 (P54 소속 팀, 끝 날짜 없는 소속 = 지금 소속)

NATIONAL_RE = re.compile(r"\b(national|olympic)\b", re.I)
TEAM_STOP = {"fc", "cf", "afc", "club", "football", "de", "the", "sc", "ac", "cd", "ud", "sd", "as", "ss", "calcio",
             "and", "of", "futbol", "fk", "sk"}
PRECISION = {11: "일", 10: "월", 9: "연도"}


def _wd_id(uri):
    return (uri or "").rsplit("/", 1)[-1]


def load_wikidata(path):
    """SPARQL JSON → (구단 이름, {Q-id: {name, dobs{날짜: 정밀도}, statements{문장: {...}}}})"""
    data = read_json(path)
    bindings = ((data.get("results") or {}).get("bindings")) or []
    club, persons = None, {}
    for b in bindings:
        def v(key):
            return (b.get(key) or {}).get("value")

        club = club or v("clubLabel")
        qid = _wd_id(v("player"))
        person = persons.setdefault(qid, {"qid": qid, "name": v("playerLabel") or qid, "dobs": {}, "statements": {}})
        if v("dob"):
            person["dobs"][v("dob")[:10]] = int(v("dobPrecision") or 0)
        if not v("st"):
            continue
        st = person["statements"].setdefault(v("st"), {
            "team": _wd_id(v("team")), "label": v("teamLabel") or _wd_id(v("team")),
            "rank": (v("rank") or "").rsplit("#", 1)[-1], "start": None, "end": None, "how": set()})
        if v("start"):
            st["start"] = (v("start")[:10], int(v("startPrecision") or 0))
        if v("end"):
            st["end"] = (v("end")[:10], int(v("endPrecision") or 0))
        if v("howLabel"):
            st["how"].add(v("howLabel"))
    for person in persons.values():
        person["statements"] = [s for s in person["statements"].values() if s["rank"] != "DeprecatedRank"]
    return club, persons


def dob_verdict(person, p):
    fpl = (p.get("birth_date") or "")[:10]
    if not person["dobs"] or not fpl:
        return "없음"
    if any(d == fpl and prec >= 11 for d, prec in person["dobs"].items()):
        return "같음"
    if any(prec < 11 and d[:4] == fpl[:4] for d, prec in person["dobs"].items()):
        return "연도만 같음"
    return "다름"


def team_tokens(name):
    return {t for t in club_key(name).split() if t not in TEAM_STOP}


def team_same(a, b):
    ta, tb = team_tokens(a), team_tokens(b)
    if not ta or not tb:
        return False
    if ta <= tb or tb <= ta:
        return True
    return difflib.SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio() >= 0.85


def _senior(name):
    return not NATIONAL_RE.search(name) and not YOUTH_RE.search(club_key(name))


def _first_seen(names):
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def _lis(seq):
    """가장 긴 증가 부분 수열의 길이 (순서가 맞는 팀 수)."""
    tails = []
    for x in seq:
        k = next((i for i, t in enumerate(tails) if t >= x), len(tails))
        if k == len(tails):
            tails.append(x)
        else:
            tails[k] = x
    return len(tails)


def analyze_wikidata(rep, paths, teams, players, boot, careers):
    rep("\n## 6. 위키데이터 (P54 소속 팀, 끝 날짜(P582)가 없는 소속 = 지금 소속)")
    index = team_index(teams, boot)
    ours = {t["team_id"]: t for t in teams}
    date_stats, order_stats, join_stats, how_labels = Counter(), Counter(), Counter(), Counter()
    order_rows = []
    for path in paths:
        data = read_json(path)
        if "results" not in data:
            rep(f"{path.name}: SPARQL 결과가 아님")
            continue
        club, persons = load_wikidata(path)
        team_id = index.get(club_key(club or ""))
        rep(f"### {path.name}: 구단 '{club}' → 우리 {ours[team_id]['tla'] if team_id else '없음'}, 사람 {len(persons)}명")
        if team_id is None:
            continue
        team_pids = [pid for pid, p in players.items() if p["team_id"] == team_id]
        current = {pid for pid in team_pids if players[pid]["status"] != "u"}
        with_dob = sum(1 for x in persons.values() if x["dobs"])
        day_dob = sum(1 for x in persons.values() if any(prec >= 11 for prec in x["dobs"].values()))
        multi = sum(1 for x in persons.values() if len(x["dobs"]) > 1)
        rep(f"  생년월일 있음 {pct(with_dob, len(persons))} (일까지 {day_dob}, 값이 둘 이상 {multi})")
        pairs = match_one_to_one([(q, x["name"]) for q, x in persons.items()], team_pids, players)
        verdicts = Counter()
        for qid, (pid, stage) in pairs.items():
            verdicts[(stage, dob_verdict(persons[qid], players[pid]))] += 1
        left_wd = [q for q in persons if q not in pairs]
        left_fpl = [pid for pid in team_pids if pid not in {pid for pid, _ in pairs.values()}]
        by_dob_wd, by_dob_fpl = defaultdict(list), defaultdict(list)
        for q in left_wd:
            for d, prec in persons[q]["dobs"].items():
                if prec >= 11:
                    by_dob_wd[d].append(q)
        for pid in left_fpl:
            if players[pid]["birth_date"]:
                by_dob_fpl[players[pid]["birth_date"][:10]].append(pid)
        dob_only = {by_dob_wd[d][0]: by_dob_fpl[d][0] for d in by_dob_wd
                    if len(by_dob_wd[d]) == 1 and len(by_dob_fpl[d]) == 1}
        both = sum(v for (s, verdict), v in verdicts.items() if verdict == "같음")
        rep(f"  FPL 짝 (같은 팀 FPL 선수 {len(team_pids)}명, 이름 단계는 1절과 같음):")
        rep(f"    이름+생년월일 둘 다 맞음 {pct(both, len(persons))} (위키데이터 기준) — "
            + ", ".join(f"{STAGE_KO[s]} {verdicts[(s, '같음')]}" for s in NAME_STAGES))
        for verdict in ("연도만 같음", "다름", "없음"):
            n = sum(v for (s, vv), v in verdicts.items() if vv == verdict)
            if n:
                rep(f"    이름만 맞음, 생년월일 {verdict}: {n} — " + "; ".join(
                    f"{persons[q]['name']}({','.join(persons[q]['dobs']) or '-'}) ↔ {label(players[pid])}"
                    f"({players[pid]['birth_date']})" for q, (pid, s) in pairs.items()
                    if dob_verdict(persons[q], players[pid]) == verdict))
        if dob_only:
            rep(f"    생년월일만 맞음(이름 다름, 같은 팀에서 서로 하나뿐) {len(dob_only)}: " + "; ".join(
                f"{persons[q]['name']} ↔ {label(players[pid])}" for q, pid in dob_only.items()))
        matched_current = {pid for pid, _ in pairs.values()} & current
        rep(f"    FPL 지금 선수(status u 제외) 중 위키데이터에 이름으로 있는 선수 {pct(len(matched_current), len(current))}, "
            f"이름+생년월일까지 {pct(sum(1 for q, (pid, _) in pairs.items() if pid in current and dob_verdict(persons[q], players[pid]) == '같음'), len(current))}")
        rest_wd = [q for q in left_wd if q not in dob_only]
        elsewhere = {}
        for q in rest_wd:
            pid, _ = lookup(persons[q]["name"], list(players), players, ("exact", "accent"))
            if pid is not None and dob_verdict(persons[q], players[pid]) == "같음":
                elsewhere[q] = pid

        def era(q):
            year = min(persons[q]["dobs"], default="")[:4]
            return "모름" if not year else "1979 이전" if year < "1980" else "1980~1999" if year < "2000" else "2000 이후"

        rest = [q for q in rest_wd if q not in elsewhere]
        eras = Counter(era(q) for q in rest)
        rep(f"    위키데이터에만 있는 사람 {len(rest_wd)} (끝 날짜가 안 적힌 지난 소속이 섞임):")
        rep(f"      FPL 다른 팀 선수로 있음(이름+생년월일) {len(elsewhere)}: " + "; ".join(
            f"{persons[q]['name']} → {ours[players[pid]['team_id']]['tla'] if players[pid]['team_id'] in ours else '?'}"
            f"({players[pid]['status']})" for q, pid in elsewhere.items()))
        rep("      나머지 출생 연도: " + ", ".join(f"{k} {eras[k]}" for k in ("1979 이전", "1980~1999", "2000 이후", "모름")))
        rep("      2000년 이후 출생: " + ", ".join(
            f"{persons[q]['name']}({min(persons[q]['dobs'])[:4]})" for q in rest if era(q) == "2000 이후"))
        rep.data.setdefault("wikidataOnly", {})[path.name] = [
            f"{persons[q]['name']}({min(persons[q]['dobs'], default='-')[:4]})" for q in rest_wd]
        rest_fpl = [pid for pid in left_fpl if pid in current and pid not in dob_only.values()]
        rep(f"    FPL 지금 선수 중 위키데이터에 없는 선수 {len(rest_fpl)}: " + ", ".join(
            f"{label(players[pid])}({players[pid]['minutes']}분)" for pid in rest_fpl))

        # 경력 날짜 (짝이 지어진 사람만)
        linked = {q: pid for q, (pid, _) in pairs.items()} | dob_only
        date_stats["people"] += len(linked)
        for q, pid in linked.items():
            for st in persons[q]["statements"]:
                national = bool(NATIONAL_RE.search(st["label"]))
                date_stats["national" if national else "club"] += 1
                if national:
                    continue
                how_labels.update(st["how"])
                is_current = st["end"] is None and _senior(st["label"]) and team_same(st["label"], club)
                start = PRECISION.get(st["start"][1], "그 밖") if st["start"] else "없음"
                date_stats[f"start:{start}"] += 1
                if not is_current:
                    date_stats["closed"] += 1
                    date_stats[f"end:{PRECISION.get(st['end'][1], '그 밖') if st['end'] else '없음'}"] += 1
                    date_stats["closedBoth"] += bool(st["start"] and st["end"])
            # 팀 순서: API 경력 ↔ 위키데이터 (각자 처음 나온 순서의 구단 목록, 국가대표·유스 뺌)
            career = careers.get(pid)
            if not career or not career["rows"]:
                order_stats["noApi"] += 1
                continue
            rows = career["rows"]
            api_clubs = _first_seen([n for n in [rows[0]["out_name"]] + [r["in_name"] for r in rows] if _senior(n)])
            dated = sorted((st for st in persons[q]["statements"] if _senior(st["label"]) and st["start"]),
                           key=lambda st: st["start"][0])
            order_stats["wdUndated"] += sum(1 for st in persons[q]["statements"] if _senior(st["label"])
                                            and not st["start"])
            wd_clubs = _first_seen([st["label"] for st in dated])
            mapped = []
            for n in api_clubs:
                k = next((k for k, w in enumerate(wd_clubs) if team_same(n, w)), None)
                order_stats["apiClubs"] += 1
                if k is not None:
                    order_stats["apiClubsFound"] += 1
                    mapped.append(k)
            order_stats["compared"] += 1
            if len(mapped) >= 2:
                order_stats["comparable"] += 1
                ok = _lis(mapped)
                order_stats["inOrder"] += ok == len(mapped)
                order_stats["lisSum"] += ok
                order_stats["mappedSum"] += len(mapped)
                if ok != len(mapped):
                    order_rows.append(f"{label(players[pid])}: API {' → '.join(api_clubs)} / 위키데이터 {' → '.join(wd_clubs)}")
            # 지금 구단에 들어온 날짜: 위키데이터 시작 ↔ API 마지막 들어온 행
            cur_st = next((st for st in persons[q]["statements"]
                           if st["end"] is None and _senior(st["label"]) and team_same(st["label"], club)), None)
            last_in = next((r for r in reversed(rows) if r["in_id"] == career["api_team"]), None)
            if cur_st is None or last_in is None or cur_st["start"] is None:
                join_stats["비교 불가"] += 1
            elif cur_st["start"][1] < 11:
                join_stats["연도만" + (" 같음" if cur_st["start"][0][:4] == last_in["date"][:4] else " 다름")] += 1
            else:
                d = abs(days_between(cur_st["start"][0], last_in["date"]))
                join_stats["같은 날" if d == 0 else f"1~7일" if d <= 7 else "8일 이상"] += 1

    rep("### 경력에 날짜가 있는 비율 (FPL과 짝지어진 사람의 P54 문장, 국가대표 문장 "
        f"{date_stats['national']}개는 뺌)")
    club_n = date_stats["club"]
    rep(f"  짝지어진 사람 {date_stats['people']}명, 사람당 구단 문장 {club_n / max(date_stats['people'], 1):.1f}개")
    rep(f"  구단 문장 {club_n}개, 시작(P580): " + ", ".join(
        f"{k} {pct(date_stats[f'start:{k}'], club_n)}" for k in ("일", "월", "연도", "없음") if date_stats[f"start:{k}"]))
    closed = date_stats["closed"]
    rep(f"  지난 소속 문장 {closed}개, 끝(P582): " + ", ".join(
        f"{k} {pct(date_stats[f'end:{k}'], closed)}" for k in ("일", "월", "연도", "없음") if date_stats[f"end:{k}"])
        + f", 시작·끝 둘 다 {pct(date_stats['closedBoth'], closed)}")
    if how_labels:
        rep("  영입 방식(P1642) 값: " + ", ".join(f"{k} {v}" for k, v in how_labels.most_common(10)))
    rep("### 1번(API-Football) 경력과 팀 순서 비교 (각자 처음 나온 순서의 구단 목록, 국가대표·유스·2군 뺌)")
    rep(f"  짝지어진 사람 중 API 경력 있음 {order_stats['compared']}명 (API 경력 없음 {order_stats['noApi']}), "
        f"API 구단이 위키데이터에도 있음 {pct(order_stats['apiClubsFound'], order_stats['apiClubs'])}, "
        f"시작 날짜가 없어 순서에서 뺀 위키데이터 구단 문장 {order_stats['wdUndated']}")
    rep(f"  겹치는 구단이 2개 이상인 {order_stats['comparable']}명 중 순서가 모두 맞음 "
        f"{pct(order_stats['inOrder'], order_stats['comparable'])}, 구단 기준 순서가 맞는 비율 "
        f"{pct(order_stats['lisSum'], order_stats['mappedSum'])}")
    if order_rows:
        rep("  순서가 다른 선수: " + "; ".join(order_rows[:15]))
    if join_stats:
        rep("  지금 구단 시작 날짜(위키데이터) ↔ API 마지막 들어온 행: " + ", ".join(f"{k} {v}" for k, v in join_stats.items()))


def main():
    sys.stdout.reconfigure(errors="replace")  # cp949 콘솔에서 악센트 글자로 멈추지 않게
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--research-dir", default=str(RESEARCH))
    p.add_argument("--bootstrap", help="FPL bootstrap 파일 (기본: data/raw/fpl-bootstrap의 가장 새 파일)")
    p.add_argument("--env-file", default=str(ROOT / ".env"))
    p.add_argument("--only", nargs="+", choices=SECTIONS, default=list(SECTIONS))
    a = p.parse_args()
    research = Path(a.research_dir)
    boot_path = Path(a.bootstrap) if a.bootstrap else latest_bootstrap()
    if boot_path is None:
        sys.exit("data/raw/fpl-bootstrap에 파일이 없다")

    rep = Report()
    teams, db_players = load_db(Path(a.env_file))
    boot = read_json(boot_path)
    players = load_fpl(boot, teams, db_players)
    only_db, only_boot = set(db_players) - set(players), {k for k, v in players.items() if not v["in_db"]}
    rep(f"입력: FPL {boot_path.relative_to(ROOT) if boot_path.is_relative_to(ROOT) else boot_path} "
        f"(선수 {len(players)}), 로컬 DB 팀 {len(teams)}·선수 {len(db_players)}"
        f" (apifootball_id {sum(1 for x in db_players.values() if x['apifootball_id'] is not None)}), "
        f"DB에만 {len(only_db)}·FPL 원본에만 {len(only_boot)}")

    files = {name: latest_file(research, name) for name in (
        "football-data-pl-teams", "api-football-squads-team42", "api-football-transfers-team42",
        "api-football-transfers-team50", "wikipedia-transfers-summer-2026", "wikipedia-search", "wikidata-arsenal",
        "wikidata-mancity")}
    fd_links = {}
    if "football-data" in a.only:
        if files["football-data-pl-teams"]:
            fd_links = analyze_football_data(rep, files["football-data-pl-teams"], teams, players)
        else:
            rep("\n## 1. football-data: 파일 없음")
    if "api-squads" in a.only:
        if files["api-football-squads-team42"]:
            analyze_squads(rep, files["api-football-squads-team42"], teams, players, db_players, fd_links)
        else:
            rep("\n## 2. API-Football 팀 명단: 파일 없음")
    tf = [(t, files[f"api-football-transfers-team{t}"]) for t in (42, 50) if files[f"api-football-transfers-team{t}"]]
    if "api-transfers" in a.only:
        if tf:
            analyze_transfers(rep, tf, teams, players, db_players)
        else:
            rep("\n## 3. API-Football 이적: 파일 없음")
    if "wikipedia" in a.only:
        if files["wikipedia-transfers-summer-2026"]:
            analyze_wikipedia(rep, files["wikipedia-transfers-summer-2026"], files["wikipedia-search"], teams, players,
                              boot)
        else:
            rep("\n## 4. 위키백과: 파일 없음")

    careers = {}
    if tf and ("api-careers" in a.only or "wikidata" in a.only):
        # 위키데이터만 볼 때도 팀 순서 비교에 5절 경력이 필요하다 (화면에는 찍지 않는다)
        target = rep if "api-careers" in a.only else Report(silent=True)
        careers = analyze_careers(target, tf, files["api-football-squads-team42"], teams, players, db_players)
    elif "api-careers" in a.only:
        rep("\n## 5. API-Football 경력: transfers 파일 없음")
    if "wikidata" in a.only:
        wd = [f for f in (files["wikidata-arsenal"], files["wikidata-mancity"]) if f]
        if wd:
            analyze_wikidata(rep, wd, teams, players, boot, careers)
        else:
            rep("\n## 6. 위키데이터: 파일 없음")

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    research.mkdir(parents=True, exist_ok=True)
    (research / f"analysis-{stamp}.txt").write_text("\n".join(rep.lines) + "\n", encoding="utf-8")
    rep.data["inputs"] = {k: v.name if v else None for k, v in files.items()} | {"bootstrap": str(boot_path)}
    (research / f"analysis-{stamp}.json").write_text(json.dumps(rep.data, ensure_ascii=False, indent=2, default=str),
                                                     encoding="utf-8")
    print(f"\n저장: {research / f'analysis-{stamp}.txt'} (+ .json)")


if __name__ == "__main__":
    main()
