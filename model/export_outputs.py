"""
모델 결과 파일 내보내기 (백엔드 A 작업용, 11-20 영훈과 합의)

  python model/export_outputs.py              → data/model/outputs/{ratings,simulation,performance}/{종류}_{시각}.json
  python model/export_outputs.py --stamp 20261120T010203Z

- 시각(UTC)은 같은 배치의 predictions.csv predicted_at과 같게 맞춘다 (없으면 지금 시각)
- 경기는 API-Football fixtureId, 팀은 {"apifootballId", "name"}으로만 가리킨다. 서버가 자기 matchId·팀 객체로 바꿔 준다
  (MODEL_SOURCE=rds면 경기 키가 처음부터 우리 DB matchId다. sources.py의 key·json_key)
- 모든 값은 서비스 모델(≤2025 학습)과 '경기 전' 피처로만 계산한다. 26/27 성적은 같은 방식으로 다시 계산한 재현 성적(basis: replay)
- 순서: step3_model.py --predict-only 뒤에 실행 → publish_outputs.py가 model-outputs 브랜치에 올린다
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd

import step3_model as s3
import evaluation as ev
import convert_apifootball as cv
from step1_adjusted_xg import load_matches, finalize_matches, DATA_DIR

SEASON = cv.CURRENT_SEASON
OUT_DIR = os.path.join(DATA_DIR, "outputs")
N_SIM = 10_000                 # 시즌 시뮬레이션 횟수
SIM_SEED = 42
TREND_POINTS = 11              # 팀 레이팅 추이: 최근 10경기 + 지금
FINISHED = {"FT", "AET", "PEN"}

# 공개 전 검증 기록 (docs/MODEL_GUIDE.md, docs/progress/2026-11-20-summary.md). 25/26은 봉인 시즌 최종 시험
WALK_FORWARD = [
    {"season": "2023/24", "model": 0.9256, "modelRps": 0.1889, "elo": 0.9289, "odds": 0.9093, "league": 1.0535,
     "leagueRps": 0.2337, "verdict": "Elo와 구분 안 됨 · 배당사가 확실히 좋음"},
    {"season": "2024/25", "model": 0.9641, "modelRps": 0.1957, "elo": 0.9820, "odds": 0.9706, "league": 1.0818,
     "leagueRps": 0.2355, "verdict": "Elo보다 확실히 좋음 · 배당사와 구분 안 됨"},
    {"season": "2025/26", "model": 1.0276, "modelRps": 0.2083, "elo": 1.0412, "odds": 1.0153, "league": 1.0851,
     "leagueRps": 0.2278, "verdict": "최종 시험(한 번만 채점) · Elo·배당사 모두 구분 안 됨"},
]

r4 = lambda x, n=4: None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


# ─────────────────────────────────────────────
# 입력: 이번 시즌 일정 (API-Football) + 지난 경기 기록
# ─────────────────────────────────────────────
def ref():
    """경기 키 (일정 표의 열, 결과 JSON 키): csv → fixture_id·fixtureId, rds → db_match_id·matchId"""
    from sources import get_source
    src = get_source()
    return src.key, src.json_key


def season_fixtures():
    """이번 시즌 경기 목록: 경기 키, 라운드, 팀(538 이름·API ID), 상태 (sources.py 3번 모양)"""
    from sources import get_source
    fx = get_source().season_fixtures()
    if fx.empty:
        raise ValueError(f"{SEASON} 시즌 일정이 없음 → collect_xg.py · convert_apifootball.py를 먼저 실행")
    if fx.duplicated(["team1", "team2"]).any():
        raise ValueError("같은 홈·원정 짝이 두 번 있음 (시즌 일정 확인)")
    return fx


def team_objects(fx):
    """538 이름 → {"apifootballId", "name"(API 이름)}"""
    pairs = pd.concat([fx[["team1", "home_api", "home_api_name"]].set_axis(["t", "id", "n"], axis=1),
                       fx[["team2", "away_api", "away_api_name"]].set_axis(["t", "id", "n"], axis=1)]).drop_duplicates("t")
    return {r.t: {"apifootballId": int(r.id), "name": r.n} for r in pairs.itertuples()}


# ─────────────────────────────────────────────
# '그 시점' 상태: 알려진 경기만으로 남은 모든 홈·원정 짝을 예측
# ─────────────────────────────────────────────
def state(hist, model, known_ids, teams, as_of):
    """
    known_ids: 반영할 이번 시즌 match_id (끝난 경기)
    반환: 남은 짝 예측 (index = (홈, 원정), 열 xg_home·xg_away·p_*·h_att… ) , 전체 피처
    한 시즌은 모든 홈·원정 짝이 한 번씩이므로, 남은 경기 = 아직 안 치른 짝
    남은 짝의 날짜 = 반영한 마지막 경기 다음 날 (as_of는 날짜에 쓰지 않는다).
      예전엔 as_of(오늘)였는데, 그러면 0라운드 상태(지난 시즌 마지막 경기 2026-05-24 뒤)가 12-11부터 200일을 넘어
      모든 팀이 새 구간이 되고 check_stints가 멈췄다 (k라운드 상태도 시즌이 흐르면 같은 문제). 영훈 재현 11-29
      피처는 경기 순서로만 계산하므로(날짜는 구간 판정·정렬에만 쓰임) 200일 안에서는 결과가 예전과 같다
    """
    cur = hist[hist.season == SEASON]
    known = hist[(hist.season < SEASON) | hist.match_id.isin(known_ids)]
    played = set(zip(cur[cur.match_id.isin(known_ids)].team1, cur[cur.match_id.isin(known_ids)].team2))
    rest = [(h, a) for h in teams for a in teams if h != a and (h, a) not in played]
    fx = pd.DataFrame(rest, columns=["team1", "team2"])
    after_known = pd.Timestamp(known.date.max()).normalize() + pd.Timedelta(days=1)   # 반영한 경기보다 늘 뒤
    fx["date"], fx["season"], fx["is_fixture"] = after_known, SEASON, True
    for c in ["xg1", "xg2", "score1", "score2", *s3.ABSENCE_COLS]:
        fx[c] = np.nan
    allm = pd.concat([known.drop(columns=["match_id", "result"]), fx], ignore_index=True)
    feats, _ = s3.assemble(finalize_matches(allm), s3.SERVICE_TRAIN_END)
    up = feats[feats.is_fixture.fillna(False).astype(bool)].copy()
    up["no_crowd"] = 0
    if len(up):
        lh, la = model.expected_goals(up)
        res = s3.summarize(lh, la)
        for c in ["team1", "team2", "h_att", "h_dfn", "a_att", "a_dfn", "h_elo", "a_elo"]:
            res[c] = up[c].values
        res = res.set_index(["team1", "team2"])
    else:
        res = pd.DataFrame()
    return res, feats


# ─────────────────────────────────────────────
# 팀 레이팅
# ─────────────────────────────────────────────
def ratings(now_res, feats, teams, tobj, as_of, model_json):
    done = feats[(feats.season == SEASON) & feats.result.notna()].sort_values("date")
    items = []
    for t in teams:
        trend = []
        for x in done.itertuples():
            side = "h" if x.team1 == t else "a" if x.team2 == t else None
            if side:
                trend.append({"date": x.date.date().isoformat(), "att": r4(getattr(x, f"{side}_att"), 3),
                              "dfn": r4(getattr(x, f"{side}_dfn"), 3), "elo": round(getattr(x, f"{side}_elo"))})
        # 지금 값 = 다음 경기 전 값 (남은 경기의 홈 쪽, 없으면 원정 쪽, 시즌이 끝났으면 마지막 경기 전 값)
        home = now_res[now_res.index.get_level_values(0) == t] if len(now_res) else now_res
        away = now_res[now_res.index.get_level_values(1) == t] if len(now_res) else now_res
        if len(home):
            att, dfn, elo = home.h_att.iloc[0], home.h_dfn.iloc[0], home.h_elo.iloc[0]
        elif len(away):
            att, dfn, elo = away.a_att.iloc[0], away.a_dfn.iloc[0], away.a_elo.iloc[0]
        else:
            att, dfn, elo = trend[-1]["att"], trend[-1]["dfn"], trend[-1]["elo"]
        trend.append({"date": as_of.date().isoformat(), "att": r4(att, 3), "dfn": r4(dfn, 3), "elo": round(elo)})
        items.append({"team": tobj[t], "att": r4(att, 3), "dfn": r4(dfn, 3), "elo": round(elo),
                      "trend": trend[-TREND_POINTS:]})
    for fld, low_is_good in [("elo", False), ("att", False), ("dfn", True)]:   # dfn은 낮을수록 좋은 수비
        for i, x in enumerate(sorted(items, key=lambda t: t[fld], reverse=not low_is_good)):
            x[fld + "Rank"] = i + 1
    items.sort(key=lambda t: t["eloRank"])
    return {"modelVersion": s3.MODEL_VERSION, "asOf": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items,
            "model": {"homeGoals": model_json["home_goals"], "awayGoals": model_json["away_goals"],
                      "maxGoals": model_json["max_goals"], "oddsMargin": model_json["odds_margin"]}}


# ─────────────────────────────────────────────
# 시즌 시뮬레이션
# ─────────────────────────────────────────────
def simulate(res, done, teams, rng, keep=False):
    """done: 반영한 끝난 경기. 반환: 현재 승점, 시뮬 승점(N×20), 순위(N×20), 경기별 결과 부호"""
    idx = {t: i for i, t in enumerate(teams)}
    pts, gd, gf = np.zeros(len(teams)), np.zeros(len(teams)), np.zeros(len(teams))
    for x in done.itertuples():
        a, b = idx[x.team1], idx[x.team2]
        gf[a] += x.score1; gf[b] += x.score2
        gd[a] += x.score1 - x.score2; gd[b] += x.score2 - x.score1
        pts[a] += 3 if x.score1 > x.score2 else 1 if x.score1 == x.score2 else 0
        pts[b] += 3 if x.score2 > x.score1 else 1 if x.score1 == x.score2 else 0
    P, G, F = (np.tile(v, (N_SIM, 1)) for v in (pts, gd, gf))
    signs = {}
    for (h, a), row in res.iterrows():
        gh, ga = rng.poisson(row.xg_home, N_SIM), rng.poisson(row.xg_away, N_SIM)
        i, j = idx[h], idx[a]
        P[:, i] += np.where(gh > ga, 3, np.where(gh == ga, 1, 0))
        P[:, j] += np.where(ga > gh, 3, np.where(gh == ga, 1, 0))
        G[:, i] += gh - ga; G[:, j] += ga - gh; F[:, i] += gh; F[:, j] += ga
        if keep:
            signs[(h, a)] = np.sign(gh - ga)
    key = P * 1e6 + G * 1e3 + F + rng.random(P.shape)          # 승점 → 득실차 → 다득점 → 무작위
    rank = (-key).argsort(1).argsort(1) + 1
    return pts, P, rank, signs


def simulation(hist, model, cur, fx, teams, tobj, as_of, after_round, now_res):
    idx = {t: i for i, t in enumerate(teams)}
    rng = np.random.default_rng(SIM_SEED)
    done = cur[cur.result.notna()]
    pts, P, rank, signs = simulate(now_res, done, teams, rng, keep=True)
    items = [{"team": tobj[t], "points": int(pts[idx[t]]), "expectedPoints": r4(P[:, idx[t]].mean(), 1),
              "title": r4((rank[:, idx[t]] == 1).mean()), "top4": r4((rank[:, idx[t]] <= 4).mean()),
              "relegation": r4((rank[:, idx[t]] >= 18).mean())} for t in teams]
    items.sort(key=lambda x: -x["expectedPoints"])

    # 라운드가 끝날 때마다의 우승 확률 (k라운드까지 결과만 아는 상태)
    trend = []
    for k in range(0, after_round + 1):
        ids = cur[cur.result.notna() & (cur["round"] <= k)].match_id
        res_k, _ = state(hist, model, set(ids), teams, as_of) if k < after_round else (now_res, None)
        dk = cur[cur.match_id.isin(ids)]
        _, _, rk, _ = simulate(res_k, dk, teams, np.random.default_rng(SIM_SEED))
        trend.append({"afterRound": k, "items": [{"team": tobj[t], "p": r4((rk[:, idx[t]] == 1).mean())} for t in teams]})

    # 가장 중요한 경기: 다음 라운드 경기 중 우승 확률 상위 3팀의 승패에 따라 우승 확률이 가장 크게 갈리는 경기
    top3 = [t for t in sorted(teams, key=lambda t: -(rank[:, idx[t]] == 1).mean())[:3]]
    nxt = fx[(fx["round"] == after_round + 1) & ~fx.status.isin(FINISHED)]
    best = None
    key, jkey = ref()
    for x in nxt.itertuples():
        o = signs.get((x.team1, x.team2))
        if o is None:
            continue
        for side, t in ((1, x.team1), (-1, x.team2)):
            if t not in top3:
                continue
            won, lost = o == side, o == -side
            pw, pl = (rank[won, idx[t]] == 1).mean(), (rank[lost, idx[t]] == 1).mean()
            if best is None or pw - pl > best["swing"]:
                best = {jkey: int(getattr(x, key)), "team": tobj[t], "base": r4((rank[:, idx[t]] == 1).mean()),
                        "ifWin": r4(pw), "ifLose": r4(pl), "swing": pw - pl}
    if best:
        best["swing"] = r4(best["swing"])
    return {"modelVersion": s3.MODEL_VERSION, "asOf": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "afterRound": after_round,
            "simulations": N_SIM, "remaining": int(len(now_res)), "items": items, "titleTrend": trend, "keyMatch": best}


# ─────────────────────────────────────────────
# 모델 성적 (26/27 끝난 경기, 경기 전 피처로 다시 계산한 재현 성적)
# ─────────────────────────────────────────────
def performance(hist, model, feats, cur, as_of, after_round):
    done = cur[cur.result.notna()].sort_values(["date", "team1"])
    if done.empty:
        return {"modelVersion": s3.MODEL_VERSION, "asOf": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "basis": "replay",
                "season": SEASON, "matchCount": 0, "walkForward": WALK_FORWARD}
    f = feats[(feats.season == SEASON) & feats.result.notna()].set_index(["team1", "team2"])
    f = f.loc[list(zip(done.team1, done.team2))].copy()
    f["no_crowd"] = 0
    lh, la = model.expected_goals(f)
    s = s3.summarize(lh, la)
    PM = s[["p_home", "p_draw", "p_away"]].to_numpy()
    PM = PM / PM.sum(1, keepdims=True)
    Y = done.result.astype(int).to_numpy()
    from sources import get_source            # Elo 사전 계산 결과(2011~2015): csv면 E0_*.csv, rds면 fduk_results
    PE = ev.elo_baseline_probs(hist, get_source().elo_warmup(), s3.SERVICE_TRAIN_END, done.match_id.tolist(),
                               coefs=model.elo_baseline)       # model.json 계수 (학습 없음)
    ev.check_probs(PM, "모델 성적"); ev.check_probs(PE, "Elo 기준선")
    lm, le = ev.match_losses(PM, Y), ev.match_losses(PE, Y)
    bs = ev.paired_bootstrap(le, lm)
    hits = PM.argmax(1) == Y
    rounds = done["round"].to_numpy()
    cum = [{"round": int(k), "model": r4(lm[rounds <= k].mean()), "elo": r4(le[rounds <= k].mean())}
           for k in sorted(set(rounds)) if (rounds <= k).any()]
    cal = []
    flatP, flatY = PM.ravel(), np.eye(3)[Y].ravel()
    for lo in np.arange(0, 1, 0.1):
        sel = (flatP >= lo) & (flatP < lo + 0.1)
        if sel.sum():
            cal.append({"from": r4(lo, 1), "to": r4(lo + 0.1, 1), "n": int(sel.sum()),
                        "predicted": r4(flatP[sel].mean()), "actual": r4(flatY[sel].mean())})
    by_round = {}
    key, jkey = ref()
    for i, x in enumerate(done.itertuples()):
        by_round.setdefault(int(x.round), []).append({
            jkey: int(getattr(x, key)), "hit": bool(hits[i]), "pActual": r4(PM[i, Y[i]]),
            "xgReal": [r4(x.xg1, 2), r4(x.xg2, 2)], "lossModel": r4(lm[i]), "lossElo": r4(le[i])})
    return {
        "modelVersion": s3.MODEL_VERSION, "asOf": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "basis": "replay",
        "season": SEASON, "matchCount": int(len(done)), "throughRound": after_round,
        "accuracy": r4(hits.mean()), "hits": int(hits.sum()),
        "logLoss": {"model": r4(lm.mean()), "elo": r4(le.mean()), "odds": None},
        "bootstrap": {"diff": r4(bs["diff"]), "lo": r4(bs["lo"]), "hi": r4(bs["hi"]), "significant": bool(bs["significant"])},
        "cumulative": cum, "calibration": cal, "walkForward": WALK_FORWARD,
        "rounds": {str(k): {"matches": v, "hits": sum(e["hit"] for e in v), "upsets": sum(e["pActual"] < 0.3 for e in v),
                            "logLoss": r4(np.mean([e["lossModel"] for e in v])), "logLossElo": r4(np.mean([e["lossElo"] for e in v]))}
                   for k, v in sorted(by_round.items())},
    }


# ─────────────────────────────────────────────
STAMP_MAX_AGE = pd.Timedelta(hours=1)   # 이보다 오래된 predictions.csv는 이번 배치 것이 아니다 (예정 경기가 없던 날 등)


def batch_stamp():
    """같은 배치의 predictions.csv 계산 시각. 없거나 오래됐으면 지금 시각"""
    now = pd.Timestamp.now(tz="UTC").floor("s")
    p = os.path.join(DATA_DIR, "predictions.csv")
    if os.path.exists(p):
        at = pd.read_csv(p, usecols=["predicted_at"]).predicted_at
        if len(at) and now - pd.Timestamp(at.iloc[0]) <= STAMP_MAX_AGE:
            return pd.Timestamp(at.iloc[0])
    print("[내보내기] 이번 배치의 predictions.csv가 없음 → 지금 시각을 씀")
    return now


def main(stamp=None):
    t0 = time.time()
    as_of = pd.Timestamp(stamp) if stamp else batch_stamp()
    as_of = as_of.tz_convert("UTC") if as_of.tzinfo else as_of.tz_localize("UTC")
    tag = as_of.strftime("%Y%m%dT%H%M%SZ")
    hist = load_matches()
    fx = season_fixtures()
    cur = hist[hist.season == SEASON].merge(fx, on=["team1", "team2"], how="left", validate="1:1")
    key, _ = ref()
    miss = cur[cur.result.notna() & cur[key].isna()]
    if len(miss):
        raise ValueError(f"끝난 경기 {len(miss)}개를 시즌 일정에서 못 찾음: {miss[['date', 'team1', 'team2']].values.tolist()}")
    teams = sorted(set(fx.team1) | set(fx.team2))
    if len(teams) != 20:
        raise ValueError(f"이번 시즌 팀 수가 20이 아님: {len(teams)}")
    tobj = team_objects(fx)
    # 끝난 라운드 = 1라운드부터 연속으로 모든 경기가 끝난 마지막 라운드 (연기 경기가 있으면 그 라운드 전까지)
    after_round = 0
    for k in sorted(fx["round"].dropna().unique()):
        ids = set(fx[fx["round"] == k][key])
        if ids <= set(cur[cur.result.notna()][key]):
            after_round = int(k)
        else:
            break

    model = s3.load_service_model()            # model.json 계수만 읽는다 (매일 다시 학습하지 않음, numpy·pandas만)
    with open(s3.MODEL_FILE, encoding="utf-8") as fp:
        model_json = json.load(fp)
    now_res, feats = state(hist, model, set(cur[cur.result.notna()].match_id), teams, as_of)

    out = {"ratings": ratings(now_res, feats, teams, tobj, as_of, model_json),
           "simulation": simulation(hist, model, cur, fx, teams, tobj, as_of, after_round, now_res),
           "performance": performance(hist, model, feats, cur, as_of, after_round)}
    for kind, body in out.items():
        d = os.path.join(OUT_DIR, kind)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{kind}_{tag}.json")
        with open(path, "w", encoding="utf-8", newline="\n") as fp:     # 윈도우에서도 LF
            json.dump(body, fp, ensure_ascii=False, indent=1)
        print(f"[저장] {os.path.relpath(path, DATA_DIR)}")
    perf = out["performance"]
    top = sorted(out["simulation"]["items"], key=lambda x: -x["title"])[:3]
    print(f"[요약] {after_round}라운드까지 · 26/27 {perf['matchCount']}경기 재현 log loss {perf.get('logLoss', {}).get('model')} "
          f"(Elo {perf.get('logLoss', {}).get('elo')}) · 우승 확률 " + ", ".join(f"{x['team']['name']} {x['title']:.0%}" for x in top)
          + f" · {time.time() - t0:.0f}초")
    return tag


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="모델 결과 파일(ratings·simulation·performance) 내보내기")
    ap.add_argument("--stamp", help="계산 시각 UTC (예: 20261120T010203Z). 없으면 predictions.csv의 predicted_at")
    a = ap.parse_args()
    main(a.stamp)
