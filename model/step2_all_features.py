"""
[보관용] 최종 모델은 step3_model.py. 이 파일은 피처 실험 기록으로만 남겨 둔다.
  - 여기서 시험한 홈 이점·일정·동기부여는 검증에서 성능이 나빠져 step3에 넣지 않았다
  - 사전값은 아직 TRAIN_END_SEASON(고정값)을 쓴다. 다시 실험하려면 step3처럼 학습 끝 시즌을 인자로 넘겨야 한다

2~4단계: 홈 이점 → 결장·라인업 → 상황 변수를 1단계(상대 보정 xG) 위에 쌓고 모델 학습
--------------------------------------------------------------------------
우선순위(사용자 설정): ① 상대 보정 xG  ② 홈 이점  ③ 결장·라인업  ④ 상황 변수
각 요소의 '가중치'는 사람이 정하지 않고 로지스틱 회귀가 데이터로 학습한다. [주1]
"""
import os
import numpy as np
import pandas as pd

from step1_adjusted_xg import (load_matches, build_features, apply_by_stint,
                               TRAIN_END_SEASON, DATA_DIR)
import step3_model as step3      # 결장 보정 상수·계산은 step3 하나로 관리
from step3_model import ABSENCE_ALPHA, ABSENCE_COLS

# ─────────────────────────────────────────────
# 설정값
# ─────────────────────────────────────────────
HOME_EDGE_PRIOR_WEIGHT = 15     # [주2] 팀별 홈 이점은 노이즈가 커서 사전값(리그 평균)을 강하게 믿음
NO_CROWD_START = "2020-06-17"   # [주3] 코로나 무관중 기간
NO_CROWD_END = "2021-05-18"
REST_CLIP = (3, 14)             # 휴식일은 3~14일로 자름 (시즌 첫 경기의 수십 일 공백 등 제거)
ABSENCE_FILE = os.path.join(DATA_DIR, "absences.csv")   # [주4] 결장 정보 파일 (없으면 결장 보정 생략)
# [주5] 결장 보정 비율 ABSENCE_ALPHA와 계산식은 step3_model.apply_absences 하나로 관리
EXTRA_FILE = os.path.join(DATA_DIR, "extra_features.csv")  # [주6] 날씨·심판 등 외부 feature 파일 (없으면 생략)


# ═════════════════════════════════════════════
# ② 홈 이점
# ═════════════════════════════════════════════
def add_home_features(feats, rows):
    """
    (a) 리그 전체 홈 이점 → 모델 절편이 자동으로 학습 (별도 feature 불필요)
    (b) 무관중 여부      → 무관중이면 홈 이점이 줄어드는 효과를 학습
    (c) 팀별 홈 이점     → 이 팀이 홈에서 유독 강한지 (리그 평균 대비)
    """
    feats["no_crowd"] = feats.date.between(NO_CROWD_START, NO_CROWD_END, inclusive="left").astype(int)

    # 팀의 경기별 '순 경기력' = 보정 xG득점 − 보정 xG실점
    rows = rows.copy()
    rows["perf"] = rows.adj_xgf - rows.adj_xga
    rows["perf_home"] = rows.perf.where(rows.is_home == 1)   # 홈 경기만 값, 나머지 NaN
    rows["perf_away"] = rows.perf.where(rows.is_home == 0)   # 원정 경기만 값

    train = rows[rows.season <= TRAIN_END_SEASON]
    for side in ["home", "away"]:
        rows[f"prior_{side}"] = train[f"perf_{side}"].mean()   # 리그 평균 홈/원정 경기력
        rows[f"pre_perf_{side}"] = apply_by_stint(              # [주7] NaN은 건너뛰므로 홈/원정만 따로 평균
            rows, f"perf_{side}", f"prior_{side}", prior_weight=HOME_EDGE_PRIOR_WEIGHT)

    league_edge = rows.prior_home.iloc[0] - rows.prior_away.iloc[0]
    rows["home_edge"] = (rows.pre_perf_home - rows.pre_perf_away) - league_edge   # 리그 평균 대비 추가 홈 이점

    h = rows[rows.is_home == 1][["match_id", "home_edge"]].rename(columns={"home_edge": "h_home_edge"})
    feats = feats.merge(h, on="match_id", how="left")
    print(f"[홈 이점] 리그 평균 홈−원정 순 xG 차이: {league_edge:.2f}")
    return feats


# ═════════════════════════════════════════════
# ③ 결장·라인업 (예측 시점 보정)
# ═════════════════════════════════════════════
def apply_absences(feats, path=ABSENCE_FILE, alpha=ABSENCE_ALPHA):
    """
    absences.csv 형식 (경기마다 필요한 팀만 적으면 됨)
      match_id, side, att_share, dfn_share
      2540,     home, 0.25,      0.00     ← 홈팀 공격 xG+xA의 25%를 담당하던 선수 결장
    att_share : 결장 선수들이 팀 공격 기여(xG+xA)에서 차지하던 비중 (0~1)
    dfn_share : 결장 선수들이 수비에서 차지하던 비중 (예: 주전 CB 출전시간 비중 × 추정 기여)
    이 파일을 h_/a_ 비중 열로 바꾼 뒤 step3의 apply_absences로 계산한다.
    """
    if not os.path.exists(path):
        print("[결장] absences.csv 없음 → 보정 생략")
        return feats
    ab = pd.read_csv(path)
    wide = ab.assign(p=ab.side.map({"home": "h", "away": "a"})).pivot_table(
        index="match_id", columns="p", values=["att_share", "dfn_share"], aggfunc="sum")
    wide.columns = [f"{p}_{v}" for v, p in wide.columns]           # 예: ("att_share", "h") → h_att_share
    feats = feats.merge(wide.reset_index(), on="match_id", how="left")
    feats = step3.apply_absences(feats, alpha=alpha)
    feats = feats.drop(columns=[c for c in ABSENCE_COLS if c in feats.columns])
    print(f"[결장] {len(ab)}건 반영 (alpha={alpha})")
    return feats


# ═════════════════════════════════════════════
# ④ 상황 변수
# ═════════════════════════════════════════════
def add_schedule(feats, rows):
    """일정: 휴식일, 최근 14일 경기 수 (EPL 경기만 기준) [주8]"""
    r = rows.sort_values(["team", "date"]).copy()
    r["rest"] = r.groupby("team").date.diff().dt.days.clip(*REST_CLIP).fillna(REST_CLIP[1])
    r["games14"] = r.groupby("team").apply(
        lambda g: pd.Series([((g.date < d) & (g.date >= d - pd.Timedelta(days=14))).sum() for d in g.date],
                            index=g.index)).reset_index(level=0, drop=True)
    for side, p in [(1, "h"), (0, "a")]:
        part = r[r.is_home == side][["match_id", "rest", "games14"]]
        feats = feats.merge(part.rename(columns={"rest": f"{p}_rest", "games14": f"{p}_games14"}),
                            on="match_id", how="left")
    feats["d_rest"] = feats.h_rest - feats.a_rest
    feats["d_games14"] = feats.h_games14 - feats.a_games14
    return feats


def add_motivation(feats):
    """
    동기부여: 경기 전 순위표 기준으로 '아직 걸린 게 있는 팀'이면 1, 아니면 0 [주9]
    걸린 것 = 우승선(1·2위 사이), 챔스선(4·5위), 강등선(17·18위) 중
              남은 경기로 뒤집을 수 있거나 뒤집힐 수 있는 선이 하나라도 있음
    """
    mot = {}
    for season, sdf in feats.groupby("season"):
        teams = pd.unique(sdf[["team1", "team2"]].values.ravel())
        pts = dict.fromkeys(teams, 0); played = dict.fromkeys(teams, 0)
        for date, day in sdf.sort_values("date").groupby("date"):
            # (1) 경기 전 순위표로 동기 계산 — 같은 날 다른 경기 결과는 아직 반영 안 함
            table = sorted(teams, key=lambda t: -pts[t])
            P = [pts[t] for t in table]
            for r in day.itertuples():
                for team, key in [(r.team1, "h"), (r.team2, "a")]:
                    rem = 38 - played[team]
                    reach = 3 * rem                                   # 남은 경기로 벌 수 있는 최대 승점
                    alive = False
                    for upper in [0, 3, 16]:                          # 선 위쪽 순위(0=1위, 3=4위, 16=17위)
                        above, below = P[upper], P[upper + 1]
                        if pts[team] >= above:                        # 선 위에 있음 → 지켜야 할 게 있나
                            alive |= (pts[team] - below) <= reach
                        else:                                         # 선 아래 → 올라갈 수 있나
                            alive |= (above - pts[team]) <= reach
                    mot[(r.match_id, key)] = int(alive)
            # (2) 그날 경기가 모두 끝난 뒤 순위표 갱신
            for r in day.itertuples():
                played[r.team1] += 1; played[r.team2] += 1
                if r.score1 > r.score2: pts[r.team1] += 3
                elif r.score1 < r.score2: pts[r.team2] += 3
                else: pts[r.team1] += 1; pts[r.team2] += 1
    feats["h_motivation"] = [mot[(m, "h")] for m in feats.match_id]
    feats["a_motivation"] = [mot[(m, "a")] for m in feats.match_id]
    feats["d_motivation"] = feats.h_motivation - feats.a_motivation
    return feats


def add_extra(feats, path=EXTRA_FILE):
    """날씨·심판 등: match_id + 숫자 열로 된 파일이 있으면 자동으로 붙임 [주6]"""
    if not os.path.exists(path):
        print("[외부 feature] extra_features.csv 없음 → 생략")
        return feats, []
    ex = pd.read_csv(path)
    cols = [c for c in ex.columns if c != "match_id"]
    print(f"[외부 feature] {cols} 추가")
    return feats.merge(ex, on="match_id", how="left"), cols


# ═════════════════════════════════════════════
# 학습 & 평가: 우선순위대로 하나씩 쌓으면서 효과 확인
# ═════════════════════════════════════════════
def evaluate(feats, groups):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import log_loss, accuracy_score

    data = feats.dropna(subset=["xg1"])
    cols, model = [], None
    print("\n[우선순위대로 feature를 쌓을 때 성능] walk-forward 2019~2022")
    for name, g in groups:
        cols = cols + g
        P, Y = [], []
        for vs in [2019, 2020, 2021, 2022]:
            tr, te = data[data.season < vs], data[data.season == vs]
            model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000))
            model.fit(tr[cols].fillna(0), tr.result)
            P.append(model.predict_proba(te[cols].fillna(0))); Y.append(te.result.values)
        P, Y = np.vstack(P), np.concatenate(Y)
        print(f"  + {name:20s} log loss {log_loss(Y, P):.4f}   정확도 {accuracy_score(Y, P.argmax(1)):.3f}")

    # 최종 모델의 학습된 가중치 (표준화 계수 → feature끼리 크기 비교 가능) [주10]
    coef = pd.DataFrame(model[-1].coef_.T, index=cols, columns=["홈승", "무", "원정승"])
    coef.loc["(절편 = 리그 홈 이점)"] = model[-1].intercept_
    print("\n[학습된 가중치 — 표준화 계수, 마지막 학습(2016~2021)]")
    print(coef.round(3).to_string())
    return model, cols


if __name__ == "__main__":
    df = load_matches()
    feats, rows = build_features(df)                 # ① 상대 보정 xG (1단계)
    feats = add_home_features(feats, rows)           # ② 홈 이점
    feats = apply_absences(feats)                    # ③ 결장·라인업
    feats = add_schedule(feats, rows)                # ④-1 일정
    feats = add_motivation(feats)                    # ④-2 동기부여
    feats, extra_cols = add_extra(feats)             # ④-3 날씨·심판 등 (파일이 있을 때만)

    groups = [("① 상대 보정 xG", ["d_att", "d_dfn"]),
              ("② 홈 이점", ["h_home_edge", "no_crowd"]),
              ("④ 일정", ["d_rest", "d_games14"]),
              ("④ 동기부여", ["d_motivation"])]
    if extra_cols:
        groups.append(("④ 날씨·심판 등", extra_cols))
    evaluate(feats, groups)

    feats.to_csv(os.path.join(DATA_DIR, "features_step2.csv"), index=False)
    pd.DataFrame(columns=["match_id", "side", "att_share", "dfn_share"]).to_csv(
        os.path.join(DATA_DIR, "absences_template.csv"), index=False)
    print("\n저장 완료: features_step2.csv, absences_template.csv")
