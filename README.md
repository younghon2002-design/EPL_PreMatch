# model-outputs

모델 배치 결과만 쌓는 브랜치예요 (main과 이력 없음). `model/publish_outputs.py`가 매일 배치 끝에 파일을 **추가만** 해요.
한 번 올린 파일은 고치거나 지우지 않아요.

| 폴더 | 내용 |
|---|---|
| `predictions/predictions_<시각>.csv` | 예정 경기 예측. 시각 = 계산 시각(UTC) = 파일 안 `predicted_at` |
| `ratings/ratings_<시각>.json` | 팀 레이팅·추이 (`/api/ratings`) |
| `simulation/simulation_<시각>.json` | 시즌 시뮬레이션 (`/api/simulation`) |
| `performance/performance_<시각>.json` | 26/27 재현 성적 (`/api/predictions/performance`, basis: replay) |

경기는 API-Football `fixtureId`, 팀은 `{"apifootballId", "name"}`로 가리켜요. 형식은 main의 `frontend/API_PROPOSAL.md` 6절.
