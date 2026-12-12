# API 공통 응답 규칙

2-2a(2026-11-05)에 확정했고 2-2b에서 경기 중심 API를, 9-a(2026-11-20)에서 팀원 모델 연동(`features`, `predictionHistory`, 모델 결과 API 3개, `basis`)을, 5단계(2026-11-26)에서 예상 선발 rule-v1·핵심 선수·선수 사진(`keyPlayers`, `attShare`·`dfnShare`, `photoUrl`, `appearances`)을 더했고 같은 날 비중을 팀원 정의(반감기 10경기 가중, `keyPlayers` 6명)로 바꿨다. C2(2026-11-27)에서 예측 게임(닉네임 프로필·쿠키 세션·포인트·예측·정산·랭킹·꾸미기 상점, 아래 'C2 예측 게임')과 모든 `prediction`의 `multiplier`를 더했다. 선수 정보(2026-12-01, 아래 '선수 정보')에서 선수가 나오는 9곳에 한글 이름·사진·등번호·생년월일·나이·국적(`nameKo`, `photoUrl`, `shirtNumber`, `birthDate`, `age`, `nationality`, `nationalityKo`)을, 선수 페이지에 위키백과 이적(`transfers`)·위키데이터 경력(`career`)을, 팀 상세에 이번 창 이적(`transfers`)을 더했다. 베스트 11·선수 평점(2026-12-05, 아래 '베스트 11과 선수 평점')에서 베스트 11 API 3개와 라인업·선수 페이지의 API-Football 평점(`rating`, `averageRating`·`ratedMatches`)을 더했다. 예상 선발 자리(2026-12-06)에서 `predicted`의 `grid`·`formation`을 기준 경기 실제 라인업에서 물려받게 했다(응답 모양 그대로, 아래 '예상 선발 rule-v1'). 빈자리 다시 고르기(2026-12-12)에서 `predicted`의 대체 선수를 출전 시간에 더해 평소 자리까지 보고 고르게 했다(`method` `rule-v2`, 응답 모양 그대로, 같은 절). 치장 동기화(2026-12-09, 아래 'C2 예측 게임'의 치장)에서 상점 아이템을 팀원 시안(`shopItems.js`)과 같게 하고 분류 `bg`(프로필 배경, `equipped.bg`)를 더했다. 선수 검색(2026-12-09, 아래 '선수 검색')에서 검색창용 `GET /api/players/search`를 더했다. 베스트 11 개편(2026-12-09, 아래 '베스트 11과 선수 평점'의 '라운드 평점과 평소 자리')에서 베스트 11 라운드 상세 `players`에 그 라운드 경기 평점 `rating`과 이번 시즌 평소 자리 `usualX`·`usualY`를 더했다. 팀 시즌 기록(2026-12-10, 아래 '팀 시즌 기록')에서 팀 상세용 `GET /api/teams/{id}/season-stats`(성적·경기 통계·팀 평점과 20팀 중 순위·리그 평균)를 더했다. 백엔드 `/api/**`의 모든 응답에 적용하고, 새 API도 이 규칙을 따른다. 실제 응답은 [2-2a-examples.md](2-2a-examples.md), [2-2b-examples.md](2-2b-examples.md), [9-a-examples.md](9-a-examples.md), [5-examples.md](5-examples.md), [c2-examples.md](c2-examples.md), [player-info-examples.md](player-info-examples.md), [best-xi-ratings-examples.md](best-xi-ratings-examples.md), [predicted-grid-examples.md](predicted-grid-examples.md), [team-season-stats-examples.md](team-season-stats-examples.md)에 있다.

## 형식

| 규칙 | 내용 |
| --- | --- |
| 필드 이름 | camelCase (예: `kickoffAt`, `nameKo`, `pHome`) |
| 시각 | UTC ISO 8601, 끝에 `Z` (예: `2026-10-31T15:30:00Z`). DB에 저장된 값에 따라 초 아래 자릿수가 붙을 수 있다(예: `...:02.350707Z`). KST 변환은 프론트가 한다 |
| 날짜 | 시각이 없는 날짜는 `YYYY-MM-DD`, 시간대 없음 (예: 선수 `birthDate` `2001-09-05`). 변환하지 않고 그대로 보인다 (12-01) |
| 빈 값 | 필드를 빼지 않고 `null`로 내려준다. 빈 목록은 `[]` |
| 목록 | 배열을 그대로 내보내지 않고 `{"items": [...]}`로 감싼다. 페이지 정보 등은 같은 객체에 필드를 더해서 붙인다(예: 뉴스의 `page`·`size`·`hasNext`) |
| 팀 | 팀이 나오는 곳은 어디서나 같은 요약 모양 `{id, name, shortName, tla, nameKo, crestUrl}` |
| 확률 | `pHome`·`pDraw`·`pAway`는 0~1 숫자(합 1). 퍼센트 변환은 프론트가 한다. 어느 행을 보여줄지는 아래 '예측 표시와 인정 규칙' |
| 응답 객체 | 엔티티를 그대로 내보내지 않고 응답용 record를 따로 둔다 |

## 오류

Spring Boot ProblemDetail(RFC 9457) 형식이고 `Content-Type`은 `application/problem+json`이다.

```json
{"title": "Not Found", "status": 404, "detail": "Team 999 not found", "instance": "/api/teams/999"}
```

| 상황 | 상태 |
| --- | --- |
| 없는 리소스 (없는 팀·경기·선수 id, 그 경기 두 팀 소속이 아닌 선수의 서랍, 저장되지 않은 베스트 11 라운드, `/api` 아래 없는 경로) | 404 |
| 잘못된 파라미터 (형식이 틀린 날짜, 숫자 자리에 문자, 허용 범위 밖 값, 허용되지 않은 `sort`, 투표 `choice`가 `HOME`·`DRAW`·`AWAY`가 아님, 본문이 JSON이 아님, 뉴스 `q`가 2~50자가 아님, 선수 검색 `q`가 없거나 공백·구분 기호만 있거나 50자를 넘음, 클릭 id가 64자 16진수가 아님) | 400 |
| 다른 사이트의 `Origin`으로 온 뉴스 클릭, C2 게임 쓰기(POST·PUT·DELETE) | 403 |
| 뉴스 클릭이 IP·기사당 분당 10번 또는 IP당 분당 300번을 넘음, C2 프로필 만들기 IP당 분당 30번·복구 코드 입력 IP당 분당 10번·복구 코드 새로 받기 IP당 분당 10번·예측 저장 프로필당 분당 30번을 넘음 (모두 서버마다 센다) | 429 |
| C2: 프로필이 필요한 API에 쿠키가 없거나 세션이 없음·만료 (`profile required`) | 401 |
| C2: 게임 쓰기가 행 잠금을 2초 안에 얻지 못함, 데드락·직렬화 실패 (SQLState `55P03`·`40P01`·`40001`, `Busy; try again in a moment`) | 503 |
| 투표 마감 (상태가 `SCHEDULED`·`TIMED`가 아님(`POSTPONED` 포함) 또는 킥오프 시각이 지남). `detail`에 이유 | 409 |
| C2: 닉네임 중복·예약, 출석 중복, 예측 마감, 포인트 부족, 이미 보유·업적 전용 아이템 등 (문구는 아래 'C2 예측 게임') | 409 |

`/api/**` 아래의 없는 경로는 `index.html`로 넘기지 않고 404를 준다. 그 밖의 경로만 프론트 라우팅용으로 `index.html`을 준다.

## 파라미터 세부

| 항목 | 규칙 |
| --- | --- |
| 날짜 `from`·`to` | `YYYY-MM-DD`. **KST 날짜**로 해석하고 둘 다 포함한다. 예: `from=2026-11-01&to=2026-11-01`은 UTC `2026-10-31T15:00Z` 이상 `2026-11-01T15:00Z` 미만 |
| 페이지 `page` | **0부터** 시작한다 |
| 개수 `size`·`limit` | 기본 20, 1~50. 범위를 벗어나면 잘라 쓰지 않고 400 |
| 정렬 | 같은 조건이면 항상 같은 순서가 나오도록 끝에 보조 정렬을 둔다 (경기: 킥오프 → id, 뉴스: 발행 시각 → id, 뉴스 조회순: 조회 수 → 발행 시각 → id) |

## 설정값

| 설정 | 환경변수 | 기본값 | 용도 |
| --- | --- | --- | --- |
| `app.season` | - | `2026` | 현재 시즌(시작 연도). 경기·순위 조회의 기준 |
| `app.prediction.model-version` | `PREDICTION_MODEL_VERSION` | `elo-baseline-v1` | 화면에 보여줄 예측 모델. 쓰는 방식은 아래 '예측 표시와 인정 규칙' |
| `app.game.season-deadline` | - | `2027-01-31T23:59:00Z` | C2 시즌 특별 예측 마감(UTC) |
| `app.game.session-ttl` | - | `90d` | C2 세션 쿠키·세션 행의 만료(마지막 사용 뒤) |
| `app.game.lock-timeout` | - | `2s` | C2 게임 쓰기가 행 잠금을 기다리는 최대 시간(넘으면 503) |
| `app.game.settle.*` | - | `interval=5s`, `max-matches=2`, `max-profiles=200`, `max-time=150ms` | C2 전체 정산: 서버마다 간격, 요청 한 번의 상한(끝난 경기 수·시도하는 프로필 수·시간). 11-29 `max-picks`에서 이름을 바꿨다(정산한 예측 수가 아니라 시도한 프로필 수) |
| `app.game.limits.*` | - | 프로필 30, 복구 10, 예측 저장 30 (분당) | C2 횟수 제한(서버마다). 복구 코드 새로 받기는 복구와 같은 수를 따로 센다 |
| `app.game.cache-ttl` | - | `10s` | C2 게임 읽기의 서버별 캐시(시즌 경기 요약·모델 기준선·시즌 선택지). `0s`면 캐시하지 않는다 |

C2 설정은 기본값이 코드에 있어 EC2 환경변수(`web-bootstrap.sh`의 키 목록)를 더하지 않는다.

## 예측 표시와 인정 규칙

2-2b 보완(2026-11-07)에 정리했다. 기획서 5절 '화면 표시'와 '예측 확정 시점'을 따른다.

| 규칙 | 내용 |
| --- | --- |
| 인정되는 예측 행 | 킥오프 전에 계산된 예측만 인정한다(`predicted_at < kickoff_at`, SQL에서 건다). |
| 표시용 예측 | 인정되는 행 중 설정 모델(`app.prediction.model-version`) 행 → 없으면 `elo-baseline-v1` 행 → 둘 다 없으면 `null`. 모양은 `{modelVersion, pHome, pDraw, pAway, predictedAt, features, multiplier}` (`features`는 9-a, `multiplier`는 C2에서 추가) |
| `multiplier` (C2) | 이 확률로 계산한 지금의 예측 게임 보상 배수 `{home, draw, away}`: 1 ÷ (확률 × 1.05)를 소수 둘째 자리로 반올림(프론트 `toMultiplier`와 같은 double 연산, 값은 `2.30`처럼 소수 둘째 자리까지). 확률이 0이면 그 결과는 `null`. 가상 포인트용 숫자이며 실제 돈과 무관하다. 예측을 저장하면 그 순간 값이 예측에 고정된다 |
| `features` (9-a) | 그 행의 `predictions.features`(jsonb)를 그대로 내보낸다. 없으면 `null`. 키는 camelCase이고 홈·원정이 있는 값은 끝에 `Home`/`Away`, 없는 값은 접미사가 없다. `elo-baseline-v1`은 `{eloHome, eloAway, eloDiff}`(V9가 예전 `homeElo`·`awayElo` 키를 바꿨다), `xg-poisson-v1`은 `{xgHome, xgAway, likelyScore, pOver25, eloHome, eloAway, attHome, dfnHome, attAway, dfnAway}`(팀원 CSV 열을 camelCase로, 빈 값은 `null`). 모델마다 키가 다르므로 프론트는 없는 키를 견뎌야 한다 |
| 표시용 예측을 쓰는 곳 | `/api/matches` 목록, `/api/teams/{id}`의 `upcomingMatches`, `/api/players/{id}`의 `upcoming`, `/api/matches/{id}`의 `match.prediction`과 `headToHead.matches`(이번 시즌 행만. 지난 시즌 행(`fduk_results`)은 `id`·`matchday`·`prediction`이 `null`). 확률이 나오는 곳은 모두 같은 규칙이다 |
| 경기 상세 | 확률은 `match.prediction` 하나뿐이다. `result.aiPick`·`aiHit`도 이 값(사용자가 실제로 본 확률)으로 판정하고, 없으면 둘 다 `null` |
| 모델 성적 | `/api/predictions/accuracy`(경기 상세 `modelScore`)는 기준선으로 대신하지 않고 설정 모델과 기준선을 각각 집계한다. 인정되는 행만 대상이다. 그래서 설정 모델 행이 무효인 경기는 화면에서 기준선 확률이 보여도 모델 성적에는 들어가지 않는다 |
| 팀원 모델 행 (9-a) | `xg-poisson-v1` 행은 팀원 배치 파일에서 적재한다. `predictedAt`은 파일의 계산 시각이고, 늦게 올라와도 킥오프 전에 계산한 줄이면 인정한다(표시 행은 킥오프 전 계산 중 가장 늦은 것). 그래서 이미 끝난 경기의 표시 확률이 나중 적재로 바뀔 수 있다(기획서 5절 '킥오프 전만 덮어쓴다'와 다른 점, intent 9-a 5) |

## 예측 이력 (`predictionHistory`, 경기 상세, 9-a)

| 규칙 | 내용 |
| --- | --- |
| 저장 | `prediction_history`(V9)에 (경기, 모델, 계산 시각)마다 한 행. 팀원 모델은 모든 계산, Elo 기준선은 값이 바뀐 계산을 남긴다 |
| 어느 모델 | `match.prediction.modelVersion`(실제로 보인 모델). 설정 모델 행이 없어 기준선이 보였으면 기준선 이력. `match.prediction`이 `null`이면 `[]` |
| 어느 행 | 인정되는 행만(`predicted_at < kickoff_at`), 계산 시각 오름차순. 바로 앞 행과 확률 셋이 같으면 접는다(앞 행이 남는다). 그래서 확률이 바뀐 시점만 나온다 |
| 모양 | `[{predictedAt, pHome, pDraw, pAway, reason}]`. 없으면 `[]` |
| `reason` | 첫 행 `FIRST`, 나머지 `UPDATE`. 저장하지 않고 응답 때 정한다. 화면 문구('첫 예측'·'확률 변화')는 프론트가 정한다 |
| 마지막 행 | 확률은 `match.prediction`과 같다. 다만 팀원 모델은 `match.prediction`이 '킥오프 전 마지막 계산'이라, 마지막 기록의 `predictedAt`(그 확률이 처음 나온 계산)이 `match.prediction.predictedAt`보다 이를 수 있다. Elo 기준선은 둘이 같다 |

## 2-2a API 요약

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/teams` | `{items: [팀 요약]}` | 영문 `name` 순 |
| `GET /api/teams/{id}` | `{team, startingXI, squad: {gkp, def, mid, fwd}, unavailable, upcomingMatches, keyPlayers, transfers}` | `squad`는 status가 `u`·`n`이 아닌 선수, 각 포지션 목록은 출전 시간 많은 순 → 이름순. `unavailable`은 status가 `i`·`s`·`d`인 선수만(같은 순서, 2-2b 변경), 5단계부터 원소마다 `attShare`·`dfnShare`. `startingXI`는 아래 '시즌 주요 선발'. `upcomingMatches`는 지금 이후 킥오프하는 현재 시즌 경기, 킥오프 순 최대 5개. `keyPlayers`는 아래 '핵심 선수와 기여 비중'(5단계). 선수 정보(12-01): `squad` 원소에 7개 모두, `startingXI` 선수에 `nameKo`·`photoUrl`·`shirtNumber`, `unavailable`·`keyPlayers` 원소에 `nameKo`·`photoUrl`, 맨 끝 `transfers`(가장 최근 이적 시장 창에 들어온·나간 선수, 아래 '선수 정보') |
| `GET /api/matches` | `{items: [경기 요약]}` | 경기 요약은 `{id, season, matchday, kickoffAt, status, home, away, homeScore, awayScore, prediction}`, `prediction`은 표시용 예측(2-2b 보완). 킥오프 오름차순 |
| `GET /api/standings` | `{items: [순위 행]}` | `position` 순. 행마다 `updatedAt` |
| `GET /api/players?sort=goals\|assists\|points&limit=` | `{items: [순위 행]}` | 기본 `sort=goals`. `points`는 공격포인트(goals + assists)이며 FPL 포인트가 아니다. 표시 순서는 기준값 → 출전 시간 적은 순 → `webName` 순. `rank`는 공동 순위: 기준값이 같으면 같은 `rank`, 다음 `rank`는 그 인원만큼 건너뛴다(1, 1, 3). 2-2b 변경. 12-01부터 행마다 `nameKo`·`photoUrl` |
| `GET /api/news?team=&sort=&q=&page=&size=` | `{items, page, size, hasNext}` | `sort`(11-27): `latest`(기본, 발행 시각 최신순) 또는 `views`(**최근 7일** 발행 기사만, `clickCount` 많은 순 → 발행 시각 최신순 → id). 그 밖의 값은 400. `q`(11-27): 앞뒤 공백을 뺀 2~50자, `title`·`titleKo`·`summaryKo` 부분 일치(대소문자 무시, `%`·`_`·`\`는 글자 그대로). 주면 빈 값·1자도 400이니 검색어가 없으면 보내지 않는다. `team`·`sort`·`q`·`page`·`size`는 함께 쓸 수 있다. 원문 요약(`summarySrc`)은 찾지도 내려주지도 않는다. `clickCount`(V10)는 조회 수다(아래 `POST /api/news/{id}/click`). `teams`는 기사 관련 팀 요약 배열(리그 전체 기사는 `[]`). `titleKo`·`summaryKo`는 수집 때 기사마다 한 번 만든 AI 한국어 제목·요약이다(7-1): `titleKo`가 null이면 요약 대기·실패라 영어 `title`만 보인다, `summaryKo`만 null이면 원문 요약문이 없던 기사(제목만 번역). `thumbnailUrl`(V10)은 RSS의 사진 주소 하나이고 없으면 null이다: https, 매체별 허용 호스트(BBC `ichef.bbci.co.uk`, Sky `e0`·`e1`·`e2.365dm.com`(11-27), Athletic `static01.nyt.com`), 500자 이하만 남긴다. 허용 목록에서 빠진 호스트의 저장된 사진은 다음 뉴스 적재 때 null이 된다. 사진은 원 매체 서버에 있고 우리가 받거나 옮기지 않으므로 화면에 출처(© BBC Sport 등)를 함께 보인다. 기사는 지우지 않는다(11-26) |
| `GET /api/meta/freshness` | `{items: [{source, lastSuccessAt, lastStatus, lastRunAt}], oldestSuccessAt}` | 실행 기록이 있는 모든 소스, 이름순. `lastSuccessAt`은 마지막으로 정상 확인한 시각이다. `success` 또는 `partial`로 끝난 마지막 실행의 종료 시각이고, 넣은 행이 0개인 실행(새 경기가 없어 날짜 조회만 한 실행, 이미 저장된 것보다 오래된 원본이라 모두 막힌 실행 등)도 포함한다. 그래서 데이터가 마지막으로 바뀐 시각이 아니다. 그런 실행이 없으면 `null`. `partial`(V7)은 수집 실패가 섞였거나, 예상 밖 이유로 건너뛴 행이나 데이터가 빠진 경고가 있었던 실행이다(선수 매핑 경고만으로는 `success`). `lastStatus`는 그 소스의 원본 종류별(collection_runs `details.key`의 `raw/{원본 종류}/`, 예: collect-fpl의 `fpl-bootstrap`·`fpl-fixtures`) 마지막 실행 중 가장 나쁜 상태다(`failed` > `partial` > `success`). 원본 종류를 모르는 V7 전 행은 그보다 나중인 원본 종류가 있는 실행이 없을 때만 센다. `lastRunAt`은 마지막으로 끝난 실행의 종료 시각이다(끝난 실행이 없으면 둘 다 `null`). 3단계 리뷰 반영 ② 보완 변경. `oldestSuccessAt`은 `lastSuccessAt`이 있는 소스들 중 가장 오래된 값(하나도 없으면 `null`). 9-a부터 `model-batch`(팀원 모델 결과)는 `items`에는 있지만 `oldestSuccessAt` 계산에서는 뺀다(팀원이 배치를 하루 쉬어도 사이트 전체가 오래된 데이터로 보이지 않게). 12-05부터 `load-ratings`(선수 평점 백필 `{"mode": "ratings"}`, 배포 때 손으로 한 번 돈다)도 같은 이유로 뺀다(그 뒤로 다시 돌지 않아 시각이 늘 오래돼 보인다) |

## 2-2b API 요약

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/matches/{id}` | `{match, predictionHistory, scorers: {home, away}, comparison, headToHead, unavailable: {home, away}, stats, modelScore, vote, result}` | `match`는 경기 요약 + `updatedAt`이고 확률은 `match.prediction` 하나뿐이다(최상위 `prediction`은 2-2b 보완에서 제거). `predictionHistory`는 그 확률의 변화 기록(9-a, 위 '예측 이력'). `scorers`는 `player_match_stats`의 `goals > 0` 선수 `{id, webName, goals, nameKo, photoUrl}`(득점 많은 순 → 이름순, 기록 없으면 `[]`. `nameKo`·`photoUrl`은 12-01, 선수 행이 없으면 `null`). `unavailable` 원소에도 12-01부터 `nameKo`·`photoUrl`. `comparison`은 두 팀 순위표 행 `{home, away}`(둘 다 없으면 `null`). `headToHead`는 이 경기 킥오프 이전의 종료된 맞대결(시즌 무관) 최근 5개 `{matches, homeWins, draws, awayWins}`, 승·패는 **이 경기의** 홈·원정팀 기준. 출처는 시즌으로 나눈다(12-01): 이 경기 시즌은 `matches`, 그 전 시즌은 `fduk_results`(V8, `season` < 이 경기 시즌). 2025/26 경기는 두 표에 다 있지만 `fduk_results` 쪽을 쓴다(그 시즌 순위는 적재하지 않아 경기 상세가 빈 화면이고, 지난 시즌 화면은 MVP 범위 밖, PLAN 11-09). `fduk_results`는 `teams.fduk_name`으로 잇고, `match_date`(영국 날짜)가 이 경기 킥오프의 영국 날짜(Europe/London)보다 앞선 경기만이다. 두 팀 중 `fduk_name`이 없는 팀이 있으면 이번 시즌 행만 나온다. 두 출처에서 각각 최대 5개를 읽어 합친 뒤 최신순 5개. 지난 시즌 행(`fduk_results`)은 `id`·`matchday`·`prediction`이 `null`이고, `kickoffAt`은 그 날짜의 00:00Z라 시각은 의미 없다(날짜만). `unavailable`은 팀 상세와 같은 모양. `stats`는 `match_stats` 원본 `{home, away, fetchedAt}` 또는 `null`이다. 외부 API 원본이므로 프론트는 텍스트로만 렌더링한다(HTML로 삽입하지 않는다). `modelScore`는 `/api/predictions/accuracy`와 같은 객체. `vote`는 `{home, draw, away, total, open}`(행이 없으면 0). `result`는 FINISHED일 때만 `{actual, aiPick, aiHit, fanPick, fanHit}`, `aiPick`은 `match.prediction`으로 판정 |
| `GET /api/matches/{id}/lineups` | `{home, away}` | 팀마다 `{team, kind, formation, method, hitCount, available, players}`. 포메이션 이름(`formation`)은 API-Football 값(예 `"4-2-3-1"`)이다. `official`·`actual`은 그 경기 값이고, `predicted`는 기준 경기 실제 라인업에서 11명 자리를 모두 물려받았을 때만 그 경기 값, 아니면 `null`이다(12-06, 아래 '예상 선발 rule-v1'. 기획서 6-1절의 '예상 선발에는 포메이션 이름을 붙이지 않는다'와 다르다). 보여주는 단계는 `actual` → `official` → `predicted` 중 있는 것. `available`은 그 팀에 있는 단계(`predicted`, `official`, `actual` 순). `players`는 `{id, webName, position, line, order, grid, badge, inPredicted, nameKo, photoUrl, shirtNumber}`, 줄(GKP→FWD) → `order` 순(뒤의 셋은 12-01 선수 정보, `webName`처럼 `players` 값이라 매핑에 실패한 자리는 `null`). `predicted`는 적재 뒤 계산이 만든다(5단계 rule-v1, 12-12부터 rule-v2, 아래 '예상 선발 rule-v1·rule-v2'). `webName`·`position`은 `players` 테이블 값이라 없는 선수면 `null`. `grid`는 API-Football 경기장 위치 `"행:열"`(예 `"4:2"`)다. 행 1이 골키퍼이고 숫자가 클수록 앞쪽이며, 열 1은 그 팀의 왼쪽(왼쪽 풀백 쪽)이다. 4-2-3-1이면 행이 5개라 `line`(줄 4개)과 다를 수 있다. `predicted`는 `formation`처럼 11명 모두 자리를 물려받았을 때만 있고 아니면 11명 모두 `null`이다(12-06). 값이 없는 행도 `null`이다. 선수 매핑에 실패한 자리는 `id`·`webName`이 `null`이어도 `grid`는 있다. `inPredicted`는 `official`·`actual`일 때만 값이 있고, 그때도 매핑에 실패한 자리(`id`가 `null`)는 예상 선발에 있었는지 알 수 없어 `null`이다. 라인업이 없는 팀은 `null`(경기가 있으면 200). 12-05부터 `players` 원소 끝에 `rating`(아래 '베스트 11과 선수 평점') |
| `GET /api/matches/{id}/players/{playerId}` | `{player, thisMatch, recent}` | `player`는 `{id, webName, position, team, status, news, chanceOfPlayingNext, nameKo, photoUrl, shirtNumber, birthDate, age, nationality, nationalityKo}`(`nameKo`부터 12-01 선수 정보). `thisMatch`는 그 경기 기록 `{started, minutes, goals, assists, yellowCards, redCards, saves, bps, xg, xa}` 또는 `null`. `recent`는 그 경기 킥오프 **이전**의 종료 경기 최근 5개(최신순). 선수가 두 팀 중 하나에 지금 소속이거나 그 경기 기록이 두 팀 중 하나 소속으로 있어야 하고, 아니면 404 |
| `POST /api/news/{id}/click` | 204 (본문 없음) | 11-27. 기사를 열기 직전에 프론트가 보낸다(`navigator.sendBeacon`). 조회 수를 `UPDATE … SET click_count = click_count + 1` 한 문장으로 1 올린다(동시에 눌러도 빠지지 않는다). 누가 눌렀는지·IP는 DB·로그에 남기지 않는다. `Origin` 헤더가 있으면 이 사이트와 같아야 한다(다르면 403). 제한은 두 겹이다(메모리, 넘으면 429, 11-27 리뷰 C2): IP·기사당 분당 10번(한 사람이 한 기사를 되풀이해 올리지 못하게), IP당 분당 300번(모든 기사 합. 발표장처럼 여럿이 공인 IP 하나를 써도 막히지 않게). IP는 ALB가 붙인 `X-Forwarded-For`의 마지막 값이다(헤더가 여러 줄이면 마지막 줄의 마지막 값). 이 제한은 **서버마다** 세므로 서버가 N대면 N배까지 느슨해진다(감수). '같은 브라우저 하루 1회'는 프론트가 localStorage로 맡는다(발표장은 같은 와이파이라 IP·기사당 1회는 쓰지 않는다). id가 64자 소문자 16진수가 아니면 400, 없는 기사면 404. 확인 순서는 403 → 429(IP) → 400 → 429(IP·기사) → 404(기사 id는 형식을 본 뒤에만 제한 키로 쓴다) |
| `POST /api/matches/{id}/vote` | `{home, draw, away, total}` | body `{"choice": "HOME"\|"DRAW"\|"AWAY"}`(대문자만). 증가는 `INSERT ... ON CONFLICT (match_id) DO UPDATE SET <선택> = vote_counts.<선택> + 1` 한 문장. 404 → 400 → 409 순으로 확인한다 |
| `GET /api/predictions/accuracy` | `{modelVersion, baselineVersion, season, basis, accuracy: {matchCount, hits, rate}, logLoss: {model, baseline, betterThanBaseline}, vsFans: {matchCount, aiHits, aiRate, fanHits, fanRate}}` | 아래 '모델 성적'. `basis`는 9-a에서 추가, 항상 `"live"` |
| `GET /api/players/{id}` | `{player, seasonStats, upcoming, matchLog, transfers, career}` | `player`는 서랍 필드 + `newsAddedAt`, 5단계부터 `photoUrl`·`attShare`·`dfnShare`·`shareRank`(아래 '핵심 선수와 기여 비중'), 12-01부터 선수 정보 7개와 위키백과 이적 `transfers`·위키데이터 경력 `career`(아래 '선수 정보'). `seasonStats`는 `players` 시즌 누적 `{appearances, minutes, starts, goals, assists, cleanSheets, yellowCards, redCards, saves, xg, xa}`이고, `appearances`(5단계)만 이번 시즌 `player_match_stats` 행 수(= `matchLog` 길이. 0분 기록은 저장하지 않으므로 출전 경기 수)다. 12-05부터 `seasonStats` 끝에 `averageRating`·`ratedMatches`(아래 '베스트 11과 선수 평점'). `upcoming`은 팀 상세 `upcomingMatches`와 같다. `matchLog`는 현재 시즌 기록, 킥오프 오름차순 |

`recent`·`matchLog` 한 줄은 `{matchId, matchday, kickoffAt, status, opponent, homeAway, homeScore, awayScore, stats, rating}`이다(`rating`은 12-05, 아래 '베스트 11과 선수 평점'). `homeAway`·`opponent`는 그 경기 당시 소속(`player_match_stats.team_id`) 기준이라 이적한 선수도 맞게 나온다. `stats`는 `thisMatch`와 같은 모양이다.

## 예상 선발 rule-v1·rule-v2 (`/api/matches/{id}/lineups`의 `predicted`, 5단계, 12-12)

`lambdas/load_to_rds/predicted_lineups.py`가 적재 뒤(5분 예약·세션 시작·수동 `{"mode": "lineups"}`) 계산해 `lineups`(`kind = predicted`)에 쓴다. `method`는 12-12부터 `rule-v2`이고, 그 전에 계산해 고정된 행(킥오프 지남·공식 선발 도착)은 `rule-v1` 그대로 남는다. 규칙은 기획서 6-1과 `lambdas/README.md` '예상 선발 rule-v2'. 응답 모양은 2-2b 그대로다.

| 항목 | 규칙 |
| --- | --- |
| 누구 | 직전 유효 경기 선발에서 결장(부상·징계·이적·출전 가능성 50% 미만)을 빼고, 빈자리는 같은 포지션에서 출전 시간 순으로 채운다(`rule-v1`). `rule-v2`는 아래 `grid` 자리를 모두 알 때만, 출전 시간 순 대체 선수와 그 포지션 다음 후보 1명 중 평소 자리(그 팀 이번 시즌 실제 선발 2경기 이상의 평균 자리)가 빈 자리에 확실히 가까운 선수로 바꾼다. 줄이나 가운데·측면이 어긋날 때만 바꾸고 좌우만 다르면 바꾸지 않는다. 평소 자리를 모르는 선수는 고르지 않고(대체 선수였으면 그대로), 자리를 모르면 출전 시간 순 그대로다. 예: 리버풀 15R에서 수비형(3:2)·왼쪽 윙(4:1)이 빠지면 윙어 둘 대신 윙어 4:1·수비형 3:2 |
| 어느 경기 | 이번 시즌 `SCHEDULED`·`TIMED`이고 킥오프가 7일 안인 경기의 두 팀(그 팀 선수가 있을 때). 킥오프가 지나거나 그 팀 `official`·`actual`이 들어오면 더는 바뀌지 않는다(적중 수의 기준). 공식 선발이 먼저 들어온 팀은 `predicted`가 없다 |
| `line`·`order` | `line`은 지금 FPL 포지션(GKP·DEF·MID·FWD). `order`는 `grid`가 있으면 줄 안에서 `grid`(행, 열) 순(`official`·`actual`과 같은 뜻), 없으면 선수 id 순이라 왼쪽→오른쪽 뜻이 없다. `grid`가 없으면 화면은 줄 기준으로 같은 줄을 균등 분할한다 |
| `badge` | `"doubtful"`(FPL 출전 불투명 `d`이고 다음 경기 출전 가능성 50% 이상 또는 모름) 또는 `null` |
| `grid`·`formation` | 12-06부터 기준 경기(위 규칙의 '가장 최근 유효 경기')의 그 팀 `actual` 행에서 물려받는다(`lambdas/load_to_rds/lineup_grid.py`). 남은 선수는 그 경기에서 선 `grid`, 대체 선수는 뺀 선수의 `grid`(같은 포지션끼리. 한 포지션에서 둘 이상 빠지면 대체 선수의 평소 자리, 즉 그 팀 이번 시즌 실제 라인업에서 선 자리에 가까운 쪽으로 짝짓는다. 가까움은 12-07부터 앞뒤(어느 줄) > 넓이(가운데·측면, 좌우 무관) > 좌우 순으로 본다. 좌우를 오가는 윙어는 측면으로 남고, 좌우는 다른 것이 같을 때 가른다(왼쪽·오른쪽 풀백이 함께 빠지면 평소 쪽으로). 기록이 없으면 후보 순 ↔ `grid` (행, 열) 순). 실제 라인업 자리는 `player_id`로, 비어 있으면 `players.apifootball_id`로 찾는다. 11명이고 모두 정해졌을 때만 `grid`와 그 경기 `formation`을 주고, 하나라도 못 정하면(기준 경기 실제 라인업 없음, 자리를 못 찾은 선발, `grid` 없음, 11명 못 채움, 기준 경기 없음) 모두 `null`이다. 기준 경기 실제 라인업이 나중에 적재되면 그 뒤 계산에서 채워진다. 직전 경기 FPL 기록이 그 경기 실제 라인업보다 먼저 오면 기준 경기가 그 경기로 바뀌어, 실제 라인업이 들어올 때까지 열린 예상 행이 잠깐 `null`(줄 기준)로 돌아갔다가 다시 채워진다. 이미 고정된 행(킥오프 지남·공식·실제 있음)은 바뀌지 않아 12-06 전 계산이면 `null`로 남는다. 응답 모양은 2-2b 그대로 |
| 선수 수 | 보통 11명. 같은 포지션에서 채울 선수가 없으면 그 자리는 비어 11명보다 적다 |
| `hitCount` | `official`·`actual` 행에만: 예상 선발에도 있던 선수 수(매핑 실패 자리는 세지 않음, 분모는 11). 적재 단계가 쓰고, 공식·실제가 다시 적재돼 선수가 바뀌면 다시 센다. 그 경기에 `predicted`가 없으면 `null` |
| `inPredicted` | 2-2b 그대로. `official`·`actual`에서 `true`인 자리 수가 `hitCount`다 |

## 핵심 선수와 기여 비중 (`keyPlayers`, `attShare`·`dfnShare`, `photoUrl`, 5단계)

정의는 팀원(모델 담당)이 정했다(11-26). 모델의 팀 값이 반감기 10경기 EWMA라 비중도 같은 가중으로 센다. 계산은 `PlayerShareService` 한 곳이다.

| 값 | 식 |
| --- | --- |
| 가중치 | 그 팀의 이번 시즌 끝난(FINISHED) 리그 경기마다 `w = 0.5^(age/10)`. `age`는 **경기 수**이고 킥오프가 가장 늦은 경기가 0이다(matchday가 아니라 `kickoff_at` 순, 같으면 `match_id`). 선수 기록이 아직 없는 끝난 경기도 자리를 차지한다. `player_match_stats.team_id`가 그 팀인 행만 쓴다(이적 전 기록은 전 팀 몫) |
| `attShare` | Σ w·(xg + xa)<sub>선수</sub> ÷ Σ w·(xg + xa)<sub>팀 전체</sub>. NULL은 0 |
| `dfnShare` | Σ w·pw·minutes<sub>선수</sub> ÷ Σ w·pw·minutes<sub>팀 전체</sub>. pw는 지금 FPL 포지션(`players.position`)으로 GKP 1.0 · DEF 1.0 · MID 0.5 · FWD 0(팀원 가정값) |
| null | 분모가 0이면(그 팀 기록이 없음, 시즌 초, xg가 모두 NULL이면 `attShare`만, FWD뿐이면 `dfnShare`만) `null`. 분모가 있는데 그 팀 기록이 없는 선수는 `0` |
| 숫자 | 0~1, 소수 4자리(HALF_UP). 팀 안 합은 반올림 전 1이다. 퍼센트는 프론트가 만든다 |
| 순서 | 반올림 전 `attShare + dfnShare`(null은 0) 큰 순 → 가중 출전 시간 Σ w·minutes 큰 순 → `webName` → `id` |

| 필드 | 규칙 |
| --- | --- |
| `keyPlayers` (팀 상세) | `[{id, webName, position, status, chanceOfPlayingNext, xg, xa, attShare, dfnShare, photoUrl}]` 최대 **6명**. 지금 그 팀 소속이고 status가 `u`·`n`이 아닌 선수를 위 '순서'로(**GK 포함**, 부상·결장 `i`·`s`·`d`도 넣는다). 6명보다 적으면 있는 만큼. `position`·`status`는 FPL 코드 그대로(`GKP`…, `a`…. 화면 뜻 a→available, d→doubt, i·s→out은 프론트가 바꾼다). `xg`·`xa`는 표시용으로 **가중치 없는 그 팀 소속 시즌 합**이라 선수 페이지 `seasonStats.xg`(FPL 시즌 누적, 이적 전 팀 포함)와 다를 수 있다. 그 팀 기록이 없으면 `null` |
| `unavailable[]` (팀 상세·경기 상세) | 기존 필드 + `attShare`·`dfnShare`(그 선수 지금 소속 팀의 비중) |
| `player.attShare`·`dfnShare`·`shareRank` (선수 페이지) | 지금 소속 팀의 비중. `shareRank`는 그 팀 스쿼드(status `u`·`n` 제외, GK 포함) 안에서 `keyPlayers`와 같은 '순서'의 자리다(공동 순위 없음, 1~6이면 `keyPlayers`에 있다). 그 팀 기록이 없어 비중이 둘 다 `null`이거나 선수가 스쿼드 밖(`u`·`n`)이면 `null` |
| `photoUrl` (`keyPlayers[]`, 선수 페이지 `player`, 12-01부터 선수가 나오는 9곳 모두: 아래 '선수 정보') | API-Football 선수 사진 `https://media.api-sports.io/football/players/{players.apifootball_id}.png`. 짝(`apifootball_id`, V6)이 없으면 `null`이고 프론트가 이니셜을 그린다. 다른 사이트 사진은 쓰지 않는다. 짝은 라인업과 12-01부터 API-Football 팀 명단으로 찾는다 |

## 9-a API 요약 (팀원 모델 결과)

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/ratings` | 팀원 파일 그대로 + `generatedAt`. 모양은 팀원 브랜치 `model-outputs`의 파일(팀원 README는 `frontend/API_PROPOSAL.md` 6절을 가리킨다) `{modelVersion, asOf, items[{team, att, dfn, elo, attRank, dfnRank, eloRank, trend}], model}` | 팀 레이팅 |
| `GET /api/simulation` | 팀원 파일 그대로 + `generatedAt`. `{modelVersion, afterRound, simulations, remaining, items[{team, points, expectedPoints, title, top4, relegation}], titleTrend[{afterRound, items[{team, p}]}], keyMatch{fixtureId, matchId, team, ...}}` | 시즌 시뮬레이션 |
| `GET /api/predictions/performance` | 팀원 파일 그대로 + `generatedAt`, `basis: "replay"`. `{modelVersion, season, matchCount, throughRound, accuracy, hits, logLoss, bootstrap, cumulative, calibration, walkForward, rounds{"N": {matches[{fixtureId, matchId, ...}], ...}}}` | 재현 성적 (아래 '성적 두 종류') |

| 규칙 | 내용 |
| --- | --- |
| 어느 결과 | 종류마다 적재된 결과 중 `generatedAt`(파일 이름의 계산 시각, 초까지)이 가장 늦은 것. 같으면 모델 버전 순. 표시 모델(`app.prediction.model-version`)로 거르지 않는다(전환 전에도 팀원 결과가 보인다) |
| 응답 모양 | 팀원 파일 jsonb를 그대로 내보내고 서버는 `generatedAt`(와 performance의 `basis`)만 더한다. 이 세 API는 '응답 객체는 record를 따로 둔다'의 예외다. 서버가 정하는 키는 파일에 있으면 서버가 넣을 값과 같아야 한다: `generatedAt`은 파일에 있으면 안 되고, `basis`는 performance 파일의 `"replay"`만 받는다(팀원 파일이 재현 성적임을 밝힌다). 다른 값이면 적재가 거절하고, 응답 값은 늘 서버가 정한다 |
| 팀 객체 | `team`은 어디서나(`items[].team`, `titleTrend[].items[].team`, `keyMatch.team`) 팀 요약 `{id, name, shortName, tla, nameKo, crestUrl}`이다. 팀원 파일은 팀을 `{apifootballId, name}`(API-Football 팀 ID)으로 적고, 팀 정보의 기준은 우리 DB라 적재가 `teams.apifootball_id`로 찾아 우리 요약으로 바꾼다 |
| 경기 | 팀원 PC 배치 파일은 경기를 API-Football 경기 ID `fixtureId`로 적는다. 적재가 그 옆에 우리 경기 id `matchId`를 붙인다(`matches.apifootball_fixture_id` → 팀원 예측 이력의 `fixture_id`). 못 찾으면 `matchId`는 `null`. 예측 배치 Lambda(9-b) 파일은 처음부터 `matchId`이고, 적재가 옆에 `fixtureId`(`matches.apifootball_fixture_id`, 예정 경기처럼 없으면 `null`)를 붙인다. 어느 쪽이든 응답에는 `fixtureId`·`matchId`가 함께 있다 |
| 시각 | 팀원 파일의 `asOf`(계산 시각, 필수)는 파일 이름 시각(초까지)과 같아야 한다. 다르면 적재가 거절한다. 그래서 응답의 `asOf`(파일 그대로)와 `generatedAt`(서버가 더함)은 같은 값이다. `modelVersion`은 파일 그대로이고 저장 열 `model_results.model_version`이 된다 |
| 없음 | 적재된 결과가 없으면 404 ProblemDetail (`detail`: `No ratings result loaded yet` 등) |

**성적 두 종류**: `/api/predictions/performance`는 `basis: "replay"`다. 팀원이 1라운드부터 '그 경기 전 정보만으로' 예측을 다시 계산해 채점한 재현 성적이다. `/api/predictions/accuracy`(경기 상세 `modelScore`)는 `basis: "live"`다. DB에 실제로 킥오프 전 계산으로 인정된 예측(`predicted_at < kickoff_at`)만 채점한 실전 기록이다. 늦게 적재된 킥오프 전 계산도 실전에 들어간다(적재 시각은 `prediction_history.loaded_at`에 남는다).

## 모델 성적 (`/api/predictions/accuracy`, 경기 상세 `modelScore`)

| 항목 | 규칙 |
| --- | --- |
| `basis` (9-a) | 항상 `"live"`. 위 '성적 두 종류' |
| 결과 | 홈 스코어 기준 `HOME`·`DRAW`·`AWAY` |
| AI 선택 | 최대 확률의 결과. 최대값이 같으면 `HOME` → `DRAW` → `AWAY` 순으로 앞의 것 |
| 팬 선택 | 최다 득표. 최다가 둘 이상이면 `"SPLIT"`, 0표면 `null`. 이때 `fanHit`은 `null` |
| 적중률 대상 | 현재 시즌 FINISHED 경기 중 **인정되는** 화면 모델과 `elo-baseline-v1` 예측이 모두 있는 경기 (화면 모델이 기준선이면 그 하나). 기준선으로 대신하지 않는다 |
| Log Loss | 실제 결과에 준 확률의 −ln 평균. 확률이 `1e-6`보다 작으면 `1e-6`으로 자른다 |
| `betterThanBaseline` | 화면 모델 Log Loss < 기준선이면 `true`. 화면 모델이 기준선 자신이면 `null` |
| AI vs 팬 대상 | FINISHED 중 인정되는 화면 모델 예측이 있고 투표 합 1 이상이며 최다 득표가 동률이 아닌 경기 |
| 대상 0경기 | `matchCount` 0, 비율과 Log Loss는 `null` |
| 숫자 | 비율·Log Loss는 반올림하지 않은 실수. 퍼센트·소수점 처리는 프론트가 한다 |

## 시즌 주요 선발 (`startingXI`, 팀 상세)

2-2b(2026-11-05)에 11-05 실험 결과로 확정했다. 계산은 `StartingXiCalculator`가 한다.

```
{basis, formation, lineConfig, configMatches, matchCount, lines: {gkp, def, mid, fwd}}
선수: {id, webName, position, status, starts, minutes, nameKo, photoUrl, shirtNumber, usualX, usualY}   (nameKo~shirtNumber는 12-01 선수 정보, usualX·usualY는 12-11)
```

1. 현재 시즌(`app.season`) `player_match_stats`에서 경기마다 그 팀(`team_id`) 선발(`started`) 선수를 모아 `players.position`으로 GKP·DEF·MID·FWD 수를 센다. 11명이고 GKP가 1명인 경기만 유효하다. 줄 구성은 `"DEF-MID-FWD"` (예: `4-5-1`)
2. 대표 줄 구성은 가장 많이 나온 것. 횟수가 같으면 가장 최근 경기에 나온 것
3. 후보는 지금 그 팀 소속(`players.team_id`)이고 status가 `u`·`n`이 아닌 선수. 시즌 선발 수 → 출전 시간(둘 다 많은 순) → `webName` 순. 선발 수·출전 시간은 그 팀 소속으로 뛴 경기 기록의 합이다
4. GKP 1명, DEF·MID·FWD는 대표 줄 구성 수만큼 후보 상위에서 채운다. 후보가 모자라면 있는 만큼만 넣는다(빈자리를 다른 포지션으로 채우지 않음)
5. 유효 경기가 없으면 `basis="default"`, `lineConfig="4-3-3"`이고 `players`의 시즌 누적 `starts`·`minutes`로 같은 방식을 쓴다

| 필드 | 의미 |
| --- | --- |
| `basis` | `fpl-starts`(경기별 선발 기록으로 계산) 또는 `default` |
| `formation` | 항상 `null`. 실제 포메이션은 나중에 공식·실제 라인업 기반으로 계산할 때만 채운다 |
| `lineConfig` | 피치에 줄을 나누는 화면 배치용 값이다. 포메이션 이름으로 표시하지 않는다(`basis`가 `default`일 때의 `4-3-3`도 데이터에서 나온 값이 아니라 기본 배치다) |
| `configMatches` | 대표 줄 구성이 나온 경기 수 (`default`면 0) |
| `matchCount` | 줄 구성 계산에 쓴 유효 경기 수 (`default`면 0) |
| 선수 `starts`·`minutes` | 후보 정렬에 쓴 값 (`fpl-starts`면 경기 기록 합, `default`면 `players` 누적) |
| 선수 `usualX`·`usualY` | 평소 자리(12-11, 0~1, x 0 = 그 팀 왼쪽, y 0 = 골키퍼, 소수 셋째 자리). 베스트 11과 같은 정의(`UsualPosition`)지만 이번 시즌 **그 팀**의 끝난 경기 실제 라인업(`lineups` kind `actual`) grid만 쓴다. 선발 3경기 미만이면 `null`. 선수 선정·`lineConfig`에는 쓰지 않고, 화면은 줄 모양(줄 수·줄별 인원)을 그대로 둔 채 MID 아래·위 줄 나누기(usualY 낮은 쪽이 아래 줄)와 줄 안 좌우 순서에만 쓴다. 팀 상세 쿼리 +1 |

## 선수 정보 (12-01, 한글 이름·사진·등번호·생년월일·나이·국적·이적·경력)

intent [stage-player-info.md](../intent/stage-player-info.md), 예시 [player-info-examples.md](player-info-examples.md). 선수가 나오는 응답에 필드를 **더하기만** 했다(기존 필드는 그대로). 값이 없으면 필드를 빼지 않고 `null`, 빈 목록은 `[]`이다.

| 필드 | 타입 | 값 | `null`일 때 |
| --- | --- | --- | --- |
| `nameKo` | 문자열 | 한글 이름 (예: `"부카요 사카"`). 사전 `lambdas/common/names_ko.json`(키 FPL 선수 코드) | 사전에 없음(새로 온 선수 등) → `webName`을 보인다 |
| `photoUrl` | 문자열 | API-Football 사진 주소(위 '핵심 선수와 기여 비중'의 `photoUrl` 행) | 짝 없음 → 이니셜 |
| `shirtNumber` | 정수 1~99 | 등번호. API-Football 팀 명단, 지금 소속 팀 명단에 있을 때만. 같은 팀에 같은 번호가 있어도 어느 응답(라인업·스쿼드·결장 등)도 거르지 않고 그대로 낸다 | 사진 짝이 없거나 명단에 없음 |
| `birthDate` | `YYYY-MM-DD` | 생년월일 (아래 '생년월일') | 출처 셋 모두 없음 |
| `age` | 정수 | **KST 오늘** 기준 만 나이 (`birthDate`로 서버가 센다) | `birthDate`가 `null` |
| `nationality` | 문자열 | 국적 영어 원문(football-data, 예: `"England"`, `"Ivory Coast"`) | football-data 명단과 짝이 없음 |
| `nationalityKo` | 문자열 | 국적 한글(같은 사전, 예: `"잉글랜드"`). `USA`·`United States`처럼 같은 나라의 다른 표기는 같은 한글 | `nationality`가 `null`이거나 사전에 없음 |

| 응답 | 더한 필드 |
| --- | --- |
| 선수 페이지 `player` (`GET /api/players/{id}`), 서랍 `player` (`GET /api/matches/{id}/players/{playerId}`), 팀 상세 `squad.*[]` | 7개 모두 (선수 페이지는 `photoUrl`이 5단계부터 있다) |
| 라인업 `players[]` (`GET /api/matches/{id}/lineups`), 팀 상세 `startingXI.lines.*[]` | `nameKo`, `photoUrl`, `shirtNumber` |
| 결장 `unavailable[]`(팀 상세·경기 상세) | `nameKo`, `photoUrl`, `shirtNumber`(12-09: 화면 결장 목록이 있으면 사진 대신 쓴다) |
| 득점자 `scorers.*[]`, 선수 순위 `items[]` (`GET /api/players`) | `nameKo`, `photoUrl` |
| 선수 검색 `items[]` (`GET /api/players/search`, 12-09) | `nameKo`, `photoUrl` (처음부터 있다) |
| 핵심 선수 `keyPlayers[]` | `nameKo` (`photoUrl`은 5단계부터) |

**생년월일**: 출처 세 곳(FPL·football-data·위키데이터)의 값을 따로 저장하고 서버(`PlayerInfo`)가 하나를 고른다. 기본은 FPL 값이다. FPL 값이 1월 1일(임시값일 수 있다)이고 위키데이터·football-data가 같은 해의 다른 날이면 그 값(위키데이터 먼저), FPL과 football-data가 다른데 위키데이터가 football-data와 같으면 football-data 값, FPL 값이 없으면 football-data → 위키데이터 순이다. 위키데이터 값은 위키데이터와 짝지어진 선수만 있다(일 정밀도이고 값이 하나일 때).

**한글 이름 검수**: 사전의 첫 판은 Claude Code가 썼고, 주요 선수(팀마다 출전 상위 5명)는 영훈이 검수한다(사전의 `reviewed`, 응답에는 없다). 검수 전 표기가 바뀔 수 있다.

### 이적 (위키백과, 선수 페이지 `transfers`, 팀 상세 `transfers`)

출처는 영어 위키백과 'List of English football transfers <창>' 문서의 이적 표·임대 표다(결정 ④). 범위는 2025 여름·2025–26 겨울·2026 여름 세 창이고, 이적 시장 기간에는 하루 1회 새로 받는다. 우리 20팀이 낀 행만 있다. 위키에서 지워진 행은 응답에서 빠진다.

| 필드 | 값 |
| --- | --- |
| `date` | 이적·임대 시작 날짜 `YYYY-MM-DD` (위키 표의 날짜) |
| `window` | 이적 시장 창. 창이 열리는 연-월 `YYYY-MM`: `2025-06`(2025 여름), `2026-01`(2025–26 겨울), `2026-06`(2026 여름), 다음은 `2027-01`. 글자 순서가 시간 순서다 |
| `type` | `transfer` 또는 `loan` |
| `from`·`to` (선수 페이지) | `{team, name}`. `team`은 우리 팀이면 팀 요약, 아니면 `null`. `name`은 위키 표기 원문(예: `"Example Town"`, `"Unattached"`) |
| `fee` | 이적료 원문(각주 뺌, 예: `"£52m"`, `"Undisclosed"`, `"Free"`). 임대는 `null` |
| `feeType` | `amount`(금액), `undisclosed`(비공개), `free`(자유 이적·계약 만료), `unknown`(그 밖·빈칸). 임대는 `null` |
| `loanEndDate` | 임대 끝 날짜(위키에 날짜로 적혀 있을 때만, 아니면 `null`). 이적은 `null` |
| `sourceUrl` | 그 행을 읽은 위키 문서의 원문 주소(가능하면 그 판 `oldid`) |

- **선수 페이지 `transfers`**: 그 선수와 짝지어진 행 전부(모든 창), 날짜 최신순. 없으면 `[]`. 이름으로 짝을 짓기 때문에(정확 → 악센트 → 성만: 성만은 FPL 합류일 = 이적 날짜일 때만) 못 찾은 행은 선수 페이지에 나오지 않는다.
- **팀 상세 `transfers`**: `{window, in, out}`. `window`는 적재된 창 중 가장 최근 창이고, `in`은 그 창에 이 팀으로 들어온 행, `out`은 나간 행(각각 날짜 최신순)이다. 적재된 이적이 하나도 없으면 `transfers`가 `null`이다. 원소는 `{date, type, player, playerName, team, fee, feeType, loanEndDate, sourceUrl}`이다.
  - `player`는 FPL 선수와 짝지어졌으면 `{id, webName, nameKo, photoUrl}`, 아니면 `null`이다(유스·다른 리그 선수). `playerName`은 위키 원문 이름이라 늘 있다.
  - `team`은 **상대 팀**이다(들어온 선수면 보낸 팀, 나간 선수면 받은 팀, 모양은 `{team, name}`).

### 경력 (위키데이터, 선수 페이지 `career`)

출처는 위키데이터 소속 팀 문장(P54, 시작 P580·끝 P582·영입 방식 P1642)이다(결정 ⑩). 위키데이터 사람과 **이름과 생년월일이 둘 다 맞는** 선수만 경력이 있고, 짝이 없으면 `career`는 `[]`이다(지금 소속은 `player.team`으로 보인다). 국가대표·연령별 대표팀과 여자 팀 문장은 뺀다.

짝 단계(`load_to_rds/wikidata_careers.py`): ① 전에 저장한 위키데이터 ID → ② 이름이 정확·악센트로 맞고(전체 FPL 선수) 위키데이터 생년월일(일 정밀도)이 FPL 또는 football-data 생년월일과 같음 → ③ **성만 + 생년월일 + 같은 구단**: 그 사람이 나온 구단 결과(우리 팀) 선수 중 성만 맞고 생년월일(1월 1일 아님)이 같은 선수가 하나뿐. 어느 단계든 후보가 둘 이상이거나 한 선수를 두 사람이 원하면 짓지 않는다.

| 필드 | 값 |
| --- | --- |
| `fromYear`·`toYear` | 연도(정수). 위키데이터 날짜의 연도만 쓴다. `toYear`가 `null`이면 끝을 모르거나 지금 소속이다. 끝이 그 정밀도(연·월·일)로 보아도 시작보다 앞서는 문장(위키데이터 오류)은 끝을 버려 `toYear`가 `null`이고, 시작은 일·끝은 연처럼 정밀도만 달라 같은 해 안이면 끝을 남긴다(`fromYear` = `toYear`). `fromYear`가 `null`인 문장(시작 날짜 없음)은 맨 뒤에 온다 |
| `team` | 우리 20팀이면 팀 요약, 다른 구단이면 `null`(엠블럼 없음) |
| `teamName` | 위키데이터 영어 이름(예: `"Borussia Dortmund"`). 아래 '지금 소속 줄'은 우리 팀 이름(`teams.name`) |
| `teamNameKo` | 우리 팀이면 `teams.name_ko`, 다른 구단이면 위키데이터 한국어 라벨(없으면 `null` → `teamName`을 보인다) |
| `loan` | 임대(영입 방식이 loan) |
| `youth` | 2군·유스(U-21·Under-23s·B·II·Reserves·Academy·Jong·Castilla 등, 이름으로 판정) |
| `current` | 지금 FPL 소속 줄 하나만 `true`. `player.status`가 `u`(팀을 떠남)이면 모두 `false` |

- 순서: 시작이 이른 순 → 끝 → 위키데이터 문장 순. 화면은 "2019–2024 브렌트퍼드"처럼 연도 범위로 보인다(결정 ⑩).
- **지금 소속은 FPL 기준이다.** 지금 FPL 팀과 같은 구단의 끝 없는 1군 문장 중 가장 늦게 시작한 것이 `current`다. 그런 문장이 없으면(위키데이터에 이번 이적이 아직 없음) 지금 소속 줄을 하나 붙인다: `fromYear`는 FPL 합류일의 연도, 없으면 그 팀으로 들어온 가장 최근 위키백과 이적 날짜의 연도, `loan`은 그 이적이 임대인지다. 단 `player.status`가 `u`(팀을 떠남, FPL 팀이 옛 팀으로 남는다)이면 어느 줄도 `current`가 아니고(위키데이터에 옛 팀 문장이 끝 없이 남아 있어도) 지금 소속 줄도 붙이지 않는다(위키데이터 문장만).

### 출처 표시

- 국적·생년월일은 football-data.org와 FPL, 등번호·사진은 API-Football이다(데이터 출처 화면 `LegalPage`의 기존 항목).
- **이적(위키백과, CC BY-SA 4.0)**: 이적을 보이는 화면에 "출처: 위키백과 (CC BY-SA 4.0)"와 원문 링크(`sourceUrl`)를 함께 보인다(결정 ④, 라이선스 조건). `LegalPage` 데이터 출처에도 위키백과를 더한다.
- **경력(위키데이터, CC0)**: 출처 표시 의무는 없지만 `LegalPage` 데이터 출처 목록에는 적는다(결정 ⑩).

## 베스트 11과 선수 평점 (12-05, V17)

intent [stage-best-xi-ratings.md](../intent/stage-best-xi-ratings.md), 예시 [best-xi-ratings-examples.md](best-xi-ratings-examples.md). 베스트 11은 새 API 3개이고, 평점은 기존 응답에 필드를 **더하기만** 했다.

### 베스트 11 (FPL 공식 라운드 베스트 11)

출처는 FPL `/api/dream-team/{event}/`다. 화면·API 이름은 '베스트 11'(best-xi)이고, 선정 기준은 응답의 `basis: "fpl-round-points"`(FPL 라운드 점수)로 밝힌다. FPL 라운드가 끝나고(`finished`) 점수 확인(`data_checked`)까지 끝나면 수집(`collect_fpl_history`, 4시간마다)이 한 번 받고 적재가 한 번 넣는다. 그 뒤로는 **고치지 않는다**(적재 계정 `epl_loader`에 두 표의 UPDATE 권한이 없다). 다음 라운드가 확정될 때까지 직전 확정 라운드가 최신이다.

| 규칙 | 내용 |
| --- | --- |
| 시즌 | 이번 시즌(`app.season`)만 보인다. 지난 시즌 라운드는 DB에 있어도 나오지 않는다 |
| `round` | **FPL 라운드(게임위크) 번호**다. 연기 경기가 다른 라운드로 옮겨지면 경기 목록의 `matchday`(`/api/matches?matchday=`)와 다를 수 있다. FPL은 라운드 단위로 고르고 더블 게임위크면 두 경기 점수를 합친다 |
| 선정 당시 값 | 11명의 `points`·`position`·`team`은 선정 당시 값(스냅숏)이다. 팀은 그 라운드 FPL 경기 기록(`stats.bps`의 홈/원정 선수 목록)에서 읽어 1월 이적 뒤에도 지난 라운드는 그때 팀으로 보인다(경기 기록에 없으면 수집 때의 FPL 소속). 이름·사진·등번호(`webName`·`nameKo`·`photoUrl`·`shirtNumber`)는 지금 `players` 값이다 |
| `slot` | FPL 화면 자리 순서 1~11 (FPL이 포지션 순서 GKP → DEF → MID → FWD로 준다) |
| `formation` | 11명의 선정 당시 포지션을 센 `"DEF-MID-FWD"`(예: `"4-5-1"`). FPL 자리 번호는 쓰지 않는다. 적재는 GKP 1·DEF 3~5·MID 2~5·FWD 1~3인 라운드만 넣는다 |
| `totalPoints` | 11명 `points` 합 |
| `topPlayer` | 라운드 최고 선수(MVP, FPL `top_player`). `points`는 FPL 값. 11명 안이면 그 자리의 선정 당시 `position`·`team`, 11명 밖이면 지금 값 |
| `deadlineAt` | FPL 라운드 마감 시각 |
| 선수 id | `id`는 FPL 선수 id(`players.player_id`)라 시즌마다 바뀐다. 다음 시즌 전환 때 기록을 이을 수 있게 DB에는 선정 당시 FPL `code`도 저장한다(`best_xi_players.fpl_code`, `best_xi_rounds.top_player_fpl_code`, 응답에는 없다) |

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/best-xi` | `{season, basis, rounds, latest}` | `rounds`는 저장된 라운드 번호 오름차순, `latest`는 그 마지막 라운드의 상세(아래와 같은 모양). 저장된 라운드가 없으면 `rounds: []`, `latest: null`(200) |
| `GET /api/best-xi/rounds/{round}` | `{season, round, basis, deadlineAt, formation, totalPoints, topPlayer, players}` | `players`는 `slot` 순 11명 `{slot, points, id, webName, nameKo, position, team, photoUrl, shirtNumber, rating, usualX, usualY}`(끝의 셋은 12-09, 아래 '라운드 평점과 평소 자리'. `GET /api/best-xi`의 `latest`도 같다), `topPlayer`는 `{points, id, webName, nameKo, position, team, photoUrl, shirtNumber}`. 1~38 밖이면 400 `round must be between 1 and 38`, 숫자가 아니면 400, 저장되지 않은 라운드는 404 `Best XI for round 14 not found` |
| `GET /api/best-xi/selections?position=&limit=` | `{items: [{rank, selections, points, lastRound, id, webName, nameKo, position, team, photoUrl, shirtNumber}]}` | 이번 시즌 베스트 11에 든 횟수 순위. `position`은 `gkp`·`def`·`mid`·`fwd`(소문자만, 그 밖은 400 `position must be one of gkp, def, mid, fwd`), 생략하면 전체. 필터는 **선정 당시 포지션**으로 센다. `limit`은 기본 20, 1~50(400 `limit must be between 1 and 50`). 정렬은 `selections` → `points`(든 라운드들의 점수 합) → `webName` → `id`. `rank`는 `selections`만 보는 공동 순위(1, 1, 3). `lastRound`는 마지막으로 든 라운드. 행의 `position`은 (필터 안에서) 마지막으로 뽑혔을 때 포지션이고, `team`은 지금 소속이다(시즌 누적 순위라) |

#### 라운드 평점과 평소 자리 (12-09)

화면 표시용 필드다. FPL이 고른 11명·`formation`·`points`는 그대로이고, `players` 원소 **끝에만** 더했다(`topPlayer`·`selections`는 그대로). DB 변경은 없다.

| 규칙 | 내용 |
| --- | --- |
| 그 라운드 경기 | DB에 경기별 FPL 라운드가 없어 FPL 마감 시각으로 정한다. 이번 시즌 끝난(`FINISHED`) 경기 중 다음 라운드가 저장돼 있으면 `deadlineAt(N) ≤ kickoffAt < deadlineAt(N+1)`, N이 최신 라운드면 `kickoffAt ≥ deadlineAt(N)`이고 `matchday ≤ N`(진행 중인 다음 라운드 경기가 섞이지 않게). 12-09 기준 380경기 모두 `matchday`와 FPL 라운드가 같다. 더블 게임위크가 생기면 N+1이 저장되기 전과 뒤의 결과가 다를 수 있다 |
| `rating` | 그 라운드 경기의 API-Football 평점(위 '선수 평점'과 같은 `current_match_player_ratings`, 짝은 `players.apifootball_id`). 두 경기면 `null`이 아닌 평점의 단순 평균. 원래 값(소수 둘째 자리)으로 평균한 뒤 **한 번만** 소수 첫째 자리 HALF_UP(예: 8.10·7.65 → 7.875 → `7.9`). 짝이 없거나, 그 라운드 평점 행이 없거나, 모두 `null`이면 `null` |
| `usualX`·`usualY` | 이번 시즌 실제 선발(`lineups.kind = 'actual'`)의 `grid` 평균 자리, 0~1, 소수 셋째 자리 HALF_UP. 경기마다 `x = (열 − 0.5) / 그 행 인원`(0이 그 팀의 왼쪽), `y = (행 − 1) / (마지막 행 − 1)`(0이 골키퍼, 1이 가장 앞 줄. 행이 하나면 0)로 바꾼 뒤 단순 평균한다. lambda `load_to_rds/lineup_grid.py`의 `normalize`·`usual_positions`와 같은 정의다(같은 결과인지 `UsualPositionTests`의 golden 파일로 확인) |
| 평소 자리 경기 범위 | `kickoffAt < deadlineAt(N)`인 이번 시즌 끝난 경기와 그 라운드 경기. 그 뒤 경기는 넣지 않아 지난 라운드 화면이 나중에 바뀌지 않는다. 팀은 가리지 않는다(이적 전 팀 경기도 넣는다) |
| 슬롯 → 선수 | 슬롯의 `player_id`, 없으면 `apifootball_id`로 `players`를 찾는다. 한 경기에서 두 슬롯이 같은 선수로 풀리면 그 경기는 그 선수 평균에서 뺀다. `grid`를 해석할 수 없는 슬롯은 자리 계산에서 뺀다 |
| `usualX`·`usualY`의 `null` | 위 범위의 선발이 **3경기 미만**이면 둘 다 `null` |
| 화면에서 쓰는 법 (12-09 배치 개편) | 평균 자리라 **좌표로 그대로 쓰지 않는다**(그대로 쓰면 한쪽으로 쏠린다). `usualX`는 **같은 줄 안 좌우 순서**에만, `usualY`는 **MID 줄 나누기**에만 쓴다: MID를 `usualY` 순으로 정렬해 가장 크게 벌어진 곳이 0.12 이상이면 수비형·공격형 두 줄(MID 2명 이하·`usualY` 전부 `null`이면 한 줄, 나눈 한쪽이 1명이고 그 선수 `usualX`가 0.25 미만·0.75 초과(측면)여도 한 줄, `null`인 MID는 나머지 평균으로 정렬). 줄 안 자리는 `(i+1)/(n+1)`로 고르게, 같은 줄은 같은 높이. 피치 표시 포메이션은 줄별 인원(예: 4-1-4-1)이고 응답 `formation`(FPL 포메이션, 예: 4-5-1)은 그대로다. 프론트 `lib/bestXi.js` `layoutXi` |

[best-xi-ratings-examples.md](best-xi-ratings-examples.md)는 12-05에 실제로 호출한 응답 기록이라 이 세 필드가 없다.

### 선수 평점 (API-Football `games.rating`)

출처는 이미 수집 중인 API-Football `/fixtures?id=` 원본(`api-football-fixtures`)의 `players[].statistics[0].games.rating`이다(API-Football 추가 호출 0). 경기 통계와 같은 적재에서 쓰고, 같은 경기의 더 새 원본이 오면 덮는다. 경기·팀마다 가장 새 원본의 행만 보인다(뷰 `current_match_player_ratings`: 적재 계정에 DELETE가 없어 새 원본에서 빠진 선수 행이 표에 남는다).

| 규칙 | 내용 |
| --- | --- |
| 값 | 0 초과 10 이하 숫자, 소수 둘째 자리까지. DB가 `numeric(4,2)`라 서버는 늘 둘째 자리까지 쓴다(예: `8.10`, `6.85`. JSON 숫자라 `8.1`과 같다) |
| `null` | 평점 행이 없음(경기 전, 뛰지 않음, 짝 없음, 아직 원본이 없음) 또는 뛰었지만 API-Football 평점이 없음(짧게 뛴 교체 등). API-Football이 `"0"`으로 준 평점도 `null`이다(8라운드쯤부터 미출전 교체가 `rating "0"`·`minutes 0`으로 오지만 뛰지 않아 행이 없다. 뛴 선수의 `"0"`은 드물다: 로컬 원본 100경기에 1건) |
| 저장 대상 | 그 경기에서 뛴 선수(`minutes` 1 이상)만. 덜 채워진 응답은 팀 단위로 쓰지 않는다: 한 팀에서 뛴 선수나 평점이 있는 선수가 11명 미만이면 그 팀은 이전 원본의 값을 그대로 보인다(처음부터 그랬으면 `null`. 경기 통계·라인업의 '나쁜 응답은 덮지 않음'과 같다) |
| 짝 | 사진과 같은 `players.apifootball_id`. 짝이 없는 선수는 사진처럼 평점도 `null`이다. DB에는 API-Football 이름으로 행이 남아, 팀 명단 적재로 짝이 나중에 생기면 다시 적재하지 않아도 붙는다 |

| 응답 | 더한 필드 |
| --- | --- |
| 라인업 `players[]` (`GET /api/matches/{id}/lineups`) | `rating`: 그 경기 평점. 보이는 단계(`actual`·`official`·`predicted`)와 관계없이 선수 짝으로 찾는다(`predicted`는 보통 경기 전이라 `null`) |
| 선수 페이지 `matchLog[]`, 서랍 `recent[]` (같은 레코드) | `rating`: 그 경기 평점 |
| 선수 페이지 `seasonStats` | `averageRating`: `matchLog`(이번 시즌) 평점 중 `null`이 아닌 것의 단순 평균(출전 시간 가중 없음), 소수 둘째 자리 HALF_UP. 하나도 없으면 `null`. `ratedMatches`: 그 평균에 쓴 경기 수(정수, 0일 수 있다). 최소 경기 수는 없다(화면이 `ratedMatches`로 정한다) |

## 선수 검색 (12-09, 검색창)

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/players/search?q=` | `{items: [{id, webName, nameKo, position, team, photoUrl}]}` | 최대 8명. `team`은 팀 요약, `nameKo`·`photoUrl`은 없으면 `null`. 맞는 선수가 없으면 `items: []`(200) |

- **대상**: 리그에 남은 선수만. 스쿼드와 같은 기준으로 status `u`·`n`은 빼고 `a`·`d`·`i`·`s`(와 status 없음)는 넣는다
- **`q`**: 앞뒤 공백을 뺀 1~50자(code point). `q`가 없거나, 50자를 넘거나, 아래 정규화 뒤 빈 값(공백·구분 기호만)이면 400. 뉴스 `q`(2~50자)와 달리 한 글자도 받는다. 오류 `detail`에는 검색어를 넣지 않고 길이만 넣으며, 서버는 검색어를 로그에 남기지 않는다
- **정규화**(검색어와 이름 모두): 소문자 → NFKD로 나눠 결합 문자 삭제(é→e, ö→o) → 나뉘지 않는 글자 바꾸기(ø→o, đ·ð→d, ı→i, ł→l, ß→ss, æ→ae, œ→oe, þ→th) → 공백·`.`·`-`·`'`·`’`·`·` 삭제 → NFC(한글 음절 복원). DB 확장(unaccent) 없이 서버(`SearchText`)가 한다. 그래서 `반다이크`·`van dijk`, `odegaard`·`Ødegaard`, `SAKA`·`saka`는 같은 검색어다
- **찾는 이름**: `nameKo`, FPL 표시 이름(`known_name`), `webName`, 이름+성(`first_name second_name`). 이름마다 단어가 시작하는 자리부터 끝까지 이어 붙인 값을 키로 쓴다(`버질 반 다이크` → `버질반다이크`·`반다이크`·`다이크`)
- **순서**: 정확히 일치(키와 같음) → 앞부분 일치(키가 검색어로 시작) → 중간 일치(키가 검색어를 포함), 같으면 이번 시즌 출전 시간(`players.minutes`) 많은 순 → `webName` → `id`. 예: `사카`는 부카요 사카(정확) → 사카모토(앞부분) → 이름 중간에 '사카'가 있는 선수 순
- 팀은 이 API에 없다. 검색창이 `GET /api/teams`를 브라우저에서 같은 정규화로 거르고, 자주 갈리는 표기(`아스날`→아스널 등)는 프론트 `frontend/src/lib/search.js`의 별칭으로 맞춘다
- 예: `GET /api/players/search?q=사카` → `{"items": [{"id": 4, "webName": "Saka", "nameKo": "부카요 사카", "position": "MID", "team": {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널", "crestUrl": "https://crests.football-data.org/57.png"}, "photoUrl": "https://media.api-sports.io/football/players/1460.png"}, ...]}` (id·사진 번호는 예시)

## 팀 시즌 기록 (12-10, 팀 상세)

예시 [team-season-stats-examples.md](team-season-stats-examples.md)(테스트 시드의 가짜 데이터 응답). 화면은 팀원이 붙인다.

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/teams/{id}/season-stats` | `{team, asOf, record, metrics, home, away, recent, rating}` | 현재 시즌(`app.season`). 없는 팀은 404(`Team {id} not found`, 팀 상세와 같다). 경기가 없는 팀도 200이고 값은 아래 `null`·0 규칙을 따른다. 요청마다 리그 전체를 계산한다(캐시 없음, 쿼리 4번) |

- **대상 경기**: 이번 시즌 `FINISHED`·`AWARDED`이고 두 점수가 다 있는 경기(게임 정산과 같은 조건)
- **`asOf`**: 리그 전체 대상 경기 중 가장 늦은 `kickoffAt`(없으면 `null`). "이 경기까지의 기록"이라는 뜻이다. 순위·리그 평균이 다른 팀 경기에도 기대므로 그 팀 경기가 아니라 리그 기준이다
- **`record`** `{played, won, draw, lost, points}`, **`home`·`away`** `{played, won, draw, lost, points, goalsFor, goalsAgainst, xg, xgMatches}`
  - 경기 결과(점수)로 센다. 이름은 순위표(`/api/standings`)와 같다
  - `points` = 3 × `won` + `draw`. 승점 삭감은 반영하지 않는다. 순위표는 football-data 표 그대로라 삭감이 있으면 `points`만 다를 수 있다
  - `xg`: 그쪽 경기 중 통계가 있는 경기의 xG 합(소수 둘째 자리, 그런 경기가 없으면 `null`)
  - `xgMatches`: `xg`를 낸 경기 수
- **`recent`**: 대상 경기 최대 5개. 최신순(킥오프 → id). 모양은 `{matchId, opponent(팀 요약), venue: HOME|AWAY, goalsFor, goalsAgainst, result: W|D|L, kickoffAt}`
- **`metrics`**: 항목 14개. 각 항목 모양은 `{value, perMatch, leagueAvg, rank, lowerIsBetter, matches}`

| 항목 | 출처 | `value` | `lowerIsBetter` |
| --- | --- | --- | --- |
| `goalsFor` | 점수 | 득점 합 | false |
| `goalsAgainst` | 점수 | 실점 합 | true |
| `xg` | 통계 `expected_goals` | xG 합 | false |
| `xga` | 상대 쪽 `expected_goals` | 상대 xG 합 | true |
| `shots` | `Total Shots` | 슈팅 합 | false |
| `shotsOnTarget` | `Shots on Goal` | 유효 슈팅 합 | false |
| `shotsAgainst` | 상대 쪽 `Total Shots` | 허용 슈팅 합 | true |
| `possession` | `Ball Possession` (`"64%"`) | 경기 점유율의 평균 % | false |
| `passAccuracy` | `Passes accurate`·`Total passes` | 100 × Σ성공 패스 ÷ Σ전체 패스 % | false |
| `corners` | `Corner Kicks` | 코너킥 합 | false |
| `fouls` | `Fouls` | 파울 합 | true |
| `yellowCards` | `Yellow Cards` | 경고 합 | true |
| `redCards` | `Red Cards` | 퇴장 합 | true |
| `cleanSheets` | 점수 | 무실점 경기 수 | false |

- **`perMatch`**: 합계 항목은 `value` ÷ `matches`. 비율 항목(`possession`·`passAccuracy`)은 `value`와 같은 시즌 %다
- **`passAccuracy`**: 원본 `Passes %`는 쓰지 않는다. 원본 형식 B에는 `Passes %`가 없어서다
- **`matches`**: 그 항목에 실제로 쓴 경기 수
  - 점수 항목(`goalsFor`·`goalsAgainst`·`cleanSheets`)은 `record.played`와 같다
  - 통계 항목은 `match_stats`가 있고 그 값이 있는 경기만 센다. 막 끝나 통계를 아직 수집하지 않은 경기나 원본 값이 `null`인 경기는 그 항목에서만 빠진다
- **통계 원본 해석** (`MatchStatValues`)
  - `[{type, value}]`에서 type 이름으로 찾는다
  - 문자열은 끝의 `%`를 떼고 숫자로 바꾼다(`"64%"`→64, `"1.88"`→1.88). 숫자로 바꿀 수 없으면 값이 없는 것으로 본다
  - `Yellow Cards`·`Red Cards`는 항목이 있고 값이 `null`이면 0이다. 로컬 원본 100경기의 null 114건이 모두 경기 이벤트상 0장이었다. 항목 자체가 없으면 값이 없는 것으로 본다
  - 원본 형식 두 가지를 똑같이 읽는다. 형식 A는 `Passes %`·`goals_prevented`가 있고, 형식 B는 `Free Kicks`가 있다
  - xG는 경기 상세 통계·모델과 같은 API-Football 값이다. `matches.home_xg`(football-data.co.uk)는 쓰지 않는다
- **반올림** (HALF_UP): `perMatch`·`leagueAvg`·xG 합은 소수 둘째 자리, 비율 항목은 첫째 자리, 개수 합은 정수
- **`rank`**: 대상 경기가 있는 팀들 사이에서 매긴다
  - 기준은 보이는 값(반올림한 `perMatch`, 비율 항목은 %)이다
  - 공동 순위(1, 1, 3)를 쓴다
  - `lowerIsBetter`가 `true`면 값이 작을수록 1위다
- **`leagueAvg`**: 그 팀들의 보이는 값을 단순 평균한 뒤 다시 반올림한다
- **`matches`가 0일 때**: `value`·`perMatch`·`rank`가 `null`이고, 그 팀은 순위·평균에서 빠진다. `leagueAvg`는 그대로 나온다
- **`rating`** `{value, ratedMatches, leagueAvg, rank, top}`: API-Football 선수 평점이다. 출처는 아래 '선수 평점'과 같고, 경기·팀마다 가장 새 원본만 쓴다
  - `value`: (경기, 팀)마다 `null`이 아닌 평점을 평균하고, 그 평균들을 다시 평균한다(소수 둘째 자리)
  - `ratedMatches`: 평점이 있는 대상 경기 수. 평점이 없는 경기는 빠진다
  - 팀 단위로 세므로 선수 짝이 없는 선수 평점도 들어간다
  - `leagueAvg`·`rank`는 `metrics`와 같은 규칙이고, 평점이 높을수록 1위다
- **`rating.top`**: 최대 3명. 모양은 `{player: {id, webName, nameKo, position, team, photoUrl}, rating, ratedMatches}`이고, 선수 요약은 선수 검색과 같은 모양이다
  - 대상: 지금 이 팀 스쿼드(status `u`·`n` 제외) 중 선수 짝(`apifootball_id`)이 있고 평점이 있는 경기가 5경기 이상인 선수
  - `rating`·`ratedMatches`는 선수 페이지 `seasonStats`의 `averageRating`·`ratedMatches`와 같은 값이다. **그래서 시즌 중 이적한 선수는 이전 팀에서 뛴 경기의 평점도 들어간다**
  - 짝이 없는 선수는 선수 페이지 평점도 `null`이라 넣지 않는다. 운영에서 몇 명인지는 확인 SQL의 `rating.unlinkedPlayers` 행으로 본다
  - 순서: 평점 높은 순 → `ratedMatches` 많은 순 → `webName` → `id`
- **운영 확인**: [`infra/sql/team-season-stats-check.sql`](../../infra/sql/team-season-stats-check.sql)을 쓴다(읽기만). API 코드와 따로 쓴 SQL이고, 백엔드 테스트가 테스트 시드에 돌려 API와 같은 숫자인지 확인한다. 돌리는 법은 `infra/runbook.md` 1-m

## C2 예측 게임 (닉네임 프로필·포인트·예측·정산·랭킹, 2026-11-27)

intent [stage-c2-game-server.md](../intent/stage-c2-game-server.md). 응답 모양은 프론트 C1(`frontend/src/api/local/game.js`, 브라우저 저장)과 같아 프론트가 `VITE_GAME_SERVER=on`이면 고치지 않고 서버로 온다. 프론트가 `detail`로 분기하는 문구(`match <id>: closed`, `balance: insufficient`)는 C1과 서버가 글자까지 같다. 다른 문구도 있다: 참여 포인트 400(경기·시즌 같은 문구)은 C1이 `stake must be a multiple of 10 between 10 and 50000`, 서버가 `stake must be 10-50000 in steps of 10`이고, 시즌 마감 409 `season pick: closed`는 C1에 없다(아래 'C1과 다른 점'). 프론트는 400을 `detail`과 관계없이 공통 문구로 보여 주므로 이 차이는 C1(`VITE_GAME_SERVER`를 끈 브라우저 저장 모드)에서만 드러나고 서버 모드 화면에는 영향이 없다(12-1 배포 전 리뷰). **가상 포인트만**: 시작 보상·출석·적중으로만 받고 충전·환전·선물·현금화가 없다. 예시는 [c2-examples.md](c2-examples.md).

| 항목 | 규칙 |
| --- | --- |
| 프로필 | 비밀번호·이메일 없음. 저장하는 개인정보는 닉네임·동의 여부·응원 팀·알림 설정뿐이다(IP·토큰·복구 코드 원문은 어디에도 없다). 닉네임은 앞뒤 공백을 뺀 NFC 2~12자(UTF-16 단위, 프론트와 같음), 꺾쇠·따옴표·백틱·제어·서식 문자, 한글 채움 문자(U+115F·U+1160·U+3164·U+FFA0), U+0020이 아닌 공백 문자(NBSP·전각 공백 등) 금지(400 `nickname: 2-12 chars`, 빈칸처럼 보이는 이름을 막는다). 대소문자를 무시하고 유일하다. `모델 (기준선)`, `admin…`, 헤더 `X-Load-Test: k6` 없는 `k6-…`는 예약어라 409 `nickname: taken`. 예약어는 NFKC로 바꾸고 소문자로 한 뒤 공백·괄호를 뺀 키로 비교한다(`모델(기준선)`·`ＡＤＭＩＮ`·`ad min`도 예약). 동의 `age`·`terms`가 `true`가 아니면 400 `agreements: required items missing`. `teamId`는 숫자나 숫자 문자열, 없는 팀이면 400 `teamId: invalid` |
| 세션 쿠키 | `epl_game` = 32바이트 난수(base64url 43자). `HttpOnly; SameSite=Lax; Path=/api; Max-Age=90일`. **HTTPS가 없어 `Secure`를 붙일 수 없고 쿠키가 평문으로 오간다**(같은 와이파이에서 엿볼 수 있다). 가상 포인트 게임이라 감수한다. DB에는 SHA-256만(`game_sessions`, 기기마다 한 행, 프로필당 최근 10개). 사용 시각·만료·쿠키는 하루 한 번만 갱신한다. 서버는 세션을 메모리에 두지 않아 어느 서버로 가도 이어진다(무상태, ALB 고정 세션 없음) |
| 401 | 프로필이 필요한 API에 쿠키가 없거나, 모르는 토큰이거나, 만료면 401 `profile required`이고 쿠키를 지운다(`Max-Age=0`). DB 오류 때는 지우지 않는다. 프로필 없이도 되는 API: `GET /api/game`, `/api/game/leaderboard`, `/api/shop`, 닉네임 확인, 로그아웃 |
| 복구 코드 | Crockford Base32 16자 `XXXX-XXXX-XXXX-XXXX`(80비트). 만들 때 한 번만 응답에 나온다. DB에는 SHA-256만. 입력은 대소문자·하이픈·공백을 가리지 않고 O→0, I·L→1로 읽는다. 새로 받으면(`POST /api/profile/recovery-code`) 옛 코드와 지금 밖의 세션이 모두 끊긴다. 새로 받기는 복구와 같은 IP당 분당 10번(따로 센다): 훔친 쿠키로 되풀이해 주인을 계속 내쫓지 못하게. 지금 코드는 묻지 않는다(잃어버린 사람이 새로 받을 수 있게) |
| 쓰기 보호 | 게임 쓰기(POST·PUT·DELETE)는 뉴스 클릭과 같은 Origin 규칙(`common/SameOrigin`): `Origin`이 있으면 이 사이트의 host:port여야 한다(다르면 403 `Origin is not this site`). 쿠키의 SameSite=Lax와 두 겹이다. 로컬 Vite 프록시를 문자열(`'/api': 'http://localhost:8080'`)로 쓰면 `changeOrigin: true`라 Host가 8080으로 바뀌어 이 검사에 걸린다(뉴스 클릭도 같다). 같은 출처인 AWS에는 해당 없다 |
| 확인 순서 | 뉴스 클릭과 같은 틀: 403(Origin) → 429(IP: 프로필 만들기·복구·복구 코드 새로 받기) → 401 → 429(프로필: 예측·시즌 예측 저장) → 400 → 404 → 409 |
| 횟수 제한 | `PerMinuteLimiter`(1분 고정 창, 메모리, **서버마다**)와 `ClientAddress`(X-Forwarded-For 마지막 값). 프로필 만들기 IP당 30, 복구 코드 입력 IP당 10, 복구 코드 새로 받기 IP당 10(복구와 따로), 예측·시즌 예측 저장 프로필당 30. 서버 N대면 N배까지 느슨하다(감수, 뉴스 클릭과 같음). IP·누가 했는지는 DB·로그에 남기지 않는다 |
| 잔액 일관성 | 잔액은 프로필 행의 캐시(`CHECK (balance >= 0)`)이고 바뀔 때마다 거래 내역(`game_ledger`)에 `balance_after`와 한 줄. 포인트를 바꾸는 모든 쓰기는 한 트랜잭션에서 프로필 행을 먼저 잠근다(`FOR NO KEY UPDATE`, 잠금 대기 2초 넘으면 503). 코드에서는 `Upkeep.withAccount` 하나로 한다: 잠금 → 내 정산·주간 지급 → 그 쓰기 → 잔액 저장(바뀐 것이 없어도 늘 저장. 11-29 리뷰 ①: 같은 시즌 예측 재전송이 정산만 커밋하고 잔액을 저장하지 않았다). 시각은 잠금을 얻은 뒤의 시각이다. 한 번만 받는 것은 거래 내역 유일 키 `(profile_id, ref_key)`(`join`, `checkin:<KST 날짜>`, `refill:<KST 월요일>`, `settle:<예측 id>`, `void:<예측 id>`, `rule:season-others`: V13 규칙 변경 환불, `retire:<아이템 id>`: V19 판매 종료 아이템 환불) |
| 보상 배수·지급 | 배수 = 1 ÷ (표시용 예측 확률 × 1.05), 소수 둘째 자리. 저장하는 순간 서버가 계산해 예측에 고정한다(브라우저 값은 받지 않는다). 지급 = floor(참여 포인트 × 배수)를 **정수로** 계산한다(예: 100 × 1.13 = 113. 소수 계산 `Math.floor(100 * 1.13)`은 112. 11-30 전수 확인: 참여 포인트 10~500P 전부 × 배수 0.95~100.00 등 515,500 조합에서 정수식이 정확하고, 소수 계산은 6,563개가 1P 적다. 12-09 50,000P까지 넓힌 뒤 510~50,000P는 배수 표본, 시즌 상한 ×50까지 더해 1,060,150 조합에서 정확). 시즌 예측 배수에는 상한 ×50이 있다(아래 '시즌 특별 예측'). 금액은 모두 int(DB `integer`): 한 건 최대 지급은 경기 50,000 × 9,523.81(확률 `numeric(5,4)` 최소 0.0001) = 476,190,500, 시즌 50,000 × 50 = 2,500,000으로 넘치지 않는다 |
| 주요 매치 5경기 | 프론트 `rounds.js`·`featured.js`와 같은 규칙(stage-4 결정 5): 현재 시즌 경기를 라운드로 묶어 끝나지(FINISHED·AWARDED) 않았고 연기·취소(POSTPONED·CANCELLED)도 아닌 경기가 있는 첫 라운드(없으면 마지막), 그 라운드의 끝나지 않은 경기 중 `features.eloHome`·`eloAway`가 있는 경기를 같은 `modelVersion`끼리(`xg-poisson-v1` 우선, 없으면 가장 많은 모델) Elo 합 큰 순 → 킥오프 → id, 모자라면 나머지를 킥오프 → id 순. **다른 점: 표시용 예측이 없는 경기는 고르지 않는다**(게임 화면이 그리지 못한다. 프론트 `featured.js`는 남은 자리를 킥오프 순으로 채우므로 홈의 주요 매치와 게임 목록이 다를 수 있다). 연기·취소된 경기로 이번 라운드를 정하지 않는 것(11-29 리뷰 ③: 연기 경기는 원래 라운드 번호를 그대로 가져 그 라운드가 몇 주 동안 '이번 라운드'로 남고 모든 예측이 마감이었다)과 AWARDED를 끝난 경기로 보는 것은 프론트 `rounds.js`도 같다(PR #4, `05d1850`) |
| 예측 저장 | 참여 포인트 10~50,000P, 10P 단위(12-09 팀원 화면 `frontend/src/lib/points.js`, DB V20. 11-30부터 10~500P, 그 전 50·100·300·500). 숫자나 다섯 자리까지의 숫자 문자열. 틀리면 400 `stake must be 10-50000 in steps of 10`. 고를 수 있는 값은 `rules.minStake`~`maxStake`의 `stakeStep` 단위, 화면의 처음 값은 `rules.defaultStake`(100). `rules.stakes`(50·100·300·500)·`rules.seasonStakes`(100·300·500·1000)는 12-09 전 화면(배포 전에 열어 둔 탭)이 바로 읽는 빠른 선택 목록이라 남겼다(빼면 그 화면이 깨진다. 값은 모두 범위 안, 다음 배포에서 뺄 수 있다). 예측할 수 있는 경기 = 지금 주요 매치에 있고 `SCHEDULED`·`TIMED`이고 킥오프 전. 아니면 409 `match <id>: closed`. 배수가 없으면 409 `match <id>: no prediction`. 킥오프 전 변경은 이전 참여 포인트를 돌려준 뒤(`refund`) 새로 참여(`pick`). **이미 저장된 것과 같은 항목은 상태와 관계없이 아무 검사 없이 통과한다**(지금 화면은 바뀐 예측만 보낸다(11-29, `frontend/src/pages/game/GamePage.jsx`). 처음 화면은 킥오프가 지난 대기 예측까지 다시 보냈고, 같은 요청의 재시도나 내 예측 전부를 보내는 클라이언트가 이미 시작한 경기 때문에 409가 되지 않게 그대로 둔다). '저장된 것'은 이 요청의 정산 전 기준이라 그 정산이 방금 연기로 무효 처리한 예측을 다시 보내도 통과한다(11-29 리뷰 ⑥). 마감 판단의 상태·킥오프와 시각은 프로필을 잠근 뒤 다시 읽는다(리뷰 ⑦: 잠금을 기다리는 동안 킥오프가 지나거나 연기되면 마감). 주요 매치인지와 배수는 요청 앞의 경기 요약으로 본다. 경기 id는 `1`~`9999999999` 형식, 한 번에 50경기·바뀐 항목 10개까지(넘으면 400). 잔액은 '바뀐 항목의 새 참여 포인트 − 이전 참여 포인트'로 판단하고(부족하면 409 `balance: insufficient`, 아무것도 저장하지 않는다) 환불을 먼저 쓴다 |
| 시즌 특별 예측 | 선택지는 가장 늦게 적재된 시즌 시뮬레이션의 우승 확률 상위 7팀(확률 0 초과, 같은 확률은 시뮬레이션 순서. 11-30 새 게임 화면: 전에는 상위 4팀 + '그 외 팀' `teamId` 0). 7팀이 안 되면 있는 만큼, 시뮬레이션이 없거나 쓸 팀이 없으면 `[]`이고 저장은 400 `teamId: invalid`(`teamId` 0도). 배수는 경기와 같은 식에 **상한 ×50**(`rules.seasonMaxMultiplier`, 12-1. 확률이 아주 낮은 팀이 수백 배가 되지 않게. `p`는 실제 확률 그대로라 화면은 `p`로 다시 계산하지 말고 `multiplier`를 쓴다. 경기 배수에는 상한이 없다). 저장할 때 고정되므로 이미 저장된 배수는 그대로다. `label`은 늘 `null`(응답 모양을 지키려고 남긴 자리). 참여 포인트는 경기와 같은 10~50,000P, 10P 단위(12-09, `rules.seasonMinStake`·`seasonMaxStake`·`seasonStakeStep`. 화면은 `seasonStakeStep`이 있으면 범위로 검사하고 `seasonStakes` 목록은 읽지 않는다. 전에는 100·300·500·1000만, 그때 저장된 예측도 범위 안이라 그대로다). 틀리면 경기와 같은 400 `stake must be 10-50000 in steps of 10`(전에는 `stake must be one of 100,300,500,1000`). 같은 팀·같은 포인트를 다시 보내면 그대로(배수도 그대로): **그 팀이 지금 선택지 밖으로 밀려났어도**(11-30. 그 팀으로 포인트만 바꾸는 것은 400, 순서는 400 teamId → 400 stake → 409 그대로). 대기 중이던 '그 외 팀' 예측은 V13이 배포 때 한 번 참여 포인트를 돌려주고(`refund` '규칙 변경으로 환불 · 시즌 특별 예측(그 외 팀) 참여 포인트 반환', `rule:season-others`) 지웠다. 그 뒤로 DB가 `team_id > 0`만 받는다. `app.game.season-deadline`이 지나면 409 `season pick: closed`(잠근 뒤의 시각으로 본다). 저장만 하고 정산은 시즌 종료 뒤(이번 범위 밖) |
| 정산 | 웹 서버 안 예약 작업이 없다(서버 여러 대, 8-b 메모). 요청 때 하고 **DB가 한 번만을 보장한다**: 프로필 행 잠금 → `UPDATE game_picks … WHERE status = 'pending'`이 1행일 때만 지급 → 거래 내역 유일 키 `settle:<예측 id>`. FINISHED·AWARDED + 점수: 맞히면 `win`(지급), 틀리면 `miss`(delta 0 한 줄). FINISHED인데 점수가 없으면 기다린다. POSTPONED·CANCELLED: 대기 예측의 참여 포인트를 돌려주고(`refund`, `void:<예측 id>`) 예측을 지운다(일정이 다시 잡히면 새로 예측). 그 밖에 **킥오프 14일이 지나도 대기**인 예측(SUSPENDED, 점수 없는 FINISHED, 갱신되지 않은 경기 등)도 같은 식으로 돌려주고 지운다(문구 `경기 결과 없음(킥오프 14일 지남)`, 11-29 리뷰 ⑧: 영영 대기면 주간 기본 지급을 못 받는다). 한 예측의 `settle:`·`void:` 키가 이미 있으면 그 프로필의 정산을 통째로 되돌린다(환불 없이 지우지 않는다) |
| 누가 정산하나 | 쓰기(예측·시즌 예측·구매·장착·출석)는 같은 잠금 안에서 그 사람 것을 먼저 정산한다(정산된 뒤 잔액으로 판단). `GET /api/profile`·`/api/me/wallet`·`/api/game/me`·`/api/shop`은 정산할 것이 있을 때만 그 사람 것을. `GET /api/game`·`/api/game/leaderboard`는 전체를 **요청 한 번에 끝난 경기 2개(오래된 킥오프부터), 그 경기에 대기 예측이 있는 프로필 200명까지 시도하고, 첫 프로필을 시도한 뒤에는 150ms가 지나면 멈춘다**(정산한 것이 0개여도. 11-29 리뷰 ④: 정산한 수로 세서 앞 프로필이 잠겨 있거나 다른 서버가 이미 정산했으면 시간 상한 없이 목록 끝까지 돌았다). 남은 것은 다음 요청이 잇는다. 서버 안에서는 한 번에 하나만(다른 요청이 정산 중이면 기다리지 않고 건너뜀), 5초 간격. 프로필은 `SKIP LOCKED`로 잠가 사용자가 쓰고 있는 프로필은 건너뛰고, 프로필마다 자기 트랜잭션이라 한 프로필이 실패하면 그 프로필만 되돌리고 로그를 남긴 뒤 다음 프로필로 간다(리뷰 ⑤). 정산 실패는 로그만 남기고 읽기 응답은 그대로다. 그래서 GET이 쓰기를 할 수 있다(C1도 읽을 때 정산) |
| 주간 기본 지급 | C1 규칙: 잔액이 50P보다 적고(최소 참여 포인트가 10P가 된 11-30 뒤에도, 최대가 50,000P가 된 12-09 뒤에도 50P 그대로, `Upkeep.REFILL_BELOW`) 대기 중인 경기 예측이 없으면(시즌 예측은 빼고 본다) KST 주(월요일 시작)마다 한 번, **그 주에 조건이 처음 맞는 요청 때** +300P(`refill`, `refill:<KST 월요일>`). 월요일의 첫 요청이 아니어도 된다(예: 수요일에 상점에서 50P 밑으로 쓰면 그다음 요청 때). 월요일 0시 예약이 아니라 요청 때 계산한다 |
| 출석 | KST 날짜마다 한 번 +50P. 두 번째는 409 `check-in: already today` |
| 랭킹 | 순이익 = 정산된 예측의 받은 포인트 − 참여 포인트(시작 보상·출석 제외). 참여자 = 예측을 한 번이라도 저장한 프로필, 부하 테스트(`load_test`, k6) 프로필은 뺀다. 공동 순위(1, 1, 3), 상위 50명(11-30, 전에는 10명. 같으면 먼저 시작한 사람). 모델 기준선 = 이번 시즌 끝난 경기(FINISHED·AWARDED, 점수 있음: 사용자 정산과 같은 경기)마다 표시용 예측의 가장 높은 결과(같으면 HOME → DRAW → AWAY)에 50P, 같은 정수 지급식. `model.rank` = 1 + 모델보다 순이익이 큰 참여자 수, `aboveModel` = 그 수. `participants`·`aboveModel`은 늘 숫자 |
| 치장(꾸미기 상점) | 아이템 목록은 코드(`game/ShopCatalog`, `frontend/src/api/local/shopItems.js`와 같음, 두 곳을 같이 바꾼다. 12-09 팀원 시안 37개). 분류는 `frame`·`emblem`·`title`·`name`·`bg`(프로필 배경, 12-09 V18). 사면 바로 장착하고 같은 분류의 장착은 벗는다. 구매 거래 내역은 `shop` '치장 · {이름} 구매'(휘장은 '{이름} 휘장', 배경은 '{이름} 배경', C1과 같음. 12-09 전 내역은 '꾸미기 상점 · {이름} 구매' 그대로). 업적 아이템(전승 링·트로피·첫 적중·모델 상대 승리·강심장·개근상·배당 킬러)은 지급하지 않고 사지도 못한다(409 `item: achievement only`, 조건은 팀원 확인 전). 12-09에 목록에서 빠진 육각 휘장(`e-hex`)·오버 2.5 장인(`t-over`)은 V19가 배포 때 한 번 거래 내역의 실제 구매가를 돌려주고(`refund` '치장 판매 종료로 환불 · {이름}', `retire:<아이템 id>`) 보유 행을 장착 여부와 상관없이 지웠다. 그 뒤로 DB가 두 아이템을 받지 않는다. 그 밖의 환불·선물 없음 |
| 알림 설정 | 저장만(발송 없음). 저장한 적이 없으면 C1 기본값(응원 팀, `lineup` true, `bigChange` true, `result` false, `gameDeadline` true). 형식이 틀리면 400(알려진 팀 20개까지, 불리언 넷) |
| 서버 표시 | `/api` 응답마다 `X-Served-By`: 서버 호스트 이름 SHA-256 앞 8자(서버 2대 이상에서 같은 쿠키로 이어지는지 보는 표시) |
| 읽기 캐시 | `GET /api/game`·`/api/game/leaderboard`·`/api/game/me`의 시즌 경기 요약·모델 기준선·시즌 선택지는 서버마다 `app.game.cache-ttl`(10초) 동안 기억한다(11-29 리뷰 ⑬, `GameReadCache`). 그래서 경기 상태·점수·배수·모델 순이익 표시는 최대 10초 늦을 수 있다. 내 예측·잔액·시즌 예측·랭킹 줄은 늘 DB에서 읽고, 예측·시즌 예측 저장은 캐시를 쓰지 않는다(배수는 저장하는 순간 값, 마감은 잠근 뒤 DB에서) |

| API | 응답 | 세부 |
| --- | --- | --- |
| `POST /api/profile` | `me` + `recoveryCode`, 쿠키 | 본문 `{nickname, teamId, agreements{age, terms, alerts}}`. 시작 1,000P(`join`). 이 브라우저가 들고 온 다른 세션은 끝낸다 |
| `GET /api/profile` | `me` = `{nickname, admin(false), teamId, team, createdAt, storage('server'), equipped{frame, emblem, title, name, bg: 아이템 또는 null}, stats{picks, hits, settled, bestMultiplier, profit}}` | 401 |
| `GET /api/profile/nicknames/check?nickname=` | `{nickname, available}` | 형식·예약·중복이면 `false` |
| `POST /api/profile/logout` | `{}` | 이 브라우저의 세션만 끝내고 쿠키를 지운다 |
| `POST /api/profile/restore` | `me`, 쿠키 | `{recoveryCode}`. 400(형식) → 404 `profile not found` |
| `POST /api/profile/recovery-code` | `{recoveryCode}` | 새 코드. 지금 밖의 세션을 끊는다. 403 → 429(IP당 분당 10번) → 401 |
| `DELETE /api/profile` | `{}` | 프로필과 세션·거래 내역·예측·아이템을 모두 지운다 |
| `GET /api/me/wallet` | `{balance, inPlay, potential, profit, checkedInToday, history[최근 50, 최신순]{at, type, text, delta, balance}}` | `type`: join·checkin·pick·refund·win·miss·shop·refill. `inPlay`·`potential`에 대기 중인 시즌 예측 포함 |
| `POST /api/me/check-in` | `{balance}` | 409 `check-in: already today` |
| `GET`·`PUT /api/me/alerts` | `{teamIds[], lineup, bigChange, result, gameDeadline}` | 저장만 |
| `GET /api/game` | `{participants, round{matchday, matches[경기 요약 + multiplier]}, myPicks{경기 id: {choice, stake, multiplier, status, at}}(대기만), seasonPick, seasonOptions[{teamId, team, p, multiplier, label(null)}](최대 7개), seasonDeadline, balance, rules{stakes(옛 화면 빠른 선택), defaultStake(100), minStake(10), maxStake(50000), stakeStep(10), seasonStakes(옛 화면 목록), seasonMinStake(10), seasonMaxStake(50000), seasonStakeStep(10), seasonMaxMultiplier(시즌 배수 상한 50.00)}, leaderboard, stats(null)}` | `stats`는 정의가 없어 `null`(결과 화면이 읽는 자리). `rules` 필드는 위 '예측 저장'·'시즌 특별 예측'(12-09). [c2-examples.md](c2-examples.md)는 11-27 응답 기록이라 지금 규칙과 다를 수 있다. 기준은 이 문서다 |
| `PUT /api/game/picks` | `{balance, picks{경기 id: 예측}}`(내 예측 전부) | 위 '예측 저장' |
| `PUT /api/game/season-pick` | `{balance, seasonPick{teamId, name, stake, multiplier, status, at}}` | 위 '시즌 특별 예측' |
| `GET /api/game/leaderboard` | `{scope('server'), participants, top[{rank, name, profit}](최대 50명), model{name, profit, stake, rank}, me{name, profit, rank 또는 null} 또는 null, aboveModel, meAboveModel}` | `me.rank`는 예측을 아직 안 했으면 `null` |
| `GET /api/game/me` | `{user{nickname}, balance, profit, rank, participants, modelProfit, picks[{match, choice, stake, multiplier, status, at, payout}], seasonPick}` | `picks`는 킥오프 최신순, `payout`은 상태와 관계없이 '맞히면 받는 포인트' |
| `GET /api/shop` | `{balance 또는 null, items[{id, category, name, price, color, shape, tag, achievement, owned, equipped}]}` | 없는 값도 키를 두고 `null`. 업적 아이템은 `price` null + `achievement` 조건 문구. 프론트는 frame·title·name·bg를 `id`로, emblem을 `shape`로 그리고(`lib/cosmetics.js`) 모르면 `color` |
| `POST /api/shop/{itemId}/purchase` | `{balance, owned[아이템 id], equipped{분류: 아이템 id}}` | 404 `item not found` → 409 `item: achievement only` → `item: already owned` → `balance: insufficient` |
| `PUT /api/me/equipped` | `{equipped{분류: 아이템 id}}` | 본문 `{category, itemId 또는 null}`, `category`는 위 다섯 분류. 400 `category: invalid` → 409 `item: not owned` |

C1 전용 `/api/profile/list`·`/switch`·`/demo`는 만들지 않았다(`/api` 아래 없는 경로라 404).

**C1과 다른 점**: `POST /api/profile` 응답에 `recoveryCode`가 더해진다 · 닉네임 중복은 대소문자 무시, 예약어도 `nickname: taken` · 예측 저장의 검사 순서는 400 → 409(C1은 마감 409가 먼저) · 같은 항목 다시 보내기는 마감 검사 없이 통과 · 시즌 예측 같은 내용이면 그대로, 마감 검사 있음 · 지급은 정수 계산 · 주요 매치에서 예측 없는 경기를 뺀다 · 연기·취소 경기와 킥오프 14일이 지나도 결과가 없는 경기의 대기 예측은 반환하고 지운다 · AWARDED는 점수가 있으면 정산한다 · 닉네임에 한글 채움 문자·U+0020이 아닌 공백 금지, 예약어는 비슷한 이름도 · `equipped`와 상점 아이템은 키를 빼지 않고 `null` · 12-09 판매 종료 아이템(`e-hex`·`t-over`)은 서버가 V19로 산 값을 돌려주고 보유 행을 지웠고, C1은 보유 기록을 남긴 채 장착 없음으로 본다(환불 없음) · 403·429·503이 있다 · 선택지 밖으로 밀려난 팀의 같은 시즌 예측 재전송은 서버가 통과시키고 C1은 400 `teamId: invalid` · 참여 포인트 400 문구(경기·시즌 같음)와 규칙 변경 환불의 거래 내역 문구가 다르다(C1 `규칙 변경으로 환불 · 시즌 특별 예측 (그 외 팀)`, 서버 V13 `규칙 변경으로 환불 · 시즌 특별 예측(그 외 팀) 참여 포인트 반환`). 11-30 규칙 변경(시즌 상위 7팀·그 외 팀 없음·배수 상한 ×50, 참여 포인트 10~500P 10P 단위, 대기 중인 그 외 팀 예측 환불)은 C1(`api/local`)도 따른다(12-1 main, 팀원이 화면과 함께 맞췄다. 랭킹은 C1이 나와 모델만 보여 주고, mock 모드(`npm run dev:mock`)에서만 데모 표본 50명). 12-09 참여 포인트 10~50,000P(경기·시즌 같은 범위)도 C1이 먼저 따랐다(PR #7). C1 `rules`에는 `stakes`·`seasonStakes`가 없고 서버는 옛 화면 때문에 남겼다. 이 차이들은 C1(브라우저 저장 모드)에서만 보이고 서버 모드에는 영향이 없다
