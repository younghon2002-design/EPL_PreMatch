"""우리 Elo 기준선(load_to_rds/elo.py)이 팀원 코드 model/evaluation.py의 elo_baseline_probs와 같은가.

DB·네트워크·data/ 없이 돈다. numpy·pandas·scikit-learn은 requirements-dev.txt에 있다(없으면 실패한다: 건너뛰지 않는다).
"""

import json
import math
import random
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

import fduk_history_data as data
from load_to_rds import elo
from tools import model_ref

TOL = 1e-9
K, HFA, START = 30, 60, 1500


def fake_games():
    """2017~2021 다섯 시즌, 6팀 리그(홈·원정 두 번 = 시즌 30경기), 시즌마다 2팀 승강.

    - D는 2018 뒤 강등됐다가 2020에 돌아온다(몇 시즌 만의 복귀도 '직전 시즌에 없던 팀'이다)
    - 같은 날 여러 경기, 마지막 시즌 뒤쪽 6경기는 안 치름(점수 None)
    - 2020은 학습에서 빠져야 한다(evaluation.BASE_FIT_EXCLUDE)
    """
    leagues = {2017: "ABCDEF", 2018: "ABCDGH", 2019: "ABCGIJ", 2020: "ABCGDE", 2021: "ABCDEK"}
    rng = random.Random(42)
    games, gid = [], 0
    for season, teams in leagues.items():
        # 라운드마다 6팀 모두 한 경기(같은 날 3경기). 실제 리그처럼 한 팀이 하루 두 경기는 없다
        pairs = [pair for rnd in data.round_robin(teams, rng) for pair in rnd]
        for i, (h, a) in enumerate(pairs):
            day = date(season, 8, 12) + timedelta(days=(i // 3) * 7)
            unplayed = season == 2021 and i >= len(pairs) - 6
            hs, as_ = (None, None) if unplayed else (rng.choice((0, 1, 1, 2, 3)), rng.choice((0, 0, 1, 2)))
            games.append(elo.Game(gid, season, day, h, a, hs, as_))
            gid += 1
    return games


@pytest.fixture(scope="module")
def evaluation():
    return model_ref.load_evaluation()


def test_settings_match_evaluation(evaluation):
    assert evaluation.BASE_ELO == {"k": K, "hfa": HFA, "start": START}
    assert evaluation.BASE_FIT_EXCLUDE == {2020}


@pytest.mark.parametrize("warmup_until", [None, 2018], ids=["no-warmup", "warmup-2017-2018"])
def test_pre_match_diff_and_fit_rows_match_evaluation(evaluation, warmup_until):
    games = fake_games()
    ids = {g.game_id: g.game_id for g in games}
    warm = [g for g in games if warmup_until is not None and g.season <= warmup_until]
    hist = [g for g in games if g not in warm]
    test_ids = [g.game_id for g in hist]
    _, model = model_ref.run_elo_baseline_probs(
        evaluation, model_ref.frames(hist, ids), model_ref.frames(warm, ids) if warm else None, 2021, test_ids)
    ours = elo.run_elo(games, K, HFA, START).diff
    theirs = model.proba_X["diff"].to_numpy()
    assert len(theirs) == len(test_ids)
    assert max(abs(ours[i] - d) for i, d in zip(test_ids, theirs)) <= TOL
    # 학습: train_end까지, 2020 제외, 결과 있는 경기
    fit_rows = [g for g in hist if g.played and g.season != 2020]
    assert len(model.fit_X) == len(fit_rows)
    assert max(abs(ours[g.game_id] - d) for g, d in zip(fit_rows, model.fit_X["diff"].to_numpy())) <= TOL


def test_promoted_and_returning_teams_inherit_the_relegated_mean():
    games = fake_games()
    start_2020 = elo.run_elo(games, K, HFA, START).season_start[2020]
    end_2019 = elo.run_elo([g for g in games if g.season <= 2019], K, HFA, START).ratings
    # 2019 → 2020: I·J 강등, D(2018 뒤 강등)·E(2017 뒤 강등) 복귀. 2019 마지막 경기 뒤 I·J 평균을 D·E가 받는다
    assert start_2020["D"] == start_2020["E"] == (end_2019["I"] + end_2019["J"]) / 2
    assert start_2020["D"] != START


def test_softmax_matches_predict_proba_with_the_same_coefficients():
    games = fake_games()
    run = elo.run_elo(games, K, HFA, START)
    played = [g for g in games if g.played]
    x = np.array([[run.diff[g.game_id]] for g in played])
    y = np.array([0 if g.home_score > g.away_score else 1 if g.home_score == g.away_score else 2 for g in played])
    model = LogisticRegression().fit(x, y)
    assert list(model.classes_) == [0, 1, 2] and model.coef_.shape == (3, 1)
    coef = elo.Coefficients(elo.MODEL_VERSION, K, HFA, START, 2017, 2017, tuple(model.intercept_),
                            tuple(model.coef_[:, 0]), {})
    grid = np.linspace(-8, 8, 161)
    theirs = model.predict_proba(grid.reshape(-1, 1))
    ours = np.array([coef.probs(v) for v in grid])
    assert np.abs(ours - theirs).max() <= TOL


def test_committed_coefficients_file_matches_sklearn():
    """커밋된 계수 JSON으로 만든 sklearn 모델의 predict_proba와 같은가 (JSON이 생긴 뒤부터 돈다)."""
    path = elo.COEFFICIENTS_FILE
    if not path.exists():
        pytest.skip(f"{path.name} not committed yet (tools/train_elo_baseline.py)")
    raw = json.loads(path.read_text(encoding="utf-8"))
    coef = elo.load_coefficients()
    assert (coef.k, coef.hfa, coef.start, coef.first_season, coef.warmup_last_season) == (K, HFA, START, 2011, 2015)
    assert raw["fit"]["seasons"] == [s for s in range(2016, 2026) if s != 2020]
    model = LogisticRegression()
    model.classes_ = np.array([0, 1, 2])
    model.coef_ = np.array(coef.coef).reshape(3, 1)
    model.intercept_ = np.array(coef.intercept)
    model.n_features_in_ = 1
    grid = np.linspace(-8, 8, 161)
    ours = np.array([coef.probs(v) for v in grid])
    assert np.abs(ours - model.predict_proba(grid.reshape(-1, 1))).max() <= TOL


def coefficients_json(tmp_path, **changes):
    raw = {"modelVersion": "elo-baseline-v1", "elo": {"k": 30, "hfa": 60, "start": 1500, "firstSeason": 2011,
                                                      "warmupLastSeason": 2015},
           "classes": [0, 1, 2], "intercept": [0.3, -0.2, -0.1], "coef": [0.4, 0.0, -0.4], "fit": {}}
    raw.update(changes)
    path = tmp_path / "coef.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_coefficients_round_trip_exactly(tmp_path):
    values = [0.1 + 0.2, -1 / 3, 2.718281828459045]
    coef = elo.load_coefficients(coefficients_json(tmp_path, intercept=values))
    assert coef.intercept == tuple(values)


@pytest.mark.parametrize(("changes", "message"), [
    ({"modelVersion": "elo-baseline-v2"}, "modelVersion"),
    ({"classes": [2, 1, 0]}, "classes"),
    ({"coef": [0.1, 0.2]}, "coef"),
    ({"intercept": [0.1, float("nan"), 0.2]}, "intercept"),
], ids=["version", "classes", "coef-length", "nan"])
def test_bad_coefficients_files(tmp_path, changes, message):
    with pytest.raises(elo.EloError, match=message):
        elo.load_coefficients(coefficients_json(tmp_path, **changes))


def test_missing_coefficients_file(tmp_path):
    with pytest.raises(elo.EloError, match="coefficients file missing"):
        elo.load_coefficients(tmp_path / "nope.json")


@pytest.mark.parametrize("x", [-30.0, -8.0, -0.5, 0.0, 0.37, 4.0, 30.0])
def test_rounded_probabilities_pass_the_sum_check(x):
    coef = elo.Coefficients(elo.MODEL_VERSION, K, HFA, START, 2011, 2015, (0.3, -0.2, -0.1), (0.4, 0.0, -0.4), {})
    probs = coef.probs(x)
    assert math.isclose(sum(probs), 1, abs_tol=1e-12)
    out = elo.rounded(probs)
    assert all(d == d.quantize(Decimal("0.0001")) and Decimal(0) <= d <= Decimal(1) for d in out)
    assert Decimal("0.999") <= sum(out) <= Decimal("1.001")


def test_promotion_check():
    games = fake_games()
    with pytest.raises(elo.EloError, match="season 2018: 2 team"):   # 6팀 리그라 2팀씩 바뀐다
        elo.check_promotions(games)


def test_train_tool_copies_what_evaluation_fitted(evaluation, tmp_path):
    """tools/train_elo_baseline.train: 가짜 15시즌(2011~2025)으로 evaluation이 학습한 계수를 그대로 JSON에 옮긴다."""
    from tools import train_elo_baseline as tool

    teams = data.season_teams()
    games = [elo.Game(("fduk", s, h, a), s, d, h, a, hs, as_)
             for s in data.SEASONS for d, h, a, hs, as_ in data.season_matches(s, teams[s])]
    raw, max_error = tool.train(games, evaluation)
    assert max_error <= TOL
    assert raw["fit"]["seasons"] == [2016, 2017, 2018, 2019, 2021, 2022, 2023, 2024, 2025]
    assert raw["fit"]["matches"] == 9 * 380 and raw["classes"] == [0, 1, 2]
    # 같은 입력으로 직접 학습한 것과 같다
    ids = tool.ordered_ids(games)
    hist = [g for g in games if g.season > 2015]
    _, model = model_ref.run_elo_baseline_probs(
        evaluation, model_ref.frames(hist, ids), model_ref.frames([g for g in games if g.season <= 2015], ids), 2025,
        [ids[g.game_id] for g in hist])
    assert raw["intercept"] == [float(v) for v in model.intercept_]
    assert raw["coef"] == [float(v) for v in model.coef_[:, 0]]
    path = tmp_path / "elo_baseline_v1.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    coef = elo.load_coefficients(path)
    assert list(coef.intercept) == raw["intercept"] and list(coef.coef) == raw["coef"]
