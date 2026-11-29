"""팀원 코드 model/evaluation.py를 읽기만 하고 불러 쓰는 도우미 (테스트·도구용. Lambda zip에 들어가지 않는다).

evaluation.py는 `from step1_adjusted_xg import DATA_DIR`로 같은 폴더 모듈을 이름만으로 import한다. 그래서 model/ 폴더를
sys.path '끝'에 붙인다(앞에 붙이면 같은 이름의 lambdas 모듈을 가릴 수 있다. 지금은 겹치는 이름이 없다).
step1_adjusted_xg와 evaluation은 import할 때 파일을 읽지 않는다(상수·함수 정의뿐).

elo_baseline_probs는 확률만 돌려주고 경기 전 Elo 차이를 밖으로 내지 않는다. 팀원 PR #2(numpy 전용 배치) 뒤로는
학습이 _fit_logit 안의 `from sklearn.linear_model import LogisticRegression`(부를 때 import)이고, 확률은
elo_logit_probs(계수, diff)가 numpy로 계산한다. 그래서 sklearn.linear_model.LogisticRegression을 기록용 하위 클래스로,
evaluation.elo_logit_probs를 입력을 적어 두는 감싸개로 잠시 바꿔 끼워 학습 입력(fit_X·fit_y), 예측 입력
(proba_X = test_ids 순서의 diff), 학습된 coef_·intercept_를 꺼낸다. 동작은 그대로다.
numpy·pandas·scikit-learn은 requirements-dev.txt (model/requirements.txt와 같은 버전).
"""

import importlib
import sys
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parents[2] / "model"


def load_module(name):
    """model/의 모듈 하나를 이름으로 import한다 (model/은 sys.path 끝에, 위 설명)."""
    path = str(MODEL_DIR)
    if path not in sys.path:
        sys.path.append(path)
    return importlib.import_module(name)


def load_evaluation():
    return load_module("evaluation")


def spy_class():
    from sklearn.linear_model import LogisticRegression

    class SpyLogisticRegression(LogisticRegression):
        """LogisticRegression 그대로 + 마지막으로 학습한 인스턴스와 입력 기록."""
        last = None

        def fit(self, X, y, *args, **kwargs):
            self.fit_X, self.fit_y = X.copy(), y.copy()
            type(self).last = self
            return super().fit(X, y, *args, **kwargs)

        def predict_proba(self, X):
            self.proba_X = X.copy()
            return super().predict_proba(X)

    return SpyLogisticRegression


def run_elo_baseline_probs(evaluation, history, warmup, train_end, test_ids, **kwargs):
    """evaluation.elo_baseline_probs를 그대로 부른다. (확률 배열, 학습된 모델) — 모델의 fit_X·proba_X가 diff다.

    계수를 넘기면(coefs=) 학습이 없어 모델은 None이다(예측 입력만 볼 때는 쓰지 않는다)."""
    import pandas as pd
    import sklearn.linear_model as linear_model

    spy = spy_class()
    seen = []
    original_probs = evaluation.elo_logit_probs

    def recording_probs(coefs, diffs):
        seen.append(pd.DataFrame({"diff": pd.Series(diffs, dtype=float).to_numpy()}))
        return original_probs(coefs, diffs)

    original_class = linear_model.LogisticRegression
    linear_model.LogisticRegression, evaluation.elo_logit_probs = spy, recording_probs
    try:
        probs = evaluation.elo_baseline_probs(history, warmup, train_end, test_ids, **kwargs)
    finally:
        linear_model.LogisticRegression, evaluation.elo_logit_probs = original_class, original_probs
    model = spy.last
    if model is not None:
        [model.proba_X] = seen
    return probs, model


def frames(games, ids):
    """elo.Game 목록 → elo_baseline_probs 입력 DataFrame (date, season, team1, team2, score1, score2, match_id, result).

    ids: {game_id: 0 이상 정수 match_id}. 안 치른 경기는 점수·result가 NaN이다(원본 함수가 NaN을 '안 치름'으로 본다).
    """
    import pandas as pd

    rows = []
    for g in games:
        result = None
        if g.played:
            result = 0 if g.home_score > g.away_score else 1 if g.home_score == g.away_score else 2
        rows.append({"date": pd.Timestamp(g.date), "season": g.season, "team1": g.home, "team2": g.away,
                     "score1": float(g.home_score) if g.played else float("nan"),
                     "score2": float(g.away_score) if g.played else float("nan"),
                     "match_id": ids[g.game_id], "result": float("nan") if result is None else float(result)})
    return pd.DataFrame(rows, columns=["date", "season", "team1", "team2", "score1", "score2", "match_id", "result"])
