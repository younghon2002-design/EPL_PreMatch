"""Elo 기준선 elo-baseline-v1의 계산 (순수 파이썬, DB 없음). Lambda zip에 numpy·scikit-learn을 넣지 않기 위해 옮겨 쓴다.

원본은 팀원 코드 model/evaluation.py의 elo_baseline_probs(77~104줄)다. 줄 단위로 같은 순서를 따른다:
    - 경기 순서: 시즌 오름차순, 시즌 안에서 (날짜, 홈 팀 이름) 오름차순 (원본: date·team1 정렬 뒤 season groupby).
      원정 팀 이름을 세 번째 키로 둔다: 실제 리그는 한 팀이 하루 두 경기를 하지 않아 (날짜, 홈)이 겹치지 않으므로
      결과는 원본과 같고, 겹치는 입력이 와도 DB가 돌려준 순서와 관계없이 같은 결과가 나온다
    - 첫 시즌 모든 팀 START. 그 뒤 시즌은 직전 시즌에 없던 팀(승격·몇 시즌 만에 복귀)이 직전 시즌 강등팀 평균을 받는다
      (강등팀이 없으면 START). 시즌의 팀은 그 시즌 모든 경기(안 치른 경기 포함)에서 모은다
    - 경기마다 갱신 '전' 차이 (홈 − 원정)/100을 기록하고, 두 점수가 있으면 갱신한다. 점수 차 가중 없음
    - 확률: 다항 로지스틱. 입력은 위 차이 하나, 열 순서 0 홈승·1 무·2 원정승. 계수는 도구(tools/train_elo_baseline.py)가
      evaluation.elo_baseline_probs로 한 번 학습해 COEFFICIENTS_FILE에 고정했다. 여기서는 softmax만 계산한다
같은 결과인지는 tests/test_elo_baseline_equivalence.py(가짜 데이터)와 tools/compare_elo_baseline.py(실데이터)가 본다.
"""

import json
import math
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

MODEL_VERSION = "elo-baseline-v1"
COEFFICIENTS_FILE = Path(__file__).with_name("elo_baseline_v1.json")
CLASSES = (0, 1, 2)                    # 0 홈승, 1 무, 2 원정승
PROMOTED_PER_SEASON = 3
PROB_PLACES = Decimal("0.0001")        # predictions.p_* numeric(5,4)
PROB_SUM_RANGE = (Decimal("0.999"), Decimal("1.001"))   # predictions_sum_check (V1)


class EloError(Exception):
    pass


@dataclass(frozen=True)
class Game:
    """Elo 입력 경기 하나. 점수가 하나라도 None이면 안 치른 경기(갱신 없이 경기 전 값만 기록)."""
    game_id: object
    season: int
    date: date
    home: str
    away: str
    home_score: int | None = None
    away_score: int | None = None

    @property
    def played(self):
        return self.home_score is not None and self.away_score is not None


@dataclass
class EloRun:
    diff: dict = field(default_factory=dict)          # game_id → (홈 − 원정)/100, 갱신 전
    pre: dict = field(default_factory=dict)           # game_id → (홈 Elo, 원정 Elo), 갱신 전
    post: dict = field(default_factory=dict)          # game_id → (홈 Elo, 원정 Elo), 치른 경기만 갱신 뒤
    season_start: dict = field(default_factory=dict)  # 시즌 → {팀: 시즌 시작 Elo}
    ratings: dict = field(default_factory=dict)       # 마지막 경기 뒤 Elo


def _mean(values):
    """순차 합 / 개수 (numpy 작은 배열 합과 같은 순서. 3.12+ sum()은 보정 합이라 마지막 비트가 다를 수 있다)."""
    total = 0.0
    for value in values:
        total += value
    return total / len(values)


def by_season(games):
    seasons = {}
    for g in games:
        seasons.setdefault(g.season, []).append(g)
    return {s: sorted(gs, key=lambda g: (g.date, g.home, g.away)) for s, gs in sorted(seasons.items())}


def run_elo(games, k, hfa, start):
    """경기 전 차이와 Elo 이력. 모양은 EloRun."""
    out = EloRun()
    ratings, prev = {}, set()
    for season, season_games in by_season(games).items():
        teams = {g.home for g in season_games} | {g.away for g in season_games}
        if not ratings:
            ratings = dict.fromkeys(teams, float(start))
        else:
            relegated = prev - teams
            inherit = _mean([ratings[t] for t in sorted(relegated)]) if relegated else float(start)
            for t in teams - prev:
                ratings[t] = inherit
        out.season_start[season] = {t: ratings[t] for t in teams}
        for g in season_games:
            rh, ra = ratings[g.home], ratings[g.away]
            out.diff[g.game_id] = (rh - ra) / 100              # 갱신 전에 기록 (누수 방지)
            out.pre[g.game_id] = (rh, ra)
            if not g.played:
                continue
            e = 1 / (1 + 10 ** (-(rh + hfa - ra) / 400))
            s = 1.0 if g.home_score > g.away_score else 0.5 if g.home_score == g.away_score else 0.0
            ratings[g.home], ratings[g.away] = rh + k * (s - e), ra - k * (s - e)
            out.post[g.game_id] = (ratings[g.home], ratings[g.away])
        prev = teams
    out.ratings = dict(ratings)
    return out


def check_promotions(games):
    """시즌 경계마다 새로 나온 팀이 정확히 3팀인가. 출처가 바뀌는 시즌(과거 표 → matches)에서 팀 표기가 어긋나면
    그 팀이 승격팀으로 잘못 취급되므로 계산 전에 멈춘다. 계산 방식은 바꾸지 않는 검사다."""
    seasons = by_season(games)
    names = {s: {g.home for g in gs} | {g.away for g in gs} for s, gs in seasons.items()}
    order = list(names)
    for prev, season in zip(order, order[1:]):
        new = sorted(names[season] - names[prev])
        if len(new) != PROMOTED_PER_SEASON:
            raise EloError(f"season {season}: {len(new)} team(s) not in season {prev} {new}, expected "
                           f"{PROMOTED_PER_SEASON} promoted (a team spelled differently between the sources?)")


@dataclass(frozen=True)
class Coefficients:
    model_version: str
    k: float
    hfa: float
    start: float
    first_season: int
    warmup_last_season: int
    intercept: tuple
    coef: tuple
    fit: dict

    def probs(self, x):
        """(홈승, 무, 원정승) 확률. z_j = intercept_j + coef_j · x 의 softmax (최댓값을 빼서 넘침 방지)."""
        z = [b + w * x for b, w in zip(self.intercept, self.coef)]
        top = max(z)
        e = [math.exp(v - top) for v in z]
        total = 0.0
        for v in e:
            total += v
        return tuple(v / total for v in e)


def _numbers(value, what, n):
    if not isinstance(value, list) or len(value) != n or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        raise EloError(f"coefficients: {what} must be {n} finite numbers")
    return tuple(float(v) for v in value)


def load_coefficients(path=COEFFICIENTS_FILE):
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EloError(f"coefficients file missing: {path.name} (make it with tools/train_elo_baseline.py)") from None
    if raw.get("modelVersion") != MODEL_VERSION:
        raise EloError(f"coefficients: modelVersion {raw.get('modelVersion')!r}, expected {MODEL_VERSION!r}")
    if raw.get("classes") != list(CLASSES):
        raise EloError(f"coefficients: classes must be {list(CLASSES)}")
    elo = raw.get("elo") or {}
    try:
        return Coefficients(MODEL_VERSION, *_numbers([elo.get("k"), elo.get("hfa"), elo.get("start")], "elo", 3),
                            int(elo["firstSeason"]), int(elo["warmupLastSeason"]),
                            _numbers(raw.get("intercept"), "intercept", 3), _numbers(raw.get("coef"), "coef", 3),
                            dict(raw.get("fit") or {}))
    except (KeyError, TypeError, ValueError) as e:
        raise EloError(f"coefficients: bad elo settings ({type(e).__name__}: {e})") from None


def rounded(probs):
    """4자리 반올림한 Decimal 셋. 합이 predictions_sum_check 범위 밖이면 EloError (반올림 오차는 최대 0.00015)."""
    out = tuple(Decimal(p).quantize(PROB_PLACES, ROUND_HALF_UP) for p in probs)
    if not PROB_SUM_RANGE[0] <= sum(out) <= PROB_SUM_RANGE[1]:
        raise EloError(f"rounded probabilities {out} do not sum to 1")
    return out
