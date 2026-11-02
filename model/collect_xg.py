import argparse, json, os, pathlib, time, urllib.request

BASE = "https://v3.football.api-sports.io"
KEY = os.environ["APIFOOTBALL_KEY"]      # 키는 환경변수에서만 읽는다
OUT = pathlib.Path("data/apifootball")

def get(path):
    req = urllib.request.Request(BASE + path, headers={"x-apisports-key": KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(f"{path}: {body['errors']}")
    return body["response"]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seasons", nargs="+", type=int, required=True)
    p.add_argument("--limit", type=int, default=95)   # 오늘 쓸 최대 호출 수
    a = p.parse_args()
    used = 0
    for season in a.seasons:
        fx_file = OUT / f"fixtures_{season}.json"
        if not fx_file.exists():
            if used >= a.limit:
                break
            fx_file.parent.mkdir(parents=True, exist_ok=True)
            fx_file.write_text(json.dumps(get(f"/fixtures?league=39&season={season}")), encoding="utf-8")
            used += 1
            time.sleep(7)                     # 분당 호출 제한 대비
        fixtures = json.loads(fx_file.read_text(encoding="utf-8"))
        stat_dir = OUT / "stats" / str(season)
        stat_dir.mkdir(parents=True, exist_ok=True)
        for f in fixtures:
            if f["fixture"]["status"]["short"] != "FT":
                continue
            out = stat_dir / f"{f['fixture']['id']}.json"
            if out.exists():                  # 이미 받은 경기는 건너뜀
                continue
            if used >= a.limit:
                print(f"오늘 한도 도달: {used}회 사용, 내일 다시 실행")
                return
            out.write_text(json.dumps(get(f"/fixtures/statistics?fixture={f['fixture']['id']}")), encoding="utf-8")
            used += 1
            time.sleep(7)
    print(f"남은 경기 없음: {used}회 사용")

if __name__ == "__main__":
    main()