"""팀원 코드 model/evaluation.py를 읽기만 하고 불러 쓰는 도우미 (테스트·도구용. Lambda zip에 들어가지 않는다).

evaluation.py는 `from step1_adjusted_xg import DATA_DIR`로 같은 폴더 모듈을 이름만으로 import한다. 그래서 model/ 폴더를
sys.path '끝'에 붙인다(앞에 붙이면 같은 이름의 lambdas 모듈을 가릴 수 있다. 지금은 겹치는 이름이 없다).
step1_adjusted_xg와 evaluation은 import할 때 파일을 읽지 않는다(상수·함수 정의뿐).

elo_baseline_probs는 확률만 돌려주고 경기 전 Elo 차이를 밖으로 내지 않는다. 함수 안에서 모듈 전역 이름
LogisticRegression으로 학습·예측하므로(evaluation.py 13·102줄), 그 이름을 기록용 하위 클래스로 잠시 바꿔 끼워
학습 입력(fit_X·fit_y), 예측 입력(proba_X = test_ids 순서의 diff), 학습된 coef_·intercept_를 꺼낸다. 동작은 그대로다.
numpy·pandas·scikit-learn은 requirements-dev.txt (model/requirements.txt와 같은 버전).
"""

import importlib
import sys
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parents[2] / "model"


def load_evaluation():
    path = str(MODEL_DIR)
    if path not in sys.path:
        sys.path.append(path)
    return importlib.import_module("evaluation")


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
    """evaluation.elo_baseline_probs를 그대로 부른다. (확률 배열, 학습된 모델) — 모델의 fit_X·proba_X가 diff다."""
    spy = spy_class()
    original = evaluation.LogisticRegression
    evaluation.LogisticRegression = spy
    try:
        probs = evaluation.elo_baseline_probs(history, warmup, train_end, test_ids, **kwargs)
    finally:
        evaluation.LogisticRegression = original
    return probs, spy.last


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
