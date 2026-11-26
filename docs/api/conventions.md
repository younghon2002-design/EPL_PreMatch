# API 공통 응답 규칙

2-2a(2026-11-05)에 확정했고 2-2b에서 경기 중심 API를, 9-a(2026-11-20)에서 팀원 모델 연동(`features`, `predictionHistory`, 모델 결과 API 3개, `basis`)을, 5단계(2026-11-26)에서 예상 선발 rule-v1·핵심 선수·선수 사진(`keyPlayers`, `attShare`·`dfnShare`, `photoUrl`, `appearances`)을 더했고 같은 날 비중을 팀원 정의(반감기 10경기 가중, `keyPlayers` 6명)로 바꿨다. 백엔드 `/api/**`의 모든 응답에 적용하고, 새 API도 이 규칙을 따른다. 실제 응답은 [2-2a-examples.md](2-2a-examples.md), [2-2b-examples.md](2-2b-examples.md), [9-a-examples.md](9-a-examples.md), [5-examples.md](5-examples.md)에 있다.

## 형식

| 규칙 | 내용 |
| --- | --- |
| 필드 이름 | camelCase (예: `kickoffAt`, `nameKo`, `pHome`) |
| 시각 | UTC ISO 8601, 끝에 `Z` (예: `2026-10-31T15:30:00Z`). DB에 저장된 값에 따라 초 아래 자릿수가 붙을 수 있다(예: `...:02.350707Z`). KST 변환은 프론트가 한다 |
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
| 없는 리소스 (없는 팀·경기·선수 id, 그 경기 두 팀 소속이 아닌 선수의 서랍, `/api` 아래 없는 경로) | 404 |
| 잘못된 파라미터 (형식이 틀린 날짜, 숫자 자리에 문자, 허용 범위 밖 값, 허용되지 않은 `sort`, 투표 `choice`가 `HOME`·`DRAW`·`AWAY`가 아님, 본문이 JSON이 아님, 뉴스 `q`가 2~50자가 아님, 클릭 id가 64자 16진수가 아님) | 400 |
| 다른 사이트의 `Origin`으로 온 뉴스 클릭 | 403 |
| 뉴스 클릭이 IP·기사당 분당 10번 또는 IP당 분당 300번을 넘음 (서버마다 센다) | 429 |
| 투표 마감 (상태가 `SCHEDULED`·`TIMED`가 아님(`POSTPONED` 포함) 또는 킥오프 시각이 지남). `detail`에 이유 | 409 |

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

## 예측 표시와 인정 규칙

2-2b 보완(2026-11-07)에 정리했다. 기획서 5절 '화면 표시'와 '예측 확정 시점'을 따른다.

| 규칙 | 내용 |
| --- | --- |
| 인정되는 예측 행 | 킥오프 전에 계산된 예측만 인정한다(`predicted_at < kickoff_at`, SQL에서 건다). |
| 표시용 예측 | 인정되는 행 중 설정 모델(`app.prediction.model-version`) 행 → 없으면 `elo-baseline-v1` 행 → 둘 다 없으면 `null`. 모양은 `{modelVersion, pHome, pDraw, pAway, predictedAt, features}` (`features`는 9-a에서 추가) |
| `features` (9-a) | 그 행의 `predictions.features`(jsonb)를 그대로 내보낸다. 없으면 `null`. 키는 camelCase이고 홈·원정이 있는 값은 끝에 `Home`/`Away`, 없는 값은 접미사가 없다. `elo-baseline-v1`은 `{eloHome, eloAway, eloDiff}`(V9가 예전 `homeElo`·`awayElo` 키를 바꿨다), `xg-poisson-v1`은 `{xgHome, xgAway, likelyScore, pOver25, eloHome, eloAway, attHome, dfnHome, attAway, dfnAway}`(팀원 CSV 열을 camelCase로, 빈 값은 `null`). 모델마다 키가 다르므로 프론트는 없는 키를 견뎌야 한다 |
| 표시용 예측을 쓰는 곳 | `/api/matches` 목록, `/api/teams/{id}`의 `upcomingMatches`, `/api/players/{id}`의 `upcoming`, `/api/matches/{id}`의 `match.prediction`과 `headToHead.matches`. 확률이 나오는 곳은 모두 같은 규칙이다 |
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
| `GET /api/teams/{id}` | `{team, startingXI, squad: {gkp, def, mid, fwd}, unavailable, upcomingMatches, keyPlayers}` | `squad`는 status가 `u`·`n`이 아닌 선수, 각 포지션 목록은 출전 시간 많은 순 → 이름순. `unavailable`은 status가 `i`·`s`·`d`인 선수만(같은 순서, 2-2b 변경), 5단계부터 원소마다 `attShare`·`dfnShare`. `startingXI`는 아래 '시즌 주요 선발'. `upcomingMatches`는 지금 이후 킥오프하는 현재 시즌 경기, 킥오프 순 최대 5개. `keyPlayers`는 아래 '핵심 선수와 기여 비중'(5단계) |
| `GET /api/matches` | `{items: [경기 요약]}` | 경기 요약은 `{id, season, matchday, kickoffAt, status, home, away, homeScore, awayScore, prediction}`, `prediction`은 표시용 예측(2-2b 보완). 킥오프 오름차순 |
| `GET /api/standings` | `{items: [순위 행]}` | `position` 순. 행마다 `updatedAt` |
| `GET /api/players?sort=goals\|assists\|points&limit=` | `{items: [순위 행]}` | 기본 `sort=goals`. `points`는 공격포인트(goals + assists)이며 FPL 포인트가 아니다. 표시 순서는 기준값 → 출전 시간 적은 순 → `webName` 순. `rank`는 공동 순위: 기준값이 같으면 같은 `rank`, 다음 `rank`는 그 인원만큼 건너뛴다(1, 1, 3). 2-2b 변경 |
| `GET /api/news?team=&sort=&q=&page=&size=` | `{items, page, size, hasNext}` | `sort`(11-27): `latest`(기본, 발행 시각 최신순) 또는 `views`(**최근 7일** 발행 기사만, `clickCount` 많은 순 → 발행 시각 최신순 → id). 그 밖의 값은 400. `q`(11-27): 앞뒤 공백을 뺀 2~50자, `title`·`titleKo`·`summaryKo` 부분 일치(대소문자 무시, `%`·`_`·`\`는 글자 그대로). 주면 빈 값·1자도 400이니 검색어가 없으면 보내지 않는다. `team`·`sort`·`q`·`page`·`size`는 함께 쓸 수 있다. 원문 요약(`summarySrc`)은 찾지도 내려주지도 않는다. `clickCount`(V10)는 조회 수다(아래 `POST /api/news/{id}/click`). `teams`는 기사 관련 팀 요약 배열(리그 전체 기사는 `[]`). 원문 요약(`summarySrc`)은 내려주지 않는다. `titleKo`·`summaryKo`는 수집 때 기사마다 한 번 만든 AI 한국어 제목·요약이다(7-1): `titleKo`가 null이면 요약 대기·실패라 영어 `title`만 보인다, `summaryKo`만 null이면 원문 요약문이 없던 기사(제목만 번역). `thumbnailUrl`(V10)은 RSS의 사진 주소 하나이고 없으면 null이다: https, 매체별 허용 호스트(BBC `ichef.bbci.co.uk`, Sky `e0`·`e1`·`e2.365dm.com`(11-27), Athletic `static01.nyt.com`), 500자 이하만 남긴다. 허용 목록에서 빠진 호스트의 저장된 사진은 다음 뉴스 적재 때 null이 된다. 사진은 원 매체 서버에 있고 우리가 받거나 옮기지 않으므로 화면에 출처(© BBC Sport 등)를 함께 보인다. 기사는 지우지 않는다(11-26) |
| `GET /api/meta/freshness` | `{items: [{source, lastSuccessAt, lastStatus, lastRunAt}], oldestSuccessAt}` | 실행 기록이 있는 모든 소스, 이름순. `lastSuccessAt`은 마지막으로 정상 확인한 시각이다. `success` 또는 `partial`로 끝난 마지막 실행의 종료 시각이고, 넣은 행이 0개인 실행(새 경기가 없어 날짜 조회만 한 실행, 이미 저장된 것보다 오래된 원본이라 모두 막힌 실행 등)도 포함한다. 그래서 데이터가 마지막으로 바뀐 시각이 아니다. 그런 실행이 없으면 `null`. `partial`(V7)은 수집 실패가 섞였거나, 예상 밖 이유로 건너뛴 행이나 데이터가 빠진 경고가 있었던 실행이다(선수 매핑 경고만으로는 `success`). `lastStatus`는 그 소스의 원본 종류별(collection_runs `details.key`의 `raw/{원본 종류}/`, 예: collect-fpl의 `fpl-bootstrap`·`fpl-fixtures`) 마지막 실행 중 가장 나쁜 상태다(`failed` > `partial` > `success`). 원본 종류를 모르는 V7 전 행은 그보다 나중인 원본 종류가 있는 실행이 없을 때만 센다. `lastRunAt`은 마지막으로 끝난 실행의 종료 시각이다(끝난 실행이 없으면 둘 다 `null`). 3단계 리뷰 반영 ② 보완 변경. `oldestSuccessAt`은 `lastSuccessAt`이 있는 소스들 중 가장 오래된 값(하나도 없으면 `null`). 9-a부터 `model-batch`(팀원 모델 결과)는 `items`에는 있지만 `oldestSuccessAt` 계산에서는 뺀다(팀원이 배치를 하루 쉬어도 사이트 전체가 오래된 데이터로 보이지 않게) |

## 2-2b API 요약

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/matches/{id}` | `{match, predictionHistory, scorers: {home, away}, comparison, headToHead, unavailable: {home, away}, stats, modelScore, vote, result}` | `match`는 경기 요약 + `updatedAt`이고 확률은 `match.prediction` 하나뿐이다(최상위 `prediction`은 2-2b 보완에서 제거). `predictionHistory`는 그 확률의 변화 기록(9-a, 위 '예측 이력'). `scorers`는 `player_match_stats`의 `goals > 0` 선수 `{id, webName, goals}`(득점 많은 순 → 이름순, 기록 없으면 `[]`). `comparison`은 두 팀 순위표 행 `{home, away}`(둘 다 없으면 `null`). `headToHead`는 이 경기 킥오프 이전의 종료된 맞대결(시즌 무관) 최근 5개 `{matches, homeWins, draws, awayWins}`, 승·패는 **이 경기의** 홈·원정팀 기준. `unavailable`은 팀 상세와 같은 모양. `stats`는 `match_stats` 원본 `{home, away, fetchedAt}` 또는 `null`이다. 외부 API 원본이므로 프론트는 텍스트로만 렌더링한다(HTML로 삽입하지 않는다). `modelScore`는 `/api/predictions/accuracy`와 같은 객체. `vote`는 `{home, draw, away, total, open}`(행이 없으면 0). `result`는 FINISHED일 때만 `{actual, aiPick, aiHit, fanPick, fanHit}`, `aiPick`은 `match.prediction`으로 판정 |
| `GET /api/matches/{id}/lineups` | `{home, away}` | 팀마다 `{team, kind, formation, method, hitCount, available, players}`. 포메이션 이름(`formation`)은 `official`·`actual`에만 있고 `predicted`는 DB 값과 무관하게 항상 `null`이다(기획서 6-1절). 보여주는 단계는 `actual` → `official` → `predicted` 중 있는 것. `available`은 그 팀에 있는 단계(`predicted`, `official`, `actual` 순). `players`는 `{id, webName, position, line, order, grid, badge, inPredicted}`, 줄(GKP→FWD) → `order` 순. `predicted`는 5단계부터 적재 뒤 계산 rule-v1이 만든다(아래 '예상 선발 rule-v1'). `webName`·`position`은 `players` 테이블 값이라 없는 선수면 `null`. `grid`는 API-Football 경기장 위치 `"행:열"`(예 `"4:2"`)로 `official`·`actual`에만 있다. 행 1이 골키퍼이고 숫자가 클수록 앞쪽이며, 열 1은 그 팀의 왼쪽(왼쪽 풀백 쪽)이다. 4-2-3-1이면 행이 5개라 `line`(줄 4개)과 다를 수 있다. `predicted`는 `formation`처럼 DB 값과 무관하게 `null`이고, 값이 없는 행도 `null`이다. 선수 매핑에 실패한 자리는 `id`·`webName`이 `null`이어도 `grid`는 있다. `inPredicted`는 `official`·`actual`일 때만 값이 있고, 그때도 매핑에 실패한 자리(`id`가 `null`)는 예상 선발에 있었는지 알 수 없어 `null`이다. 라인업이 없는 팀은 `null`(경기가 있으면 200) |
| `GET /api/matches/{id}/players/{playerId}` | `{player, thisMatch, recent}` | `player`는 `{id, webName, position, team, status, news, chanceOfPlayingNext}`. `thisMatch`는 그 경기 기록 `{started, minutes, goals, assists, yellowCards, redCards, saves, bps, xg, xa}` 또는 `null`. `recent`는 그 경기 킥오프 **이전**의 종료 경기 최근 5개(최신순). 선수가 두 팀 중 하나에 지금 소속이거나 그 경기 기록이 두 팀 중 하나 소속으로 있어야 하고, 아니면 404 |
| `POST /api/news/{id}/click` | 204 (본문 없음) | 11-27. 기사를 열기 직전에 프론트가 보낸다(`navigator.sendBeacon`). 조회 수를 `UPDATE … SET click_count = click_count + 1` 한 문장으로 1 올린다(동시에 눌러도 빠지지 않는다). 누가 눌렀는지·IP는 DB·로그에 남기지 않는다. `Origin` 헤더가 있으면 이 사이트와 같아야 한다(다르면 403). 제한은 두 겹이다(메모리, 넘으면 429, 11-27 리뷰 C2): IP·기사당 분당 10번(한 사람이 한 기사를 되풀이해 올리지 못하게), IP당 분당 300번(모든 기사 합. 발표장처럼 여럿이 공인 IP 하나를 써도 막히지 않게). IP는 ALB가 붙인 `X-Forwarded-For`의 마지막 값이다(헤더가 여러 줄이면 마지막 줄의 마지막 값). 이 제한은 **서버마다** 세므로 서버가 N대면 N배까지 느슨해진다(감수). '같은 브라우저 하루 1회'는 프론트가 localStorage로 맡는다(발표장은 같은 와이파이라 IP·기사당 1회는 쓰지 않는다). id가 64자 소문자 16진수가 아니면 400, 없는 기사면 404. 확인 순서는 403 → 429(IP) → 400 → 429(IP·기사) → 404(기사 id는 형식을 본 뒤에만 제한 키로 쓴다) |
| `POST /api/matches/{id}/vote` | `{home, draw, away, total}` | body `{"choice": "HOME"\|"DRAW"\|"AWAY"}`(대문자만). 증가는 `INSERT ... ON CONFLICT (match_id) DO UPDATE SET <선택> = vote_counts.<선택> + 1` 한 문장. 404 → 400 → 409 순으로 확인한다 |
| `GET /api/predictions/accuracy` | `{modelVersion, baselineVersion, season, basis, accuracy: {matchCount, hits, rate}, logLoss: {model, baseline, betterThanBaseline}, vsFans: {matchCount, aiHits, aiRate, fanHits, fanRate}}` | 아래 '모델 성적'. `basis`는 9-a에서 추가, 항상 `"live"` |
| `GET /api/players/{id}` | `{player, seasonStats, upcoming, matchLog}` | `player`는 서랍 필드 + `newsAddedAt`, 5단계부터 `photoUrl`·`attShare`·`dfnShare`·`shareRank`(아래 '핵심 선수와 기여 비중'). `seasonStats`는 `players` 시즌 누적 `{appearances, minutes, starts, goals, assists, cleanSheets, yellowCards, redCards, saves, xg, xa}`이고, `appearances`(5단계)만 이번 시즌 `player_match_stats` 행 수(= `matchLog` 길이. 0분 기록은 저장하지 않으므로 출전 경기 수)다. `upcoming`은 팀 상세 `upcomingMatches`와 같다. `matchLog`는 현재 시즌 기록, 킥오프 오름차순 |

`recent`·`matchLog` 한 줄은 `{matchId, matchday, kickoffAt, status, opponent, homeAway, homeScore, awayScore, stats}`이다. `homeAway`·`opponent`는 그 경기 당시 소속(`player_match_stats.team_id`) 기준이라 이적한 선수도 맞게 나온다. `stats`는 `thisMatch`와 같은 모양이다.

## 예상 선발 rule-v1 (`/api/matches/{id}/lineups`의 `predicted`, 5단계)

`lambdas/load_to_rds/predicted_lineups.py`가 적재 뒤(5분 예약·세션 시작·수동 `{"mode": "lineups"}`) 계산해 `lineups`(`kind = predicted`, `method = rule-v1`)에 쓴다. 규칙은 기획서 6-1과 `lambdas/README.md` '예상 선발 rule-v1'. 응답 모양은 2-2b 그대로다.

| 항목 | 규칙 |
| --- | --- |
| 어느 경기 | 이번 시즌 `SCHEDULED`·`TIMED`이고 킥오프가 7일 안인 경기의 두 팀(그 팀 선수가 있을 때). 킥오프가 지나거나 그 팀 `official`·`actual`이 들어오면 더는 바뀌지 않는다(적중 수의 기준). 공식 선발이 먼저 들어온 팀은 `predicted`가 없다 |
| `line`·`order` | `line`은 지금 FPL 포지션(GKP·DEF·MID·FWD). `order`는 줄 안에서 선수 id 순이라 왼쪽→오른쪽 뜻이 없다(FPL에 위치 정보가 없음). 같은 줄은 화면이 균등 분할한다 |
| `badge` | `"doubtful"`(FPL 출전 불투명 `d`이고 다음 경기 출전 가능성 50% 이상 또는 모름) 또는 `null` |
| `grid`·`formation` | 항상 `null` (2-2b) |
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
| `photoUrl` (`keyPlayers[]`, 선수 페이지 `player`) | API-Football 선수 사진 `https://media.api-sports.io/football/players/{players.apifootball_id}.png`. 짝(`apifootball_id`, V6)이 없으면 `null`이고 프론트가 이니셜을 그린다. 다른 사이트 사진은 쓰지 않는다 |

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
| 경기 | 팀원 파일은 경기를 API-Football 경기 ID `fixtureId`로 적는다. 적재가 그 옆에 우리 경기 id `matchId`를 붙인다(`matches.apifootball_fixture_id` → 팀원 예측 이력의 `fixture_id`). 못 찾으면 `matchId`는 `null` |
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
선수: {id, webName, position, status, starts, minutes}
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
