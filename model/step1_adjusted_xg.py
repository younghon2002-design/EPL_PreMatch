"""
1단계: 상대 보정 xG feature 만들기
--------------------------------------------------
입력 : 538 EPL 경기 데이터 (경기 1행 = 홈팀·원정팀 정보)
출력 : 경기마다 "경기 시작 전" 기준의 홈/원정 공격력(att)·수비력(dfn)
       - att : 상대 수준을 보정한 xG 득점 평균 (높을수록 공격이 강함)
       - dfn : 상대 수준을 보정한 xG 실점 평균 (낮을수록 수비가 강함)
"""
import os
import numpy as np
import pandas as pd

# ─────────────────────────────────────────────
# 설정값
# ─────────────────────────────────────────────
# 입력·출력 파일은 리포 루트의 data/model/ 에 둔다 (data/ 는 커밋하지 않음)
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "model")
DATA_PATH = os.path.join(DATA_DIR, "EPL_xG_538_2016-2023.xlsx")     # 538: 2016~2022 시즌
API_PATH = os.path.join(DATA_DIR, "apifootball_matches.csv")       # API-Football: 2023~ (convert_apifootball.py가 만든다)
SHEET = "EPL 경기"
RECENT_N = 0              # [주A] 최근 N경기 특별 대우. 0 = 순수 EWMA (검증 결과 가장 좋아 기본값으로 사용)
RECENT_BOOST = 2.0        # [주B] RECENT_N > 0일 때 최근 경기 가중치 (예: RECENT_N=5, BOOST=2 → 최근 5경기 2배)
HALFLIFE = 10             # [주1] 반감기: 10경기 지날 때마다 가중치 절반 (RECENT_N > 0이면 최근 N경기 다음부터 적용)
PRIOR_WEIGHT = 4          # [주2] 사전값(prior)을 "경기 4개 분량"의 무게로 취급
NEW_STINT_GAP_DAYS = 200  # [주3] 같은 팀 경기 간격이 200일 넘으면 강등 후 재승격으로 봄
PROMOTED_PER_SEASON = 3   # EPL은 시즌마다 3팀 승격·3팀 강등 (check_stints의 이름 표기 검사)
TRAIN_END_SEASON = 2021   # [주4] build_features의 train_end 기본값 (보관용 step2·이 파일의 예시 실행용).
                          #       step3는 단계마다 학습 끝 시즌을 직접 넘긴다
ABSENCE_ALPHA = 0.5       # [주F] 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (가정값). step2·step3 공통


# ─────────────────────────────────────────────
# ① 데이터 불러오기
# ─────────────────────────────────────────────
def load_matches(path=DATA_PATH, api_path=API_PATH):
    """
    538 엑셀(2016~2022) 뒤에 API-Football 변환 CSV(2023~)를 이어 붙인다.
    학습에 쓰지 않는 시즌도 과거 기록으로는 꼭 이어 붙여야 한다. 빠지면 마지막 경기와의 공백이
    200일을 넘어 모든 팀이 새 구간(승격팀 사전값)이 되고, Elo도 모두 초기화된다.
    """
    df = pd.read_excel(path, sheet_name=SHEET)
    df["source"] = "538"
    if not os.path.exists(api_path):
        raise FileNotFoundError(f"{api_path} 없음 → model/convert_apifootball.py를 먼저 실행")
    api = pd.read_csv(api_path, parse_dates=["date"])
    api["source"] = "apifootball"
    overlap = sorted(set(df.season) & set(api.season))
    if overlap:
        raise ValueError(f"538과 API-Football에 같은 시즌이 있음: {overlap}")
    both = pd.concat([df, api], ignore_index=True)
    both["date"] = pd.to_datetime(both["date"])
    dup = both.duplicated(["date", "team1", "team2"], keep=False)
    if dup.any():
        raise ValueError(f"(date, team1, team2) 중복 {dup.sum()}행:\n{both.loc[dup, ['date', 'team1', 'team2', 'source']]}")
    return finalize_matches(both)


def finalize_matches(df):
    """정렬·번호·타깃 생성. 아직 안 치른 경기(score가 비어 있음)도 받을 수 있음"""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["date", "team1"]).reset_index(drop=True)  # 시간순 정렬이 모든 계산의 전제
    df["match_id"] = df.index                                       # 경기 고유 번호
    # 타깃: 0=홈승, 1=무, 2=원정승 (안 치른 경기는 NaN)
    df["result"] = np.select([df.score1 > df.score2, df.score1 == df.score2], [0, 1], 2).astype(float)
    df.loc[df.score1.isna() | df.score2.isna(), "result"] = np.nan
    return df


# ─────────────────────────────────────────────
# ② 경기 1행 → 팀 관점 2행으로 펼치기
# ─────────────────────────────────────────────
def to_team_rows(df):
    base = ["match_id", "date", "season"]
    home = df[base + ["team1", "team2", "xg1", "xg2"]].copy()
    home.columns = base + ["team", "opp", "xgf", "xga"]   # 홈팀 입장: 내 xG = xg1
    home["is_home"] = 1
    away = df[base + ["team2", "team1", "xg2", "xg1"]].copy()
    away.columns = base + ["team", "opp", "xgf", "xga"]   # 원정팀 입장: 내 xG = xg2
    away["is_home"] = 0
    rows = pd.concat([home, away])
    return rows.sort_values(["team", "date"]).reset_index(drop=True)  # [주5]


# ─────────────────────────────────────────────
# ③ 승격 구간(stint) 표시
# ─────────────────────────────────────────────
def add_stints(rows):
    gap = rows.groupby("team")["date"].diff().dt.days          # 직전 경기와의 간격(일)
    rows["new_stint"] = gap.isna() | (gap > NEW_STINT_GAP_DAYS)  # 첫 경기 또는 NEW_STINT_GAP_DAYS(200일) 넘게 공백
    rows["stint"] = rows.groupby("team")["new_stint"].cumsum()   # 팀별 구간 번호 1, 2, …
    start = rows.groupby(["team", "stint"])["season"].transform("min")
    rows["promoted"] = start > rows["season"].min()              # [주6]
    return rows


def check_stints(rows):
    """
    시즌마다 '그 시즌에 새 구간을 시작한 팀' = '직전 시즌에 없던 팀' (데이터로 계산)인지 검사.
    팀 이름 표기가 시즌 사이에 달라지거나 시즌이 빠지면 여기서 어긋난다. 어긋나면 멈춘다.
    반환: {시즌: 새 구간 팀 목록} (데이터 첫 시즌 제외)
    """
    teams = rows.groupby("season").team.agg(set)
    seasons = sorted(teams.index)
    out = {}
    for prev, s in zip(seasons, seasons[1:]):
        started = set(rows.loc[(rows.season == s) & rows.new_stint, "team"])
        expected = teams[s] - teams[prev]
        if started != expected:
            raise AssertionError(f"{s}: 새 구간 팀 {sorted(started)} ≠ 직전 시즌에 없던 팀 {sorted(expected)}")
        # 이름 표기가 바뀐 팀은 '직전 시즌에 없던 팀'으로도 보여 위 검사를 통과한다 → 승격·강등 수로 한 번 더 잡는다
        gone = teams[prev] - teams[s]
        if (s in fixed_seasons(rows)) and (len(expected) != PROMOTED_PER_SEASON or len(gone) != PROMOTED_PER_SEASON):
            raise AssertionError(f"{s}: 새로 온 팀 {sorted(expected)}, 빠진 팀 {sorted(gone)} — "
                                 f"각각 {PROMOTED_PER_SEASON}팀이어야 함 (팀 이름 표기가 바뀌었는지 확인)")
        out[s] = sorted(started)
    return out


def fixed_seasons(rows):
    """380경기가 다 들어 있는 시즌 (예측용으로 예정 경기 일부만 붙인 시즌은 승격·강등 수 검사에서 뺀다)"""
    n = rows.groupby("season").size()          # 팀 관점 행 = 경기 수 × 2
    return set(n[n >= 2 * 380].index)


# ─────────────────────────────────────────────
# ④ 핵심 함수: "최근 N경기 강조 + 이후 반감기" 가중 평균 (경기 전 기준)
# ─────────────────────────────────────────────
def match_weight(age, recent_n=RECENT_N, boost=RECENT_BOOST, halflife=HALFLIFE):
    """
    age : 몇 경기 전인지 (0 = 직전 경기)
    반환: 그 경기의 가중치
      - 기본값(recent_n=0, 순수 EWMA) → 직전 경기=1, 10경기 전=0.5, 20경기 전=0.25 …
      - recent_n > 0 일 때 (예: recent_n=5, boost=2)
          age 0~4  (최근 5경기) → boost
          age 5 이상            → 1에서 출발해 반감기마다 절반 (5경기 전=1, 15경기 전=0.5 …)
    """
    age = np.asarray(age, dtype=float)
    return np.where(age < recent_n, boost, 0.5 ** ((age - recent_n) / halflife))  # [주C]


def pre_match_weighted(values, prior, prior_weight=PRIOR_WEIGHT, **kw):
    """
    values : 한 팀(한 구간)의 경기별 값, 시간순
    prior  : 기록이 없을 때 출발점으로 쓸 값
    반환   : 각 경기 '직전'까지의 가중 평균
    """
    values = np.asarray(values, dtype=float)
    out = np.empty(len(values))
    for i in range(len(values)):
        past = values[:i][::-1]                 # [주7] i번째 경기 '이전'만, 최신순으로 뒤집기 = shift(1)
        w = match_weight(np.arange(i), **kw)    # 최신 경기부터 age 0, 1, 2, …
        ok = ~np.isnan(past)                    # xG 결측 경기는 제외
        pw = prior_weight * match_weight(i, **kw)  # [주D] 사전값은 '가장 오래된 기록'처럼 취급
        out[i] = (pw * prior + (w[ok] * past[ok]).sum()) / (pw + w[ok].sum())
    return out


def apply_by_stint(rows, col, prior_col, **kw):
    """팀·구간별로 pre_match_weighted 적용"""
    out = pd.Series(np.nan, index=rows.index)
    for _, g in rows.groupby(["team", "stint"]):
        out[g.index] = pre_match_weighted(g[col].values, g[prior_col].iloc[0], **kw)
    return out


# ─────────────────────────────────────────────
# ⑤ 기준값·사전값 (학습 시즌 데이터로만)
# ─────────────────────────────────────────────
def make_priors(rows, cols, train_end):
    train = rows[rows.season <= train_end]     # 학습 끝 시즌까지만 → 채점 시즌 정보가 섞이지 않음
    league_avg = train["xgf"].mean()     # 리그 평균 xG = 보정의 기준값(BASE)
    first_season = train[train.promoted & (train.season == train.groupby(["team", "stint"])["season"].transform("min"))]
    promo = {c: first_season[c].mean() for c in cols}   # 승격팀이 승격 첫 시즌에 보인 평균
    return league_avg, promo


def set_prior(rows, col, league_avg, promo):
    # 승격팀 → 승격팀 평균, 데이터 시작 시즌(2016) 팀 → 리그 평균
    rows[f"prior_{col}"] = np.where(rows.promoted, promo[col], league_avg)


# ─────────────────────────────────────────────
# ⑥ 전체 파이프라인
# ─────────────────────────────────────────────
def build_features(df, train_end=TRAIN_END_SEASON, **kw):
    """
    train_end : 기준값·사전값을 계산할 마지막 시즌 (그 단계의 학습 끝 시즌)
    kw        : recent_n, boost, halflife 를 바꿔 실험할 때 사용
    """
    rows = add_stints(to_team_rows(df))

    # (a) 원본 xG의 경기 전 평균 — 상대 보정에 쓸 '상대의 평소 수준'
    base, promo = make_priors(rows, ["xgf", "xga"], train_end)
    for c in ["xgf", "xga"]:
        set_prior(rows, c, base, promo)
        rows[f"pre_{c}"] = apply_by_stint(rows, c, f"prior_{c}", **kw)

    # (b) 같은 경기의 상대팀 행에서 '상대의 경기 전 평균'을 가져옴
    opp = rows[["match_id", "team", "pre_xgf", "pre_xga"]].rename(
        columns={"team": "opp", "pre_xgf": "opp_pre_xgf", "pre_xga": "opp_pre_xga"})
    rows = rows.merge(opp, on=["match_id", "opp"], how="left")

    # (c) 경기별 상대 보정값 [주8]
    rows["adj_xgf"] = rows.xgf - rows.opp_pre_xga + base   # 상대가 평소 내주는 것보다 얼마나 더 만들었나
    rows["adj_xga"] = rows.xga - rows.opp_pre_xgf + base   # 상대가 평소 만드는 것보다 얼마나 더 내줬나

    # (d) 보정값의 경기 전 평균 = 최종 feature
    rows = rows.sort_values(["team", "date"]).reset_index(drop=True)
    _, promo_adj = make_priors(rows, ["adj_xgf", "adj_xga"], train_end)
    for c, name in [("adj_xgf", "att"), ("adj_xga", "dfn")]:
        set_prior(rows, c, base, promo_adj)
        rows[name] = apply_by_stint(rows, c, f"prior_{c}", **kw)

    # (e) 다시 경기 1행으로: 홈팀 값은 h_, 원정팀 값은 a_ 접두어
    keep = ["match_id", "att", "dfn"]
    h = rows[rows.is_home == 1][keep].rename(columns={"att": "h_att", "dfn": "h_dfn"})
    a = rows[rows.is_home == 0][keep].rename(columns={"att": "a_att", "dfn": "a_dfn"})
    out = df.merge(h, on="match_id").merge(a, on="match_id")
    out["d_att"] = out.h_att - out.a_att   # 로지스틱 회귀용 차이 feature
    out["d_dfn"] = out.h_dfn - out.a_dfn
    return out.sort_values("match_id").reset_index(drop=True), rows


# ─────────────────────────────────────────────
# ⑥-2 결장 보정 (step2 실험·step3 예측 공통) [주F]
# ─────────────────────────────────────────────
ABSENCE_COLS = ["h_att_share", "h_dfn_share", "a_att_share", "a_dfn_share"]


def apply_absences(feats, alpha=ABSENCE_ALPHA):
    """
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


# ─────────────────────────────────────────────
# ⑦ 누수 검사 [주9]
# ─────────────────────────────────────────────
def leakage_test(df, match_id):
    cols = ["h_att", "h_dfn", "a_att", "a_dfn"]
    f1, _ = build_features(df)
    df2 = df.copy()
    df2.loc[df2.match_id == match_id, ["xg1", "xg2"]] += 5.0   # 그 경기 xG를 터무니없이 바꿈
    f2, _ = build_features(df2)
    same_now = np.allclose(f1.loc[f1.match_id == match_id, cols], f2.loc[f2.match_id == match_id, cols])
    home = df.loc[df.match_id == match_id, "team1"].item()
    nxt = f1[(f1.match_id > match_id) & ((f1.team1 == home) | (f1.team2 == home))].match_id.min()
    changed_next = not np.allclose(f1.loc[f1.match_id == nxt, cols], f2.loc[f2.match_id == nxt, cols])
    print(f"그 경기 feature 그대로인가? {same_now}  /  다음 경기 feature는 바뀌었나? {changed_next}")


# ─────────────────────────────────────────────
# ⑧ 가중 방식 비교 [주E]  (scikit-learn 필요)
# ─────────────────────────────────────────────
COMPARE_TRAIN_END, COMPARE_TEST = 2023, 2024   # 설정 비교는 ② 분할(≤2023 학습 → 2024 채점)에서만 한다


def compare_weighting(df, settings):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import log_loss
    df = df[df.season <= COMPARE_TEST]                 # 채점 시즌 뒤(25/26 등)는 넣지 않는다
    for name, kw in settings.items():
        f, _ = build_features(df, train_end=COMPARE_TRAIN_END, **kw)
        f = f.dropna(subset=["result"])
        tr, te = f[f.season <= COMPARE_TRAIN_END], f[f.season == COMPARE_TEST]
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
        m.fit(tr[["d_att", "d_dfn"]], tr.result)
        print(f"{name:28s} log loss = {log_loss(te.result, m.predict_proba(te[['d_att', 'd_dfn']]), labels=[0, 1, 2]):.4f}")


if __name__ == "__main__":
    df = load_matches()
    feats, rows = build_features(df)

    print("결측 feature 개수:", feats[["h_att", "h_dfn", "a_att", "a_dfn"]].isna().sum().sum())

    ex = feats[(feats.team1 == "Arsenal") & (feats.team2 == "Manchester United") & (feats.season == 2022)]
    print(ex.assign(date=ex.date.dt.date)[["date", "team1", "team2", "h_att", "h_dfn", "a_att", "a_dfn", "d_att", "d_dfn"]].round(2).to_string(index=False))

    leakage_test(df, int(ex.match_id.iloc[0]))

    out = feats[["match_id", "date", "season", "team1", "team2", "score1", "score2", "result",
                 "h_att", "h_dfn", "a_att", "a_dfn", "d_att", "d_dfn"]]
    out.to_csv(os.path.join(DATA_DIR, "features_step1.csv"), index=False)
    print("저장 완료: features_step1.csv", out.shape)

    # 가중 방식 비교 (시간이 좀 걸려 기본은 끔. 실행하려면 RUN_COMPARE = True)
    RUN_COMPARE = False
    if RUN_COMPARE:
        compare_weighting(df, {
            "순수 EWMA 반감기10 (현재 설정)": dict(recent_n=0, boost=1.0, halflife=10),
            "최근5 ×2 + 반감기10":           dict(recent_n=5, boost=2.0, halflife=10),
            "최근5 ×3 + 반감기10":           dict(recent_n=5, boost=3.0, halflife=10),
        })
