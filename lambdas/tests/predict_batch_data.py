"""예측 배치(9-b) 합성 입력: 팀원 모델의 검사를 모두 통과하는 실제 크기 데이터를 만든다 (data/·네트워크 없이).

- 538 엑셀(2016~2022, 시트 'EPL 경기')과 API-Football CSV(2023~CURRENT_SEASON-1)를 폴더에 쓴다
- 테스트 DB에 이번 시즌(CURRENT_SEASON) 380경기(matches) + 끝난 경기 xG(match_stats) + fduk_results 2011~2015를 넣는다
모델 검사: 시즌마다 20팀·380경기, 승격·강등 3팀(stint·Elo 초기화 검사), 팀 이름은 538 표기, 이번 시즌 팀은 V2 20팀
(teams.apifootball_id → sources.APIFOOTBALL_TEAMS → convert_apifootball.TEAM_MAP), fduk 이름은 step3.FD_TEAM_MAP.

날짜는 실제 지금(UTC) 기준이다: 이번 시즌 14라운드까지 끝남(마지막이 5일 전), 15라운드가 2일 뒤, 16라운드가 9일 뒤
(예정 경기 14일 창 안 20경기, 창 경계 근처엔 경기 없음). 시즌은 38라운드 × 7일, 여름 휴식 SUMMER_DAYS(89일, 25/26 끝
5-24 → 26/27 개막 8-21과 같음). 그래서 오늘과 지난 시즌 마지막 경기의 간격이 185일로 실제 11월 말과 비슷하다
(팀원 수정 9f664e4 전에는 export_outputs의 0라운드 상태가 남은 짝을 오늘 날짜에 두어, 이 간격이 200일을 넘으면 팀원
check_stints가 멈췄다: 실제 데이터에서는 2026-12-11부터). 그 간격은 96일(이번 시즌 개막 → 오늘) + 여름 휴식이라, build의
summer_days로 바꿀 수 있다(105면 201일 = 12-11 상황, test_predict_batch_gap.py).
팀원 predict_only가 predicted_at을 실제 지금으로 쓰므로 시간을 고정할 수 없어서다. 그래서 지금이 이번 시즌 기간
(적재의 season_of: 7월~다음 해 6월) 안이어야 한다. 밖이면 모델의 CURRENT_SEASON을 먼저 올려야 한다는 오류로 멈춘다.
existing=True면 이미 있는 이번 시즌 경기(dev-seed 등)의 홈·원정 짝은 두고 나머지 짝만 채운다.
"""

from datetime import datetime, time, timedelta, timezone

import numpy as np
import pandas as pd

import fduk_history_data
from load_to_rds.base import season_of
from tools import model_ref

FIRST_538, LAST_538 = 2016, 2022
WARMUP = (2011, 2015)
FINISHED_ROUNDS = 14
KICKOFF = time(15, 0)
MATCH_ID_BASE = 800000
EXTRA_538 = ["Burnley", "Wolverhampton", "West Ham United", "Leicester City", "Southampton", "Watford",
             "Norwich City", "Sheffield United", "Luton Town", "West Bromwich Albion", "Stoke City", "Swansea City",
             "Middlesbrough", "Cardiff City", "Huddersfield Town"]
SUMMER_DAYS = 89                                  # build의 summer_days 기본값
NO_XG_INDEX = 25                                  # 이번 시즌 끝난 경기 하나는 match_stats가 없다 (xG 결측 경로)


def model_modules():
    return (model_ref.load_module("convert_apifootball"), model_ref.load_module("sources"),
            model_ref.load_module("step3_model"))


def leagues(current_teams, pool, first, last, rng):
    """시즌 → 20팀 집합. 마지막 시즌(last)이 current_teams이고, 앞 시즌마다 3팀이 바뀐다(뒤에서부터 만든다)."""
    out = {last: set(current_teams)}
    for season in range(last - 1, first - 1, -1):
        later = out[season + 1]
        promoted = set(rng.choice(sorted(later), 3, replace=False))
        relegated = set(rng.choice(sorted(set(pool) - later), 3, replace=False))
        out[season] = (later - promoted) | relegated
    return out


def strengths(names, rng):
    return {n: (rng.normal(0, 0.18), rng.normal(0, 0.15)) for n in sorted(names)}


def play(home, away, power, rng):
    (ah, dh), (aa, da) = power[home], power[away]
    xg1 = round(float(1.45 * np.exp(ah - da)), 2)
    xg2 = round(float(1.15 * np.exp(aa - dh)), 2)
    return xg1, xg2, int(rng.poisson(xg1)), int(rng.poisson(xg2))


def schedule(teams, season_start, seed):
    """[(라운드, 킥오프 UTC, 홈, 원정)] 380경기 (fduk_history_data.round_robin, 라운드마다 7일)."""
    import random
    rounds = fduk_history_data.round_robin(sorted(teams), random.Random(seed))
    return [(r + 1, datetime.combine(season_start + timedelta(weeks=r), KICKOFF, timezone.utc), h, a)
            for r, rnd in enumerate(rounds) for h, a in rnd]


def bulk_insert(con, table, columns, rows, casts):
    if not rows:
        return
    cols = list(zip(*rows))
    params = {f"c{i}": list(c) for i, c in enumerate(cols)}
    select = ", ".join(f"CAST(:c{i} AS {t}[])" for i, t in enumerate(casts))
    con.run(f"INSERT INTO {table} ({', '.join(columns)}) SELECT * FROM unnest({select})", **params)


def build(con, out_dir, now=None, existing=False, seed=7, summer_days=SUMMER_DAYS):
    """입력 파일 두 개를 out_dir에 쓰고 DB에 이번 시즌·fduk를 넣는다. 만든 것의 요약(dict)을 돌려준다.
    summer_days: 시즌 사이 여름 휴식(일). 0라운드 상태의 간격 = 7 × FINISHED_ROUNDS − 2 + summer_days (모듈 설명)."""
    season_days = 7 * 37 + summer_days                              # 한 시즌 시작에서 다음 시즌 시작까지
    cv, sources, s3 = model_modules()
    current = cv.CURRENT_SEASON
    now = now or datetime.now(timezone.utc)
    today = now.date()
    start = today - timedelta(days=7 * FINISHED_ROUNDS - 2)          # 15라운드 = today + 2일
    soon = [datetime.combine(start + timedelta(weeks=r), KICKOFF, timezone.utc) for r in (FINISHED_ROUNDS,
                                                                                          FINISHED_ROUNDS + 1)]
    if {season_of([k]) for k in soon} != {current} or season_of([datetime.combine(start, KICKOFF, timezone.utc)]) != current:
        raise AssertionError(f"지금({today})이 model CURRENT_SEASON {current} 시즌 기간 밖: 합성 시즌이 적재의 시즌과 "
                             "어긋난다. 팀원 모델의 CURRENT_SEASON을 먼저 올린다")
    rng = np.random.default_rng(seed)

    teams = {api: tid for tid, api in con.run("SELECT team_id, apifootball_id FROM teams WHERE apifootball_id IS NOT NULL")}
    name_of = {tid: cv.TEAM_MAP[sources.APIFOOTBALL_TEAMS[api]] for api, tid in teams.items()}
    assert len(name_of) == 20, name_of
    by_name = {n: tid for tid, n in name_of.items()}
    current_names = set(name_of.values())
    league = leagues(current_names, current_names | set(EXTRA_538), FIRST_538, current, rng)
    power = strengths(set().union(*league.values()), rng)

    def season_start(season):
        return start - timedelta(days=season_days * (current - season))

    hist = []
    for season in range(FIRST_538, current):
        for _, kickoff, h, a in schedule(league[season], season_start(season), seed + season):
            xg1, xg2, s1, s2 = play(h, a, power, rng)
            hist.append({"date": kickoff.date().isoformat(), "season": season, "team1": h, "team2": a,
                         "xg1": xg1, "xg2": xg2, "score1": s1, "score2": s2})
    hist = pd.DataFrame(hist)
    out_dir.mkdir(parents=True, exist_ok=True)
    old = hist[hist.season <= LAST_538].assign(date=lambda d: pd.to_datetime(d.date))
    old.to_excel(out_dir / "EPL_xG_538_2016-2023.xlsx", sheet_name="EPL 경기", index=False)
    hist[hist.season > LAST_538].to_csv(out_dir / "apifootball_matches.csv", index=False)

    taken = set()
    if existing:
        taken = {(h, a) for h, a in con.run("SELECT home_team_id, away_team_id FROM matches WHERE season = :s",
                                            s=current)}
    matches, stats = [], []
    finished = upcoming = 0
    for i, (rnd, kickoff, h, a) in enumerate(schedule(current_names, start, seed + current)):
        home, away = by_name[h], by_name[a]
        if (home, away) in taken:
            continue
        match_id = MATCH_ID_BASE + i
        if rnd <= FINISHED_ROUNDS:
            xg1, xg2, s1, s2 = play(h, a, power, rng)
            matches.append((match_id, current, rnd, kickoff, home, away, "FINISHED", s1, s2))
            if i != NO_XG_INDEX:
                stats.append((match_id, f'[{{"type": "expected_goals", "value": "{xg1:.2f}"}}]',
                              f'[{{"type": "expected_goals", "value": {xg2}}}]', now))
            finished += 1
        else:
            matches.append((match_id, current, rnd, kickoff, home, away, "TIMED", None, None))
            upcoming += kickoff <= now + timedelta(days=cv.UPCOMING_DAYS)
    bulk_insert(con, "matches", ["match_id", "season", "matchday", "kickoff_at", "home_team_id", "away_team_id", "status",
                                 "home_score", "away_score"], matches,
                ["integer", "smallint", "smallint", "timestamptz", "integer", "integer", "varchar", "smallint", "smallint"])
    bulk_insert(con, "match_stats", ["match_id", "home_stats", "away_stats", "fetched_at"], stats,
                ["integer", "jsonb", "jsonb", "timestamptz"])

    fd_names = sorted(s3.FD_TEAM_MAP)
    fd_league = leagues(set(fd_names[:20]), fd_names, WARMUP[0], WARMUP[1], rng)
    fd_power = strengths(fd_names, rng)
    fduk = []
    for season in range(WARMUP[0], WARMUP[1] + 1):
        for _, kickoff, h, a in schedule(fd_league[season], season_start(season), seed + season):
            _, _, s1, s2 = play(h, a, fd_power, rng)
            fduk.append((season, kickoff.date(), h, a, s1, s2))
    bulk_insert(con, "fduk_results", ["season", "match_date", "home_name", "away_name", "home_score", "away_score"],
                fduk, ["smallint", "date", "varchar", "varchar", "smallint", "smallint"])
    return {"season": current, "finished": finished, "upcoming": upcoming, "history": len(hist),
            "fduk": len(fduk), "start": start.isoformat()}
