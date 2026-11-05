# API 공통 응답 규칙

2-2a(2026-11-05)에 확정했다. 백엔드 `/api/**`의 모든 응답에 적용하고, 새 API도 이 규칙을 따른다. 실제 응답은 [2-2a-examples.md](2-2a-examples.md)에 있다.

## 형식

| 규칙 | 내용 |
| --- | --- |
| 필드 이름 | camelCase (예: `kickoffAt`, `nameKo`, `pHome`) |
| 시각 | UTC ISO 8601, 끝에 `Z` (예: `2026-10-31T15:30:00Z`). DB에 저장된 값에 따라 초 아래 자릿수가 붙을 수 있다(예: `...:02.350707Z`). KST 변환은 프론트가 한다 |
| 빈 값 | 필드를 빼지 않고 `null`로 내려준다. 빈 목록은 `[]` |
| 목록 | 배열을 그대로 내보내지 않고 `{"items": [...]}`로 감싼다. 페이지 정보 등은 같은 객체에 필드를 더해서 붙인다(예: 뉴스의 `page`·`size`·`hasNext`) |
| 팀 | 팀이 나오는 곳은 어디서나 같은 요약 모양 `{id, name, shortName, tla, nameKo, crestUrl}` |
| 확률 | `pHome`·`pDraw`·`pAway`는 0~1 숫자(합 1). 퍼센트 변환은 프론트가 한다 |
| 응답 객체 | 엔티티를 그대로 내보내지 않고 응답용 record를 따로 둔다 |

## 오류

Spring Boot ProblemDetail(RFC 9457) 형식이고 `Content-Type`은 `application/problem+json`이다.

```json
{"title": "Not Found", "status": 404, "detail": "Team 999 not found", "instance": "/api/teams/999"}
```

| 상황 | 상태 |
| --- | --- |
| 없는 리소스 (없는 팀 id, `/api` 아래 없는 경로) | 404 |
| 잘못된 파라미터 (형식이 틀린 날짜, 숫자 자리에 문자, 허용 범위 밖 값, 허용되지 않은 `sort`) | 400 |

`/api/**` 아래의 없는 경로는 `index.html`로 넘기지 않고 404를 준다. 그 밖의 경로만 프론트 라우팅용으로 `index.html`을 준다.

## 파라미터 세부

| 항목 | 규칙 |
| --- | --- |
| 날짜 `from`·`to` | `YYYY-MM-DD`. **KST 날짜**로 해석하고 둘 다 포함한다. 예: `from=2026-11-01&to=2026-11-01`은 UTC `2026-10-31T15:00Z` 이상 `2026-11-01T15:00Z` 미만 |
| 페이지 `page` | **0부터** 시작한다 |
| 개수 `size`·`limit` | 기본 20, 1~50. 범위를 벗어나면 잘라 쓰지 않고 400 |
| 정렬 | 같은 조건이면 항상 같은 순서가 나오도록 끝에 보조 정렬을 둔다 (경기: 킥오프 → id, 뉴스: 발행 시각 → id) |

## 설정값

| 설정 | 환경변수 | 기본값 | 용도 |
| --- | --- | --- | --- |
| `app.season` | - | `2026` | 현재 시즌(시작 연도). 경기·순위 조회의 기준 |
| `app.prediction.model-version` | `PREDICTION_MODEL_VERSION` | `elo-baseline-v1` | 화면에 보여줄 예측 모델. 그 모델의 행이 없으면 `prediction`은 `null` |

## 2-2a API 요약

| API | 응답 | 세부 |
| --- | --- | --- |
| `GET /api/teams` | `{items: [팀 요약]}` | 영문 `name` 순 |
| `GET /api/teams/{id}` | `{team, squad: {gkp, def, mid, fwd}, unavailable, upcomingMatches}` | 각 포지션 목록은 출전 시간 많은 순 → 이름순. `unavailable`은 status가 `a`가 아닌 선수(같은 순서). `upcomingMatches`는 지금 이후 킥오프하는 현재 시즌 경기, 킥오프 순 최대 5개 |
| `GET /api/matches` | `{items: [경기 요약]}` | 경기 요약은 `{id, season, matchday, kickoffAt, status, home, away, homeScore, awayScore, prediction}`. 킥오프 오름차순 |
| `GET /api/standings` | `{items: [순위 행]}` | `position` 순. 행마다 `updatedAt` |
| `GET /api/players?sort=goals\|assists\|points&limit=` | `{items: [순위 행]}` | 기본 `sort=goals`. `points`는 공격포인트(goals + assists)이며 FPL 포인트가 아니다. 동률은 출전 시간 적은 순 → `webName` 순. `rank`는 이 순서의 1, 2, 3… (공동 순위 없음) |
| `GET /api/news?team=&page=&size=` | `{items, page, size, hasNext}` | 발행 시각 최신순. `teams`는 기사 관련 팀 요약 배열(리그 전체 기사는 `[]`). 원문 요약(`summarySrc`)은 내려주지 않는다 |
| `GET /api/meta/freshness` | `{items: [{source, lastSuccessAt}], oldestSuccessAt}` | 실행 기록이 있는 모든 소스, 이름순. 성공한 적이 없으면 `lastSuccessAt`은 `null`. `oldestSuccessAt`은 성공 기록이 있는 소스들의 마지막 성공 시각 중 가장 오래된 값(하나도 없으면 `null`) |
