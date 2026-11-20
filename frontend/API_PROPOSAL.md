# 프론트 시안 화면용 API 제안 (영훈 검토용)

> 11-19 · 모델 담당 작성 · **11-20 영훈과 합의한 내용 반영** (용어, 닉네임 프로필, C1/C2, 순이익 랭킹, features 키 규칙). 프론트는 시안(`docs/design/EPLPLUS_design_2026-11-16.pdf`)의 화면을 모두 만들었고,
> 아래 API는 **지금 mock(`npm run dev:mock`)에만 있다.** 응답 모양은 `docs/api/conventions.md`를 따른다
> (camelCase, 목록은 `{items}`, 시각은 UTC `Z`, 팀 요약은 `{id,name,shortName,tla,nameKo,crestUrl}`, 오류는 ProblemDetail).
> mock 응답 예시는 `src/api/mock/*.json`과 `src/api/mock/index.js`에 있다.

## 1. 모델 담당이 정한 것 (stage-4 '확정 전에 정할 것' 중)

| 항목 | 결정 |
|---|---|
| 1. 메뉴 | 시안대로 **리그(이번 라운드·뉴스·일정·결과·순위·시즌 예측) · 팀(팀 레이팅·가상 매치업) · 예측 게임 · 모델(성적·작동 원리·데이터·고지)** + 로그인. 모바일은 하단 탭(리그·팀·게임·모델·마이) |
| 2. 시안에만 있는 화면 | **모두 만든다.** 로그인·마이·예측 게임·랭킹·시즌 예측·가상 매치업·관리자·알림 설정·공유 이미지·확률 변화 기록 |
| 3. 배당 → 보상 배수 | (11-20) 예측 게임용 **보상 배수**로만 쓴다. 프론트에서 `1 ÷ (확률 × 1.05)`, 예측 시점 값으로 고정. 화면 용어는 '배당'·'베팅'·'걸기' 대신 '보상 배수'·'예측'·'참여 포인트'. API 필드는 `multiplier` |
| 5. 홈 주요 매치 | **이번 라운드(안 끝난 첫 라운드)의 남은 경기 중 두 팀 Elo 합 상위 5경기 자동 선정** (`prediction.features.eloHome + eloAway`) |
| 프로필·포인트 (11-20 합의) | 비밀번호·이메일 없이 **닉네임 프로필**. 마이페이지에 **보유 포인트(Deposit)**. 맞히면 **참여 포인트 × 보상 배수**. 포인트로 **꾸미기 아이템**(테두리·휘장·칭호·닉네임 색). **가상 포인트만**: 시작·출석·적중으로만 받고 충전·환전·선물 불가. 랭킹은 **예측 순이익** 순 |
| 4. 모델 연동 (11-20 합의) | `model_version` = `xg-poisson-v1`. `predictions.csv`에 `model_version`, `elo_home`… 열 추가 완료. 매일 10:00(KST) 배치, 10:30까지 S3 (경로는 영훈) |
| 6. API 키 (11-20) | 로컬 수집 = 모델 담당 키, AWS = 영훈 키. 하루 100회를 따로 씀 |

백엔드 순서 (11-20 합의): **A** (`prediction.features`, 예측 이력, `predictions.csv` S3 적재, `/api/ratings` · `/api/simulation` · `/api/predictions/performance`) → **8-b** → **B** (선수 상세·`keyPlayers`) → **C2** (아래 4절).
**C1**(프로필·포인트·예측 게임·상점·내 기록을 브라우저에 저장)은 프론트 `src/api/local`에 있다. 같은 주소·같은 응답 모양이라 C2가 열리면 `.env`에 `VITE_GAME_SERVER=on`만 넣으면 서버로 간다.

## 2. 기존 API에 필드 추가

### `prediction.features` (경기 목록·상세의 `match.prediction` 안, `predictions.features` jsonb 그대로)
키 규칙 (11-20): 홈·원정이 있는 값은 끝에 `Home`/`Away` (`eloHome`), 없는 값은 접미사 없음 (`likelyScore`, `pOver25`). CSV는 snake_case(`elo_home`), API는 camelCase
```json
{ "xgHome": 0.90, "xgAway": 1.79, "likelyScore": "0-1", "pOver25": 0.50,
  "eloHome": 1575, "eloAway": 1842, "attHome": 1.36, "dfnHome": 1.65, "attAway": 1.65, "dfnAway": 0.85 }
```
- 쓰는 곳: 경기 상세(예상 득점·스코어 확률표·확률의 근거), 홈 주요 매치 선정(Elo), 결과 화면
- 없으면 해당 칸만 빠지고 화면은 동작한다
- 모델 쪽 `predictions.csv` 열 (11-20 추가 완료): `predicted_at, model_version, fixture_id, kickoff_utc, date, home, away, home_apifootball_id, away_apifootball_id, p_home, p_draw, p_away, xg_home, xg_away, likely_score, p_over25, odds_home, odds_draw, odds_away, elo_home, elo_away, att_home, dfn_home, att_away, dfn_away` (`home_apifootball_id`·`away_apifootball_id`는 API-Football 팀 ID. 예정 경기는 서버 DB에 apifootball_fixture_id가 아직 없어서 시즌 + 이 두 ID로 찾는다. `odds_*`는 예전 이름 그대로 남긴 보상 배수 값. 프론트는 쓰지 않고 확률로 다시 계산)

### `GET /api/matches/{id}` → `predictionHistory`
```json
[{ "predictedAt": "2026-11-08T17:30:00Z", "pHome": 0.18, "pDraw": 0.22, "pAway": 0.60, "reason": "첫 예측 공개" }, ...]
```
- 확률이 바뀐 시점만. PLAN 5절 구조(예측 덮어쓰기)로는 못 만들어서 **예측 이력 테이블이 필요**하다
- 모델 쪽은 11-19부터 `predictions_history/`에 실행마다 사본을 쌓고 있다

### `GET /api/teams/{id}` → `rating`, `keyPlayers`
- `rating`: 아래 `/api/ratings`의 그 팀 항목
- `keyPlayers`: `[{id, name, position(GK·DF·MF·FW), status(available·doubt·out), xg, xa, attShare, dfnShare, photoUrl}]` (`photoUrl`은 API-Football 얼굴 사진, 없으면 프론트가 이니셜)
- 기존 FPL 모양(`webName`, `GKP·DEF·MID·FWD`, `a·d·i·s·u`)도 프론트가 받아서 바꾼다 (`src/lib/players.js`)

## 3. 새 API

| 메서드 · 주소 | 화면 | 응답 요약 | 만드는 쪽 |
|---|---|---|---|
| `GET /api/ratings` | 팀 레이팅, 가상 매치업, 팀·선수 상세 | `{asOf, items[{team, att, dfn, elo, attRank, dfnRank, eloRank, trend[{date, att, dfn, elo}]}], model{homeGoals, awayGoals, maxGoals, oddsMargin}}` | 모델 배치가 파일로 → 백엔드 서빙. `model`은 `model.json` 그대로 |
| `GET /api/simulation` | 시즌 예측, 순위 옆 우승 확률, 예측 게임 시즌 픽 | `{afterRound, simulations, remaining, items[{team, points, expectedPoints, title, top4, relegation}], titleTrend[{afterRound, title{TLA: p}}], keyMatch{matchId, team, base, ifWin, ifLose}}` | 모델 배치 (라운드 끝날 때 1번) |
| `GET /api/predictions/performance` | 모델 성적, 결과 | `{modelVersion, matchCount, throughRound, accuracy, hits, logLoss{model, elo, odds}, bootstrap{diff, lo, hi, significant}, cumulative[{round, model, elo}], calibration[{from, to, n, predicted, actual}], walkForward[...], rounds{"10": {matches[{matchId, hit, pActual, xgReal}], hits, upsets, logLoss, logLossElo}}}` | 모델 배치 |
| `GET /api/players/{id}` | 선수 상세 | `{player{..., team, shareRank, appearances, minutes}, games[{matchId, kickoffAt, opponent, venue, minutes, xg, xa, shots}], nextMatch, rating}` | 백엔드 (API-Football 선수 기록) |
| `GET /api/profile` · `POST /api/profile` | 시작하기·헤더·마이 | 만들기 요청 `{nickname, teamId, agreements{age, terms, alerts}}` → `me` / 400(닉네임 2~12자·필수 동의), 409(`nickname: taken`). 만들면 1,000P. `me` = `{nickname, admin, teamId, team, createdAt, storage, equipped{frame, emblem, title, name}, stats{picks, hits, settled, bestMultiplier, profit}}` / 프로필 없으면 401 | C1 브라우저 → C2 서버. C2는 만들 때 `{me, token, recoveryCode}`를 돌려주고 이후 요청은 토큰으로 |
| `GET /api/profile/nicknames/check?nickname=` · `POST /api/profile/logout` | 시작하기·마이 | `{nickname, available}` / `{}` | C1 → C2 |
| `GET /api/profile/list` · `POST /api/profile/switch` | 시작하기 | 이 브라우저의 프로필 목록 / 고르기 | **C1 전용**. C2에서는 `POST /api/profile/restore {recoveryCode}`로 대신 |
| `GET /api/me/wallet` | 마이페이지·헤더 | `{balance, inPlay, potential, profit, checkedInToday, history[{at, type(join·checkin·pick·refund·win·miss·shop·refill), text, delta, balance}]}` | C1 → C2 |
| `POST /api/me/check-in` | 마이페이지 | 하루 1번 +50P / 409(오늘 이미) | C1 → C2 |
| `GET /api/shop` · `POST /api/shop/{itemId}/purchase` · `PUT /api/me/equipped` | 꾸미기 상점·마이페이지 | 아이템 `{id, category(frame·emblem·title·name), name, price, color, shape, tag, achievement, owned, equipped}` / 구매 409(포인트 부족·이미 보유·업적 전용), 장착 `{category, itemId\|null}` | C1 → C2. 아이템 목록은 `src/api/local/shopItems.js` |
| `GET /api/game` | 예측 게임 | `{participants, round{matchday, matches(주요 매치 5경기 + multiplier{home, draw, away})}, myPicks{matchId: {choice, stake, multiplier, status}}, seasonOptions[{teamId, team, p, multiplier}], seasonPick, balance, rules{stakes, maxStake, seasonStakes}, leaderboard}` | C1 → C2 |
| `PUT /api/game/picks` · `PUT /api/game/season-pick` | 예측 저장 | 요청 `{picks: {matchId: {choice, stake}}}` / `{teamId, stake}` → 401, 400(참여 포인트는 50·100·300·500, 시즌 100·300·500·1000), 409(마감·포인트 부족) | C1 → **C2는 서버가 보상 배수를 그 시점 확률로 계산해 저장** |
| `GET /api/game/leaderboard` · `GET /api/game/me` | 랭킹·내 기록 | `{scope(server·browser·sample), participants, top[{rank, name, profit}], model{rank, name, profit, stake}, me{rank, name, profit}, aboveModel}` / `{balance, profit, rank, participants, modelProfit, picks[{match, choice, stake, multiplier, status, payout}], seasonPick}` | C2 서버. **순위 = 예측 순이익** (받은 포인트 − 참여 포인트, 출석·시작 보상 제외). C1은 나와 모델만 (`scope: browser`) |
| `GET` · `PUT /api/me/alerts` | 알림 설정 | `{teamIds[], lineup, bigChange, result, gameDeadline}` | 백엔드. 실제 푸시 발송은 별도 작업 |
| `GET /api/admin/overview` · `POST /api/admin/absences` | 관리자 | 배치 기록·데이터 검사·API 호출 수·결장 목록 / 결장 추가 후 재예측 | 백엔드 + 모델 (결장 → 예측 배치 입력) |

## 4. 포인트 규칙 (C1 프론트와 C2 서버가 같은 규칙)
- 시작 1,000P · 매일 출석 50P · 0P가 되고 진행 중인 예측이 없으면 매주 월요일 300P
- 경기마다 참여 포인트 50·100·300·500P 중 하나 (한 경기 최대 500P). 저장하는 순간 잔액에서 빠지고, 킥오프 전에 바꾸면 예전 참여 포인트를 돌려준 뒤 새로 참여한다
- 보상 배수는 **예측한 시점의** `1 ÷ (모델 확률 × 1.05)`를 소수 둘째 자리로 고정해 저장한다 (나중에 확률이 바뀌어도 그대로)
- 경기가 끝나면 맞힌 예측은 `floor(참여 포인트 × 보상 배수)`을 지급, 틀리면 0. 시즌 특별 예측은 시즌 종료 후 같은 방식
- 랭킹 = 예측 순이익 (정산된 예측의 받은 포인트 − 참여 포인트). 모델 기준선 = 26/27 끝난 경기마다 모델 예측에 50P를 썼다고 계산 (1.05 때문에 기대값이 약 −5%라 보통 마이너스)
- 상점 구매는 잔액에서 차감, 환불·선물·현금화 없음. 업적 아이템(트로피 휘장 · 개근상)은 조건 달성 시 지급
- 모든 변동은 거래 내역(`history`)에 한 줄씩 남긴다

### C2 (서버) 제안
- 프로필: 비밀번호 없이 닉네임 + 브라우저 토큰. 만들 때 복구 코드를 한 번 보여주고 서버에는 해시만 저장
- 예측 저장·보상 배수 고정·정산·랭킹은 서버만 계산 (브라우저 값은 믿지 않음)
- C2를 열 때 C1(브라우저) 기록은 옮기지 않고 '시즌 오픈'으로 새로 시작
- 횟수 제한: 발표 때 같은 와이파이(같은 IP)로 여러 명이 들어올 수 있으니 프로필 만들기는 IP당 넉넉히, 예측 저장은 토큰 단위로 제한
- 테이블(제안): `players`(닉네임·토큰 해시·복구 코드 해시), `wallet_tx`(거래 내역, 잔액은 합계 또는 캐시 컬럼), `picks`(player, match, choice, stake, multiplier, status), `season_picks`, `items`, `player_items`(보유·장착)

## 5. 지금 화면이 실제 API 없이 하는 것
- 순위 홈·원정 분리: 끝난 경기 목록으로 프론트가 계산
- 스코어 확률표: `features.xgHome·xgAway`로 프론트가 포아송 계산 (모델과 같은 식)
- 가상 매치업: `/api/ratings`의 `model` 계수로 프론트가 계산
- 팬 투표: 기존 `POST /api/matches/{id}/vote` 그대로 (PLAN 6절: 투표 전에는 참여 수만, 투표 후 비율 공개)

## 6. 모델 결과 파일 (11-20 A 작업 합의, 브랜치 `model-outputs`)
main과 이력이 없는 브랜치에 매일 배치 끝에 **추가만** 한다 (한 번 올린 파일은 고치거나 지우지 않음). 파일 이름 시각 = 계산 시각(UTC) = CSV 안 `predicted_at`.

| 파일 | 만드는 곳 | 서버 API |
|---|---|---|
| `predictions/predictions_<시각>.csv` | `model/step3_model.py --predict-only` (사본 `data/model/predictions_history/`) | 경기 목록·상세의 `prediction`, `predictionHistory` |
| `ratings/ratings_<시각>.json` | `model/export_outputs.py` | `/api/ratings` |
| `simulation/simulation_<시각>.json` | 〃 | `/api/simulation` |
| `performance/performance_<시각>.json` | 〃 | `/api/predictions/performance` (`basis: "replay"`) |

- 배치: `python model/daily_batch.py` = 수집 → 변환 → 예측 → 결과 파일 → `model/publish_outputs.py`(commit·push). 브랜치 작업 폴더는 저장소 옆 `<저장소>-model-outputs` (git worktree, 처음 한 번 `publish_outputs.py --init`)
- 모든 JSON 최상위에 `modelVersion`(`xg-poisson-v1`)과 `asOf`(계산 시각)
- 팀은 `{"apifootballId", "name"}`(API-Football 이름)으로만 쓴다 → **서버가 자기 teams 객체로 덮어서** 내려 준다
- 경기는 `fixtureId`(API-Football)로만 쓴다 → **서버가 자기 `matchId`를 붙여 준다**(못 찾으면 null). 프론트 링크는 `matchId`
- `ratings.items[].trend[].date`는 모두 ISO 날짜. 마지막 점이 '지금'(= `asOf` 날짜)
- `simulation.titleTrend`는 `[{afterRound, items[{team, p}]}]` (팀 객체가 서버에서 바뀌어도 그대로 쓰게 지도(map) 대신 목록), `keyMatch`는 `{fixtureId, team, base, ifWin, ifLose, swing}`
- `performance.rounds[k].matches[]`는 `{fixtureId, hit, pActual, xgReal, lossModel, lossElo}`. 26/27 성적은 같은 모델에 '경기 전' 피처만 넣어 다시 계산한 재현값(replay). 서버 `/api/predictions/accuracy`는 DB에 킥오프 전 저장된 실전 기록(`basis: "live"`) → 모델 성적 화면에서 둘을 나눠 보여 준다
- `predictionHistory[].reason`은 코드 `FIRST`·`UPDATE` (문구는 프론트: '첫 예측 공개'·'새 경기 결과 반영'). 확률이 안 바뀐 계산은 접으므로 마지막 줄 시각이 `match.prediction.predictedAt`보다 이를 수 있다
- 홈 주요 매치 Elo 합은 같은 `modelVersion`끼리만 비교한다 (서비스 모델 Elo K=20과 기준선 Elo K=30이 섞이지 않게, `xg-poisson-v1` 우선)
