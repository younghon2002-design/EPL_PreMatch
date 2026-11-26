"""
다른 예측 모델과 같은 경기로 비교 (walk-forward, ① 진단 2023/24 · ② 설정 고르기 2024/25)
--------------------------------------------------------------------------
비교 대상 (모두 '그 경기 전까지의 정보'만 쓴다)
- 우리 모델: step3_model과 같은 방식 (≤train_end 학습, 피처는 경기마다 갱신)
- Dixon-Coles (1997): 팀별 공격·수비 + 홈 이점 + 저득점 보정(rho), 시간 감쇠 가중.
  채점 시즌에는 매주(7일) 그때까지 끝난 경기로 다시 맞춘다
- pi-rating + 그래디언트 부스팅: Constantinou & Fenton(2013)의 pi-rating(팀별 홈·원정 레이팅)을
  피처로 HistGradientBoostingClassifier가 승무패 확률을 낸다 (2017 Soccer Prediction Challenge 1위 계열을 단순화)
- 기존 기준선: 리그 비율 · Elo(K=30) · 배당(마진 제거)
점수: log loss · RPS (낮을수록 좋음), 우리 모델과의 쌍 부트스트랩 (evaluation.paired_bootstrap)
2025/26은 봉인 시즌이라 채점하지 않는다 (step3_model.SEALED_SEASON)

실행 (저장소 최상위 폴더): model\\.venv\\Scripts\\python.exe model/compare_models.py
"""
import glob
import os
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson
from sklearn.ensemble import HistGradientBoostingClassifier

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evaluation as ev  # noqa: E402
import step3_model as s3  # noqa: E402
from step1_adjusted_xg import load_matches  # noqa: E402

STAGES = [s3.DIAG, s3.SELECT]
DC_XI = 0.0019          # Dixon-Coles 시간 감쇠 (하루당). 반감기 약 1년
DC_WINDOW_DAYS = 3 * 365
DC_REFIT_DAYS = 7
DC_MAX_GOALS = 10
PI_LAMBDA = 0.035       # pi-rating 학습률 (논문 값)
PI_GAMMA = 0.7          # 홈 경기 결과가 원정 레이팅에 옮겨 가는 비율 (논문 값)
PI_C = 3.0              # 레이팅 → 예상 골 차 변환 상수 (논문 값)


def outcome_codes(df):
    return np.where(df.score1 > df.score2, 0, np.where(df.score1 == df.score2, 1, 2))


# ─────────────────────────────────────────────
# Dixon-Coles
# ─────────────────────────────────────────────
def _tau(x, y, lh, la, rho):
    t = np.ones_like(lh)
    t = np.where((x == 0) & (y == 0), 1 - lh * la * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + lh * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + la * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t


def dc_fit(train, ref_date):
    """train: date·team1·team2·score1·score2. 팀별 attack/defence(합 0 제약), home, rho"""
    d = train[(train.date < ref_date) & (train.date >= ref_date - pd.Timedelta(days=DC_WINDOW_DAYS))]
    teams = sorted(set(d.team1) | set(d.team2))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    h = d.team1.map(ix).values
    a = d.team2.map(ix).values
    x = d.score1.values.astype(int)
    y = d.score2.values.astype(int)
    w = np.exp(-DC_XI * (ref_date - d.date).dt.days.values)

    def unpack(p):
        att = np.append(p[: n - 1], -p[: n - 1].sum())
        dfn = np.append(p[n - 1: 2 * n - 2], -p[n - 1: 2 * n - 2].sum())
        return att, dfn, p[-2], p[-1]

    def nll(p):
        att, dfn, home, rho = unpack(p)
        lh = np.exp(home + att[h] - dfn[a])
        la = np.exp(att[a] - dfn[h])
        t = np.clip(_tau(x, y, lh, la, rho), 1e-10, None)
        ll = np.log(t) + poisson.logpmf(x, lh) + poisson.logpmf(y, la)
        return -(w * ll).sum()

    p0 = np.concatenate([np.zeros(2 * n - 2), [0.25, -0.05]])
    bounds = [(None, None)] * (2 * n - 2) + [(None, None), (-0.2, 0.2)]
    res = minimize(nll, p0, method="L-BFGS-B", bounds=bounds)
    att, dfn, home, rho = unpack(res.x)
    return {"att": dict(zip(teams, att)), "dfn": dict(zip(teams, dfn)), "home": home, "rho": rho}


def dc_probs(params, home_team, away_team, newcomer):
    """처음 보는 팀(승격팀)은 newcomer(지난 시즌 강등팀 평균) 값을 쓴다"""
    att, dfn = params["att"], params["dfn"]
    ah, dh = att.get(home_team, newcomer[0]), dfn.get(home_team, newcomer[1])
    aa, da = att.get(away_team, newcomer[0]), dfn.get(away_team, newcomer[1])
    lh, la = np.exp(params["home"] + ah - da), np.exp(aa - dh)
    g = np.arange(DC_MAX_GOALS + 1)
    M = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    X, Y = np.meshgrid(g, g, indexing="ij")
    M = M * _tau(X, Y, np.full_like(M, lh), np.full_like(M, la), params["rho"])
    M /= M.sum()
    return np.array([np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()])


def dixon_coles(hist, test_season):
    """채점 시즌을 7일 단위로 나눠, 각 구간 시작 전까지 끝난 경기로 다시 맞춰 예측"""
    te = hist[hist.season == test_season].sort_values("date")
    prev = hist[hist.season == test_season - 1]
    out = {}
    start = te.date.min()
    while start <= te.date.max():
        end = start + pd.Timedelta(days=DC_REFIT_DAYS)
        block = te[(te.date >= start) & (te.date < end)]
        if len(block):
            params = dc_fit(hist, start)
            # 승격팀 초기값: 지난 시즌 승점 하위 3팀(강등팀) 평균
            relegated = bottom3(prev)
            vals = [(params["att"][t], params["dfn"][t]) for t in relegated if t in params["att"]]
            newcomer = tuple(np.mean(vals, axis=0)) if vals else (-0.3, -0.3)
            for r in block.itertuples():
                out[r.match_id] = dc_probs(params, r.team1, r.team2, newcomer)
        start = end
    return np.array([out[m] for m in te.match_id]), te


def bottom3(season_df):
    pts = {}
    for r in season_df.itertuples():
        p1 = 3 if r.score1 > r.score2 else 1 if r.score1 == r.score2 else 0
        p2 = 3 if r.score2 > r.score1 else 1 if r.score1 == r.score2 else 0
        pts[r.team1] = pts.get(r.team1, 0) + p1
        pts[r.team2] = pts.get(r.team2, 0) + p2
    return sorted(pts, key=pts.get)[:3]


# ─────────────────────────────────────────────
# pi-rating + 그래디언트 부스팅
# ─────────────────────────────────────────────
def _expected_gd(r):
    return np.sign(r) * (10 ** (abs(r) / PI_C) - 1)


def pi_features(hist):
    """모든 경기에 대해 경기 전 pi-rating (홈팀 홈 레이팅, 원정팀 원정 레이팅). 처음 보는 팀은 0에서 시작"""
    R = {}
    rows = []
    for r in hist.sort_values(["date", "match_id"]).itertuples():
        hh, ha = R.get(r.team1, (0.0, 0.0))
        ah, aa = R.get(r.team2, (0.0, 0.0))
        rows.append((r.match_id, hh, aa, hh - aa, ha, ah))
        gd_pred = _expected_gd(hh) - _expected_gd(aa)
        gd_obs = r.score1 - r.score2
        err = abs(gd_obs - gd_pred)
        step = PI_C * np.log10(1 + err) * PI_LAMBDA * np.sign(gd_obs - gd_pred)
        R[r.team1] = (hh + step, ha + step * PI_GAMMA)
        R[r.team2] = (ah - step * PI_GAMMA, aa - step)
    return pd.DataFrame(rows, columns=["match_id", "pi_home", "pi_away", "pi_diff", "pi_home_away", "pi_away_home"]).set_index("match_id")


def pi_gbm(hist, train_end, test_season):
    f = pi_features(hist[hist.season <= test_season])
    first = hist.season.min()
    tr = hist[(hist.season <= train_end) & (hist.season > first)]          # 첫 시즌은 레이팅 예열용
    te = hist[hist.season == test_season].sort_values("date")
    cols = ["pi_home", "pi_away", "pi_diff", "pi_home_away", "pi_away_home"]
    clf = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0, random_state=42)
    clf.fit(f.loc[tr.match_id, cols].values, outcome_codes(tr))
    P = clf.predict_proba(f.loc[te.match_id, cols].values)
    return P / P.sum(1, keepdims=True), te


# ─────────────────────────────────────────────
# 우리 모델 · 기존 기준선 (run_stage와 같은 계산, 출력만 다르게)
# ─────────────────────────────────────────────
def ours_and_baselines(hist, train_end, test):
    feats, _ = s3.assemble(hist[hist.season <= test], train_end)
    tr = feats[(feats.season <= train_end) & feats.result.notna()]
    te = feats[(feats.season == test) & feats.result.notna()]
    s = s3.summarize(*s3.GoalModel().fit(tr).expected_goals(te))
    probs = {"우리 모델 (xG+Elo 포아송)": s[["p_home", "p_draw", "p_away"]].values}
    probs["리그 비율"] = ev.league_rate_probs(tr, len(te))
    warm = s3.load_elo_warmup() if glob.glob(s3.ELO_WARMUP_GLOB) else None
    probs["Elo (K=30)"] = ev.elo_baseline_probs(hist[hist.season <= test], warm, train_end, te.match_id.values)
    odds = ev.odds_probs(te, s3.FD_TEAM_MAP)
    if odds is not None:
        probs["배당 (마진 제거)"] = odds[0]
    return probs, te


def main():
    hist = load_matches()
    rows = []
    for st in STAGES:
        train_end, test = st["train_end"], st["test"]
        if test >= s3.SEALED_SEASON:
            raise RuntimeError("봉인 시즌은 채점하지 않는다")
        probs, te = ours_and_baselines(hist, train_end, test)
        order = te.match_id.values
        P, te_dc = dixon_coles(hist[hist.season <= test], test)
        probs["Dixon-Coles"] = pd.DataFrame(P, index=te_dc.match_id).loc[order].values
        P, te_pi = pi_gbm(hist, train_end, test)
        probs["pi-rating + GBM"] = pd.DataFrame(P, index=te_pi.match_id).loc[order].values
        Y = te.result.values.astype(int)
        ours = ev.match_losses(probs["우리 모델 (xG+Elo 포아송)"], Y)
        print(f"\n{test}/{(test + 1) % 100:02d} 시즌 ({len(Y)}경기, ≤{train_end} 학습)")
        for name, Pm in probs.items():
            ev.check_probs(Pm, name)
            ll, rps = s3.scores(Pm, Y)
            acc = (Pm.argmax(1) == Y).mean()
            line = f"  {name:22s} log loss {ll:.4f}  RPS {rps:.4f}  적중률 {acc:.1%}"
            verdict = ""
            if not name.startswith("우리"):
                b = ev.paired_bootstrap(ev.match_losses(Pm, Y), ours)
                verdict = ("우리 모델이 확실히 좋음" if b["significant"] and b["diff"] > 0 else
                           "우리 모델이 확실히 나쁨" if b["significant"] else "구분 안 됨")
                line += f"  | 우리 모델 대비 차이 {b['diff']:+.4f} [{b['lo']:+.4f}, {b['hi']:+.4f}] {verdict}"
            print(line)
            rows.append(dict(season=f"{test}/{(test + 1) % 100:02d}", model=name, log_loss=round(ll, 4), rps=round(rps, 4),
                             accuracy=round(acc, 4), vs_ours=verdict))
    out = os.path.join(s3.DATA_DIR, "model_comparison.csv")
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
