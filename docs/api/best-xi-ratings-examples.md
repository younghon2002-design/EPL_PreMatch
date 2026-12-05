# 베스트 11·선수 평점 API 응답 예시 (12-05)

베스트 11(FPL 공식 라운드 베스트 11)과 API-Football 선수 평점 단계에서 새로 생기거나 바뀐 응답이다. 앞 단계 예시와 같은 방법으로 만들었다(2026-12-05): 임시 PostgreSQL 16 컨테이너(로컬 개발 DB가 아님)에 backend `bootRun`으로 Flyway V1~V17을 적용하고 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣은 뒤 실제로 호출했다. 팀은 실제 20개 팀이고 선수·베스트 11·평점은 가짜다. dev-seed의 베스트 11은 2026 시즌 9·10라운드와 2025 시즌 38라운드(이번 시즌 응답에 나오지 않는지 보려는 행)다.

응답 규칙은 [conventions.md](conventions.md)의 '베스트 11과 선수 평점' 절에 있다. 평점은 기존 응답에 필드를 **더하기만** 했다. 같은 팀 요약이 되풀이되는 곳은 `{"id", "tla", …}`로, 바뀌지 않은 부분과 긴 목록은 `…`로 줄였다. 평점은 DB `numeric(4,2)`라 서버가 늘 소수 둘째 자리까지 쓴다(`8.10`. JSON 숫자라 `8.1`과 같다).

## 1. 베스트 11 첫 화면 (`GET /api/best-xi`)

`rounds`는 이번 시즌 저장된 라운드(오름차순, 화면에서 옆으로 넘기기용), `latest`는 그 마지막 라운드의 상세다(아래 2와 같은 모양). `basis`는 선정 기준 'FPL 라운드 점수'다. 2025 시즌 38라운드는 DB에 있지만 나오지 않는다. 저장된 라운드가 하나도 없으면 `{"season": 2026, "basis": "fpl-round-points", "rounds": [], "latest": null}`(200)이다(`BestXiApiTests`).

```json
// 200 GET /api/best-xi
{
  "season": 2026,
  "basis": "fpl-round-points",
  "rounds": [9, 10],
  "latest": {
    "season": 2026,
    "round": 10,
    "basis": "fpl-round-points",
    "deadlineAt": "2026-10-31T10:00:00Z",
    "formation": "3-5-2",
    "totalPoints": 110,
    "topPlayer": {
      "points": 15,
      "id": 99013,
      "webName": "Adams",
      "nameKo": "애덤스",
      "position": "FWD",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910013.png",
      "shirtNumber": 9
    },
    "players": [
      {
        "slot": 1,
        "points": 8,
        "id": 99001,
        "webName": "Holt",
        "nameKo": "홀트",
        "position": "GKP",
        "team": {"id": 57, "tla": "ARS", …},
        "photoUrl": null,
        "shirtNumber": 1
      },
      …
    ]
  }
}
```

## 2. 라운드 상세 (`GET /api/best-xi/rounds/10`)

- `players`는 FPL 화면 자리 순서(`slot` 1~11) 11명이다. `points`·`position`·`team`은 선정 당시 값, 이름·사진·등번호는 지금 `players` 값이다(짝이 없으면 `photoUrl` `null`, 한글 이름이 없으면 `nameKo` `null`).
- `formation`은 11명의 선정 당시 포지션을 센 DEF-MID-FWD(여기서는 DEF 3·MID 5·FWD 2 → `3-5-2`), `totalPoints`는 11명 `points` 합(110)이다.
- `topPlayer`는 라운드 최고 선수(FPL `top_player`)다. 11명 안에 있으면(여기서는 Adams, `slot` 10) 그 자리의 선정 당시 `position`·`team`이다.
- `deadlineAt`은 FPL 라운드 마감 시각이다. `round`는 FPL 라운드 번호라 연기 경기가 옮겨지면 경기 목록의 `matchday`와 다를 수 있다.

```json
// 200 GET /api/best-xi/rounds/10
{
  "season": 2026,
  "round": 10,
  "basis": "fpl-round-points",
  "deadlineAt": "2026-10-31T10:00:00Z",
  "formation": "3-5-2",
  "totalPoints": 110,
  "topPlayer": {
    "points": 15,
    "id": 99013,
    "webName": "Adams",
    "nameKo": "애덤스",
    "position": "FWD",
    "team": {"id": 57, "tla": "ARS", …},
    "photoUrl": "https://media.api-sports.io/football/players/910013.png",
    "shirtNumber": 9
  },
  "players": [
    {
      "slot": 1,
      "points": 8,
      "id": 99001,
      "webName": "Holt",
      "nameKo": "홀트",
      "position": "GKP",
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "photoUrl": null,
      "shirtNumber": 1
    },
    {
      "slot": 2,
      "points": 9,
      "id": 99003,
      "webName": "Okafor",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 3,
      "points": 7,
      "id": 99103,
      "webName": "Haddad",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 397, "tla": "BHA", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 4,
      "points": 8,
      "id": 99205,
      "webName": "Cole",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 5,
      "points": 12,
      "id": 99108,
      "webName": "Baker",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 397, "tla": "BHA", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 6,
      "points": 10,
      "id": 99008,
      "webName": "Carter",
      "nameKo": "카터",
      "position": "MID",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910008.png",
      "shirtNumber": 8
    },
    {
      "slot": 7,
      "points": 9,
      "id": 99202,
      "webName": "Evans",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 8,
      "points": 11,
      "id": 99401,
      "webName": "Palmer",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 61, "tla": "CHE", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 9,
      "points": 8,
      "id": 99302,
      "webName": "Alvarez",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 65, "tla": "MCI", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "slot": 10,
      "points": 15,
      "id": 99013,
      "webName": "Adams",
      "nameKo": "애덤스",
      "position": "FWD",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910013.png",
      "shirtNumber": 9
    },
    {
      "slot": 11,
      "points": 13,
      "id": 99201,
      "webName": "Silva",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    }
  ]
}
```

## 3. 선정 당시 팀 (`GET /api/best-xi/rounds/9`)

Moss(99211)는 9라운드 때 리버풀(64) 소속으로 뽑혔고 지금은 맨유(66) 소속이다(dev-seed의 가짜 이적). 라운드 상세는 선정 당시 팀(64)을, 선정 횟수 순위(아래 6)는 지금 팀(66)을 보인다. 4-4-2, 앞 9명은 줄였다.

```json
// 200 GET /api/best-xi/rounds/9
{
  "season": 2026,
  "round": 9,
  "basis": "fpl-round-points",
  "deadlineAt": "2026-10-24T10:00:00Z",
  "formation": "4-4-2",
  "totalPoints": 97,
  "topPlayer": {
    "points": 12,
    "id": 99013,
    "webName": "Adams",
    "nameKo": "애덤스",
    "position": "FWD",
    "team": {"id": 57, "tla": "ARS", …},
    "photoUrl": "https://media.api-sports.io/football/players/910013.png",
    "shirtNumber": 9
  },
  "players": [
    …,
    {
      "slot": 10,
      "points": 12,
      "id": 99013,
      "webName": "Adams",
      "nameKo": "애덤스",
      "position": "FWD",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910013.png",
      "shirtNumber": 9
    },
    {
      "slot": 11,
      "points": 10,
      "id": 99211,
      "webName": "Moss",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    }
  ]
}
```

## 4. 저장되지 않은 라운드와 잘못된 값

저장되지 않은 라운드(11)는 404, 1~38 밖은 400이다. 숫자가 아닌 라운드(`/rounds/abc`)도 400이다. `position`은 `gkp`·`def`·`mid`·`fwd` 소문자만 받는다(`DEF`·`gk`는 400).

```json
// 404 GET /api/best-xi/rounds/11
{
  "detail": "Best XI for round 11 not found",
  "instance": "/api/best-xi/rounds/11",
  "status": 404,
  "title": "Not Found"
}
```

```json
// 400 GET /api/best-xi/rounds/0
{
  "detail": "round must be between 1 and 38",
  "instance": "/api/best-xi/rounds/0",
  "status": 400,
  "title": "Bad Request"
}
```

```json
// 400 GET /api/best-xi/selections?position=gk
{
  "detail": "position must be one of gkp, def, mid, fwd",
  "instance": "/api/best-xi/selections",
  "status": 400,
  "title": "Bad Request"
}
```

## 5. 선정 횟수 순위 (`GET /api/best-xi/selections?limit=8`)

이번 시즌 베스트 11에 든 횟수(`selections`) 순이다. 같으면 그 라운드들의 점수 합(`points`) → `webName` → `id` 순이고, `rank`는 `selections`만 보는 공동 순위라 2번 든 6명이 모두 1위, 다음이 7위다. `lastRound`는 마지막으로 든 라운드, `position`은 마지막으로 뽑혔을 때 포지션, `team`은 지금 소속이다(Moss는 맨유 66). `limit`은 기본 20, 1~50이다.

```json
// 200 GET /api/best-xi/selections?limit=8
{
  "items": [
    {
      "rank": 1,
      "selections": 2,
      "points": 27,
      "lastRound": 10,
      "id": 99013,
      "webName": "Adams",
      "nameKo": "애덤스",
      "position": "FWD",
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "photoUrl": "https://media.api-sports.io/football/players/910013.png",
      "shirtNumber": 9
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 21,
      "lastRound": 10,
      "id": 99108,
      "webName": "Baker",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 397, "tla": "BHA", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 21,
      "lastRound": 10,
      "id": 99008,
      "webName": "Carter",
      "nameKo": "카터",
      "position": "MID",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910008.png",
      "shirtNumber": 8
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 19,
      "lastRound": 10,
      "id": 99401,
      "webName": "Palmer",
      "nameKo": null,
      "position": "MID",
      "team": {"id": 61, "tla": "CHE", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 17,
      "lastRound": 10,
      "id": 99003,
      "webName": "Okafor",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 15,
      "lastRound": 10,
      "id": 99103,
      "webName": "Haddad",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 397, "tla": "BHA", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 7,
      "selections": 1,
      "points": 13,
      "lastRound": 10,
      "id": 99201,
      "webName": "Silva",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 7,
      "selections": 1,
      "points": 10,
      "lastRound": 9,
      "id": 99211,
      "webName": "Moss",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 66, "tla": "MUN", …},
      "photoUrl": null,
      "shirtNumber": null
    }
  ]
}
```

## 6. 포지션 필터 (`?position=def`, `?position=fwd`)

필터는 **선정 당시 포지션**으로 센다. 순위도 필터 안에서 다시 매긴다(DEF: 1, 1, 3, 3, 3). FWD의 Moss는 9라운드에 리버풀 소속으로 뽑혔지만 순위 행의 `team`은 지금 소속(맨유)이다. 2025 시즌 38라운드의 기록은 세지 않는다.

```json
// 200 GET /api/best-xi/selections?position=def
{
  "items": [
    {
      "rank": 1,
      "selections": 2,
      "points": 17,
      "lastRound": 10,
      "id": 99003,
      "webName": "Okafor",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 1,
      "selections": 2,
      "points": 15,
      "lastRound": 10,
      "id": 99103,
      "webName": "Haddad",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 397, "tla": "BHA", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 3,
      "selections": 1,
      "points": 8,
      "lastRound": 10,
      "id": 99205,
      "webName": "Cole",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 3,
      "selections": 1,
      "points": 7,
      "lastRound": 9,
      "id": 99305,
      "webName": "Price",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 65, "tla": "MCI", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 3,
      "selections": 1,
      "points": 7,
      "lastRound": 9,
      "id": 99502,
      "webName": "Walsh",
      "nameKo": null,
      "position": "DEF",
      "team": {"id": 73, "tla": "TOT", …},
      "photoUrl": null,
      "shirtNumber": null
    }
  ]
}
```

```json
// 200 GET /api/best-xi/selections?position=fwd
{
  "items": [
    {
      "rank": 1,
      "selections": 2,
      "points": 27,
      "lastRound": 10,
      "id": 99013,
      "webName": "Adams",
      "nameKo": "애덤스",
      "position": "FWD",
      "team": {"id": 57, "tla": "ARS", …},
      "photoUrl": "https://media.api-sports.io/football/players/910013.png",
      "shirtNumber": 9
    },
    {
      "rank": 2,
      "selections": 1,
      "points": 13,
      "lastRound": 10,
      "id": 99201,
      "webName": "Silva",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 64, "tla": "LIV", …},
      "photoUrl": null,
      "shirtNumber": null
    },
    {
      "rank": 2,
      "selections": 1,
      "points": 10,
      "lastRound": 9,
      "id": 99211,
      "webName": "Moss",
      "nameKo": null,
      "position": "FWD",
      "team": {"id": 66, "tla": "MUN", …},
      "photoUrl": null,
      "shirtNumber": null
    }
  ]
}
```

## 7. 라인업 평점 (`GET /api/matches/990001/lineups`)

라인업 `players[]` 원소 끝에 `rating`이 더해졌다(그 경기 API-Football 평점). 선수 짝은 사진과 같은 `players.apifootball_id`다.
- Adams·Carter는 짝이 있어 평점이 있다(8.10, 7.65).
- Holt는 dev-seed에 짝이 없는 평점 행(API-Football 920001)이 있지만 짝이 없어 사진처럼 평점도 `null`이다.
- 원정(브라이턴)은 평점 행이 없어 모두 `null`이다. 경기 전 라인업(`predicted`·`official`)도 보통 `null`이다.

```json
// 200 GET /api/matches/990001/lineups
{
  "home": {
    "team": {"id": 57, "tla": "ARS", …},
    "kind": "actual",
    "formation": "4-3-3",
    "method": "fpl-actual",
    "hitCount": 9,
    "available": ["predicted", "actual"],
    "players": [
      {
        "id": 99001,
        "webName": "Holt",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": true,
        "nameKo": "홀트",
        "photoUrl": null,
        "shirtNumber": 1,
        "rating": null
      },
      …,
      {
        "id": 99008,
        "webName": "Carter",
        "position": "MID",
        "line": "MID",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": true,
        "nameKo": "카터",
        "photoUrl": "https://media.api-sports.io/football/players/910008.png",
        "shirtNumber": 8,
        "rating": 7.65
      },
      …,
      {
        "id": 99013,
        "webName": "Adams",
        "position": "FWD",
        "line": "FWD",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": true,
        "nameKo": "애덤스",
        "photoUrl": "https://media.api-sports.io/football/players/910013.png",
        "shirtNumber": 9,
        "rating": 8.10
      },
      …
    ]
  },
  "away": {
    "team": {"id": 397, "tla": "BHA", …},
    "kind": "actual",
    "formation": "4-4-2",
    "method": "fpl-actual",
    "hitCount": null,
    "available": ["actual"],
    "players": [
      {
        "id": 99101,
        "webName": "Vermeer",
        …,
        "rating": null
      },
      …
    ]
  }
}
```

## 8. 선수 페이지 (`GET /api/players/99013`)

`matchLog[]` 원소 끝에 `rating`, `seasonStats` 끝에 `averageRating`·`ratedMatches`가 더해졌다. `averageRating`은 `matchLog`(이번 시즌) 평점 중 `null`이 아닌 것의 단순 평균이다(출전 시간 가중 없음, 소수 둘째 자리 HALF_UP): (8.10 + 8.90 + 6.55) / 3 = 7.85. 990012는 아스널의 옛 원본에만 있던 행(API-Football 920002)이 DB에 남아 있지만 뷰가 가장 새 원본의 행만 보여 Adams·Carter만 읽힌다.

```json
// 200 GET /api/players/99013
{
  "player": {"id": 99013, "webName": "Adams", …},
  "seasonStats": {
    "appearances": 3,
    "minutes": 850,
    "starts": 10,
    "goals": 10,
    "assists": 2,
    "cleanSheets": 0,
    "yellowCards": 1,
    "redCards": 0,
    "saves": 0,
    "xg": 8.40,
    "xa": 1.90,
    "averageRating": 7.85,
    "ratedMatches": 3
  },
  "upcoming": …,
  "matchLog": [
    {
      "matchId": 990001,
      "matchday": 10,
      "kickoffAt": "2026-10-31T15:30:00Z",
      "status": "FINISHED",
      "opponent": {"id": 397, "tla": "BHA", …},
      "homeAway": "HOME",
      "homeScore": 2,
      "awayScore": 1,
      "stats": {…},
      "rating": 8.10
    },
    {
      "matchId": 990011,
      "matchday": 7,
      "kickoffAt": "2026-11-02T19:30:00Z",
      "status": "FINISHED",
      "opponent": {"id": 58, "tla": "AVL", …},
      "homeAway": "HOME",
      "homeScore": 2,
      "awayScore": 0,
      "stats": {…},
      "rating": 8.90
    },
    {
      "matchId": 990012,
      "matchday": 8,
      "kickoffAt": "2026-11-04T19:45:00Z",
      "status": "FINISHED",
      "opponent": {"id": 67, "tla": "NEW", …},
      "homeAway": "AWAY",
      "homeScore": 1,
      "awayScore": 1,
      "stats": {…},
      "rating": 6.55
    }
  ],
  "transfers": …,
  "career": …
}
```

## 9. 뛰었지만 평점이 없는 경기 (`GET /api/players/99008`)

Carter는 990011에서 뛰었지만(행은 있음) API-Football 평점이 없다(`null`, 짧게 뛴 교체 등). 평균에서 빠진다: (7.65 + 7.20) / 2 = 7.425 → 7.43, `ratedMatches` 2.

```json
// 200 GET /api/players/99008
{
  "player": {"id": 99008, "webName": "Carter", …},
  "seasonStats": {…, "averageRating": 7.43, "ratedMatches": 2},
  "matchLog": [
    {"matchId": 990001, …, "rating": 7.65},
    {"matchId": 990011, …, "rating": null},
    {"matchId": 990012, …, "rating": 7.20}
  ],
  …
}
```

## 10. 짝이 없는 선수 (`GET /api/players/99001`)

Holt는 `players.apifootball_id`(사진 짝)가 없어 평점을 찾지 않는다. `averageRating`은 `null`, `ratedMatches`는 0이다.

```json
// 200 GET /api/players/99001
{
  "player": {
    "id": 99001,
    "webName": "Holt",
    "photoUrl": null,
    …
  },
  "seasonStats": {…, "averageRating": null, "ratedMatches": 0},
  "matchLog": [
    {"matchId": 990001, …, "rating": null},
    {"matchId": 990011, …, "rating": null},
    {"matchId": 990012, …, "rating": null}
  ],
  …
}
```

## 11. 라인업 선수 서랍 (`GET /api/matches/990006/players/99013`)

서랍 `recent[]`는 선수 페이지 `matchLog[]`와 같은 레코드라 `rating`이 같이 붙는다(990006은 아직 열리지 않은 경기라 `thisMatch`가 `null`).

```json
// 200 GET /api/matches/990006/players/99013
{
  "player": {"id": 99013, "webName": "Adams", …},
  "thisMatch": null,
  "recent": [
    {
      "matchId": 990012,
      "kickoffAt": "2026-11-04T19:45:00Z",
      …,
      "rating": 6.55
    },
    {
      "matchId": 990011,
      "kickoffAt": "2026-11-02T19:30:00Z",
      …,
      "rating": 8.90
    },
    {
      "matchId": 990001,
      "kickoffAt": "2026-10-31T15:30:00Z",
      …,
      "rating": 8.10
    }
  ]
}
```
