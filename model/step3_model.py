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
"""
import os
import json
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.linear_model import PoissonRegressor
from sklearn.preprocessing import StandardScaler

from step1_adjusted_xg import load_matches, finalize_matches, build_features, check_stints, DATA_DIR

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
DIAG = dict(train_end=2022, test=2023)        # ① 진단 (538만 학습 → API 첫 시즌 채점)
SELECT = dict(train_end=2023, test=2024)      # ② 설정 고르기 — 설정 비교는 여기서만
FINAL = dict(train_end=2024, test=2025)       # ③ 최종 시험 — 봉인
SERVICE_TRAIN_END = 2025                      # ④ 서비스 모델 학습 끝 시즌
SEALED_SEASON = 2025                          # ③ 전까지 점수를 계산·출력하지 않는 시즌
RUN_FINAL_TEST = False                        # [주12] 후보를 ②에서 하나로 정한 뒤에만 True로 바꿔 한 번 실행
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
    h_elo, a_elo, h_new, a_new = [], [], [], []
    for r in feats.itertuples():
        reset = {}
        for t in (r.team1, r.team2):
            # 처음 보는 팀 또는 1시즌 이상 쉬다 돌아온 팀(승격) → 출발값으로 초기화 [주2]
            reset[t] = t not in elo or r.season - last_season[t] > 1
            if reset[t]:
                elo[t] = ELO_START if r.season == first_season else ELO_PROMOTED
            last_season[t] = r.season
        a, b = elo[r.team1], elo[r.team2]
        h_elo.append(a); a_elo.append(b)                          # 경기 전 값 기록 (누수 방지)
        h_new.append(reset[r.team1]); a_new.append(reset[r.team2])   # 검사용: 이 경기에서 초기화됐나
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
    feats["h_elo_new"], feats["a_elo_new"] = h_new, a_new
    feats["d_elo"] = feats.h_elo - feats.a_elo
    return feats


def check_elo_resets(feats):
    """Elo가 초기화된 팀 = 직전 시즌에 없던 팀인지 시즌마다 검사 (데이터 첫 시즌 제외). 어긋나면 멈춘다"""
    teams = {s: set(g.team1) | set(g.team2) for s, g in feats.groupby("season")}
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
def assemble(df, train_end):
    """train_end = 이 단계의 학습 끝 시즌 (기준값·사전값을 그 시즌까지로만 계산)"""
    feats, rows = build_features(df, train_end=train_end)   # ① 상대 보정 xG (h_att, h_dfn, a_att, a_dfn)
    stints = check_stints(rows)                             # 새 구간 팀 = 직전 시즌에 없던 팀
    feats = add_elo(feats)                                  # ② Elo
    if check_elo_resets(feats) != stints:                   # Elo 초기화 팀도 같은 집합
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
    def fit(self, feats):
        self.parts = {}
        for side, target in [("h", "score1"), ("a", "score2")]:
            X = design(feats, side)
            assert_no_nan(X, f"학습({side})")
            sc = StandardScaler().fit(X)                                # [주5] 표준화
            m = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(sc.transform(X), feats[target])
            self.parts[side] = (sc, m)
        return self

    def expected_goals(self, feats):
        """λ홈, λ원정 = 각 팀의 예상 득점"""
        out = []
        for side in ["h", "a"]:
            sc, m = self.parts[side]
            X = design(feats, side)
            assert_no_nan(X, f"예측({side})")
            out.append(m.predict(sc.transform(X)))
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
# 학습·채점: 단계별 walk-forward
# ═════════════════════════════════════════════
def scores(P, Y):
    """log loss, RPS (둘 다 낮을수록 좋음). P: (n, 3) 홈승·무·원정승 확률, Y: 0/1/2"""
    onehot = np.eye(3)[Y]
    logloss = -np.mean(np.log(P[np.arange(len(Y)), Y]))
    rps = np.mean(((np.cumsum(P, 1) - np.cumsum(onehot, 1))[:, :2] ** 2).sum(1) / 2)   # [주7]
    return logloss, rps


def run_stage(df, train_end, test, label):
    """≤train_end 학습 → test 시즌 채점. 채점 시즌 뒤 시즌은 넣지 않는다"""
    if test >= SEALED_SEASON and not RUN_FINAL_TEST:
        raise RuntimeError(f"{test} 시즌은 봉인 (RUN_FINAL_TEST = False)")
    feats, _ = assemble(df[df.season <= test], train_end)
    tr = feats[(feats.season <= train_end) & feats.result.notna()]
    te = feats[(feats.season == test) & feats.result.notna()]
    s = summarize(*GoalModel().fit(tr).expected_goals(te))
    P, Y = s[["p_home", "p_draw", "p_away"]].values, te.result.values.astype(int)
    ll, rps = scores(P, Y)
    rate = tr.result.value_counts(normalize=True).reindex([0, 1, 2]).values   # 기준선: 학습 구간 결과 비율
    ll_b, rps_b = scores(np.tile(rate, (len(Y), 1)), Y)
    print(f"\n[{label}] ≤{train_end} 학습({len(tr)}경기) → {test} 채점({len(te)}경기)")
    print(f"  우리 모델   log loss {ll:.4f}  RPS {rps:.4f}")
    print(f"  리그 비율   log loss {ll_b:.4f}  RPS {rps_b:.4f}  (참고 기준선)")
    b = te[["prob1", "probtie", "prob2"]] if "prob1" in te else None
    if b is not None and b.notna().all().all():          # 538 확률은 그 열이 있는 시즌에서만 비교
        b = b.values / b.values.sum(1, keepdims=True)
        print(f"  538 참고    log loss {scores(b, Y)[0]:.4f}")
    else:
        print("  538 참고    (이 시즌은 538 확률 없음)")
    print(f"  학습 구간 xG 결측 {int(tr.xg1.isna().sum())}경기 / 채점 시즌 xG 결측 {int(te.xg1.isna().sum())}경기")
    print(f"  LOG_FLOOR({LOG_FLOOR})로 잘린 att·dfn 값: 학습 {count_clipped(tr)}개 / 채점 {count_clipped(te)}개")
    return {"log_loss": ll, "rps": rps}


def diagnose_xg(df, seasons=(2022, 2023, 2024)):
    """출처별 시즌 평균 xG (팀·경기당). 538 → API-Football 이음매에서 수준이 튀는지 본다"""
    print("\n[① 진단] 출처별 시즌 평균 xG (팀·경기당)")
    for s in seasons:
        g = df[(df.season == s) & df.xg1.notna() & df.xg2.notna()]
        src = ",".join(sorted(g.source.unique())) if len(g) else "-"
        mean = (g.xg1.sum() + g.xg2.sum()) / (2 * len(g)) if len(g) else float("nan")
        goals = (g.score1.sum() + g.score2.sum()) / (2 * len(g)) if len(g) else float("nan")
        print(f"  {s} ({src:11s}) xG 있는 경기 {len(g):3d} | 평균 xG {mean:.3f} | 같은 경기 평균 득점 {goals:.3f}")


def run_final_test(df):
    """③ 최종 시험 (≤2024 학습 → 2025 채점). RUN_FINAL_TEST = True일 때만 실행된다"""
    if not RUN_FINAL_TEST:
        print("\n[③ 최종 시험] 봉인 상태 (RUN_FINAL_TEST = False) → 실행 안 함")
        return None
    return run_stage(df, FINAL["train_end"], FINAL["test"], "③ 최종 시험")


def train_service_model(df):
    """④ ≤2025 전체로 학습해 model.json 저장. 채점·지표 출력 없음"""
    if SERVICE_TRAIN_END not in set(df.season):
        print(f"\n[④ 서비스 모델] {SERVICE_TRAIN_END} 시즌 데이터 없음 → 학습·저장 생략 (기존 model.json은 그대로)")
        return None
    feats, _ = assemble(df, SERVICE_TRAIN_END)
    tr = feats[(feats.season <= SERVICE_TRAIN_END) & feats.result.notna()]
    print(f"\n[④ 서비스 모델] LOG_FLOOR({LOG_FLOOR})로 잘린 att·dfn 값: {count_clipped(tr)}개")
    model = GoalModel().fit(tr)
    with open(MODEL_FILE, "w", encoding="utf-8") as fp:
        json.dump(model.export(), fp, indent=2)
    hs, as_ = model.parts["h"][1].intercept_, model.parts["a"][1].intercept_
    print(f"\n[④ 서비스 모델] ≤{SERVICE_TRAIN_END} 학습, 평균 조건 예상 득점 홈 {np.exp(hs):.2f} vs 원정 {np.exp(as_):.2f}")
    print(f"[저장] {os.path.basename(MODEL_FILE)}")
    return model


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
    return res


if __name__ == "__main__":
    history = load_matches()
    print("[데이터] 시즌별 경기 수:", history.groupby("season").size().to_dict())

    # 검사: 새 구간 팀 = Elo 초기화 팀 = 직전 시즌에 없던 팀 (② 범위까지만 계산해 2025는 보지 않음)
    _, stints = assemble(history[history.season <= SELECT["test"]], SELECT["train_end"])
    print("[검사] 시즌별 새 구간 팀 (= Elo 초기화 팀):")
    for s, t in stints.items():
        print(f"  {s}: {t}")

    diagnose_xg(history)
    run_stage(history, DIAG["train_end"], DIAG["test"], "① 진단")
    run_stage(history, SELECT["train_end"], SELECT["test"], "② 설정 고르기")
    run_final_test(history)
    model = train_service_model(history)

    # 예정 경기 예측 (서비스 모델이 있고 fixtures.csv가 있을 때)
    if model is not None and os.path.exists(FIXTURES_FILE):
        fixtures = pd.read_csv(FIXTURES_FILE)
        out = predict_fixtures(history, model, fixtures)
        pd.set_option("display.width", 200)
        print("\n[예정 경기 예측]")
        print(out.round(2).to_string(index=False))
        out.to_csv(os.path.join(DATA_DIR, "predictions.csv"), index=False)
        print("[저장] predictions.csv")
