"""
평가 도구 (MODEL_GUIDE 3-2 기준선, 3-4 쌍 부트스트랩, 3-5 누수 검사)
--------------------------------------------------------------------------
- 기준선: 리그 비율 / Elo(K=30, 노트북 방식) / 배당(football-data.co.uk 평균 마감 전 배당, 마진 제거)
- 쌍 부트스트랩: 같은 경기들의 경기별 log loss 차이를 복원추출해 95% 구간이 0을 포함하는지 본다
- 누수 검사: 우리 모델이 배당보다 LEAK_MARGIN 이상 좋으면 누수를 먼저 의심한다
step3_model.run_stage가 이 함수들을 부른다. 채점 시즌 봉인(2025)은 run_stage가 막는다.
"""
import os

import numpy as np
import pandas as pd

from step1_adjusted_xg import DATA_DIR

ODDS_DIR = os.path.join(DATA_DIR, "football_data", "odds")   # E0_2324.csv 등 (Elo 사전 계산 파일과 섞이지 않게 하위 폴더)
ODDS_COLS = ("AvgH", "AvgD", "AvgA")       # 평균 마감 전 배당 (노트북 기준)
LEAK_MARGIN = 0.02                         # 배당 log loss − 이 값보다 좋으면 누수 의심
BOOT_N = 10_000
BOOT_SEED = 42                             # 다시 돌려도 같은 결과
BASE_ELO = dict(k=30, hfa=60, start=1500)  # 서비스 기준선 elo-baseline-v1 (노트북에서 train 안에서 고른 값)
BASE_FIT_EXCLUDE = {2020}                  # 노트북: Elo → 확률 변환 학습에서 무관중 시즌 제외


# ─────────────────────────────────────────────
# 점수
# ─────────────────────────────────────────────
def match_losses(P, Y):
    """경기별 log loss (−log 실제 결과에 준 확률). P: (n, 3) 홈승·무·원정승, Y: 0/1/2"""
    return -np.log(P[np.arange(len(Y)), Y])


def check_probs(P, where):
    """확률 형식 검사: 0과 1 사이, 합 1. 어긋나면 멈춘다"""
    if not (((P > 0) & (P < 1)).all() and np.allclose(P.sum(1), 1, atol=1e-6)):
        raise AssertionError(f"{where}: 확률 형식 오류 (0·1이 섞였거나 합이 1이 아님)")


def paired_bootstrap(loss_a, loss_b, n=BOOT_N, seed=BOOT_SEED):
    """
    차이 = A − B (양수면 B가 더 좋음). 95% 구간이 0을 포함하지 않을 때만 '차이 있음'
    반환: diff(평균 차이), lo·hi(95% 구간), b_better(B가 나은 비율), significant
    """
    diff = np.asarray(loss_a) - np.asarray(loss_b)
    rng = np.random.default_rng(seed)
    boot = diff[rng.integers(0, len(diff), size=(n, len(diff)))].mean(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {"diff": diff.mean(), "lo": lo, "hi": hi, "b_better": (boot > 0).mean(), "significant": lo > 0 or hi < 0}


def format_bootstrap(name_a, name_b, r):
    verdict = "차이 있음" if r["significant"] else "우연과 구분 안 됨"
    return (f"{name_a} → {name_b}: 차이 {r['diff']:+.4f}  95% 구간 [{r['lo']:+.4f}, {r['hi']:+.4f}]  "
            f"{name_b} 쪽이 나은 비율 {r['b_better']:.1%}  → {verdict}")


# ─────────────────────────────────────────────
# 기준선 ① 리그 비율
# ─────────────────────────────────────────────
def league_rate_probs(train, n):
    rate = train.result.value_counts(normalize=True).reindex([0, 1, 2]).values
    return np.tile(rate, (n, 1))


# ─────────────────────────────────────────────
# 기준선 ② Elo (노트북 방식, 서비스 기준선)
# ─────────────────────────────────────────────
ELO_BASELINE_VERSION = "elo-baseline-v1"     # 백엔드 6단계와 같은 이름 (k·hfa·start·계수가 같다)


def elo_diffs(history, warmup, k=BASE_ELO["k"], hfa=BASE_ELO["hfa"], start=BASE_ELO["start"]):
    """
    노트북 방식 Elo: 시즌마다 승격팀은 강등팀 평균 Elo를 물려받고, 점수 차 가중은 없다.
    warmup(2011~2015 결과)부터 돌려 history 각 경기 '전' Elo 차이(100점 단위)를 {match_id: diff}로 돌려준다
    """
    cols = ["date", "season", "team1", "team2", "score1", "score2"]
    hist = history[cols + ["match_id"]]
    games = pd.concat([warmup[cols].assign(match_id=-1), hist] if warmup is not None else [hist],
                      ignore_index=True).sort_values(["date", "team1"], kind="stable")
    ratings, prev, diff = {}, set(), {}
    for season, g in games.groupby("season", sort=True):
        teams = set(g.team1) | set(g.team2)
        if not ratings:
            ratings = dict.fromkeys(teams, float(start))
        else:
            relegated = prev - teams
            inherit = np.mean([ratings[t] for t in relegated]) if relegated else float(start)
            for t in teams - prev:
                ratings[t] = inherit
        for r in g.itertuples():
            rh, ra = ratings[r.team1], ratings[r.team2]
            if r.match_id >= 0:
                diff[r.match_id] = (rh - ra) / 100              # 갱신 전에 기록 (누수 방지)
            if np.isnan(r.score1) or np.isnan(r.score2):
                continue
            e = 1 / (1 + 10 ** (-(rh + hfa - ra) / 400))
            s = 1.0 if r.score1 > r.score2 else 0.5 if r.score1 == r.score2 else 0.0
            ratings[r.team1], ratings[r.team2] = rh + k * (s - e), ra - k * (s - e)
        prev = teams
    return diff


def _fit_logit(history, diff, train_end):
    """Elo 차이 → 홈승·무·원정승 다항 로지스틱 (학습: train_end까지, 2020 제외). scikit-learn은 여기서만"""
    from sklearn.linear_model import LogisticRegression
    fit = history[(history.season <= train_end) & ~history.season.isin(BASE_FIT_EXCLUDE) & history.result.notna()]
    m = LogisticRegression().fit(fit.match_id.map(diff).to_frame("diff"), fit.result.astype(int))
    return {"version": ELO_BASELINE_VERSION, **BASE_ELO, "train_end": int(train_end),
            "fit_exclude": sorted(BASE_FIT_EXCLUDE), "matches": int(len(fit)),
            "classes": m.classes_.tolist(), "intercept": m.intercept_.tolist(), "coef": m.coef_[:, 0].tolist()}


def fit_elo_baseline(history, warmup, train_end):
    """model.json에 넣을 Elo 기준선 계수 (step3.train_service_model이 부른다)"""
    return _fit_logit(history, elo_diffs(history, warmup), train_end)


def elo_logit_probs(coefs, diffs):
    """
    계수로 확률 계산 (numpy만). scikit-learn LogisticRegression.predict_proba(다항)와 같은 식:
      softmax(diff · coef + intercept), 열 순서 0·1·2
    """
    x = np.asarray(diffs, dtype=float).reshape(-1, 1)
    d = x @ np.asarray(coefs["coef"], dtype=float).reshape(1, -1) + np.asarray(coefs["intercept"], dtype=float)
    d -= d.max(axis=1, keepdims=True)
    np.exp(d, d)
    d /= d.sum(axis=1, keepdims=True)
    return d[:, np.argsort(coefs["classes"])]


def elo_baseline_probs(history, warmup, train_end, test_ids, coefs=None):
    """
    Elo 기준선 확률. test_ids: 확률을 낼 match_id 목록 (순서대로 반환)
    coefs가 있으면(매일 배치: model.json의 elo_baseline) 그 계수로, 없으면 train_end까지로 학습해서 (연구용)
    """
    diff = elo_diffs(history, warmup)
    if coefs is None:
        coefs = _fit_logit(history, diff, train_end)
    elif coefs.get("train_end") != train_end:
        raise ValueError(f"Elo 기준선 계수의 학습 끝 시즌 {coefs.get('train_end')} ≠ {train_end}")
    return elo_logit_probs(coefs, pd.Series(test_ids).map(diff).to_numpy())


# ─────────────────────────────────────────────
# 기준선 ③ 배당
# ─────────────────────────────────────────────
def odds_probs(test, team_map, cols=ODDS_COLS):
    """
    football-data.co.uk 배당 → 마진 제거 확률. test(한 시즌)의 경기마다 (홈, 원정)으로 짝짓는다
    (리그에서 같은 홈·원정 짝은 시즌에 한 번). 파일이 없으면 None
    """
    season = int(test.season.iloc[0])
    path = os.path.join(ODDS_DIR, f"E0_{season % 100:02d}{(season + 1) % 100:02d}.csv")
    if not os.path.exists(path):
        return None
    d = pd.read_csv(path).dropna(subset=["HomeTeam"]).copy()
    unknown = sorted((set(d.HomeTeam) | set(d.AwayTeam)) - set(team_map))
    if unknown:
        raise ValueError(f"{os.path.basename(path)}: FD_TEAM_MAP에 없는 팀 이름 {unknown}")
    d = d.assign(team1=d.HomeTeam.map(team_map), team2=d.AwayTeam.map(team_map))
    if d.duplicated(["team1", "team2"]).any():
        raise ValueError(f"{os.path.basename(path)}: 같은 홈·원정 짝이 두 번")
    m = test[["team1", "team2"]].merge(d[["team1", "team2", *cols]], on=["team1", "team2"], how="left")
    if m[list(cols)].isna().any().any():
        raise ValueError(f"{os.path.basename(path)}: 배당과 짝이 안 맞거나 배당이 빈 경기 {int(m[list(cols)].isna().any(axis=1).sum())}개")
    inv = 1 / m[list(cols)].values
    return inv / inv.sum(1, keepdims=True), inv.sum(1).mean() - 1      # 확률, 평균 마진
