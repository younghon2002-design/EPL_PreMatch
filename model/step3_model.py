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

사용법
  python step3_model.py                → 검증 + 최종 학습 + model.json 저장 + fixtures.csv 예측
"""
import os
import json
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.linear_model import PoissonRegressor
from sklearn.preprocessing import StandardScaler

from step1_adjusted_xg import load_matches, finalize_matches, build_features, DATA_DIR

# ─────────────────────────────────────────────
# 설정값
# ─────────────────────────────────────────────
ELO_K = 20                 # [주1] 한 경기의 Elo 반영 강도
ELO_HOME = 60              # 홈 이점 Elo 점수 (Elo 예상 승률 계산용)
ELO_START = 1500           # 데이터 시작 시즌 팀의 출발 Elo
ELO_PROMOTED = 1450        # [주2] 승격팀 출발 Elo (리그 평균보다 약하게)
NO_CROWD = ("2020-06-17", "2021-05-18")   # 무관중 기간 (끝 날짜는 미포함)
MAX_GOALS = 10             # 스코어 확률표 크기 (0~10골)
LOG_FLOOR = 0.05           # [주11] log 전에 att·dfn 하한 (0 이하면 log가 NaN/-inf가 되므로)
ODDS_MARGIN = 0.05         # [주3] 배당률 마진 5%
EVAL_SEASONS = [2019, 2020, 2021, 2022]
FIXTURES_FILE = os.path.join(DATA_DIR, "fixtures.csv")
MODEL_FILE = os.path.join(DATA_DIR, "model.json")

USE_NO_CROWD = False       # [주10] 무관중 feature 사용 여부

# 각 득점 모델에 들어가는 feature 이름 (h=홈 득점 모델, a=원정 득점 모델)
FEATURES = ["log_att", "log_opp_dfn", "elo_diff"] + (["no_crowd"] if USE_NO_CROWD else [])


# ═════════════════════════════════════════════
# ② Elo
# ═════════════════════════════════════════════
def add_elo(feats):
    """경기 '전' Elo를 기록하고, 경기 결과로 갱신. 안 치른 경기는 기록만 하고 갱신 안 함"""
    feats = feats.sort_values("match_id").copy()
    first_season = feats.season.min()
    elo, last_season = {}, {}
    h_elo, a_elo = [], []
    for r in feats.itertuples():
        for t in (r.team1, r.team2):
            # 처음 보는 팀 또는 1시즌 이상 쉬다 돌아온 팀(승격) → 출발값으로 초기화 [주2]
            if t not in elo or r.season - last_season[t] > 1:
                elo[t] = ELO_START if r.season == first_season else ELO_PROMOTED
            last_season[t] = r.season
        a, b = elo[r.team1], elo[r.team2]
        h_elo.append(a); a_elo.append(b)                          # 경기 전 값 기록 (누수 방지)
        if np.isnan(r.score1) or np.isnan(r.score2):
            continue                                               # 아직 안 치른 경기
        expected = 1 / (1 + 10 ** ((b - a - ELO_HOME) / 400))     # 홈팀 예상 승률
        actual = 1.0 if r.score1 > r.score2 else 0.5 if r.score1 == r.score2 else 0.0
        gd = abs(r.score1 - r.score2)
        mult = 1 if gd <= 1 else 1.5 if gd == 2 else (11 + gd) / 8  # 큰 점수 차는 더 크게 반영
        change = ELO_K * mult * (actual - expected)
        elo[r.team1] = a + change
        elo[r.team2] = b - change
    feats["h_elo"], feats["a_elo"] = h_elo, a_elo
    feats["d_elo"] = feats.h_elo - feats.a_elo
    return feats


# ═════════════════════════════════════════════
# feature 조립
# ═════════════════════════════════════════════
def assemble(df):
    feats, _ = build_features(df)                     # ① 상대 보정 xG (h_att, h_dfn, a_att, a_dfn)
    feats = add_elo(feats)                            # ② Elo
    feats["no_crowd"] = feats.date.between(*NO_CROWD, inclusive="left").astype(int)   # 보류 feature (USE_NO_CROWD)
    return feats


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


# ═════════════════════════════════════════════
# 모델: 포아송 회귀 2개 (홈 득점, 원정 득점)
# ═════════════════════════════════════════════
class GoalModel:
    def fit(self, feats):
        self.parts = {}
        for side, target in [("h", "score1"), ("a", "score2")]:
            X = design(feats, side)
            sc = StandardScaler().fit(X)                                # [주5] 표준화
            m = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(sc.transform(X), feats[target])
            self.parts[side] = (sc, m)
        return self

    def expected_goals(self, feats):
        """λ홈, λ원정 = 각 팀의 예상 득점"""
        out = []
        for side in ["h", "a"]:
            sc, m = self.parts[side]
            out.append(m.predict(sc.transform(design(feats, side))))
        return out

    def export(self):
        """백엔드(언어 무관)에서 쓸 수 있게 숫자만 JSON으로 [주6]"""
        js = {"features": FEATURES, "max_goals": MAX_GOALS, "odds_margin": ODDS_MARGIN}
        for side, name in [("h", "home_goals"), ("a", "away_goals")]:
            sc, m = self.parts[side]
            js[name] = {"mean": sc.mean_.tolist(), "scale": sc.scale_.tolist(),
                        "coef": m.coef_.tolist(), "intercept": float(m.intercept_)}
        return js


def score_matrix(lh, la):
    """(MAX_GOALS+1)×(MAX_GOALS+1) 스코어 확률표. M[i, j] = 홈 i골, 원정 j골 확률"""
    g = np.arange(MAX_GOALS + 1)
    M = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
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
# 검증: walk-forward
# ═════════════════════════════════════════════
def evaluate(feats):
    data = feats.dropna(subset=["xg1", "result"])
    P, Y = [], []
    for vs in EVAL_SEASONS:
        tr, te = data[data.season < vs], data[data.season == vs]
        lh, la = GoalModel().fit(tr).expected_goals(te)
        s = summarize(lh, la)
        P.append(s[["p_home", "p_draw", "p_away"]].values); Y.append(te.result.values.astype(int))
    P, Y = np.vstack(P), np.concatenate(Y)
    onehot = np.eye(3)[Y]
    logloss = -np.mean(np.log(P[np.arange(len(Y)), Y]))
    rps = np.mean(((np.cumsum(P, 1) - np.cumsum(onehot, 1))[:, :2] ** 2).sum(1) / 2)   # [주7]
    acc = np.mean(P.argmax(1) == Y)
    b = data[data.season.isin(EVAL_SEASONS)][["prob1", "probtie", "prob2"]].values
    b = b / b.sum(1, keepdims=True)
    print(f"[검증] {EVAL_SEASONS[0]}~{EVAL_SEASONS[-1]}시즌, {len(Y)}경기")
    print(f"  우리 모델  log loss {logloss:.4f}  RPS {rps:.4f}  정확도 {acc:.3f}")
    print(f"  538 참고   log loss {-np.mean(np.log(b[np.arange(len(Y)), Y])):.4f}")


# ═════════════════════════════════════════════
# ⑤ 결장 보정 + 예정 경기 예측
# ═════════════════════════════════════════════
def apply_absences(f, alpha=0.5):
    """
    fixtures.csv의 선택 열 (0~1, 없으면 0):
      h_att_share / a_att_share : 결장 선수들이 팀 공격(xG+xA)에서 차지하던 비중
      h_dfn_share / a_dfn_share : 결장 선수들이 팀 수비에서 차지하던 비중
    alpha = 빠진 몫 중 대체 선수가 메우지 못하는 비율 (가정값) [주8]
    """
    for p in ["h", "a"]:
        att = f.get(f"{p}_att_share", 0)
        dfn = f.get(f"{p}_dfn_share", 0)
        f[f"{p}_att"] = f[f"{p}_att"] * (1 - alpha * pd.Series(att, index=f.index).fillna(0))
        f[f"{p}_dfn"] = f[f"{p}_dfn"] * (1 + alpha * pd.Series(dfn, index=f.index).fillna(0))
    return f


def predict_fixtures(history, model, fixtures):
    """
    fixtures: date, season, team1(홈), team2(원정) [+ 결장 비중 열]
    지난 경기 기록 뒤에 예정 경기를 붙여 같은 코드로 '경기 전' feature를 계산 [주9]
    """
    fx = fixtures.copy()
    fx["is_fixture"] = True
    for c in ["xg1", "xg2", "score1", "score2"]:
        fx[c] = np.nan
    allm = pd.concat([history.drop(columns=["match_id", "result"]), fx], ignore_index=True)
    feats = assemble(finalize_matches(allm))
    up = feats[feats.is_fixture.fillna(False).astype(bool)].copy()
    up["no_crowd"] = 0                                   # 서비스 예측은 항상 관중 있음
    up = apply_absences(up)
    lh, la = model.expected_goals(up)
    res = summarize(lh, la)
    res.insert(0, "away", up.team2.values); res.insert(0, "home", up.team1.values)
    res.insert(0, "date", up.date.dt.date.values)
    return res


if __name__ == "__main__":
    history = load_matches()
    feats = assemble(history)

    evaluate(feats)

    # 최종 모델: 전체 기간으로 학습
    train = feats.dropna(subset=["xg1", "result"])
    model = GoalModel().fit(train)
    with open(MODEL_FILE, "w", encoding="utf-8") as fp:
        json.dump(model.export(), fp, indent=2)
    hs, as_ = model.parts["h"][1].intercept_, model.parts["a"][1].intercept_
    print(f"\n[홈 이점] 평균 조건에서 홈 예상 득점 {np.exp(hs):.2f} vs 원정 {np.exp(as_):.2f}")
    print(f"[저장] {os.path.basename(MODEL_FILE)}")

    # 예정 경기 예측 (fixtures.csv가 있을 때)
    if os.path.exists(FIXTURES_FILE):
        fixtures = pd.read_csv(FIXTURES_FILE)
        out = predict_fixtures(history, model, fixtures)
        pd.set_option("display.width", 200)
        print("\n[예정 경기 예측]")
        print(out.round(2).to_string(index=False))
        out.to_csv(os.path.join(DATA_DIR, "predictions.csv"), index=False)
        print("[저장] predictions.csv")
