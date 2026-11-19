"""실데이터 대조: 같은 입력을 model/evaluation.py의 elo_baseline_probs와 우리 구현(load_to_rds/elo.py)에 넣어 비교한다.

    lambdas\\.venv\\Scripts\\python.exe lambdas\\tools\\compare_elo_baseline.py

로컬 DB만 읽는다(네트워크·쓰기 없음, 결과는 화면에만). 입력은 Lambda와 같은 함수(elo_baseline.read_inputs)로 읽은
경기 목록 하나: 2011~2025는 fduk_results, 이번 시즌은 matches.
    A. 경기 전 Elo 차이: warmup 없이 2011~이번 시즌 전부를 history로 넣고(첫 시즌부터 같은 알고리즘) 모든 경기의 차이를
       비교한다. 기준: 2011/12~2025/26 최대 오차 1e-9 (이번 시즌은 참고로 함께 출력)
    B. 계수와 확률: 서비스와 같은 호출(warmup 2011~2015, history 2016~이번 시즌, train_end 2025)로 학습된 계수 vs 커밋된
       JSON 계수, 남은 예정 경기의 predict_proba vs 우리 softmax(1e-9), vs DB에 저장된 4자리 값(5e-5 + 1e-12 이하)
    C. 이번 시즌 승격팀의 시즌 시작 Elo(서로 같아야 한다)
하나라도 기준을 넘으면 종료 코드 1.
"""

import sys
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from common import db  # noqa: E402
from load_to_rds import elo, elo_baseline  # noqa: E402
from run_local import REPO_ROOT, load_dotenv  # noqa: E402
from tools import model_ref  # noqa: E402
from tools.train_elo_baseline import ELO_SETTINGS, FIRST_SEASON, TRAIN_END, WARMUP_LAST, ordered_ids  # noqa: E402

TOL = 1e-9
# 4자리 반올림의 최대 오차는 정확히 5e-5다. float 계산의 끝자리 때문에 그 경계를 넘지 않게 아주 작은 여유를 두고
# '이하'로 비교한다 (11-19 실측 4.999e-05)
DB_TOL = 5e-5 + 1e-12


def compare_diffs(games, evaluation):
    ids = ordered_ids(games)
    _, model = model_ref.run_elo_baseline_probs(evaluation, model_ref.frames(games, ids), None, TRAIN_END,
                                                [ids[g.game_id] for g in games])
    ours = elo.run_elo(games, **ELO_SETTINGS).diff
    per_season = {}
    for g, d in zip(games, model.proba_X["diff"].to_numpy()):
        n, worst = per_season.get(g.season, (0, 0.0))
        per_season[g.season] = (n + 1, max(worst, abs(ours[g.game_id] - float(d))))
    return per_season


def compare_probs(games, open_ids, evaluation, coef, stored):
    ids = ordered_ids(games)
    warm = [g for g in games if g.season <= WARMUP_LAST]
    hist = [g for g in games if g.season > WARMUP_LAST]
    targets = [g for g in hist if g.game_id in set(open_ids)]
    probs, model = model_ref.run_elo_baseline_probs(evaluation, model_ref.frames(hist, ids),
                                                    model_ref.frames(warm, ids), TRAIN_END,
                                                    [ids[g.game_id] for g in targets])
    coef_error = max([abs(a - float(b)) for a, b in zip(coef.intercept, model.intercept_)] +
                     [abs(a - float(b)) for a, b in zip(coef.coef, model.coef_[:, 0])])
    diff = elo.run_elo(games, **ELO_SETTINGS).diff
    prob_error, db_error, db_rows = 0.0, 0.0, 0
    for g, row in zip(targets, probs):
        ours = coef.probs(diff[g.game_id])
        prob_error = max(prob_error, *(abs(a - float(b)) for a, b in zip(ours, row)))
        if g.game_id in stored:
            db_rows += 1
            db_error = max(db_error, *(abs(float(a) - float(b)) for a, b in zip(stored[g.game_id], row)))
    return {"fitMatches": len(model.fit_X), "coefError": coef_error, "targets": len(targets), "probError": prob_error,
            "dbRows": db_rows, "dbError": db_error}


def main():
    load_dotenv(REPO_ROOT / ".env")
    coef = elo.load_coefficients(elo.COEFFICIENTS_FILE)
    con = db.connect()
    try:
        inputs = elo_baseline.read_inputs(con, FIRST_SEASON)
        stored = {r[0]: r[1:] for r in con.run("SELECT match_id, p_home, p_draw, p_away FROM predictions "
                                                "WHERE model_version = :v", v=elo.MODEL_VERSION)}
    finally:
        db.close_quietly(con)
    evaluation = model_ref.load_evaluation()
    ok = True

    print("A. pre-match Elo difference (home - away) / 100, evaluation.py vs ours")
    per_season = compare_diffs(inputs.games, evaluation)
    for season, (n, worst) in sorted(per_season.items()):
        print(f"  {season}/{(season + 1) % 100:02d}  {n:4d} matches  max error {worst:.3e}")
    past = max(w for s, (n, w) in per_season.items() if s <= TRAIN_END)
    total = sum(n for s, (n, w) in per_season.items() if s <= TRAIN_END)
    print(f"  2011/12-2025/26: {total} matches, max error {past:.3e} (limit {TOL})")
    ok &= past <= TOL

    print("B. coefficients and probabilities")
    b = compare_probs(inputs.games, inputs.open_ids, evaluation, coef, stored)
    print(f"  evaluation fit matches {b['fitMatches']} (JSON {coef.fit.get('matches')}), "
          f"max |JSON - evaluation| coefficient {b['coefError']:.3e}")
    print(f"  {b['targets']} open matches: max |ours - predict_proba| {b['probError']:.3e} (limit {TOL})")
    print(f"  {b['dbRows']} stored rows: max |DB - predict_proba| {b['dbError']:.3e} (limit 5e-05 + 1e-12)")
    ok &= b["coefError"] <= TOL and b["probError"] <= TOL and b["dbError"] <= DB_TOL

    print("C. promoted teams this season start from the same Elo")
    run = elo.run_elo(inputs.games, **ELO_SETTINGS)
    current, previous = inputs.current_season, inputs.current_season - 1
    before = {g.home for g in inputs.games if g.season == previous}
    starts = run.season_start[current]
    promoted = sorted(t for t in starts if t not in before)
    for team in promoted:
        print(f"  {team:16s} {starts[team]!r}")
    ok &= len(promoted) == elo.PROMOTED_PER_SEASON and len({starts[t] for t in promoted}) == 1

    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
