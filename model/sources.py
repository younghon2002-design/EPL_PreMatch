"""
모델 입력 읽기를 한 곳에 모은다 (9-b: Lambda predict-batch에서 RDS로 읽기)

  MODEL_SOURCE=csv (기본)  지금처럼 data/model/*.csv · data/apifootball/*.json에서 읽는다
  MODEL_SOURCE=rds         이번 시즌(2026)은 RDS에서, 지난 시즌(2023~2025)은 고정 CSV에서 읽는다

모델 코드(step1·step3·export_outputs)는 아래 세 함수의 '반환 모양'만 믿는다. 어디서 읽든 같은 열·같은 뜻이면 결과가 같다.
경기를 가리키는 키만 입력마다 다르다 (source.key = 반환 표의 열, out_col = predictions.csv 열, json_key = 결과 JSON 키)
    csv: fixture_id → predictions.csv fixture_id, JSON fixtureId   (API-Football 경기 ID)
    rds: db_match_id → predictions.csv match_id,  JSON matchId     (우리 DB matches.match_id. apifootball_fixture_id는 대부분 비어 있음)
    rds 반환 표에서 match_id가 아니라 db_match_id인 까닭: step1이 match_id를 '경기 순번'으로 쓰기 때문 (이름이 겹치면 섞인다)

1) api_matches()      API-Football 시즌(2023~)의 경기 기록. 끝난 경기만
     열: date(런던 날짜, datetime), season(int, 시작 연도), team1(홈), team2(원정)  ← 팀 이름은 538 표기(convert_apifootball.TEAM_MAP)
         xg1, xg2(float, 없으면 NaN), score1, score2(int)
     2016~2022는 538 엑셀(EPL_xG_538_2016-2023.xlsx)에서 따로 읽는다. 바뀌지 않는 파일이라 Lambda에는 함께 넣거나 S3에 둔다
2) upcoming_fixtures() 앞으로 14일 안 예정 경기 (예측 대상)
     열: <key>, kickoff_utc(ISO 문자열 'Z'), date(런던 날짜 문자열), season(int), team1, team2(538 표기),
         home_apifootball_id, away_apifootball_id(int), h_att_share, h_dfn_share, a_att_share, a_dfn_share(결장 비중, 없으면 NaN)
3) season_fixtures()  이번 시즌 전체 일정 (결과 파일: 라운드·경기 키·팀 ID)
     열: <key>, round(int), kickoff_utc(UTC Timestamp), status(FT·NS 등 API-Football 짧은 코드), team1, team2(538 표기),
         home_api, away_api(int), home_api_name, away_api_name(API-Football 이름)

4) elo_warmup()      성적 화면 Elo 기준선(elo-baseline-v1)의 사전 계산 결과 2011~2015 시즌 (서비스 예측에는 안 씀, ELO_WARMUP=False)
     열: date(datetime), season(int), team1, team2(538 표기), score1, score2(float)
     csv: data/model/football_data/E0_*.csv · rds: fduk_results (백엔드 6단계 Elo 기준선과 같은 출처)

선택 입력: 기준선 연구용 football-data E0_*.csv(HomeTeam, AwayTeam, FTHG, FTAG, Date)
출력(predictions.csv · model.json · 결과 JSON)은 아직 파일로 쓴다. Lambda에서는 S3·DB로 보내는 부분만 바꾸면 된다
"""
import atexit
import os
import re
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHARE_COLS = ["h_att_share", "h_dfn_share", "a_att_share", "a_dfn_share"]

# API-Football 팀 ID → API-Football 이름 (convert_apifootball.TEAM_MAP의 키). RDS teams.apifootball_id를 538 표기로 바꿀 때 쓴다
# 23/24·24/25 fixtures JSON과 26/27 경기 파일, V2__seed_teams.sql의 apifootball_id로 확인 (2026-11-25)
APIFOOTBALL_TEAMS = {
    33: "Manchester United", 34: "Newcastle", 35: "Bournemouth", 36: "Fulham", 39: "Wolves", 40: "Liverpool",
    41: "Southampton", 42: "Arsenal", 44: "Burnley", 45: "Everton", 46: "Leicester", 47: "Tottenham",
    48: "West Ham", 49: "Chelsea", 50: "Manchester City", 51: "Brighton", 52: "Crystal Palace", 55: "Brentford",
    57: "Ipswich", 62: "Sheffield Utd", 63: "Leeds", 64: "Hull City", 65: "Nottingham Forest", 66: "Aston Villa",
    746: "Sunderland", 1346: "Coventry", 1359: "Luton",
}


class CsvSource:
    """지금 방식: convert_apifootball.py가 만든 CSV와 API-Football 원본 JSON"""
    name = "csv"
    key, out_col, json_key = "fixture_id", "fixture_id", "fixtureId"

    def __init__(self, data_dir=None):
        from step1_adjusted_xg import DATA_DIR
        self.data_dir = data_dir or DATA_DIR

    def api_matches(self, path=None):
        path = path or os.path.join(self.data_dir, "apifootball_matches.csv")
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path} 없음 → model/convert_apifootball.py를 먼저 실행")
        return pd.read_csv(path, parse_dates=["date"])

    def upcoming_fixtures(self, path=None):
        path = path or os.path.join(self.data_dir, "fixtures.csv")
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path} 없음 → model/convert_apifootball.py를 먼저 실행")
        return pd.read_csv(path)

    def season_fixtures(self):
        import convert_apifootball as cv
        rows = []
        for f in cv._season_fixtures(cv.SEASONS[cv.CURRENT_SEASON]):
            if f["league"]["id"] != cv.EPL_LEAGUE_ID:
                continue
            m = re.search(r"(\d+)\s*$", f["league"].get("round") or "")
            h, a = f["teams"]["home"], f["teams"]["away"]
            rows.append({"fixture_id": f["fixture"]["id"], "round": int(m.group(1)) if m else None,
                         "kickoff_utc": pd.Timestamp(f["fixture"]["date"]).tz_convert("UTC"),
                         "status": f["fixture"]["status"]["short"],
                         "team1": cv.TEAM_MAP[h["name"]], "team2": cv.TEAM_MAP[a["name"]],
                         "home_api": h["id"], "away_api": a["id"], "home_api_name": h["name"], "away_api_name": a["name"]})
        return pd.DataFrame(rows)

    def elo_warmup(self):
        import step3_model as s3
        return s3.load_elo_warmup()


# ─────────────────────────────────────────────
# RDS (영훈 9-b 표 목록, 2026-11-25)
#   matches      match_id, season, matchday, kickoff_at(timestamptz), home_team_id, away_team_id, status, home_score, away_score
#   teams        team_id, apifootball_id  → APIFOOTBALL_TEAMS → convert_apifootball.TEAM_MAP (538 표기)
#   match_stats  match_id, home_stats·away_stats(jsonb, API-Football statistics [{type, value}] 원본) → type='expected_goals'
#   matches.home_xg·away_xg는 쓰지 않는다 (football-data.co.uk 출처라 모델 학습 xG와 다르다)
# ─────────────────────────────────────────────
def _xg(side):
    # 통계 행이 없거나(LEFT JOIN), 배열이 아니거나(JSON null), expected_goals가 없거나 값이 null이면 NULL → NaN
    # 값은 문자열("1.23")이든 숫자든 float로. jsonb_array_elements는 JSON null에서 오류가 나서 jsonpath(lax)를 쓴다
    return (f"(jsonb_path_query_first(ms.{side}_stats, 'lax $[*] ? (@.type == \"expected_goals\").value') #>> '{{}}')::float8")


_TEAMS_JOIN = """
FROM matches m
JOIN teams th ON th.team_id = m.home_team_id
JOIN teams ta ON ta.team_id = m.away_team_id"""

SQL_FINISHED = f"""
SELECT m.match_id, (m.kickoff_at AT TIME ZONE 'Europe/London')::date AS london_date, m.season,
       th.apifootball_id AS home_api, ta.apifootball_id AS away_api, m.home_score, m.away_score,
       {_xg('home')} AS xg1, {_xg('away')} AS xg2{_TEAMS_JOIN}
LEFT JOIN match_stats ms ON ms.match_id = m.match_id
WHERE m.season = :season AND m.status = 'FINISHED'
ORDER BY m.kickoff_at, m.match_id"""

SQL_UPCOMING = f"""
SELECT m.match_id, m.kickoff_at, m.season, th.apifootball_id AS home_api, ta.apifootball_id AS away_api{_TEAMS_JOIN}
WHERE m.season = :season AND m.status IN ('SCHEDULED', 'TIMED') AND m.kickoff_at >= :start AND m.kickoff_at <= :stop
ORDER BY m.kickoff_at, m.match_id"""

SQL_SEASON = f"""
SELECT m.match_id, m.matchday, m.kickoff_at, m.status, th.apifootball_id AS home_api, ta.apifootball_id AS away_api{_TEAMS_JOIN}
WHERE m.season = :season
ORDER BY m.kickoff_at, m.match_id"""

SQL_WARMUP = """
SELECT season, match_date, home_name, away_name, home_score, away_score
FROM fduk_results
WHERE season BETWEEN :first AND :last
ORDER BY match_date, home_name"""
WARMUP_SEASONS = (2011, 2015)       # E0_1112~E0_1516과 같은 범위
SEASON_MATCHES = 380

# football-data.org 상태 → API-Football 짧은 코드 (export_outputs는 FT·AET·PEN을 끝난 경기로 본다)
STATUS = {"FINISHED": "FT", "SCHEDULED": "NS", "TIMED": "NS", "IN_PLAY": "LIVE", "PAUSED": "LIVE",
          "EXTRA_TIME": "ET", "PENALTY_SHOOTOUT": "P", "POSTPONED": "PST", "SUSPENDED": "SUSP",
          "CANCELLED": "CANC", "AWARDED": "AWD"}


class RdsSource:
    """
    9-b: 이번 시즌은 RDS에서, 지난 시즌 기록은 고정 CSV(MODEL_HISTORY_CSV, 기본 data/model/apifootball_matches.csv의 2025 이하)에서
    - 연결: lambdas/common/db.py (pg8000, DB_URL·DB_USER·DB_PASSWORD 또는 Secrets Manager, DB_SSLMODE=verify-full)
      접속 직후 세션을 읽기 전용으로 바꾼다 (쓰기 문장은 서버가 거절)
    - query: 테스트용. (sql, params) → DataFrame 함수를 넣으면 DB 대신 그것을 쓴다
    - now: 예정 경기 14일 창의 기준 시각 (기본 지금, UTC)
    """
    name = "rds"
    key, out_col, json_key = "db_match_id", "match_id", "matchId"

    def __init__(self, query=None, now=None, history_csv=None):
        import convert_apifootball as cv
        self.cv = cv
        self.season = cv.CURRENT_SEASON
        self._query = query
        self._con = None
        self.now = now
        self.history_csv = (history_csv or os.environ.get("MODEL_HISTORY_CSV")
                            or os.path.join(ROOT, "data", "model", "apifootball_matches.csv"))

    # ── 연결 ──
    def _connect(self):
        if self._con is None:
            try:
                from common import db
            except ImportError:                       # 로컬: 저장소의 lambdas/를 찾게 한다 (Lambda에서는 common이 함께 들어 있다)
                sys.path.insert(0, os.path.join(ROOT, "lambdas"))
                from common import db
            con = db.connect()
            con.run("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            self._con = con
            atexit.register(db.close_quietly, con)
        return self._con

    def _sql(self, sql, **params):
        if self._query is not None:
            return self._query(sql, params)
        con = self._connect()
        rows = con.run(sql, **params)
        return pd.DataFrame(rows, columns=[c["name"] for c in (con.columns or [])])

    # ── 팀 ID → 이름 ──
    def _names(self, df, cols, where):
        """apifootball_id 열들 → (538 이름 열, API 이름 열). 비었거나 모르는 ID면 멈춘다"""
        ids = pd.concat([df[c] for c in cols])
        if ids.isna().any():
            raise self.cv.DataError(f"{where}: teams.apifootball_id가 빈 팀이 있음 → teams 테이블 확인")
        unknown = sorted({int(i) for i in ids} - set(APIFOOTBALL_TEAMS))
        if unknown:
            raise self.cv.DataError(f"{where}: 모르는 API-Football 팀 ID {unknown} → sources.APIFOOTBALL_TEAMS와 "
                                    "convert_apifootball.TEAM_MAP에 추가")
        api = {c: df[c].astype(int).map(APIFOOTBALL_TEAMS) for c in cols}
        return {c: (api[c].map(self.cv.TEAM_MAP), api[c]) for c in cols}

    def _now(self):
        if self.now is not None:
            t = pd.Timestamp(self.now)
            return t.tz_convert("UTC") if t.tzinfo else t.tz_localize("UTC")
        return pd.Timestamp.now(tz="UTC")

    @staticmethod
    def _utc(s):
        return pd.to_datetime(s, utc=True)

    # ── 1) 경기 기록 ──
    def api_matches(self, path=None):
        cv = self.cv
        path = path or self.history_csv
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path} 없음 → 지난 시즌 기록 CSV(MODEL_HISTORY_CSV)를 함께 넣어야 함")
        hist = pd.read_csv(path, parse_dates=["date"])
        hist = hist[hist.season < self.season]
        r = self._sql(SQL_FINISHED, season=self.season)
        if r[["home_score", "away_score"]].isna().any().any():
            raise cv.DataError(f"{self.season}: FINISHED인데 점수가 빈 경기 {r[r.home_score.isna() | r.away_score.isna()].match_id.tolist()}")
        names = self._names(r, ["home_api", "away_api"], "api_matches")
        cur = pd.DataFrame({
            "date": pd.to_datetime(r.london_date), "season": r.season.astype("int64"),
            "team1": names["home_api"][0], "team2": names["away_api"][0],
            "xg1": pd.to_numeric(r.xg1, errors="coerce").astype(float), "xg2": pd.to_numeric(r.xg2, errors="coerce").astype(float),
            "score1": r.home_score.astype("int64"), "score2": r.away_score.astype("int64")})
        miss = int((cur.xg1.isna() | cur.xg2.isna()).sum())
        print(f"[RDS] {self.season} 끝난 경기 {len(cur)}개 (xG 없음 {miss}) + 지난 시즌 기록 {len(hist)}개 ({os.path.basename(path)})")
        df = pd.concat([hist, cur], ignore_index=True).sort_values(["date", "team1"]).reset_index(drop=True)
        cv.check_seasons(df)
        if cv.FILL_DUMMY_XG and (df.xg1.isna() | df.xg2.isna()).any():
            df["xg_source"] = np.where(df.xg1.notna() & df.xg2.notna(), "api", "missing")
            df = cv.fill_dummy_xg(df)
        return df[["date", "season", "team1", "team2", "xg1", "xg2", "score1", "score2"]]

    # ── 2) 예정 경기 ──
    def upcoming_fixtures(self, path=None, days=None):
        cv = self.cv
        start = self._now()
        stop = start + pd.Timedelta(days=days or cv.UPCOMING_DAYS)
        r = self._sql(SQL_UPCOMING, season=self.season, start=start.to_pydatetime(), stop=stop.to_pydatetime())
        cols = [self.key, "kickoff_utc", "date", "season", "team1", "team2", "home_apifootball_id", "away_apifootball_id", *SHARE_COLS]
        if r.empty:
            print(f"[RDS 예정 경기] 0경기 ({start:%Y-%m-%d}부터 {days or cv.UPCOMING_DAYS}일)")
            return pd.DataFrame(columns=cols)
        names = self._names(r, ["home_api", "away_api"], "upcoming_fixtures")
        ko = self._utc(r.kickoff_at)
        up = pd.DataFrame({
            self.key: r.match_id.astype("int64"),
            "kickoff_utc": ko.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "date": ko.dt.tz_convert(cv.LOCAL_TZ).dt.strftime("%Y-%m-%d"),
            "season": r.season.astype("int64"),
            "team1": names["home_api"][0], "team2": names["away_api"][0],
            "home_apifootball_id": r.home_api.astype("int64"), "away_apifootball_id": r.away_api.astype("int64")})
        for c in SHARE_COLS:
            up[c] = np.nan                  # 결장 정보는 아직 없음 (비우면 보정 없음, ABSENCE_ALPHA도 검증 전 가정값)
        up = up.sort_values(["kickoff_utc", "team1"]).reset_index(drop=True)[cols]
        print(f"[RDS 예정 경기] {len(up)}경기 ({start:%Y-%m-%d}부터 {days or cv.UPCOMING_DAYS}일)")
        return up

    # ── 4) Elo 사전 계산 결과 (2011~2015) ──
    def elo_warmup(self):
        import step3_model as s3
        first, last = WARMUP_SEASONS
        r = self._sql(SQL_WARMUP, first=first, last=last)
        n = r.groupby("season").size().reindex(range(first, last + 1), fill_value=0)
        if (n != SEASON_MATCHES).any():
            raise self.cv.DataError(f"fduk_results {first}~{last}: 시즌마다 {SEASON_MATCHES}경기가 아님 {n.to_dict()}")
        unknown = sorted((set(r.home_name) | set(r.away_name)) - set(s3.FD_TEAM_MAP))
        if unknown:
            raise self.cv.DataError(f"fduk_results: step3_model.FD_TEAM_MAP에 없는 팀 이름 {unknown}")
        out = pd.DataFrame({"date": pd.to_datetime(r.match_date), "season": r.season.astype("int64"),
                            "team1": r.home_name.map(s3.FD_TEAM_MAP), "team2": r.away_name.map(s3.FD_TEAM_MAP),
                            "score1": r.home_score.astype(float), "score2": r.away_score.astype(float)})
        return out.sort_values(["date", "team1"]).reset_index(drop=True)

    # ── 3) 시즌 일정 ──
    def season_fixtures(self):
        r = self._sql(SQL_SEASON, season=self.season)
        if r.empty:
            return pd.DataFrame()
        unknown = sorted(set(r.status) - set(STATUS))
        if unknown:
            raise self.cv.DataError(f"season_fixtures: 모르는 경기 상태 {unknown} → sources.STATUS에 추가")
        names = self._names(r, ["home_api", "away_api"], "season_fixtures")
        return pd.DataFrame({
            self.key: r.match_id.astype("int64"), "round": r.matchday.astype("int64"),
            "kickoff_utc": self._utc(r.kickoff_at), "status": r.status.map(STATUS),
            "team1": names["home_api"][0], "team2": names["away_api"][0],
            "home_api": r.home_api.astype("int64"), "away_api": r.away_api.astype("int64"),
            "home_api_name": names["home_api"][1], "away_api_name": names["away_api"][1]})


_SOURCES = {"csv": CsvSource, "rds": RdsSource}
_current = None


def get_source():
    """MODEL_SOURCE 환경변수에 맞는 입력 (기본 csv)"""
    global _current
    kind = os.environ.get("MODEL_SOURCE", "csv").lower()
    if kind not in _SOURCES:
        raise ValueError(f"MODEL_SOURCE={kind} 모름 (csv 또는 rds)")
    if _current is None or _current.name != kind:
        _current = _SOURCES[kind]()
    return _current
