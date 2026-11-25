# EPL 프리매치 예측 모델 개발 문서 (보관본)

> **보관본입니다. 갱신하지 않습니다.** 모델 문서의 기준은 [MODEL_GUIDE.md](MODEL_GUIDE.md)입니다.
> 이 문서는 538 데이터만 쓰고 2019~2022 walk-forward로 평가하던 시점(2026-11-12 오전)의 기록입니다.
> 그 뒤 API-Football 시즌 연결, 단계 분할(①~④), 결장 보정 위치(step3) 등이 바뀌었습니다.

2026-11-12 기준

## 개요와 현재 상태

모델은 EPL 경기마다 킥오프 전 정보로 **홈승·무·원정승 확률, 예상 득점, 최빈 스코어, 오버 2.5 확률, 배당률**을 낸다. 지금은 538 데이터(2016-17~2022-23 시즌)로 학습·검증까지 끝났고, 서비스 데이터와의 연동은 아직이다.

- 코드: GitHub `main`의 `model/` (step1~3)
- 검증 성능(2019~2022, 1519경기): log loss 0.9785, 538 자체 예측 0.9769와 0.0016 차이
- 남은 큰 일: 현재 시즌 xG를 어디서 가져올지, 예측 Lambda(`predict-batch`)가 피처를 어떻게 계산할지 정하기 (마지막 절)

## 코드 구성과 실행 방법

코드는 `model/`에, 데이터와 결과물은 커밋하지 않는 `data/model/`에 둔다. step2·step3는 step1을 import해서 쓴다.

| 파일 | 역할 | 만드는 결과 (`data/model/`) |
| --- | --- | --- |
| `model/step1_adjusted_xg.py` | 상대 보정 xG 피처, 결장 보정 공통 함수, 누수 검사 | `features_step1.csv` |
| `model/step2_all_features.py` | 홈 이점·일정·동기부여 피처 실험 (로지스틱 회귀) | `features_step2.csv`, `absences_template.csv` |
| `model/step3_model.py` | 최종 모델 학습·검증·예측 | `model.json`, `predictions.csv` |
| `model/requirements.txt` | 패키지 버전 고정 | — |
| `model/collect_xg.py` | api-football 과거 xG 수집 (기존) | — |

실행 (Windows, 리포 루트 기준):

```
py -m venv model\.venv
model\.venv\Scripts\python.exe -m pip install -r model\requirements.txt
cd model
.\.venv\Scripts\python.exe step3_model.py
```

- 실행 전에 `data/model/EPL_xG_538_2016-2023.xlsx`를 넣어야 한다. 엑셀은 GitHub에 없으니 따로 주고받는다.
- requirements는 Python 3.14에서 고정한 버전이다. Colab 등 낮은 버전에서 설치가 안 되면 `==`를 `>=`로 푼다.
- 한글 출력이 깨지면 실행 전 `$env:PYTHONIOENCODING='utf-8'`을 설정한다.
- `data/model/fixtures.csv`(date, season, team1, team2)가 있으면 step3가 예정 경기 예측까지 한다.

## 학습 데이터

학습 데이터는 FiveThirtyEight(538) EPL 경기 데이터 7시즌, 2,660경기다. 파일 이름은 2016-2023이지만 시즌으로는 2016-17부터 2022-23까지다 (코드의 `season`은 시작 연도: 2016~2022).

- 파일: `data/model/EPL_xG_538_2016-2023.xlsx`, 시트 `EPL 경기`
- 경기 1행: `date`, `season`, `team1`(홈), `team2`(원정), `score1`·`score2`, `xg1`·`xg2`
- 비교용으로만 쓰는 열: 538 자체 예측 `prob1`·`probtie`·`prob2`
- 안 쓰는 열: `nsxg`, `adj_score`, `spi`, `proj_score`, `importance` 등
- 시즌마다 380경기, 팀 32개. xG 결측은 2019시즌 1경기뿐이고, 평균 계산에서 건너뛴다
- 타깃 `result`: 0=홈승, 1=무, 2=원정승 (코드가 점수로 만듦)

538은 2023년에 데이터 갱신을 멈췄다. 2023-24 이후 경기는 다른 출처가 필요하다 (마지막 절).

## 피처

최종 모델 입력은 **상대 보정 xG 공격력·수비력**과 **Elo 차이** 두 가지다. 모든 피처는 그 경기 이전 기록만 쓴다. step1의 누수 검사(한 경기 xG를 +5 조작 → 그 경기 피처는 그대로, 다음 경기만 변함)를 통과한다.

### ① 상대 보정 xG (step1)

경기별로 상대의 평소 수준을 빼고 리그 평균을 더해 보정한 뒤, 그 값을 다시 경기 전 가중 평균한다.

```
adj_xgf = xgf − 상대의 경기 전 평균 실점 xG + 리그 평균 xG
```

- `att` = adj_xgf의 경기 전 가중 평균 (높을수록 강함), `dfn` = adj_xga의 가중 평균 (낮을수록 강함)
- 가중치: 순수 EWMA, 반감기 10경기 (직전 1, 10경기 전 0.5). '최근 5경기 ×2'도 비교했지만 EWMA가 가장 좋았다 (`RECENT_N=0`)
- 사전값: 4경기 분량 무게로 섞는다. 2016부터 있던 팀은 리그 평균, 승격팀은 승격팀들의 첫 시즌 평균
- 승격 판단: 같은 팀 경기 간격이 200일을 넘으면 새 구간(stint)으로 보고 기록을 새로 시작
- 기준값·사전값은 2021시즌까지 데이터로만 계산 (`TRAIN_END_SEASON`)

### ② Elo (step3)

- K=20, 홈 보너스 60점, 시작 1500, 승격팀 1450
- 점수 차 2골이면 ×1.5, 3골 이상이면 (11+점수차)/8 배로 변동 확대
- 한 시즌 이상 빠졌다 돌아온 팀은 1450으로 초기화

### ③ 홈 이점

따로 피처를 두지 않는다. 홈 득점 모델과 원정 득점 모델의 절편 차이로 학습된다 (평균 조건에서 예상 득점 홈 1.44 vs 원정 1.17).

### ④ 결장 보정 (예측 직전에만)

학습에는 쓰지 않고, 예측할 때 att·dfn을 조정한다. 계산은 step1의 `apply_absences` 하나다.

- 입력 열(0~1, 선택): `h_att_share`, `h_dfn_share`, `a_att_share`, `a_dfn_share` = 결장 선수들이 팀 공격(xG+xA)·수비에서 차지하던 비중
- att × (1 − 0.5 × 비중), dfn × (1 + 0.5 × 비중). 0.5(`ABSENCE_ALPHA`)는 '빠진 몫의 절반은 대체 선수도 못 메운다'는 가정값이고 검증하지 않았다

### 보류한 피처 (step2에 코드만 유지)

무관중 여부, 팀별 홈 이점, 휴식일·최근 14일 경기 수, 동기부여(우승·챔스·강등선이 아직 걸려 있는지). 더할수록 검증 성능이 나빠졌다 (검증 결과 절).

## 모델과 출력

포아송 회귀 2개가 홈·원정 예상 득점(λ)을 내고, 두 포아송 분포를 곱한 스코어 확률표(0~10골)에서 모든 출력을 만든다.

| 모델 | 입력 (표준화 후) | 타깃 |
| --- | --- | --- |
| 홈 득점 | log(홈 att), log(원정 dfn), 홈 Elo − 원정 Elo | `score1` |
| 원정 득점 | log(원정 att), log(홈 dfn), 원정 Elo − 홈 Elo | `score2` |

- log를 쓰는 이유: 포아송 회귀는 log 스케일이라 '공격력 × 상대 수비 약점'의 곱셈 관계가 그대로 들어맞는다
- log 전에 att·dfn을 0.05 이상으로 자른다 (`LOG_FLOOR`). 지금 데이터 최솟값은 약 0.6이라 결과에는 영향이 없다
- 출력: `p_home`·`p_draw`·`p_away`, `xg_home`·`xg_away`(λ), `likely_score`(최빈 스코어), `p_over25`, `odds_*` = 1 / (확률 × 1.05) (마진 5%)

### model.json

학습된 숫자만 담아 Python이 아닌 환경에서도 같은 계산을 할 수 있게 했다. 위치는 `model/model.json`(git에 올림, 계수뿐이라 데이터 없음).

```
{ "version": "xg-poisson-v1", "features": ["log_att", "log_opp_dfn", "elo_diff"], "max_goals": 10, "odds_margin": 0.05,
  "home_goals": { "mean": [...], "scale": [...], "coef": [...], "intercept": 0.366 },
  "away_goals": { ... },
  "elo_baseline": { "version": "elo-baseline-v1", "k": 30, "hfa": 60, "start": 1500, "train_end": 2025, "fit_exclude": [2020],
                    "classes": [0, 1, 2], "intercept": [...], "coef": [...] },
  "training": { "seasons": [2016, 2025], "matches": 3800, "trained_at": "...Z", "python": "...", "platform": "...",
                "libraries": { "numpy": "...", "pandas": "...", "scikit-learn": "...", "scipy": "..." } } }
```

```
λ = exp( intercept + Σ coef_i × (x_i − mean_i) / scale_i )
Elo 기준선 확률 = softmax( Elo 차이/100 × coef + intercept )   (열 순서 classes)
```

- 만들기: `python model/step3_model.py --train-service` (scikit-learn 필요). 같은 `MODEL_VERSION`인데 계수가 1e-12보다 바뀌면 저장하지 않고 멈춘다 → 버전을 올린다
- 매일 배치(`--predict-only`, `export_outputs.py`)는 다시 학습하지 않고 이 파일만 읽어 numpy·pandas로 계산한다 (`requirements-batch.txt`). 버전·피처·학습 범위가 코드와 다르면 멈춘다
- 주의: model.json에는 계수만 있다. 입력 att·dfn·Elo를 만드는 계산(EWMA, 사전값, Elo 갱신)과 `LOG_FLOOR`는 들어 있지 않다.

## 검증 결과

최종 모델은 2019~2022시즌 1,519경기에서 log loss 0.9785로, 538 자체 예측(0.9769)에 0.0016 뒤진다. 검증은 walk-forward다: 시즌마다 직전 시즌까지만 학습하고 그 시즌을 예측한다.

| 모델 | log loss | RPS | 정확도 |
| --- | --- | --- | --- |
| step3 최종 (포아송, 보정 xG + Elo) | 0.9785 | 0.2027 | 0.530 |
| 538 자체 예측 (참고) | 0.9769 | — | — |
| step2 ① 상대 보정 xG만 (로지스틱) | 0.9856 | — | 0.535 |
| step2 ① + 홈 이점(무관중·팀별) | 0.9864 | — | 0.527 |
| step2 ① + 홈 이점 + 일정 | 0.9881 | — | 0.530 |
| step2 ① + 홈 이점 + 일정 + 동기부여 | 0.9882 | — | 0.529 |

- log loss·RPS는 낮을수록 좋다. RPS는 홈승→무→원정승 순서를 반영해, 홈승 경기를 '무'로 본 예측보다 '원정승'으로 본 예측을 더 크게 벌점한다
- step2에서 피처를 더할수록 나빠져 step3에서는 보류했다
- 같은 숫자가 0~3단계 수정 후에도 그대로 재현된다 (Python 3.14, 패키지는 requirements 고정 버전)

## 변경 이력

아래 수정은 모두 검증 숫자를 바꾸지 않았다.

| 커밋 | 내용 |
| --- | --- |
| `75369f1` | 결장 보정을 step1 `apply_absences` 하나로 합침. 같은 경기·팀 행이 여러 개면 비중을 더함 (예전에는 오류) |
| `0bff41c` | step3 log 전에 att·dfn 하한 0.05 (`LOG_FLOOR`) |
| `29b60ad` | step1 주석을 현재 설정(순수 EWMA, 200일 기준)에 맞게 정리 |
| `b1d210c` | step1~3을 `model/`에 추가, 데이터 경로를 `data/model/`로, requirements 추가 |

## 남은 과제와 정해야 할 것

서비스에 연결하려면 입력 데이터의 출처를 먼저 정하고, 그다음에 예측 Lambda의 계산 방식을 고른다.

### 1. 데이터 (먼저)

- [ ] 2023-24 이후 경기 xG 출처 확정: api-football(`collect_match_stats`)의 `expected_goals`를 쓸지
- [ ] 538 xG와 api-football xG가 같은 기준인지 확인 (겹치는 시즌이 있으면 비교, 없으면 리그 평균·분포로 비교)
- [ ] 팀 이름 매핑: 538 표기(예: Manchester United)와 DB 표기를 잇는 표
- [ ] 2023-24~현재 시즌 기록을 538 기록 뒤에 이어 붙이기. 사이가 비면 att·dfn·Elo가 2023년 값에 멈춰 있다

### 2. predict-batch 계산 방식 (데이터가 정해진 뒤)

| 방식 | 하는 일 | 장점 | 단점 |
| --- | --- | --- | --- |
| A. 전체 재계산 | Lambda가 DB에서 전체 경기 기록을 읽어 `assemble`을 그대로 돌림 | 학습 코드와 완전히 같음 | pandas·scikit-learn·scipy를 Lambda에 올려야 함 (패키지 크기) |
| B. 팀 상태 JSON | 학습 때 팀별 현재 상태(att·dfn 가중합, Elo)를 내보내고, Lambda는 새 경기만 순수 Python으로 갱신 | Lambda가 가볍고 빠름 | 갱신 로직을 두 벌 관리, 결과가 같은지 테스트 필요 |

### 3. 그 밖에

- [ ] 결장 비중(`*_att_share`, `*_dfn_share`)을 어느 데이터로 계산할지 (예: 라인업·FPL 수집본). `ABSENCE_ALPHA=0.5`도 검증 전 가정값
- [ ] model.json을 쓰는 쪽에서도 log 전 0.05 하한을 적용하거나, model.json에 `log_floor`를 넣기
- [ ] 재학습 주기와 `TRAIN_END_SEASON`(지금 2021)을 새 데이터에 맞게 옮길지
