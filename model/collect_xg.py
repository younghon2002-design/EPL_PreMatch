"""
API-Football에서 경기 결과·xG 받기 (키는 환경변수 APIFOOTBALL_KEY에서만 읽는다)

  23/24·24/25 (--seasons 2023 2024): /fixtures?league=39&season= 로 일정을 받고, 끝난 경기마다 /fixtures/statistics
      → data/apifootball/fixtures_{시즌}.json + stats/{시즌}/{경기ID}.json
  26/27 (--seasons 2026): 무료 플랜은 season= 조회를 2022~2024만 허용한다(11-16 확인: "Free plans do not have access
      to this season"). 그래서 경기 ID 조회(/fixtures?id=)로 받는다. 지난 경기도 되고, 한 번에 경기 정보·스코어·통계(xG)가 다 온다
      → data/apifootball/season2026/{경기ID}.json (response 목록 그대로)
      경기 ID 규칙(팀원 lambdas/collect_match_stats/backfill.py, 11-11 관찰): 26/27은 1557367부터 라운드 순서로 10개씩 빈 번호
      없이 이어진다 (1라운드 = 1557367~1557376). 보장이 아니므로 받은 응답의 리그·시즌·라운드를 확인하고, 다르면 저장하지 않고 멈춘다

26/27 하루 실행 순서 (하루 한도 --limit, 기본 95회)
  1. 저장된 경기 중 아직 안 끝난 것만 다시 받는다
     - 킥오프 뒤 150분이 지난 경기 (결과·xG 확정)
     - UPCOMING_DAYS일 안에 열리고 파일이 REFRESH_HOURS시간보다 오래된 경기 (킥오프 시간 변경 반영)
     - 연기(PST)는 3일에 한 번만 (새 날짜가 잡혔는지)
  2. 다음 경기 ID를 차례로 받는다. 한 라운드 블록(10경기)을 다 받았고 그 라운드 모든 경기가 UPCOMING_DAYS일 뒤면 멈춘다
  처음에는 지난 라운드를 다 받아야 해서 이틀쯤 걸린다 (11라운드 + 예정 2라운드 ≈ 130회)

사용법 (리포 루트에서, 키는 세션에만 넣는다)
  model\\.venv\\Scripts\\python.exe model\\collect_xg.py --seasons 2026
"""
import argparse, json, os, pathlib, time, urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://v3.football.api-sports.io"
OUT = pathlib.Path("data/apifootball")
SLEEP = 7                                  # 무료 플랜 분당 10회 제한 대비

# 26/27 경기 ID 규칙 (관찰값, 보장 아님 → 응답 확인)
BY_ID_SEASONS = {2026: 1557367}            # 시즌 → 1라운드 첫 경기 ID
ROUND_SIZE = 10
ROUNDS = 38
FINAL = {"FT", "AET", "PEN", "CANC", "ABD", "AWD", "WO"}   # 더 바뀌지 않는 상태
POSTPONED = {"PST", "SUSP", "INT"}
FINISH_AFTER = timedelta(minutes=150)      # 킥오프 뒤 이만큼 지나야 끝났다고 본다
UPCOMING_DAYS = 14                         # convert_apifootball.py의 예측 범위와 같게
REFRESH_HOURS = 20                         # 예정 경기 파일을 다시 받는 간격
POSTPONED_REFRESH = timedelta(days=3)
FINISHED = {"FT", "AET", "PEN"}            # 치른 경기 (통계가 있어야 하는 상태)
STATS_RETRY = timedelta(days=3)            # 끝났는데 xG가 비어 있으면 킥오프 뒤 이 기간까지 다시 받는다


class Stop(Exception):
    """오늘 수집을 멈춘다 (한도·규칙 깨짐 등). 받은 파일은 그대로 둔다"""


def get(path):
    req = urllib.request.Request(BASE + path, headers={"x-apisports-key": os.environ["APIFOOTBALL_KEY"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(f"{path}: {body['errors']}")
    return body["response"]


class Budget:
    def __init__(self, limit, fetch=get, sleep=time.sleep):
        self.limit, self.used, self.fetch, self.sleep = limit, 0, fetch, sleep

    def call(self, path):
        if self.used >= self.limit:
            raise Stop(f"오늘 한도 도달: {self.used}회 사용, 내일 다시 실행")
        if self.used:
            self.sleep(SLEEP)
        self.used += 1
        return self.fetch(path)


# ---------------- 23/24·24/25: 시즌 조회 ----------------
def collect_by_season(season, budget, refresh_fixtures):
    fx_file = OUT / f"fixtures_{season}.json"
    if not fx_file.exists() or refresh_fixtures:
        fx_file.parent.mkdir(parents=True, exist_ok=True)
        fx_file.write_text(json.dumps(budget.call(f"/fixtures?league=39&season={season}")), encoding="utf-8")
    fixtures = json.loads(fx_file.read_text(encoding="utf-8"))
    stat_dir = OUT / "stats" / str(season)
    stat_dir.mkdir(parents=True, exist_ok=True)
    for f in fixtures:
        if f["fixture"]["status"]["short"] != "FT":
            continue
        out = stat_dir / f"{f['fixture']['id']}.json"
        if out.exists():                      # 이미 받은 경기는 건너뜀
            continue
        out.write_text(json.dumps(budget.call(f"/fixtures/statistics?fixture={f['fixture']['id']}")), encoding="utf-8")


# ---------------- 26/27~: 경기 ID 조회 ----------------
def expected_round(fixture_id, first_id):
    return (fixture_id - first_id) // ROUND_SIZE + 1


def kickoff(f):
    return datetime.fromisoformat(f["fixture"]["date"])


def check(resp, fixture_id, season, first_id):
    """응답이 그 ID 자리의 경기인지 확인. 아니면 Stop (저장하지 않는다)"""
    if not resp:
        raise Stop(f"경기 {fixture_id}: 빈 응답 → 번호 규칙이 깨졌거나 아직 없는 ID. 저장하지 않고 멈춤")
    f = resp[0]
    want = f"Regular Season - {expected_round(fixture_id, first_id)}"
    got = (f["league"]["id"], f["league"]["season"], f["league"]["round"])
    if got != (39, season, want):
        raise Stop(f"경기 {fixture_id}: (리그, 시즌, 라운드) = {got}, 기대 (39, {season}, '{want}') "
                   "→ 번호 규칙이 깨짐. 저장하지 않고 멈춤 (경기 ID를 찾는 다른 방법 필요)")
    return f


def has_xg(f):
    """statistics에 홈·원정 expected_goals가 둘 다 값으로 들어 있는가"""
    vals = [s["value"] for t in (f.get("statistics") or []) for s in t["statistics"] if s["type"] == "expected_goals"]
    return len(vals) == 2 and all(v is not None for v in vals)


def needs_refresh(f, path, now):
    status = f["fixture"]["status"]["short"]
    age = now - datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    if status in FINISHED and not has_xg(f):
        # 결과는 확정됐지만 통계가 늦게 붙는 경우: 하루 한 번, 킥오프 뒤 STATS_RETRY까지만 다시 받는다
        return age >= timedelta(hours=REFRESH_HOURS) and kickoff(f) >= now - STATS_RETRY
    if status in FINAL:
        return False
    if status in POSTPONED:
        return age >= POSTPONED_REFRESH
    ko = kickoff(f)
    if ko <= now - FINISH_AFTER:
        return True                          # 끝났을 시간 → 결과·xG 받기
    return ko <= now + timedelta(days=UPCOMING_DAYS) and age >= timedelta(hours=REFRESH_HOURS)


def collect_by_id(season, budget, now=None):
    now = now or datetime.now(timezone.utc)
    first_id = BY_ID_SEASONS[season]
    last_id = first_id + ROUND_SIZE * ROUNDS - 1
    d = OUT / f"season{season}"
    d.mkdir(parents=True, exist_ok=True)

    def fetch_save(fid):
        f = check(budget.call(f"/fixtures?id={fid}"), fid, season, first_id)
        (d / f"{fid}.json").write_text(json.dumps([f]), encoding="utf-8")
        return f

    stored = {int(p.stem): p for p in d.glob("*.json") if p.stem.isdigit()}
    # 1. 저장된 경기 중 다시 받을 것 (킥오프 이른 순)
    todo = []
    for fid, p in stored.items():
        f = json.loads(p.read_text(encoding="utf-8"))[0]
        if needs_refresh(f, p, now):
            todo.append((kickoff(f), fid))
    refreshed = 0
    for _, fid in sorted(todo):
        fetch_save(fid)
        refreshed += 1
    # 2. 새 경기 ID (라운드 블록 단위로 멈춤 판단)
    added = 0
    fid = max(stored) + 1 if stored else first_id
    while fid <= last_id:
        if (fid - first_id) % ROUND_SIZE == 0:           # 새 라운드를 시작하기 전에 직전 라운드가 먼 미래인지 본다
            prev = [json.loads((d / f"{i}.json").read_text(encoding="utf-8"))[0]
                    for i in range(fid - ROUND_SIZE, fid) if (d / f"{i}.json").exists()]
            if prev and min(kickoff(f) for f in prev) > now + timedelta(days=UPCOMING_DAYS):
                break
        fetch_save(fid)
        added += 1
        fid += 1
    return refreshed, added


def summary(season):
    d = OUT / f"season{season}"
    fs = [json.loads(p.read_text(encoding="utf-8"))[0] for p in d.glob("*.json") if p.stem.isdigit()]
    done = [f for f in fs if f["fixture"]["status"]["short"] in {"FT", "AET", "PEN"}]
    no_xg = [f for f in done if not f.get("statistics")]
    up = [f for f in fs if f["fixture"]["status"]["short"] in {"NS", "TBD"}]
    print(f"  {season}: 저장 {len(fs)}경기 | 끝남 {len(done)} (통계 없음 {len(no_xg)}) | 예정 {len(up)}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seasons", nargs="+", type=int, required=True)
    p.add_argument("--limit", type=int, default=95)   # 오늘 쓸 최대 호출 수 (무료 하루 100회)
    p.add_argument("--refresh-fixtures", action="store_true")   # 시즌 조회 방식에서 일정 파일을 새로 받기
    a = p.parse_args()
    if not os.environ.get("APIFOOTBALL_KEY"):
        raise SystemExit("환경변수 APIFOOTBALL_KEY가 없다 → 이 PowerShell 창에서 먼저 넣고 실행")
    budget = Budget(a.limit)
    try:
        for season in a.seasons:
            if season in BY_ID_SEASONS:
                r, n = collect_by_id(season, budget)
                print(f"  {season}: 다시 받음 {r} | 새로 받음 {n}")
            else:
                collect_by_season(season, budget, a.refresh_fixtures)
        print(f"남은 경기 없음: {budget.used}회 사용")
    except Stop as e:
        print(e)
    for season in a.seasons:
        if season in BY_ID_SEASONS:
            summary(season)


if __name__ == "__main__":
    main()
