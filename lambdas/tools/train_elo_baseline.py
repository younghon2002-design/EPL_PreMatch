"""elo-baseline-v1 계수를 한 번 학습해 load_to_rds/elo_baseline_v1.json에 고정한다 (로컬 DB만 읽음, 네트워크 없음).

    lambdas\\.venv\\Scripts\\python.exe lambdas\\tools\\train_elo_baseline.py             # JSON을 쓴다
    lambdas\\.venv\\Scripts\\python.exe lambdas\\tools\\train_elo_baseline.py --dry-run   # 출력만

입력은 Lambda와 같은 함수(load_to_rds.elo_baseline.read_inputs)로 읽은 fduk_results 2011~2025다. 학습은 팀원 코드
model/evaluation.py의 elo_baseline_probs를 그대로 불러서 한다(warmup 2011~2015, history 2016~2025, train_end 2025,
2020 제외는 evaluation.BASE_FIT_EXCLUDE). 그 안의 LogisticRegression이 학습한 coef_·intercept_를 그대로 옮긴다
(tools/model_ref.py). 쓰기 전에 우리 Elo 차이(load_to_rds/elo.py)와 evaluation이 학습에 쓴 차이를 비교해 1e-9를 넘으면
쓰지 않고 종료 코드 1로 멈춘다. .env는 run_local.py와 같은 방식으로 읽고 값은 출력하지 않는다.
계수를 바꾸면 model_version도 바꾼다(v2, 새 파일).
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from common import db  # noqa: E402
from load_to_rds import elo, elo_baseline  # noqa: E402
from run_local import REPO_ROOT, load_dotenv  # noqa: E402
from tools import model_ref  # noqa: E402

FIRST_SEASON, WARMUP_LAST, TRAIN_END = 2011, 2015, 2025
ELO_SETTINGS = {"k": 30, "hfa": 60, "start": 1500}
TOL = 1e-9


def ordered_ids(games):
    return {g.game_id: i for i, g in enumerate(sorted(games, key=lambda g: (g.season, g.date, g.home, g.away)))}


def train(games, evaluation):
    """(계수 JSON dict, 우리 diff와의 최대 오차). games는 2011~2025 경기."""
    if evaluation.BASE_ELO != ELO_SETTINGS or evaluation.BASE_FIT_EXCLUDE != {2020}:
        raise SystemExit(f"model/evaluation.py settings changed: BASE_ELO {evaluation.BASE_ELO}, "
                         f"BASE_FIT_EXCLUDE {evaluation.BASE_FIT_EXCLUDE}; update this tool and the model version")
    import sklearn

    ids = ordered_ids(games)
    warm = [g for g in games if g.season <= WARMUP_LAST]
    hist = [g for g in games if g.season > WARMUP_LAST]
    _, model = model_ref.run_elo_baseline_probs(evaluation, model_ref.frames(hist, ids), model_ref.frames(warm, ids),
                                                TRAIN_END, [ids[g.game_id] for g in hist])
    ours = elo.run_elo(games, **ELO_SETTINGS).diff
    theirs = model.proba_X["diff"].to_numpy()
    max_error = max(abs(ours[g.game_id] - float(d)) for g, d in zip(hist, theirs))
    classes = [int(c) for c in model.classes_]
    if classes != list(elo.CLASSES) or model.coef_.shape != (3, 1):
        raise SystemExit(f"unexpected model shape: classes {classes}, coef_ {model.coef_.shape}")
    fit_seasons = sorted({g.season for g in hist if g.season <= TRAIN_END} - evaluation.BASE_FIT_EXCLUDE)
    raw = {
        "modelVersion": elo.MODEL_VERSION,
        "elo": {**ELO_SETTINGS, "firstSeason": FIRST_SEASON, "warmupLastSeason": WARMUP_LAST},
        "fit": {"seasons": fit_seasons, "matches": int(len(model.fit_X)), "trainEnd": TRAIN_END,
                "library": f"scikit-learn {sklearn.__version__}",
                "estimator": "LogisticRegression() defaults, fitted inside model/evaluation.py elo_baseline_probs",
                "params": {k: repr(v) for k, v in sorted(model.get_params().items())},
                "source": "fduk_results (football-data.co.uk E0 2011/12-2025/26)",
                "trainedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "maxDiffErrorVsOurs": max_error},
        "classes": classes,
        "intercept": [float(v) for v in model.intercept_],
        "coef": [float(v) for v in model.coef_[:, 0]],
    }
    return raw, max_error


def main(argv=None):
    parser = argparse.ArgumentParser(description="Fit elo-baseline-v1 coefficients through model/evaluation.py")
    parser.add_argument("--out", default=str(elo.COEFFICIENTS_FILE))
    parser.add_argument("--dry-run", action="store_true", help="print only, do not write the JSON")
    args = parser.parse_args(argv)
    load_dotenv(REPO_ROOT / ".env")
    con = db.connect()
    try:
        inputs = elo_baseline.read_inputs(con, FIRST_SEASON)
    finally:
        db.close_quietly(con)
    games = [g for g in inputs.games if g.season <= TRAIN_END]
    raw, max_error = train(games, model_ref.load_evaluation())
    print(f"games 2011-2025: {len(games)}  fit matches: {raw['fit']['matches']}  fit seasons: {raw['fit']['seasons']}")
    print(f"{raw['fit']['library']}  params: {raw['fit']['params']}")
    for name, i in (("home win", 0), ("draw", 1), ("away win", 2)):
        print(f"  {name:8s} intercept {raw['intercept'][i]!r:>24}  coef {raw['coef'][i]!r:>24}")
    print(f"max |our diff - evaluation diff| over 2016-2025: {max_error:.3e}")
    if max_error > TOL:
        print(f"FAILED: above {TOL}; nothing written", file=sys.stderr)
        return 1
    if args.dry_run:
        print("dry run: nothing written")
        return 0
    out = Path(args.out)
    out.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
