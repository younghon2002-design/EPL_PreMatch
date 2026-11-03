"""1단계: 외부 데이터 소스의 실제 응답을 data/samples/{소스}/에 저장한다 (docs/PLAN.md 17절).

리포 루트에서 실행한다. 파이썬 표준 라이브러리만 쓴다.

    python scripts/fetch_samples.py                      # 전체 소스
    python scripts/fetch_samples.py --sources fpl rss    # 일부 소스만
    python scripts/fetch_samples.py --build-teams        # 저장된 샘플로 teams.csv 생성

키(FOOTBALL_DATA_TOKEN, APIFOOTBALL_KEY)는 .env에서 읽고 화면·파일에 출력하지 않는다.
API-Football은 /status로 남은 한도를 먼저 보고, 그 외 호출은 --apifootball-calls(기본 4)회까지만 한다.
"""

import argparse
import csv
import datetime as dt
import difflib
import json
import pathlib
import re
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "samples"
TEAMS_CSV = ROOT / "backend" / "src" / "main" / "resources" / "seed" / "teams.csv"
USER_AGENT = "EPL-PreMatch-student-project"
SEASON = 2026  # 2026/27 시즌, 시작 연도 표기

FD_BASE = "https://api.football-data.org/v4"
FPL_BASE = "https://fantasy.premierleague.com/api"
CLUBELO_BASE = "http://api.clubelo.com"
AF_BASE = "https://v3.football.api-sports.io"
RSS_FEEDS = {
    "bbc_football": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "bbc_premier_league": "https://feeds.bbci.co.uk/sport/football/premier-league/rss.xml",
    "sky_11095_football": "https://www.skysports.com/rss/11095",
    "sky_11661_premier_league": "https://www.skysports.com/rss/11661",
    "athletic_news": "https://www.nytimes.com/athletic/rss/news/",
    "athletic_arsenal": "https://www.nytimes.com/athletic/rss/football/arsenal/",
}

# 국내에서 흔히 쓰는 정식 한글 이름 (football-data tla 기준, 사람이 검토)
NAME_KO = {
    "ARS": "아스널", "AVL": "애스턴 빌라", "BOU": "AFC 본머스", "BRE": "브렌트퍼드",
    "BHA": "브라이턴 앤드 호브 앨비언", "BUR": "번리", "CHE": "첼시", "CRY": "크리스털 팰리스",
    "EVE": "에버턴", "FUL": "풀럼", "LEE": "리즈 유나이티드", "LIV": "리버풀",
    "MCI": "맨체스터 시티", "MUN": "맨체스터 유나이티드", "NEW": "뉴캐슬 유나이티드",
    "NOT": "노팅엄 포리스트", "SUN": "선덜랜드", "TOT": "토트넘 홋스퍼",
    "WHU": "웨스트햄 유나이티드", "WOL": "울버햄프턴 원더러스",
    "IPS": "입스위치 타운", "LEI": "레스터 시티", "SOU": "사우샘프턴",
    "SHU": "셰필드 유나이티드", "WBA": "웨스트 브로미치 앨비언", "MID": "미들즈브러",
    "COV": "코번트리 시티", "HUL": "헐 시티", "NOR": "노리치 시티", "WAT": "왓퍼드",
    "STK": "스토크 시티", "BRC": "브리스틀 시티", "SWA": "스완지 시티", "MIL": "밀월",
}

calls = []  # 실행 기록 (키·헤더는 남기지 않는다)


def load_env(path):
    env = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip("\"'")
    return env


def fetch(source, url, headers=None, label=None):
    """GET 요청 결과를 (status, bytes)로 돌려준다. 실패하면 status는 None 또는 HTTP 코드."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    shown = label or url
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    except Exception as e:  # 키가 담긴 헤더가 메시지에 섞이지 않게 예외 종류만 남긴다
        calls.append({"source": source, "request": shown, "status": None, "error": type(e).__name__})
        print(f"  [{source}] {shown} -> {type(e).__name__}")
        return None, b""
    calls.append({"source": source, "request": shown, "status": status, "bytes": len(body)})
    print(f"  [{source}] {shown} -> HTTP {status}, {len(body)} bytes")
    return status, body


def save(source, name, body):
    path = OUT / source / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_football_data(env):
    token = env.get("FOOTBALL_DATA_TOKEN")
    if not token:
        print("  [football-data] FOOTBALL_DATA_TOKEN 없음, 건너뜀")
        return
    headers = {"X-Auth-Token": token}
    for name, path in [
        ("teams.json", f"/competitions/PL/teams?season={SEASON}"),
        ("matches.json", f"/competitions/PL/matches?season={SEASON}"),
        ("standings.json", f"/competitions/PL/standings?season={SEASON}"),
    ]:
        status, body = fetch("football-data", FD_BASE + path, headers, label=path)
        save("football-data", name, body)
        time.sleep(7)
    matches = load_json(OUT / "football-data" / "matches.json").get("matches", [])
    finished = [m for m in matches if m.get("status") == "FINISHED"]
    if finished:
        match_id = finished[-1]["id"]
        path = f"/matches/{match_id}/head2head?limit=5"
        status, body = fetch("football-data", FD_BASE + path, headers, label=path)
        save("football-data", "head2head.json", body)
        time.sleep(7)


def fetch_fpl():
    status, body = fetch("fpl", FPL_BASE + "/bootstrap-static/")
    save("fpl", "bootstrap-static.json", body)
    time.sleep(2)
    status, body = fetch("fpl", FPL_BASE + "/fixtures/")
    save("fpl", "fixtures.json", body)
    time.sleep(2)
    boot = load_json(OUT / "fpl" / "bootstrap-static.json")
    player = max(boot["elements"], key=lambda e: e.get("minutes", 0))
    status, body = fetch("fpl", FPL_BASE + f"/element-summary/{player['id']}/")
    save("fpl", f"element-summary_{player['id']}.json", body)
    time.sleep(2)
    finished = [e for e in boot["events"] if e.get("finished")]
    if finished:
        gw = finished[-1]["id"]
        status, body = fetch("fpl", FPL_BASE + f"/event/{gw}/live/")
        save("fpl", f"event_{gw}_live.json", body)
        time.sleep(2)


def fetch_clubelo():
    today = dt.date.today().isoformat()
    status, body = fetch("clubelo", f"{CLUBELO_BASE}/{today}")
    save("clubelo", f"elo_{today}.csv", body)
    time.sleep(2)
    status, body = fetch("clubelo", f"{CLUBELO_BASE}/Fixtures")
    save("clubelo", "fixtures.csv", body)
    time.sleep(2)


def fetch_rss():
    for name, url in RSS_FEEDS.items():
        status, body = fetch("rss", url)
        save("rss", f"{name}.xml", body)
        time.sleep(2)


def pick_dates(max_dates):
    """football-data 경기 일정에서 팀을 가장 많이 덮는 날짜(UTC)를 고른다.

    무료 플랜은 오늘 기준 앞뒤 하루만 날짜 조회를 허용하므로 그 안에서만 고른다(11-03 확인).
    """
    path = OUT / "football-data" / "matches.json"
    if not path.exists():
        return []
    today = dt.datetime.now(dt.timezone.utc).date()
    allowed = {(today + dt.timedelta(days=d)).isoformat() for d in (-1, 0, 1)}
    by_date = {}
    for m in load_json(path).get("matches", []):
        day = m["utcDate"][:10]
        if day not in allowed:
            continue
        by_date.setdefault(day, set()).update({m["homeTeam"]["id"], m["awayTeam"]["id"]})
    covered, dates = set(), []
    while len(dates) < max_dates:
        best = max(by_date, key=lambda d: (len(by_date[d] - covered), d), default=None)
        if best is None or not by_date[best] - covered:
            break
        dates.append(best)
        covered |= by_date.pop(best)
    return dates


def fetch_api_football(env, max_calls):
    key = env.get("APIFOOTBALL_KEY")
    if not key:
        print("  [api-football] APIFOOTBALL_KEY 없음, 건너뜀")
        return
    headers = {"x-apisports-key": key}
    status, body = fetch("api-football", AF_BASE + "/status", headers, label="/status")
    if status is None:
        print("  [api-football] /status 요청 실패, 중단 (키 형식 확인)")
        return
    save("api-football", "status.json", body)
    try:
        info = json.loads(body)
    except ValueError:
        print("  [api-football] /status 응답을 읽지 못해 중단")
        return
    if info.get("errors"):
        print(f"  [api-football] /status 오류, 중단: {info['errors']}")
        return
    req = info["response"]["requests"]
    remaining = req["limit_day"] - req["current"]
    budget = min(max_calls, remaining)
    print(f"  [api-football] 오늘 사용 {req['current']}/{req['limit_day']}, 이번 실행 최대 {budget}회")
    dates = pick_dates(max(budget - 1, 0))
    for day in dates:
        time.sleep(7)
        path = f"/fixtures?date={day}"
        status, body = fetch("api-football", AF_BASE + path, headers, label=path)
        save("api-football", f"fixtures_{day}.json", body)
    # 날짜 조회로 못 얻는 팀은 잉글랜드 팀 목록에서 찾는다 (시즌 조건이 없어 무료 플랜에서도 가능)
    if budget > len(dates):
        time.sleep(7)
        path = "/teams?country=England"
        status, body = fetch("api-football", AF_BASE + path, headers, label=path)
        save("api-football", "teams_england.json", body)


def norm(name):
    name = name.lower().replace("&", " and ")
    name = re.sub(r"\b(fc|afc)\b", " ", name)
    return re.sub(r"[^a-z0-9]+", " ", name).strip()


def assign(fd_teams, candidates):
    """후보 이름을 football-data 팀에 1:1로 붙인다. (팀 ID -> (후보, 정확 일치 여부))"""
    scored = []
    for t in fd_teams:
        names = {norm(t["name"]), norm(t["shortName"])}
        for c_name, c in candidates.items():
            n = norm(c_name)
            exact = n in names
            score = 1.0 if exact else max(difflib.SequenceMatcher(None, n, x).ratio() for x in names)
            scored.append((score, exact, t["id"], c_name, c))
    result, used = {}, set()
    for score, exact, team_id, c_name, c in sorted(scored, key=lambda s: -s[0]):
        if team_id in result or c_name in used or score < 0.5:
            continue
        result[team_id] = (c, exact, c_name, round(score, 2))
        used.add(c_name)
    return result


def build_teams():
    fd = load_json(OUT / "football-data" / "teams.json")["teams"]
    fpl_teams = load_json(OUT / "fpl" / "bootstrap-static.json")["teams"]
    fpl_by_tla = {t["short_name"]: t for t in fpl_teams}

    elo_files = sorted((OUT / "clubelo").glob("elo_*.csv"))
    elo_rows = list(csv.DictReader(elo_files[-1].read_text(encoding="utf-8").splitlines())) if elo_files else []
    elo = {r["Club"]: r for r in elo_rows if r.get("Country") == "ENG" and r.get("Level") == "1"}

    # API-Football 팀 ID는 시즌이 바뀌어도 같으므로, 과거 시즌 EPL 경기 파일(모델용 수집분)도 후보로 쓴다
    af = {}
    fixture_files = sorted((OUT / "api-football").glob("fixtures_*.json")) + sorted((ROOT / "data" / "apifootball").glob("fixtures_*.json"))
    for f in fixture_files:
        data = load_json(f)
        for fx in data.get("response", []) if isinstance(data, dict) else data:
            if fx["league"]["id"] == 39:
                for side in ("home", "away"):
                    af[fx["teams"][side]["name"]] = fx["teams"][side]
    # 그래도 없는 팀은 잉글랜드 팀 목록에서 football-data tla와 코드가 같은 1군 팀만 쓴다
    england_file = OUT / "api-football" / "teams_england.json"
    england = [x["team"] for x in load_json(england_file).get("response", [])] if england_file.exists() else []
    senior = [t for t in england if not t["national"] and not re.search(r"\b(W|U\d{2}|Res\.?)$", t["name"])]

    fpl_rest = {t["name"]: t for t in fpl_teams if t["short_name"] not in {x["tla"] for x in fd}}
    fpl_fuzzy = assign([t for t in fd if t["tla"] not in fpl_by_tla], fpl_rest)
    elo_match = assign(fd, elo)
    af_match = assign(fd, af)

    rows, notes = [], []
    for t in sorted(fd, key=lambda x: x["name"]):
        if t["tla"] in fpl_by_tla:
            fpl = fpl_by_tla[t["tla"]]
        elif t["id"] in fpl_fuzzy:
            fpl = fpl_fuzzy[t["id"]][0]
            notes.append(f"{t['name']}: FPL '{fpl['name']}' 이름 유사도 매칭")
        else:
            fpl = {}
            notes.append(f"{t['name']}: FPL 매칭 없음")
        elo_hit = elo_match.get(t["id"])
        if elo_hit and not elo_hit[1]:
            notes.append(f"{t['name']}: ClubElo '{elo_hit[2]}' 유사도 {elo_hit[3]}")
        af_hit = af_match.get(t["id"])
        if not af_hit:
            by_code = [x for x in senior if x.get("code") == t["tla"]]
            if len(by_code) > 1:  # 같은 코드가 여럿이면 이름 단어가 football-data 이름에 모두 들어 있는 팀만 남긴다
                words = set(norm(t["name"]).split())
                by_code = [x for x in by_code if set(norm(x["name"]).split()) <= words]
            if len(by_code) == 1:
                af_hit = (by_code[0], True, by_code[0]["name"], 1.0)
                notes.append(f"{t['name']}: API-Football '{by_code[0]['name']}' 팀 목록에서 코드 {t['tla']}로 매칭")
            else:
                notes.append(f"{t['name']}: API-Football 매칭 없음 (코드 후보 {len(by_code)}개)")
        elif not af_hit[1]:
            notes.append(f"{t['name']}: API-Football '{af_hit[2]}' 유사도 {af_hit[3]}")
        rows.append({
            "team_id": t["id"], "name": t["name"], "short_name": t["shortName"], "tla": t["tla"],
            "name_ko": NAME_KO.get(t["tla"], ""), "crest_url": t.get("crest", ""),
            "fpl_code": fpl.get("code", ""), "fpl_id": fpl.get("id", ""),
            "clubelo_name": elo_hit[2] if elo_hit else "",
            "apifootball_id": af_hit[0]["id"] if af_hit else "",
        })
    TEAMS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with TEAMS_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"teams.csv {len(rows)}행 저장")
    for n in notes:
        print("  확인 필요:", n)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sources", nargs="+", default=["football-data", "fpl", "clubelo", "rss", "api-football"])
    p.add_argument("--env-file", default=str(ROOT / ".env"))
    p.add_argument("--apifootball-calls", type=int, default=4)
    p.add_argument("--build-teams", action="store_true")
    a = p.parse_args()
    if a.build_teams:
        build_teams()
        return
    env_path = pathlib.Path(a.env_file)
    env = load_env(env_path) if env_path.is_file() else {}
    for source in a.sources:
        print(source)
        if source == "football-data":
            fetch_football_data(env)
        elif source == "fpl":
            fetch_fpl()
        elif source == "clubelo":
            fetch_clubelo()
        elif source == "rss":
            fetch_rss()
        elif source == "api-football":
            fetch_api_football(env, a.apifootball_calls)
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (OUT / f"_run_{stamp}.json").write_text(json.dumps(calls, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
