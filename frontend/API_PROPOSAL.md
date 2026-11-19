# 프론트 시안 화면용 API 제안 (영훈 검토용)

> 11-19 · 모델 담당 작성. 프론트는 시안(`docs/design/EPLPLUS_design_2026-11-16.pdf`)의 화면을 모두 만들었고,
> 아래 API는 **지금 mock(`npm run dev:mock`)에만 있다.** 응답 모양은 `docs/api/conventions.md`를 따른다
> (camelCase, 목록은 `{items}`, 시각은 UTC `Z`, 팀 요약은 `{id,name,shortName,tla,nameKo,crestUrl}`, 오류는 ProblemDetail).
> mock 응답 예시는 `src/api/mock/*.json`과 `src/api/mock/index.js`에 있다.

## 1. 모델 담당이 정한 것 (stage-4 '확정 전에 정할 것' 중)

| 항목 | 결정 |
|---|---|
| 1. 메뉴 | 시안대로 **리그(이번 라운드·뉴스·일정·결과·순위·시즌 예측) · 팀(팀 레이팅·가상 매치업) · 예측 게임 · 모델(성적·작동 원리·데이터·고지)** + 로그인. 모바일은 하단 탭(리그·팀·게임·모델·마이) |
| 2. 시안에만 있는 화면 | **모두 만든다.** 로그인·마이·예측 게임·랭킹·시즌 예측·가상 매치업·관리자·알림 설정·공유 이미지·확률 변화 기록 |
| 3. 배당 | **보여준다.** 프론트에서 `1 ÷ (확률 × 1.05)`, 옆에 '참고용 확률·가상 배당이며 실제 베팅과 연결되지 않아요' |
| 5. 홈 주요 매치 | **이번 라운드(안 끝난 첫 라운드)의 남은 경기 중 두 팀 Elo 합 상위 5경기 자동 선정** (`prediction.features.eloHome + eloAway`) |

남은 것: 4(모델 연동 방식), 6(API 키), 7(작업 방식), 그리고 아래 API.

## 2. 기존 API에 필드 추가

### `prediction.features` (경기 목록·상세의 `match.prediction` 안, `predictions.features` jsonb 그대로)
```json
{ "xgHome": 0.90, "xgAway": 1.79, "likelyScore": "0-1", "pOver25": 0.50,
  "eloHome": 1575, "eloAway": 1842, "attHome": 1.36, "dfnHome": 1.65, "attAway": 1.65, "dfnAway": 0.85 }
```
- 쓰는 곳: 경기 상세(예상 득점·스코어 확률표·확률의 근거), 홈 주요 매치 선정(Elo), 결과 화면
- 없으면 해당 칸만 빠지고 화면은 동작한다
- 모델 쪽 `predictions.csv`에 열을 추가해서 넘기면 된다 (지금은 xg·likely_score·p_over25만 있음 → Elo·att·dfn 추가 필요)

### `GET /api/matches/{id}` → `predictionHistory`
```json
[{ "predictedAt": "2026-11-08T17:30:00Z", "pHome": 0.18, "pDraw": 0.22, "pAway": 0.60, "reason": "첫 예측 공개" }, ...]
```
- 확률이 바뀐 시점만. PLAN 5절 구조(예측 덮어쓰기)로는 못 만들어서 **예측 이력 테이블이 필요**하다
- 모델 쪽은 11-19부터 `predictions_history/`에 실행마다 사본을 쌓고 있다

### `GET /api/teams/{id}` → `rating`, `keyPlayers`
- `rating`: 아래 `/api/ratings`의 그 팀 항목
- `keyPlayers`: `[{id, name, position(GK·DF·MF·FW), status(available·doubt·out), xg, xa, attShare, dfnShare}]`
- 기존 FPL 모양(`webName`, `GKP·DEF·MID·FWD`, `a·d·i·s·u`)도 프론트가 받아서 바꾼다 (`src/lib/players.js`)

## 3. 새 API

| 메서드 · 주소 | 화면 | 응답 요약 | 만드는 쪽 |
|---|---|---|---|
| `GET /api/ratings` | 팀 레이팅, 가상 매치업, 팀·선수 상세 | `{asOf, items[{team, att, dfn, elo, attRank, dfnRank, eloRank, trend[{date, att, dfn, elo}]}], model{homeGoals, awayGoals, maxGoals, oddsMargin}}` | 모델 배치가 파일로 → 백엔드 서빙. `model`은 `model.json` 그대로 |
| `GET /api/simulation` | 시즌 예측, 순위 옆 우승 확률, 예측 게임 시즌 픽 | `{afterRound, simulations, remaining, items[{team, points, expectedPoints, title, top4, relegation}], titleTrend[{afterRound, title{TLA: p}}], keyMatch{matchId, team, base, ifWin, ifLose}}` | 모델 배치 (라운드 끝날 때 1번) |
| `GET /api/predictions/performance` | 모델 성적, 결과 | `{modelVersion, matchCount, throughRound, accuracy, hits, logLoss{model, elo, odds}, bootstrap{diff, lo, hi, significant}, cumulative[{round, model, elo}], calibration[{from, to, n, predicted, actual}], walkForward[...], rounds{"10": {matches[{matchId, hit, pActual, xgReal}], hits, upsets, logLoss, logLossElo}}}` | 모델 배치 |
| `GET /api/players/{id}` | 선수 상세 | `{player{..., team, shareRank, appearances, minutes}, games[{matchId, kickoffAt, opponent, venue, minutes, xg, xa, shots}], nextMatch, rating}` | 백엔드 (API-Football 선수 기록) |
| `GET /api/auth/me` · `POST /api/auth/login` · `POST /api/auth/logout` | 로그인·마이 | `{nickname, email, admin}` / 비로그인 401 | 백엔드. **로그인 방식(이메일·소셜) 정해야 함** |
| `GET /api/game` | 예측 게임 | `{participants, round{matchday, matches(주요 매치 5경기)}, myPicks{matchId: HOME·DRAW·AWAY}, seasonPick, seasonOptions[{teamId, team, p, points}], seasonDeadline, leaderboard, stats{lastRoundAverage, lastRoundMatches}}` | 백엔드 |
| `PUT /api/game/picks` · `PUT /api/game/season-pick` | 픽 저장 | 401(비로그인), 409(마감) | 백엔드 |
| `GET /api/game/leaderboard` · `GET /api/game/me` | 랭킹·내 기록 | `{participants, top[{rank, name, points}], model{rank, name, points}, me, aboveModel}` | 백엔드. 점수 = 맞힌 경기마다 `100 × (1 − 모델 확률)` |
| `GET` · `PUT /api/me/alerts` | 알림 설정 | `{teamIds[], lineup, bigChange, result, gameDeadline}` | 백엔드. 실제 푸시 발송은 별도 작업 |
| `GET /api/admin/overview` · `POST /api/admin/absences` | 관리자 | 배치 기록·데이터 검사·API 호출 수·결장 목록 / 결장 추가 후 재예측 | 백엔드 + 모델 (결장 → 예측 배치 입력) |

## 4. 지금 화면이 실제 API 없이 하는 것
- 순위 홈·원정 분리: 끝난 경기 목록으로 프론트가 계산
- 스코어 확률표: `features.xgHome·xgAway`로 프론트가 포아송 계산 (모델과 같은 식)
- 가상 매치업: `/api/ratings`의 `model` 계수로 프론트가 계산
- 팬 투표: 기존 `POST /api/matches/{id}/vote` 그대로 (PLAN 6절: 투표 전에는 참여 수만, 투표 후 비율 공개)
