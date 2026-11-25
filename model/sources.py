"""
모델 입력 읽기를 한 곳에 모은다 (9-b 준비: 마지막에 Lambda predict-batch에서 RDS로 읽게 바꾸기 위해)

  MODEL_SOURCE=csv (기본)  지금처럼 data/model/*.csv · data/apifootball/*.json에서 읽는다
  MODEL_SOURCE=rds         RDS 테이블에서 읽는다 (영훈이 테이블·열 목록을 주면 RdsSource를 채운다)

모델 코드(step1·step3·export_outputs)는 아래 세 함수의 '반환 모양'만 믿는다. 어디서 읽든 같은 열·같은 뜻이면 결과가 같다.

1) api_matches()      API-Football 시즌(2023~)의 경기 기록. 끝난 경기만
     열: date(런던 날짜, datetime), season(int, 시작 연도), team1(홈), team2(원정)  ← 팀 이름은 538 표기(convert_apifootball.TEAM_MAP)
         xg1, xg2(float, 없으면 NaN), score1, score2(int)
     2016~2022는 538 엑셀(EPL_xG_538_2016-2023.xlsx)에서 따로 읽는다. 바뀌지 않는 파일이라 Lambda에는 함께 넣거나 S3에 둔다
2) upcoming_fixtures() 앞으로 14일 안 예정 경기 (예측 대상)
     열: fixture_id(int, API-Football), kickoff_utc(ISO 문자열 'Z'), date(런던 날짜 문자열), season(int), team1, team2(538 표기),
         home_apifootball_id, away_apifootball_id(int), h_att_share, h_dfn_share, a_att_share, a_dfn_share(결장 비중, 없으면 NaN)
3) season_fixtures()  이번 시즌 전체 일정 (결과 파일: 라운드·fixtureId·팀 ID)
     열: fixture_id(int), round(int), kickoff_utc(UTC Timestamp), status(FT·NS 등 API 짧은 코드), team1, team2(538 표기),
         home_api, away_api(int), home_api_name, away_api_name(API-Football 이름)

선택 입력: Elo 기준선 비교용 football-data E0_*.csv(HomeTeam, AwayTeam, FTHG, FTAG, Date) — 서비스 예측에는 안 씀 (ELO_WARMUP=False)
출력(predictions.csv · model.json · 결과 JSON)은 아직 파일로 쓴다. Lambda에서는 S3·model-outputs로 보내는 부분만 바꾸면 된다
"""
import os
import re

import pandas as pd


class CsvSource:
    """지금 방식: convert_apifootball.py가 만든 CSV와 API-Football 원본 JSON"""
    name = "csv"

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


class RdsSource:
    """
    9-b: RDS에서 위 세 모양 그대로 읽는다. 영훈이 테이블·열 목록을 주면 각 함수에 SQL을 채운다
    - 연결은 lambdas/common/db.py와 같은 방식(Secrets Manager·TLS)을 쓴다
    - 팀 이름은 538 표기로 바꿔서 돌려준다 (teams 테이블의 apifootball_id → convert_apifootball.TEAM_MAP)
    """
    name = "rds"

    def _todo(self, what):
        raise NotImplementedError(f"RdsSource.{what}: RDS 테이블·열 목록을 받은 뒤 구현 (sources.py 맨 위 모양 참고)")

    def api_matches(self, path=None):
        self._todo("api_matches")

    def upcoming_fixtures(self, path=None):
        self._todo("upcoming_fixtures")

    def season_fixtures(self):
        self._todo("season_fixtures")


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
