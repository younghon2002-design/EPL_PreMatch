"""
3단계: 최종 모델 — 포아송 회귀로 승무패 확률 · 예상 스코어 · 배당률 산출
--------------------------------------------------------------------------
최종 feature (검증 결과 기준)
  ① 상대 보정 xG 공격력·수비력 (step1, 순수 EWMA 반감기 10)
  ② Elo 차이                   (이 파일에서 계산)
  ③ 홈 이점                     (홈 득점 모델과 원정 득점 모델의 절편 차이로 자동 학습)
  ④ 결장 보정                   (학습에는 쓰지 않고, 예측 직전에 공격력·수비력을 조정)
보류: 무관중 여부 (USE_NO_CROWD로 켤 수 있음, 검증에서 오히려 약간 악화)
      팀별 홈 이점, 휴식일, 동기부여 → step2_all_features.py에 코드만 유지

학습·채점 분할 (시즌 = 시작 연도, 점수는 log loss + RPS)
  ① 진단        : ≤2022(538만) 학습 → 2023 채점. 출처별 시즌 평균 xG도 출력
  ② 설정 고르기 : ≤2023 학습 → 2024 채점. 설정 비교는 여기서만 한다
  ③ 최종 시험   : ≤2024 학습 → 2025 채점. 봉인 (RUN_FINAL_TEST = False면 실행 안 함)
  ④ 서비스 모델 : ≤2025 학습 → model.json (채점 없음)
  기준값·사전값은 단계마다 그 학습 끝 시즌까지로만 계산한다 (build_features의 train_end)

사용법 (먼저 convert_apifootball.py로 data/model/apifootball_matches.csv를 만든다)
  python step3_model.py                → ①·② 채점 + ④ model.json 저장 + fixtures.csv 예측
  python step3_model.py --train-service → ④만: model.json 다시 만들기 (계수가 바뀌면 MODEL_VERSION을 올려야 저장된다)
  python step3_model.py --predict-only  → 매일 배치: model.json 계수로 예정 경기 예측 (학습 없음)

라이브러리: 학습(GoalModel.fit, ①②③④)만 scikit-learn을 쓴다 (함수 안에서 import).
매일 배치(--predict-only, export_outputs.py)는 model.json 계수만 읽어 numpy·pandas로 계산한다 → requirements-batch.txt
"""
import os
import sys
import glob
import json
import math
import platform
import numpy as np
import pandas as pd

from step1_adjusted_xg import load_matches, finalize_matches, build_features, check_stints, DATA_DIR
import evaluation as ev

# ─────────────────────────────────────────────
# 설정값
# ─────────────────────────────────────────────
ELO_K = 20                 # [주1] 한 경기의 Elo 반영 강도
ELO_HOME = 60              # 홈 이점 Elo 점수 (Elo 예상 승률 계산용)
ELO_START = 1500           # 데이터 시작 시즌 팀의 출발 Elo
ELO_PROMOTED = 1450        # [주2] 승격팀 출발 Elo (리그 평균보다 약하게)
NO_CROWD = ("2020-06-17", "2021-05-18")   # 무관중 기간 (끝 날짜는 미포함)
MAX_GOALS = 10             # 스코어 확률표 크기 (0~10골)
LOG_FLOOR = 0.05           # [주11] log 전에 att·dfn 하한 (0 이하면 log가 NaN/-inf가 되므로). 잘린 개수는 단계마다 출력
ABSENCE_ALPHA = 0.5        # [주8] 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (가정값). 결장 보정 상수는 이것 하나
ODDS_MARGIN = 0.05         # [주3] 배당률 마진 5%
MODEL_VERSION = "xg-poisson-v1"   # predictions.csv·model.json에 함께 적는 모델 이름. 피처·설정을 바꿔 다시 학습하면 v2로 올린다
DIAG = dict(train_end=2022, test=2023)        # ① 진단 (538만 학습 → API 첫 시즌 채점)
SELECT = dict(train_end=2023, test=2024)      # ② 설정 고르기 — 설정 비교는 여기서만
FINAL = dict(train_end=2024, test=2025)       # ③ 최종 시험 — 봉인
SERVICE_TRAIN_END = 2025                      # ④ 서비스 모델 학습 끝 시즌
SEALED_SEASON = 2025                          # ③ 전까지 점수를 계산·출력하지 않는 시즌
RUN_FINAL_TEST = False                        # [주12] 후보를 ②에서 하나로 정한 뒤에만 True로 바꿔 한 번 실행
FIXTURES_FILE = os.path.join(DATA_DIR, "fixtures.csv")
MODEL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.json")   # git에 올린다 (계수뿐, 데이터 없음). Lambda도 이 파일을 읽는다
COEF_TOL = 1e-12           # model.json을 다시 만들 때 이보다 크게 바뀐 계수 = 다른 모델 → MODEL_VERSION을 올려야 저장

# [주13] Elo 사전 계산: 2011-12~2015-16 결과(football-data.co.uk E0.csv)로 Elo를 먼저 돌려
#        2016 시즌에 모든 팀이 1500에서 출발하지 않게 한다. 결과만 쓰고 xG는 쓰지 않는다.
#        채택 여부는 ②에서 비교한 뒤 정한다 (compare_elo_warmup)
ELO_WARMUP = False
ELO_WARMUP_GLOB = os.path.join(DATA_DIR, "football_data", "E0_*.csv")
# football-data 표기 → 538 표기. 2016 이후 나오지 않는 팀(Blackburn 등)은 이름을 그대로 둔다
FD_TEAM_MAP = {
    "Arsenal": "Arsenal", "Aston Villa": "Aston Villa", "Blackburn": "Blackburn", "Bolton": "Bolton",
    "Bournemouth": "AFC Bournemouth", "Burnley": "Burnley", "Cardiff": "Cardiff City", "Chelsea": "Chelsea",
    "Crystal Palace": "Crystal Palace", "Everton": "Everton", "Fulham": "Fulham", "Hull": "Hull City",
    "Leicester": "Leicester City", "Liverpool": "Liverpool", "Man City": "Manchester City",
    "Man United": "Manchester United", "Newcastle": "Newcastle", "Norwich": "Norwich City", "QPR": "QPR",
    "Reading": "Reading", "Southampton": "Southampton", "Stoke": "Stoke City", "Sunderland": "Sunderland",
    "Swansea": "Swansea City", "Tottenham": "Tottenham Hotspur", "Watford": "Watford",
    "West Brom": "West Bromwich Albion", "West Ham": "West Ham United", "Wigan": "Wigan", "Wolves": "Wolverhampton",
    # 23/24~ 배당 파일(evaluation.odds_probs)에 나오는 표기
    "Brentford": "Brentford", "Brighton": "Brighton and Hove Albion", "Ipswich": "Ipswich Town",
    "Leeds": "Leeds United", "Luton": "Luton Town", "Nott'm Forest": "Nottingham Forest",
    "Sheffield United": "Sheffield United",
}

USE_NO_CROWD = False       # [주10] 무관중 feature 사용 여부

# 각 득점 모델에 들어가는 feature 이름 (h=홈 득점 모델, a=원정 득점 모델)
FEATURES = ["log_att", "log_opp_dfn", "elo_diff"] + (["no_crowd"] if USE_NO_CROWD else [])


# ═════════════════════════════════════════════
# ② Elo
# ═════════════════════════════════════════════
def load_elo_warmup(path_glob=ELO_WARMUP_GLOB):
    """football-data E0.csv(2011-12~2015-16) → date, season, team1, team2, score1, score2. 사전에 없는 이름이면 멈춘다"""
    paths = sorted(glob.glob(path_glob))
    if not paths:
        raise FileNotFoundError(f"{path_glob} 없음 (football-data.co.uk mmz4281/<시즌>/E0.csv)")
    parts = []
    for p in paths:
        d = pd.read_csv(p).dropna(subset=["HomeTeam", "FTHG", "FTAG"])
        d["date"] = pd.to_datetime(d["Date"], dayfirst=True, format="mixed")
        d["season"] = 2000 + int(os.path.basename(p)[3:5])        # E0_1112.csv → 2011
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    unknown = sorted((set(d.HomeTeam) | set(d.AwayTeam)) - set(FD_TEAM_MAP))
    if unknown:
        raise ValueError(f"FD_TEAM_MAP에 없는 팀 이름: {unknown}")
    out = pd.DataFrame({"date": d.date, "season": d.season,
                        "team1": d.HomeTeam.map(FD_TEAM_MAP), "team2": d.AwayTeam.map(FD_TEAM_MAP),
                        "score1": d.FTHG.astype(float), "score2": d.FTAG.astype(float)})
    return out.sort_values(["date", "team1"]).reset_index(drop=True)


def add_elo(feats, warmup=None):
    """
    경기 '전' Elo를 기록하고, 경기 결과로 갱신. 안 치른 경기는 기록만 하고 갱신 안 함
    warmup: feats보다 앞선 시즌의 결과 (load_elo_warmup). 주면 그 결과로 Elo를 먼저 돌린 뒤 이어서 계산한다
    """
    feats = feats.sort_values("match_id").copy()
    first_season = (warmup if warmup is not None else feats).season.min()
    elo, last_season = {}, {}

    def step(r):
        """한 경기: 초기화 여부 판단 → 경기 전 값 반환 → 결과로 갱신"""
        reset = {}
        for t in (r.team1, r.team2):
            # 처음 보는 팀 또는 1시즌 이상 쉬다 돌아온 팀(승격) → 출발값으로 초기화 [주2]
            reset[t] = t not in elo or r.season - last_season[t] > 1
            if reset[t]:
                elo[t] = ELO_START if r.season == first_season else ELO_PROMOTED
            last_season[t] = r.season
        a, b = elo[r.team1], elo[r.team2]
        if not (np.isnan(r.score1) or np.isnan(r.score2)):           # 아직 안 치른 경기는 갱신 안 함
            expected = 1 / (1 + 10 ** ((b - a - ELO_HOME) / 400))   # 홈팀 예상 승률
            actual = 1.0 if r.score1 > r.score2 else 0.5 if r.score1 == r.score2 else 0.0
            gd = abs(r.score1 - r.score2)
            mult = 1 if gd <= 1 else 1.5 if gd == 2 else (11 + gd) / 8  # 큰 점수 차는 더 크게 반영
            change = ELO_K * mult * (actual - expected)
            elo[r.team1] = a + change
            elo[r.team2] = b - change
        return a, b, reset[r.team1], reset[r.team2]

    if warmup is not None:
        if warmup.season.max() >= feats.season.min():
            raise ValueError("Elo 사전 계산 시즌이 피처 시즌과 겹침")
        for r in warmup.itertuples():
            step(r)                                                   # 기록 없이 Elo만 갱신
    rec = [step(r) for r in feats.itertuples()]                       # 경기 전 값 기록 (누수 방지)
    feats["h_elo"], feats["a_elo"] = [x[0] for x in rec], [x[1] for x in rec]
    feats["h_elo_new"], feats["a_elo_new"] = [x[2] for x in rec], [x[3] for x in rec]   # 검사용: 초기화됐나
    feats["d_elo"] = feats.h_elo - feats.a_elo
    return feats


def check_elo_resets(feats, warmup=None):
    """
    Elo가 초기화된 팀 = 직전 시즌에 없던 팀인지 시즌마다 검사. 어긋나면 멈춘다
    warmup이 있으면 feats 첫 시즌도 warmup 마지막 시즌과 비교한다
    """
    teams = {s: set(g.team1) | set(g.team2) for s, g in feats.groupby("season")}
    if warmup is not None:
        last = warmup[warmup.season == warmup.season.max()]
        teams[int(last.season.iloc[0])] = set(last.team1) | set(last.team2)
    seasons = sorted(teams)
    out = {}
    for prev, s in zip(seasons, seasons[1:]):
        g = feats[feats.season == s]
        reset = set(g.loc[g.h_elo_new, "team1"]) | set(g.loc[g.a_elo_new, "team2"])
        expected = teams[s] - teams[prev]
        if reset != expected:
            raise AssertionError(f"{s}: Elo 초기화 팀 {sorted(reset)} ≠ 직전 시즌에 없던 팀 {sorted(expected)}")
        out[s] = sorted(reset)
    return out


# ═════════════════════════════════════════════
# feature 조립
# ═════════════════════════════════════════════
def assemble(df, train_end, elo_warmup=None):
    """
    train_end  : 이 단계의 학습 끝 시즌 (기준값·사전값을 그 시즌까지로만 계산)
    elo_warmup : True/False로 Elo 사전 계산 여부 지정. None이면 ELO_WARMUP 설정을 따른다 [주13]
    """
    feats, rows = build_features(df, train_end=train_end)   # ① 상대 보정 xG (h_att, h_dfn, a_att, a_dfn)
    stints = check_stints(rows)                             # 새 구간 팀 = 직전 시즌에 없던 팀
    warmup = load_elo_warmup() if (ELO_WARMUP if elo_warmup is None else elo_warmup) else None
    feats = add_elo(feats, warmup)                          # ② Elo
    resets = check_elo_resets(feats, warmup)
    if {s: t for s, t in resets.items() if s in stints} != stints:   # Elo 초기화 팀도 같은 집합
        raise AssertionError("새 구간 팀과 Elo 초기화 팀이 다름")
    feats["no_crowd"] = feats.date.between(*NO_CROWD, inclusive="left").astype(int)   # 보류 feature (USE_NO_CROWD)
    return feats, stints


def design(feats, side):
    """
    side='h' : 홈팀 득점 모델 입력 (홈 공격력 vs 원정 수비력)
    side='a' : 원정팀 득점 모델 입력 (원정 공격력 vs 홈 수비력)
    log를 쓰는 이유 [주4]
    att·dfn은 상대 보정 평균이라 이론상 0 이하가 될 수 있어 LOG_FLOOR로 하한을 둔다 [주11]
    (2016~2023 데이터의 최솟값은 약 0.6이라 현재 결과에는 영향 없음)
    """
    att, opp_dfn, sign = ("h_att", "a_dfn", 1) if side == "h" else ("a_att", "h_dfn", -1)
    return pd.DataFrame({
        "log_att": np.log(feats[att].clip(lower=LOG_FLOOR)),
        "log_opp_dfn": np.log(feats[opp_dfn].clip(lower=LOG_FLOOR)),
        "elo_diff": sign * feats.d_elo,                # 득점하는 팀 기준 Elo 우위
        "no_crowd": feats.no_crowd,
    }, index=feats.index)[FEATURES]


def count_clipped(feats):
    """LOG_FLOOR 아래라 design에서 잘리는 att·dfn 값 개수 (홈·원정 4개 열 합)"""
    return int((feats[["h_att", "a_att", "h_dfn", "a_dfn"]] < LOG_FLOOR).sum().sum())


# ═════════════════════════════════════════════
# 모델: 포아송 회귀 2개 (홈 득점, 원정 득점)
# ═════════════════════════════════════════════
def assert_no_nan(X, where):
    """학습·예측 직전 피처에 NaN이 있으면 멈춘다"""
    bad = X.isna().sum()
    if bad.any():
        raise AssertionError(f"{where}: 피처 NaN {bad[bad > 0].to_dict()}")


class GoalModel:
    """
    홈·원정 득점 포아송 회귀. parts[side] = 표준화 평균·스케일 + 회귀 계수·절편 (numpy 배열)
    학습(fit)만 scikit-learn을 쓰고, 예측(expected_goals)은 numpy로 계산한다 — sklearn의 predict와 같은 식:
      λ = exp((x − 평균) / 스케일 · 계수 + 절편)
    """
    def fit(self, feats):
        from sklearn.linear_model import PoissonRegressor      # 학습할 때만 필요 (매일 배치는 model.json만 읽는다)
        from sklearn.preprocessing import StandardScaler
        self.parts = {}
        for side, target in [("h", "score1"), ("a", "score2")]:
            X = design(feats, side)
            assert_no_nan(X, f"학습({side})")
            sc = StandardScaler().fit(X)                                # [주5] 표준화
            m = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(sc.transform(X), feats[target])
            self.parts[side] = {"mean": sc.mean_, "scale": sc.scale_, "coef": m.coef_, "intercept": float(m.intercept_)}
        return self

    @classmethod
    def from_json(cls, js):
        """model.json → 예측만 하는 모델 (scikit-learn 없이)"""
        self = cls()
        self.parts = {side: {k: (np.asarray(js[name][k], dtype=float) if k != "intercept" else float(js[name][k]))
                             for k in ("mean", "scale", "coef", "intercept")}
                      for side, name in [("h", "home_goals"), ("a", "away_goals")]}
        self.elo_baseline = js.get("elo_baseline")
        return self

    def expected_goals(self, feats):
        """λ홈, λ원정 = 각 팀의 예상 득점"""
        out = []
        for side in ["h", "a"]:
            p = self.parts[side]
            X = design(feats, side)
            assert_no_nan(X, f"예측({side})")
            Z = (np.asarray(X, dtype=float) - p["mean"]) / p["scale"]
            out.append(np.exp(Z @ p["coef"] + p["intercept"]))
        return out

    def export(self):
        """백엔드(언어 무관)에서 쓸 수 있게 숫자만 JSON으로 [주6]"""
        js = {"version": MODEL_VERSION, "features": FEATURES, "max_goals": MAX_GOALS, "odds_margin": ODDS_MARGIN}
        for side, name in [("h", "home_goals"), ("a", "away_goals")]:
            p = self.parts[side]
            js[name] = {"mean": p["mean"].tolist(), "scale": p["scale"].tolist(),
                        "coef": p["coef"].tolist(), "intercept": p["intercept"]}
        return js


_G = np.arange(MAX_GOALS + 1)
_LOG_FACT = np.array([math.lgamma(k + 1) for k in _G])


def poisson_pmf(lam):
    """P(골 = 0..MAX_GOALS | λ) — scipy.stats.poisson.pmf와 같은 식 exp(k·log λ − λ − log k!) (k=0이면 k·log λ = 0)"""
    return np.exp(np.where(_G == 0, 0.0, _G * np.log(lam)) - lam - _LOG_FACT)


def score_matrix(lh, la):
    """(MAX_GOALS+1)×(MAX_GOALS+1) 스코어 확률표. M[i, j] = 홈 i골, 원정 j골 확률"""
    M = np.outer(poisson_pmf(lh), poisson_pmf(la))
    return M / M.sum()                                   # 10골 초과 확률을 나눠 합 1로 맞춤


def summarize(lh, la):
    """승무패 확률, 예상 스코어, 최빈 스코어, 오버 2.5 확률, 배당률"""
    rows = []
    for x, y in zip(lh, la):
        M = score_matrix(x, y)
        p_home, p_draw, p_away = np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()
        i, j = np.unravel_index(M.argmax(), M.shape)
        total = np.add.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1))
        rows.append({
            "p_home": p_home, "p_draw": p_draw, "p_away": p_away,
            "xg_home": x, "xg_away": y,                          # 예상 득점
            "likely_score": f"{i}-{j}",                          # 가장 확률 높은 스코어
            "p_over25": M[total >= 3].sum(),                     # 3골 이상 확률
            "odds_home": 1 / (p_home * (1 + ODDS_MARGIN)),       # [주3]
            "odds_draw": 1 / (p_draw * (1 + ODDS_MARGIN)),
            "odds_away": 1 / (p_away * (1 + ODDS_MARGIN)),
        })
    return pd.DataFrame(rows)


# ═════════════════════════════════════════════
# 학습·채점: 단계별 walk-forward
# ═════════════════════════════════════════════
def scores(P, Y):
    """log loss, RPS (둘 다 낮을수록 좋음). P: (n, 3) 홈승·무·원정승 확률, Y: 0/1/2"""
    onehot = np.eye(3)[Y]
    logloss = -np.mean(np.log(P[np.arange(len(Y)), Y]))
    rps = np.mean(((np.cumsum(P, 1) - np.cumsum(onehot, 1))[:, :2] ** 2).sum(1) / 2)   # [주7]
    return logloss, rps


def run_stage(df, train_end, test, label, elo_warmup=None, with_baselines=True):
    """
    ≤train_end 학습 → test 시즌 채점. 채점 시즌 뒤 시즌은 넣지 않는다
    with_baselines: 기준선(리그 비율·Elo K=30·배당·538)과 부트스트랩·누수 검사까지 출력
    반환: log_loss, rps, losses(경기별 log loss, 쌍 부트스트랩용)
    """
    if test >= SEALED_SEASON and not RUN_FINAL_TEST:
        raise RuntimeError(f"{test} 시즌은 봉인 (RUN_FINAL_TEST = False)")
    feats, _ = assemble(df[df.season <= test], train_end, elo_warmup)
    tr = feats[(feats.season <= train_end) & feats.result.notna()]
    te = feats[(feats.season == test) & feats.result.notna()]
    s = summarize(*GoalModel().fit(tr).expected_goals(te))
    P, Y = s[["p_home", "p_draw", "p_away"]].values, te.result.values.astype(int)
    ev.check_probs(P, label)
    print(f"\n[{label}] ≤{train_end} 학습({len(tr)}경기) → {test} 채점({len(te)}경기)")
    out = {"log_loss": scores(P, Y)[0], "rps": scores(P, Y)[1], "losses": ev.match_losses(P, Y)}
    if not with_baselines:
        print(f"  우리 모델   log loss {out['log_loss']:.4f}  RPS {out['rps']:.4f}")
        return out

    # 기준선 (MODEL_GUIDE 3-2): 같은 경기에서 나란히
    base = {"리그 비율": ev.league_rate_probs(tr, len(Y))}
    hist = df[df.season <= test]
    base["Elo K=30"] = ev.elo_baseline_probs(hist, load_elo_warmup() if glob.glob(ELO_WARMUP_GLOB) else None,
                                             train_end, te.match_id.values)
    odds = ev.odds_probs(te, FD_TEAM_MAP)
    if odds is not None:
        base["배당"], margin = odds
    b538 = te[["prob1", "probtie", "prob2"]] if "prob1" in te else None
    if b538 is not None and b538.notna().all().all():            # 538 확률은 그 열이 있는 시즌에서만
        base["538"] = b538.values / b538.values.sum(1, keepdims=True)
    print(f"  {'우리 모델':10s} log loss {out['log_loss']:.4f}  RPS {out['rps']:.4f}")
    losses = {}
    for name, Pb in base.items():
        ev.check_probs(Pb, name)
        losses[name] = ev.match_losses(Pb, Y)
        note = f"  (평균 마진 {margin:.1%})" if name == "배당" else ""
        print(f"  {name:10s} log loss {losses[name].mean():.4f}  RPS {scores(Pb, Y)[1]:.4f}{note}")
    if "배당" not in base:
        print("  배당       (football_data/odds에 이 시즌 파일 없음)")

    # 격차 해소율·누수 검사·쌍 부트스트랩 (3-2, 3-4, 3-5)
    if "배당" in losses:
        e, o = losses["Elo K=30"].mean(), losses["배당"].mean()
        print(f"  격차 해소율 (Elo → 배당 중 우리 모델이 좁힌 비율): {(e - out['log_loss']) / (e - o):.0%}")
        leak = out["log_loss"] < o - ev.LEAK_MARGIN
        print(f"  누수 의심: {'예 ⚠ — 배당보다 ' + str(ev.LEAK_MARGIN) + ' 넘게 좋음, 피처를 먼저 확인' if leak else '아니오'}")
    for name in ("Elo K=30", "배당"):
        if name in losses:
            print("  " + ev.format_bootstrap(name, "우리 모델", ev.paired_bootstrap(losses[name], out["losses"])))
    print(f"  학습 구간 xG 결측 {int(tr.xg1.isna().sum())}경기 / 채점 시즌 xG 결측 {int(te.xg1.isna().sum())}경기")
    print(f"  LOG_FLOOR({LOG_FLOOR})로 잘린 att·dfn 값: 학습 {count_clipped(tr)}개 / 채점 {count_clipped(te)}개")
    return out


def diagnose_xg(df, seasons=(2022, 2023, 2024)):
    """출처별 시즌 평균 xG (팀·경기당). 538 → API-Football 이음매에서 수준이 튀는지 본다"""
    print("\n[① 진단] 출처별 시즌 평균 xG (팀·경기당)")
    for s in seasons:
        g = df[(df.season == s) & df.xg1.notna() & df.xg2.notna()]
        src = ",".join(sorted(g.source.unique())) if len(g) else "-"
        mean = (g.xg1.sum() + g.xg2.sum()) / (2 * len(g)) if len(g) else float("nan")
        goals = (g.score1.sum() + g.score2.sum()) / (2 * len(g)) if len(g) else float("nan")
        print(f"  {s} ({src:11s}) xG 있는 경기 {len(g):3d} | 평균 xG {mean:.3f} | 같은 경기 평균 득점 {goals:.3f}")


def compare_elo_warmup(df):
    """[주13] Elo 사전 계산 끄기/켜기를 ② 분할에서만 비교 (설정 비교는 ②에서만)"""
    print("\n[Elo 사전 계산 비교] ② ≤2023 학습 → 2024 채점")
    out = {}
    for on in (False, True):
        out[on] = run_stage(df, SELECT["train_end"], SELECT["test"],
                            f"② Elo 사전 계산 {'켬 (2011~2015 결과)' if on else '끔 (2016부터 1500)'}",
                            elo_warmup=on, with_baselines=False)
    d_rps = out[True]["rps"] - out[False]["rps"]
    print(f"  RPS 차이 (켬 − 끔): {d_rps:+.4f}  (음수면 켠 쪽이 좋음)")
    print("  " + ev.format_bootstrap("끔", "켬", ev.paired_bootstrap(out[False]["losses"], out[True]["losses"])))
    return out


def run_final_test(df):
    """③ 최종 시험 (≤2024 학습 → 2025 채점). RUN_FINAL_TEST = True일 때만 실행된다"""
    if not RUN_FINAL_TEST:
        print("\n[③ 최종 시험] 봉인 상태 (RUN_FINAL_TEST = False) → 실행 안 함")
        return None
    return run_stage(df, FINAL["train_end"], FINAL["test"], "③ 최종 시험")


def train_service_model(df):
    """
    ④ ≤SERVICE_TRAIN_END 전체로 학습해 model.json 저장 (scikit-learn 필요). 채점·지표 출력 없음
    함께 적는 것: 학습 범위·행 수·만든 시각·라이브러리 버전, 성적 화면 Elo 기준선(elo-baseline-v1) 계수
    이미 있는 model.json과 계수가 COEF_TOL보다 다르면 같은 MODEL_VERSION으로는 저장하지 않는다 (버전을 올려야 함)
    """
    if SERVICE_TRAIN_END not in set(df.season):
        print(f"\n[④ 서비스 모델] {SERVICE_TRAIN_END} 시즌 데이터 없음 → 학습·저장 생략 (기존 model.json은 그대로)")
        return None
    import scipy
    import sklearn
    feats, _ = assemble(df, SERVICE_TRAIN_END)
    tr = feats[(feats.season <= SERVICE_TRAIN_END) & feats.result.notna()]
    print(f"\n[④ 서비스 모델] LOG_FLOOR({LOG_FLOOR})로 잘린 att·dfn 값: {count_clipped(tr)}개")
    model = GoalModel().fit(tr)
    js = model.export()
    js["elo_baseline"] = ev.fit_elo_baseline(df, load_elo_warmup(), SERVICE_TRAIN_END)
    js["training"] = {
        "seasons": [int(tr.season.min()), SERVICE_TRAIN_END], "matches": int(len(tr)),
        "trained_at": pd.Timestamp.now(tz="UTC").floor("s").strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
        "libraries": {"numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__,
                      "scipy": scipy.__version__},
    }
    check_same_version(js)
    with open(MODEL_FILE, "w", encoding="utf-8", newline="\n") as fp:
        json.dump(js, fp, indent=2)
        fp.write("\n")
    hs, as_ = model.parts["h"]["intercept"], model.parts["a"]["intercept"]
    print(f"\n[④ 서비스 모델] ≤{SERVICE_TRAIN_END} 학습, 평균 조건 예상 득점 홈 {np.exp(hs):.2f} vs 원정 {np.exp(as_):.2f}")
    print(f"[저장] {os.path.relpath(MODEL_FILE)}")
    return GoalModel.from_json(js)


def _coef_values(js):
    """비교할 숫자: (득점 모델 2개, Elo 기준선)"""
    goals = []
    for name in ("home_goals", "away_goals"):
        goals += js[name]["mean"] + js[name]["scale"] + js[name]["coef"] + [js[name]["intercept"]]
    eb = js.get("elo_baseline") or {}
    return goals, list(eb.get("intercept", [])) + list(eb.get("coef", []))


def _max_diff(a, b):
    return max((abs(x - y) for x, y in zip(a, b)), default=0.0) if len(a) == len(b) else float("inf")


def check_same_version(js):
    """같은 MODEL_VERSION인데 계수가 바뀌었으면 멈춘다 (예측이 바뀌는데 이름이 같으면 이력·성적을 구분할 수 없음)"""
    if not os.path.exists(MODEL_FILE):
        return
    with open(MODEL_FILE, encoding="utf-8") as fp:
        old = json.load(fp)
    if old.get("version") != js["version"]:
        print(f"[④ 서비스 모델] 버전 {old.get('version')} → {js['version']}")
        return
    (og, oe), (ng, ne) = _coef_values(old), _coef_values(js)
    diff = max(_max_diff(og, ng), _max_diff(oe, ne) if oe else 0.0)     # 예전 파일(Elo 계수 없음)은 득점 모델만
    print(f"[④ 서비스 모델] 기존 model.json과 계수 차이 최대 {diff:.1e} (허용 {COEF_TOL:.0e})")
    if diff > COEF_TOL or features_changed(old, js):
        raise SystemExit(f"[중단] 계수·피처가 바뀌었는데 MODEL_VERSION이 그대로 {js['version']} "
                         "→ step3_model.py의 MODEL_VERSION을 올린 뒤 다시 실행")


def features_changed(old, new):
    return any(old.get(k) != new.get(k) for k in ("features", "max_goals", "odds_margin"))


def load_service_model(path=None):
    """매일 배치: model.json 계수로 예측 모델을 만든다 (학습·scikit-learn 없음). 버전·피처가 코드와 다르면 멈춘다"""
    path = path or MODEL_FILE
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} 없음 → python model/step3_model.py --train-service로 먼저 만든다")
    with open(path, encoding="utf-8") as fp:
        js = json.load(fp)
    want = {"version": MODEL_VERSION, "features": FEATURES, "max_goals": MAX_GOALS, "odds_margin": ODDS_MARGIN}
    bad = {k: (js.get(k), v) for k, v in want.items() if js.get(k) != v}
    tr = js.get("training", {})
    if tr.get("seasons", [None, None])[1] != SERVICE_TRAIN_END:
        bad["training.seasons"] = (tr.get("seasons"), f"[..., {SERVICE_TRAIN_END}]")
    if not js.get("elo_baseline"):
        bad["elo_baseline"] = ("없음", "계수")
    if bad:
        raise ValueError(f"{os.path.basename(path)}가 지금 코드와 맞지 않음 {bad} → python model/step3_model.py --train-service")
    print(f"[④ 서비스 모델] {os.path.relpath(path)} 읽음: {js['version']}, ≤{SERVICE_TRAIN_END} 학습 "
          f"({tr.get('trained_at')}, scikit-learn {tr.get('libraries', {}).get('scikit-learn')})")
    return GoalModel.from_json(js)


# ═════════════════════════════════════════════
# ⑤ 결장 보정 + 예정 경기 예측
# ═════════════════════════════════════════════
ABSENCE_COLS = ["h_att_share", "h_dfn_share", "a_att_share", "a_dfn_share"]


def apply_absences(feats, alpha=ABSENCE_ALPHA):
    """
    결장 보정 (예측 직전에만, 학습에는 쓰지 않음). step2(보관용)도 이 함수를 import해서 쓴다 [주8]
    feats의 선택 열 (0~1, 없거나 비어 있으면 0 = 결장 없음):
      h_att_share / a_att_share : 결장 선수들이 팀 공격(xG+xA)에서 차지하던 비중
      h_dfn_share / a_dfn_share : 결장 선수들이 팀 수비에서 차지하던 비중
    공격력은 (1 − alpha × 비중)만큼 줄이고, 실점(dfn)은 (1 + alpha × 비중)만큼 늘린다.
    d_att·d_dfn도 다시 계산해 돌려준다.
    """
    feats = feats.copy()
    for p in ["h", "a"]:
        att = pd.Series(feats.get(f"{p}_att_share", 0), index=feats.index).fillna(0)
        dfn = pd.Series(feats.get(f"{p}_dfn_share", 0), index=feats.index).fillna(0)
        feats[f"{p}_att"] = feats[f"{p}_att"] * (1 - alpha * att)   # 공격력 감소
        feats[f"{p}_dfn"] = feats[f"{p}_dfn"] * (1 + alpha * dfn)   # 실점 증가(수비력 약화)
    feats["d_att"] = feats.h_att - feats.a_att
    feats["d_dfn"] = feats.h_dfn - feats.a_dfn
    return feats


def predict_fixtures(history, model, fixtures):
    """
    fixtures: date, season, team1(홈), team2(원정)
              [+ 결장 비중 열 h_att_share, h_dfn_share, a_att_share, a_dfn_share (0~1, 선택)]
    지난 경기 기록 뒤에 예정 경기를 붙여 같은 코드로 '경기 전' feature를 계산 [주9]
    """
    fx = fixtures.copy()
    fx["is_fixture"] = True
    for c in ["xg1", "xg2", "score1", "score2"]:
        fx[c] = np.nan
    allm = pd.concat([history.drop(columns=["match_id", "result"]), fx], ignore_index=True)
    feats, _ = assemble(finalize_matches(allm), SERVICE_TRAIN_END)
    up = feats[feats.is_fixture.fillna(False).astype(bool)].copy()
    up["no_crowd"] = 0                                   # 서비스 예측은 항상 관중 있음
    up = apply_absences(up)
    print(f"[예측] LOG_FLOOR({LOG_FLOOR})로 잘린 att·dfn 값: {count_clipped(up)}개")
    lh, la = model.expected_goals(up)
    res = summarize(lh, la)
    res.insert(0, "away", up.team2.values); res.insert(0, "home", up.team1.values)
    res.insert(0, "date", up.date.dt.date.values)
    # 예측에 실제로 들어간 값 (결장 보정 뒤). 백엔드가 prediction.features로 그대로 넘긴다 (CSV는 snake_case, API는 eloHome처럼 camelCase)
    res["elo_home"], res["elo_away"] = up.h_elo.round(1).values, up.a_elo.round(1).values
    res["att_home"], res["dfn_home"] = up.h_att.round(3).values, up.h_dfn.round(3).values
    res["att_away"], res["dfn_away"] = up.a_att.round(3).values, up.a_dfn.round(3).values
    # 백엔드가 경기를 찾을 키: csv 입력이면 fixture_id(API-Football), rds 입력이면 match_id(우리 DB) (sources.py)
    from sources import get_source
    src = get_source()
    for c in ("kickoff_utc", src.key):
        if c in up:
            res.insert(0, c, up[c].values)
    if src.key in res:
        res[src.key] = res[src.key].astype("int64")
        res = res.rename(columns={src.key: src.out_col})
    # API-Football 팀 ID (홈·원정 이름 바로 뒤). 예전 fixtures.csv처럼 열이 없으면 넣지 않는다
    if {"home_apifootball_id", "away_apifootball_id"} <= set(up.columns):
        pos = res.columns.get_loc("away") + 1
        res.insert(pos, "home_apifootball_id", up.home_apifootball_id.astype("Int64").values)
        res.insert(pos + 1, "away_apifootball_id", up.away_apifootball_id.astype("Int64").values)
    return res


STALE_DAYS = 30            # 이번 시즌 마지막 끝난 경기가 예정 경기보다 이만큼 넘게 이전이면 멈춤
OFFSEASON_DAYS = 120       # 개막 직후(이번 시즌 끝난 경기 0개)에 허용하는 지난 시즌 마지막 경기와의 간격 (여름 휴식 약 90일)


def check_fresh(history, fixtures):
    """
    이번 시즌 데이터를 안 넣고 예측하는 실수 방지.
    - 이번 시즌 끝난 경기가 있으면: 그 마지막 경기가 예정 경기보다 STALE_DAYS 넘게 이전이면 멈춤
    - 아직 없으면(개막 전후): 지난 시즌 마지막 경기와의 간격이 OFFSEASON_DAYS 안일 때만 허용
      (시즌 중간에 수집이 통째로 빠진 경우는 간격이 커서 멈춘다)
    """
    first = pd.to_datetime(fixtures.date).min()
    season = int(fixtures.season.max())
    done = history[history.result.notna()]
    cur = done[done.season == season]
    if not cur.empty:
        last = cur.date.max()
        if first - last > pd.Timedelta(days=STALE_DAYS):
            raise RuntimeError(f"{season} 마지막 끝난 경기({last.date()})가 예정 경기보다 {STALE_DAYS}일 넘게 이전 "
                               "→ 이번 시즌 결과·xG를 먼저 수집·변환")
        return
    prev = done[done.season < season]
    if prev.empty or first - prev.date.max() > pd.Timedelta(days=OFFSEASON_DAYS):
        raise RuntimeError(f"{season} 끝난 경기가 없고 지난 시즌 마지막 경기도 {OFFSEASON_DAYS}일 넘게 이전 "
                           "→ 이번 시즌 결과·xG를 먼저 수집·변환")


def predict_only(history):
    """
    매일 배치용: 채점(①②③) 없이 ④ 서비스 모델 → fixtures.csv 예측 → predictions.csv
    서비스 모델은 ≤SERVICE_TRAIN_END로만 학습하므로 다시 학습하지 않고 model.json 계수를 읽는다 (numpy·pandas만).
    바뀌는 것은 26/27 경기가 쌓이며 갱신되는 피처뿐
    """
    stale = history[history.result.notna()].date.max()
    print(f"[데이터] 시즌별 경기 수: {history.groupby('season').size().to_dict()} | 마지막 끝난 경기 {stale.date()}")
    from sources import get_source            # 예정 경기: 기본은 fixtures.csv, MODEL_SOURCE=rds면 RDS (9-b)
    fixtures = get_source().upcoming_fixtures()
    if fixtures.empty:
        print("[예측] 예정 경기 없음 (fixtures.csv가 비어 있음) → predictions.csv 만들지 않음")
        return None
    check_fresh(history, fixtures)
    model = load_service_model()
    out = predict_fixtures(history, model, fixtures)
    pd.set_option("display.width", 200)
    print("\n[예정 경기 예측]")
    print(out.drop(columns=["kickoff_utc"], errors="ignore").round(2).to_string(index=False))
    # 계산 시각(UTC)을 붙이고, 매 실행 사본을 쌓는다.
    # predictions.csv는 매번 덮어쓰므로 킥오프 직전 마지막 예측(적중 판정·모델 성적 기준, PLAN 5절)은 이력에서 찾는다
    now = pd.Timestamp.now(tz="UTC").floor("s")
    out.insert(0, "model_version", MODEL_VERSION)
    out.insert(0, "predicted_at", now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    out.to_csv(os.path.join(DATA_DIR, "predictions.csv"), index=False)
    hist_dir = os.path.join(DATA_DIR, "predictions_history")
    os.makedirs(hist_dir, exist_ok=True)
    hist_file = os.path.join(hist_dir, f"predictions_{now.strftime('%Y%m%dT%H%M%SZ')}.csv")
    out.to_csv(hist_file, index=False)
    print(f"[저장] predictions.csv + 이력 {os.path.relpath(hist_file, DATA_DIR)}")
    return out


def last_before_kickoff(hist_dir=None):
    """
    이력에서 경기마다 킥오프 전에 계산된 마지막 예측 한 줄 (predicted_at < kickoff_utc)
    26/27 실전 채점과 서비스 적중 판정은 이 값으로 한다
    """
    hist_dir = hist_dir or os.path.join(DATA_DIR, "predictions_history")
    files = sorted(glob.glob(os.path.join(hist_dir, "predictions_*.csv")))
    if not files:
        return pd.DataFrame()
    allp = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    allp = allp[pd.to_datetime(allp.predicted_at) < pd.to_datetime(allp.kickoff_utc)]
    key = "fixture_id" if "fixture_id" in allp else "match_id"     # rds 입력 배치는 match_id (sources.py)
    return (allp.sort_values("predicted_at").groupby(key, as_index=False).tail(1)
            .sort_values("kickoff_utc").reset_index(drop=True))


if __name__ == "__main__":
    history = load_matches()
    if "--predict-only" in sys.argv:                    # 매일 배치: python step3_model.py --predict-only
        predict_only(history)
        sys.exit(0)
    if "--train-service" in sys.argv:                   # ④만: model.json 다시 만들기
        train_service_model(history)
        sys.exit(0)
    print("[데이터] 시즌별 경기 수:", history.groupby("season").size().to_dict())

    # 검사: 새 구간 팀 = Elo 초기화 팀 = 직전 시즌에 없던 팀 (② 범위까지만 계산해 2025는 보지 않음)
    _, stints = assemble(history[history.season <= SELECT["test"]], SELECT["train_end"])
    print("[검사] 시즌별 새 구간 팀 (= Elo 초기화 팀):")
    for s, t in stints.items():
        print(f"  {s}: {t}")

    diagnose_xg(history)
    run_stage(history, DIAG["train_end"], DIAG["test"], "① 진단")
    run_stage(history, SELECT["train_end"], SELECT["test"], "② 설정 고르기")
    if glob.glob(ELO_WARMUP_GLOB):
        compare_elo_warmup(history)
    run_final_test(history)
    model = train_service_model(history)

    # 예정 경기 예측 (서비스 모델이 있고 fixtures.csv가 있을 때)
    if model is not None and os.path.exists(FIXTURES_FILE):
        from sources import get_source
        fixtures = get_source().upcoming_fixtures()
        out = predict_fixtures(history, model, fixtures)
        pd.set_option("display.width", 200)
        print("\n[예정 경기 예측]")
        print(out.round(2).to_string(index=False))
        out.to_csv(os.path.join(DATA_DIR, "predictions.csv"), index=False)
        print("[저장] predictions.csv")
