"""
API-Football 시즌 데이터 → 538과 같은 열의 경기 CSV
--------------------------------------------------------------------------
입력 (data/apifootball/, collect_xg.py가 만든 구조. API는 부르지 않는다)
  fixtures_{시즌}.json        : /fixtures 응답의 response 목록 (경기 일정·스코어·팀 ID)
  stats/{시즌}/{경기ID}.json  : /fixtures/statistics 응답의 response 목록 (팀 2개, expected_goals 포함)
  season2025/                 : 25/26은 다른 스크립트로 받아 형식이 다르다 → 형식 확인 뒤 read_season2025 작성
출력
  data/model/apifootball_matches.csv : date, season, team1(홈), team2(원정), xg1, xg2, score1, score2

규칙
  - EPL(league 39)의 끝난 경기만. season = 시작 연도 (23/24 = 2023)
  - 날짜는 UTC → Europe/London 날짜 (538이 현지 날짜를 쓴다)
  - 홈·원정 xG는 statistics 목록 순서가 아니라 팀 ID로 짝짓는다
  - stats 파일이 없거나 expected_goals가 비어 있으면 NaN으로 두고 개수를 출력한다 (값을 채우지 않는다)
  - 팀 이름은 TEAM_MAP으로 538 표기로 바꾼다. 사전에 없는 이름이 나오면 그 목록과 함께 멈춘다

사용법 (리포 루트에서)
  model\\.venv\\Scripts\\python.exe model\\convert_apifootball.py
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
API_DIR = os.path.join(ROOT, "data", "apifootball")
OUT_FILE = os.path.join(ROOT, "data", "model", "apifootball_matches.csv")

# [더미 xG] stats 파일이 없는(또는 xG가 빈) 경기를 임시값으로 채울지.
#   방법: 받아 둔 진짜 API xG와 그 경기 실제 득점의 관계(xG = a + b × 득점)를 회귀로 구해 채운다.
#   덮어쓰기: 변환할 때마다 stats 파일이 있는 경기는 진짜 xG를 쓰므로, 나중에 파일을 추가하고
#            이 스크립트를 다시 돌리면 그 경기는 자동으로 진짜 값으로 바뀐다.
#   표시: 출력 CSV는 538과 같은 8개 열만 두고, 더미 여부는 따로 기록하지 않는다
#   누수: 그 경기 득점으로 그 경기 xG를 만들지만, 피처는 경기 '전' 기록만 쓰므로 그 경기 예측에는 들어가지 않는다
FILL_DUMMY_XG = False
DUMMY_MIN_REAL_MATCHES = 30   # 회귀에 쓸 진짜 xG 경기가 이보다 적으면 더미를 만들지 않고 멈춘다
DUMMY_XG_FLOOR = 0.05         # 0골 경기 등에서 xG가 0 이하로 나오지 않게

EPL_LEAGUE_ID = 39
FINISHED = {"FT", "AET", "PEN"}          # 끝난 경기 상태 (EPL 정규 리그는 사실상 FT)
LOCAL_TZ = "Europe/London"
FULL_SEASON_GAMES = 380
STRICT_380 = {2023, 2025}                 # 경기 수 380을 assert하는 시즌 (나머지는 출력만)

# 시즌별 입력. kind="fixtures_stats" = collect_xg.py 구조, "season2025" = 별도 형식
SEASONS = {
    2023: {"kind": "fixtures_stats",
           "fixtures": os.path.join(API_DIR, "fixtures_2023.json"),
           "stats": os.path.join(API_DIR, "stats", "2023")},
    2024: {"kind": "fixtures_stats",
           "fixtures": os.path.join(API_DIR, "fixtures_2024.json"),
           "stats": os.path.join(API_DIR, "stats", "2024")},
    2025: {"kind": "season2025",
           "dir": os.path.join(API_DIR, "season2025")},
}

# API-Football 팀 이름 → 538 팀 이름. Elo·stint가 팀 이름으로 이어지므로 538과 같은 표기여야 한다
# 538에 없는 팀(Luton, Ipswich)은 새 이름을 붙인다. 파일에서 확인한 이름만 넣는다
TEAM_MAP = {
    "Arsenal": "Arsenal",
    "Aston Villa": "Aston Villa",
    "Bournemouth": "AFC Bournemouth",
    "Brentford": "Brentford",
    "Brighton": "Brighton and Hove Albion",
    "Burnley": "Burnley",
    "Chelsea": "Chelsea",
    "Crystal Palace": "Crystal Palace",
    "Everton": "Everton",
    "Fulham": "Fulham",
    "Ipswich": "Ipswich Town",
    "Leeds": "Leeds United",
    "Leicester": "Leicester City",
    "Liverpool": "Liverpool",
    "Luton": "Luton Town",
    "Manchester City": "Manchester City",
    "Manchester United": "Manchester United",
    "Newcastle": "Newcastle",
    "Nottingham Forest": "Nottingham Forest",
    "Sheffield Utd": "Sheffield United",
    "Southampton": "Southampton",
    "Sunderland": "Sunderland",
    "Tottenham": "Tottenham Hotspur",
    "West Ham": "West Ham United",
    "Wolves": "Wolverhampton",
}


class DataError(Exception):
    """검사 실패 — 조용히 넘어가지 않고 멈춘다"""


def _load_json(path):
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def _response(body):
    """collect_xg.py는 response 목록만 저장한다. 원본 응답(dict) 형태도 받아 준다"""
    return body["response"] if isinstance(body, dict) else body


def _xg_by_team(stats_path):
    """stats 파일 → {팀 ID: xG(float) 또는 NaN}. 파일이 없으면 None"""
    if not os.path.exists(stats_path):
        return None
    out = {}
    for t in _response(_load_json(stats_path)):
        vals = [s["value"] for s in t["statistics"] if s["type"] == "expected_goals"]
        out[t["team"]["id"]] = float(vals[0]) if vals and vals[0] is not None else np.nan
    return out


def _rows(season, pairs, where):
    """
    (경기 정보, 그 경기 stats 파일 경로) 목록 → 경기 행. 23/24·24/25와 25/26이 같은 규칙을 쓴다
    경기 정보와 통계는 경기 ID로 합치고, 홈·원정 xG는 팀 ID로 짝짓는다
    """
    rows, missing_file, missing_xg = [], 0, 0
    for f, stats_path in pairs:
        if f["league"]["id"] != EPL_LEAGUE_ID or f["fixture"]["status"]["short"] not in FINISHED:
            continue
        if f["league"]["season"] != season:
            raise DataError(f"{where}: 경기 {f['fixture']['id']} league.season={f['league']['season']} (기대 {season})")
        home, away = f["teams"]["home"], f["teams"]["away"]
        xg = _xg_by_team(stats_path)
        if xg is None:
            missing_file += 1
            xg1 = xg2 = np.nan
        else:
            if set(xg) != {home["id"], away["id"]}:
                raise DataError(f"경기 {f['fixture']['id']}: stats 팀 ID {sorted(xg)} ≠ 홈·원정 {home['id']}, {away['id']}")
            xg1, xg2 = xg[home["id"]], xg[away["id"]]          # 목록 순서가 아니라 팀 ID로 짝짓기
            if np.isnan(xg1) or np.isnan(xg2):
                missing_xg += 1
        rows.append({
            "fixture_id": f["fixture"]["id"],
            "date": pd.Timestamp(f["fixture"]["date"]).tz_convert(LOCAL_TZ).tz_localize(None).normalize(),
            "season": season,
            "home_id": home["id"], "home_name": home["name"],
            "away_id": away["id"], "away_name": away["name"],
            "xg1": xg1, "xg2": xg2,
            "score1": f["goals"]["home"], "score2": f["goals"]["away"],
        })
    if len({r["fixture_id"] for r in rows}) != len(rows):
        raise DataError(f"{where}: 같은 경기 ID가 두 번 나옴")
    print(f"  {season}: 경기 {len(rows)} | stats 파일 없음 {missing_file} | 파일은 있으나 xG 비어 있음 {missing_xg}")
    return pd.DataFrame(rows)


def read_fixtures_stats(season, cfg):
    """collect_xg.py 구조 (fixtures_{시즌}.json + stats/{시즌}/{경기ID}.json) 읽기"""
    fixtures = _response(_load_json(cfg["fixtures"]))
    pairs = [(f, os.path.join(cfg["stats"], f"{f['fixture']['id']}.json")) for f in fixtures]
    df = _rows(season, pairs, cfg["fixtures"])
    # stats 폴더에 이 시즌 fixtures에 없는 경기 파일이 있으면 알려 준다 (다른 시즌 파일이 섞인 경우 등)
    if os.path.isdir(cfg["stats"]):
        known = set(df.fixture_id)
        stray = [f for f in os.listdir(cfg["stats"]) if f.endswith(".json") and int(f[:-5]) not in known]
        if stray:
            print(f"  [주의] stats/{season}에 이 시즌 경기가 아닌 파일 {len(stray)}개 (쓰지 않음): {stray[:5]}")
    return df


def read_season2025(season, cfg):
    """
    25/26 구조 읽기 (11-12 파일로 확인): season2025/{UTC 날짜}/fixtures.json (그날 경기 목록, response 배열)
    + 같은 폴더 stats_{경기ID}.json (/fixtures/statistics response 배열, 팀 2개). lineups_{경기ID}.json은 쓰지 않는다.
    backfill_meta/ 폴더는 경기 ID 조회 원본이라 건너뛴다 (날짜 폴더와 같은 380경기)
    """
    pairs = []
    for day in sorted(os.listdir(cfg["dir"])):
        fx_path = os.path.join(cfg["dir"], day, "fixtures.json")
        if day == "backfill_meta" or not os.path.exists(fx_path):
            continue
        for f in _response(_load_json(fx_path)):
            pairs.append((f, os.path.join(cfg["dir"], day, f"stats_{f['fixture']['id']}.json")))
    return _rows(season, pairs, cfg["dir"])


READERS = {"fixtures_stats": read_fixtures_stats, "season2025": read_season2025}


def _source_exists(cfg):
    return os.path.exists(cfg["fixtures"]) if cfg["kind"] == "fixtures_stats" else os.path.isdir(cfg["dir"])


def map_teams(df):
    """API 이름 → 538 이름. 사전에 없는 이름, ID·이름이 1:1이 아닌 경우 멈춤"""
    pairs = pd.concat([df[["home_id", "home_name"]].set_axis(["id", "name"], axis=1),
                       df[["away_id", "away_name"]].set_axis(["id", "name"], axis=1)]).drop_duplicates()
    unknown = sorted(set(pairs.name) - set(TEAM_MAP))
    if unknown:
        raise DataError(f"TEAM_MAP에 없는 팀 이름 {len(unknown)}개: {unknown} → 538 표기를 확인해 사전에 추가")
    multi_name = pairs.groupby("id").name.nunique()
    multi_id = pairs.groupby("name").id.nunique()
    if (multi_name > 1).any() or (multi_id > 1).any():
        raise DataError(f"팀 ID·이름이 1:1이 아님: ID {multi_name[multi_name > 1].index.tolist()}, "
                        f"이름 {multi_id[multi_id > 1].index.tolist()}")
    df = df.copy()
    df["team1"] = df.home_name.map(TEAM_MAP)
    df["team2"] = df.away_name.map(TEAM_MAP)
    return df


def check_seasons(df):
    """시즌마다 팀 20개, 경기 수 출력 (STRICT_380 시즌은 380 assert), 경기 중복 없음"""
    for season, g in df.groupby("season"):
        teams = set(g.team1) | set(g.team2)
        print(f"  {season}: 팀 {len(teams)}개, 경기 {len(g)}개")
        if len(teams) != 20:
            raise DataError(f"{season}: 팀 {len(teams)}개 (기대 20): {sorted(teams)}")
        if season in STRICT_380 and len(g) != FULL_SEASON_GAMES:
            raise DataError(f"{season}: 경기 {len(g)}개 (기대 {FULL_SEASON_GAMES})")
    dup = df.duplicated(["date", "team1", "team2"], keep=False)
    if dup.any():
        raise DataError(f"(date, team1, team2) 중복 {dup.sum()}행")


def fill_dummy_xg(df):
    """진짜 xG가 없는 경기를 '진짜 xG ~ 실제 득점' 회귀식으로 채운다"""
    df = df.copy()
    real = df[df.xg_source == "api"]
    if len(real) < DUMMY_MIN_REAL_MATCHES:
        raise DataError(f"진짜 xG 경기 {len(real)}개 < {DUMMY_MIN_REAL_MATCHES} → 더미 회귀식을 만들 수 없음")
    goals = np.concatenate([real.score1, real.score2]).astype(float)   # 팀·경기 단위 (홈·원정 모두)
    xg = np.concatenate([real.xg1, real.xg2]).astype(float)
    b, a = np.polyfit(goals, xg, 1)
    miss = df.xg_source != "api"
    for g, x in [("score1", "xg1"), ("score2", "xg2")]:
        df.loc[miss, x] = np.maximum(a + b * df.loc[miss, g].astype(float), DUMMY_XG_FLOOR)
    df.loc[miss, "xg_source"] = "dummy"
    return df


def convert():
    print("[API-Football 변환]")
    parts = []
    for season, cfg in SEASONS.items():
        if not _source_exists(cfg):
            print(f"  {season}: 입력 없음 → 건너뜀 ({cfg.get('fixtures') or cfg.get('dir')})")
            continue
        parts.append(READERS[cfg["kind"]](season, cfg))
    if not parts:
        raise DataError(f"{API_DIR}에 변환할 시즌이 없다")
    df = map_teams(pd.concat(parts, ignore_index=True))
    check_seasons(df)
    df["xg_source"] = np.where(df.xg1.notna() & df.xg2.notna(), "api", "missing")
    if FILL_DUMMY_XG and (df.xg_source != "api").any():
        df = fill_dummy_xg(df)
    df = df.sort_values(["date", "team1"])
    out = df[["date", "season", "team1", "team2", "xg1", "xg2", "score1", "score2"]]
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    out.to_csv(OUT_FILE, index=False, date_format="%Y-%m-%d")
    print(f"[저장] {os.path.relpath(OUT_FILE, ROOT)} {out.shape}")
    return df


if __name__ == "__main__":
    try:
        convert()
    except DataError as e:
        sys.exit(f"[멈춤] {e}")
