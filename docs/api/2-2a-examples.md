# 2-2a 조회 API 응답 예시

로컬 DB에 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣고 `bootRun`으로 실제 호출한 응답이다(2026-11-05). 팀은 실제 20개 팀이고, 경기·선수·뉴스·순위는 가짜다. 예정 경기의 킥오프는 시드를 넣은 시각 기준이라 실행할 때마다 다르다.

응답 규칙은 [conventions.md](conventions.md)에 있다. 긴 목록은 앞부분만 남겼고, 잘린 곳은 각 예시 위에 적었다.

> 9-a(2026-11-20)부터 `prediction`마다 `features`(없으면 `null`)가 붙고, `/api/meta/freshness`의 `oldestSuccessAt`은 `model-batch`를 빼고 계산한다. 아래는 그 전에 호출한 기록이라 고치지 않았다. 바뀐 모양은 [9-a-examples.md](9-a-examples.md)에 있다.

## 1. 팀 목록

`GET /api/teams` → 200 (`application/json`). `items` 20개 중 앞 2개만 표시.

```json
{
  "items": [
    {
      "id": 1044,
      "name": "AFC Bournemouth",
      "shortName": "Bournemouth",
      "tla": "BOU",
      "nameKo": "AFC 본머스",
      "crestUrl": "https://crests.football-data.org/bournemouth.png"
    },
    {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    }
  ]
}
```

## 2. 팀 상세

> 2-2a 시점 응답이다(`upcomingMatches`의 `prediction`만 2-2b 보완 모양으로 교체). 2-2b에서 `startingXI`가 추가되고 `squad`(status u·n 제외)와 `unavailable`(status i·s·d만) 기준이 바뀌었다. 최신 응답은 [2-2b-examples.md](2-2b-examples.md).

`GET /api/teams/57` → 200 (`application/json`). `squad.def` 5개 중 앞 2개만 표시. `squad.mid` 5개 중 앞 2개만 표시. `squad.fwd` 3개 중 앞 2개만 표시. `upcomingMatches` 2개 중 앞 1개만 표시.

```json
{
  "team": {
    "id": 57,
    "name": "Arsenal FC",
    "shortName": "Arsenal",
    "tla": "ARS",
    "nameKo": "아스널",
    "crestUrl": "https://crests.football-data.org/57.png"
  },
  "squad": {
    "gkp": [
      {
        "id": 99001,
        "webName": "Holt",
        "position": "GKP",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 900
      },
      {
        "id": 99002,
        "webName": "Varga",
        "position": "GKP",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 0,
        "minutes": 0
      }
    ],
    "def": [
      {
        "id": 99003,
        "webName": "Okafor",
        "position": "DEF",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 900
      },
      {
        "id": 99004,
        "webName": "Lindqvist",
        "position": "DEF",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 870
      }
    ],
    "mid": [
      {
        "id": 99008,
        "webName": "Carter",
        "position": "MID",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 850
      },
      {
        "id": 99009,
        "webName": "Novak",
        "position": "MID",
        "status": "d",
        "chanceOfPlayingNext": 75,
        "starts": 9,
        "minutes": 800
      }
    ],
    "fwd": [
      {
        "id": 99013,
        "webName": "Adams",
        "position": "FWD",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 850
      },
      {
        "id": 99014,
        "webName": "Ilic",
        "position": "FWD",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 3,
        "minutes": 380
      }
    ]
  },
  "unavailable": [
    {
      "id": 99009,
      "webName": "Novak",
      "position": "MID",
      "status": "d",
      "news": "Knock - 75% chance of playing",
      "newsAddedAt": "2026-11-03T18:30:00Z",
      "chanceOfPlayingNext": 75
    },
    {
      "id": 99005,
      "webName": "Moreau",
      "position": "DEF",
      "status": "i",
      "news": "Hamstring injury - Expected back 22 Nov",
      "newsAddedAt": "2026-11-02T09:00:00Z",
      "chanceOfPlayingNext": 0
    }
  ],
  "upcomingMatches": [
    {
      "id": 990006,
      "season": 2026,
      "matchday": 11,
      "kickoffAt": "2026-11-08T07:00:00Z",
      "status": "TIMED",
      "home": {
        "id": 65,
        "name": "Manchester City FC",
        "shortName": "Man City",
        "tla": "MCI",
        "nameKo": "맨체스터 시티",
        "crestUrl": "https://crests.football-data.org/65.png"
      },
      "away": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "homeScore": null,
      "awayScore": null,
      "prediction": {
        "modelVersion": "elo-baseline-v1",
        "pHome": 0.42,
        "pDraw": 0.27,
        "pAway": 0.31,
        "predictedAt": "2026-11-05T06:41:02.350707Z"
      }
    }
  ]
}
```

`GET /api/teams/999` → 404 (`application/problem+json`)

```json
{
  "detail": "Team 999 not found",
  "instance": "/api/teams/999",
  "status": 404,
  "title": "Not Found"
}
```

## 3. 경기 목록

> 2-2b 보완(2026-11-07 재호출)에서 `prediction`이 표시용 예측 `{modelVersion, pHome, pDraw, pAway, predictedAt}`으로 바뀌었다. 990002는 예측 행이 모두 킥오프 뒤에 계산돼 인정되지 않아 `null`이다. 규칙은 [conventions.md](conventions.md)의 '표시용 예측'.

`GET /api/matches` → 200 (`application/json`). `items` 16개 중 앞 2개만 표시.

```json
{
  "items": [
    {
      "id": 990002,
      "season": 2026,
      "matchday": 10,
      "kickoffAt": "2026-10-31T12:30:00Z",
      "status": "FINISHED",
      "home": {
        "id": 64,
        "name": "Liverpool FC",
        "shortName": "Liverpool",
        "tla": "LIV",
        "nameKo": "리버풀",
        "crestUrl": "https://crests.football-data.org/64.png"
      },
      "away": {
        "id": 65,
        "name": "Manchester City FC",
        "shortName": "Man City",
        "tla": "MCI",
        "nameKo": "맨체스터 시티",
        "crestUrl": "https://crests.football-data.org/65.png"
      },
      "homeScore": 1,
      "awayScore": 1,
      "prediction": null
    },
    {
      "id": 990001,
      "season": 2026,
      "matchday": 10,
      "kickoffAt": "2026-10-31T15:30:00Z",
      "status": "FINISHED",
      "home": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "away": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "homeScore": 2,
      "awayScore": 1,
      "prediction": {
        "modelVersion": "elo-baseline-v1",
        "pHome": 0.55,
        "pDraw": 0.25,
        "pAway": 0.2,
        "predictedAt": "2026-10-31T13:30:00Z"
      }
    }
  ]
}
```

`GET /api/matches?from=2026-11-01&to=2026-11-01` → 200 (`application/json`)

```json
{
  "items": [
    {
      "id": 990001,
      "season": 2026,
      "matchday": 10,
      "kickoffAt": "2026-10-31T15:30:00Z",
      "status": "FINISHED",
      "home": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "away": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "homeScore": 2,
      "awayScore": 1,
      "prediction": {
        "modelVersion": "elo-baseline-v1",
        "pHome": 0.55,
        "pDraw": 0.25,
        "pAway": 0.2,
        "predictedAt": "2026-10-31T13:30:00Z"
      }
    },
    {
      "id": 990003,
      "season": 2026,
      "matchday": 10,
      "kickoffAt": "2026-11-01T14:00:00Z",
      "status": "FINISHED",
      "home": {
        "id": 66,
        "name": "Manchester United FC",
        "shortName": "Man United",
        "tla": "MUN",
        "nameKo": "맨체스터 유나이티드",
        "crestUrl": "https://crests.football-data.org/66.png"
      },
      "away": {
        "id": 73,
        "name": "Tottenham Hotspur FC",
        "shortName": "Tottenham",
        "tla": "TOT",
        "nameKo": "토트넘 홋스퍼",
        "crestUrl": "https://crests.football-data.org/73.png"
      },
      "homeScore": 0,
      "awayScore": 2,
      "prediction": {
        "modelVersion": "elo-baseline-v1",
        "pHome": 0.45,
        "pDraw": 0.28,
        "pAway": 0.27,
        "predictedAt": "2026-11-01T12:00:00Z"
      }
    }
  ]
}
```

`GET /api/matches?from=2026-13-01` → 400 (`application/problem+json`)

```json
{
  "detail": "Failed to convert 'from' with value: '2026-13-01'",
  "instance": "/api/matches",
  "status": 400,
  "title": "Bad Request"
}
```

## 4. 순위표

`GET /api/standings` → 200 (`application/json`). `items` 20개 중 앞 2개만 표시.

```json
{
  "items": [
    {
      "position": 1,
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "played": 10,
      "won": 8,
      "draw": 1,
      "lost": 1,
      "goalsFor": 22,
      "goalsAgainst": 8,
      "goalDiff": 14,
      "points": 25,
      "form": "W,W,D,W,W",
      "updatedAt": "2026-11-05T07:41:02.358080Z"
    },
    {
      "position": 2,
      "team": {
        "id": 65,
        "name": "Manchester City FC",
        "shortName": "Man City",
        "tla": "MCI",
        "nameKo": "맨체스터 시티",
        "crestUrl": "https://crests.football-data.org/65.png"
      },
      "played": 10,
      "won": 7,
      "draw": 2,
      "lost": 1,
      "goalsFor": 21,
      "goalsAgainst": 9,
      "goalDiff": 12,
      "points": 23,
      "form": "W,D,W,W,L",
      "updatedAt": "2026-11-05T07:41:02.358080Z"
    }
  ]
}
```

## 5. 선수 순위

`GET /api/players?sort=points&limit=5` → 200 (`application/json`). `items` 5개 중 앞 3개만 표시.

> 2-2b에서 `rank`가 공동 순위로 바뀌어 이 예시의 `rank`를 고쳤다(2026-11-05). 세 선수 모두 공격포인트 12라 `rank`는 1, 1, 1이고, 표시 순서(출전 시간 적은 순 → `webName`)는 그대로다.

```json
{
  "items": [
    {
      "rank": 1,
      "id": 99013,
      "webName": "Adams",
      "position": "FWD",
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "goals": 10,
      "assists": 2,
      "points": 12,
      "minutes": 850
    },
    {
      "rank": 1,
      "id": 99008,
      "webName": "Carter",
      "position": "MID",
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "goals": 6,
      "assists": 6,
      "points": 12,
      "minutes": 850
    },
    {
      "rank": 1,
      "id": 99108,
      "webName": "Baker",
      "position": "MID",
      "team": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "goals": 8,
      "assists": 4,
      "points": 12,
      "minutes": 900
    }
  ]
}
```

`GET /api/players?sort=xg` → 400 (`application/problem+json`)

```json
{
  "detail": "sort must be one of goals, assists, points",
  "instance": "/api/players",
  "status": 400,
  "title": "Bad Request"
}
```

## 6. 뉴스

`GET /api/news?team=57&size=2` → 200 (`application/json`). `thumbnailUrl`·`clickCount`는 V10(11-26·11-27)부터 있다. `sort=views`(최근 7일, 조회 수 순)와 `q=`(검색)는 같은 모양이고, dev-seed 기사는 11월 초라 `sort=views`에는 나오지 않는다.

`POST /api/news/{id}/click` → 204, 본문 없음. 없는 id 404, 형식이 틀린 id 400, 다른 사이트 `Origin` 403, IP·기사당 분당 10번 또는 IP당 분당 300번을 넘으면 429(ProblemDetail, 아래 4절 모양)

```json
{
  "items": [
    {
      "id": "2f1a5f7d25114ece0d6fe28d154c2dc3c5b87e46d8a04d392d0cf88e6b07ca3f",
      "source": "athletic",
      "teams": [
        {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        }
      ],
      "title": "Inside Arsenal's pressing structure",
      "titleKo": null,
      "summaryKo": null,
      "url": "https://example.com/dev/arsenal-pressing",
      "thumbnailUrl": null,
      "clickCount": 0,
      "publishedAt": "2026-11-04T08:00:00Z"
    },
    {
      "id": "c24f1a0a1d9bd74b89c7f46c6273a308ee51c9fd45e58500fc8821aec25e2c8e",
      "source": "sky",
      "teams": [
        {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        }
      ],
      "title": "Moreau faces three weeks out",
      "titleKo": "모로, 3주 결장 예상",
      "summaryKo": "수비수 모로가 햄스트링 부상으로 약 3주간 결장한다.",
      "url": "https://example.com/dev/moreau-injury",
      "thumbnailUrl": "https://e0.365dm.com/dev/moreau-injury.jpg?20261102",
      "clickCount": 0,
      "publishedAt": "2026-11-02T10:00:00Z"
    }
  ],
  "page": 0,
  "size": 2,
  "hasNext": true
}
```

## 7. 수집 최신 시각

`GET /api/meta/freshness` → 200 (`application/json`)

dev-seed 기준. `lastSuccessAt`은 마지막으로 정상 확인한 시각(`success`·`partial`, 넣은 행이 0개인 실행 포함)이라 데이터가 마지막으로 바뀐 시각과 다를 수 있다. collect-match-stats는 `partial`(수집 실패가 섞이는 등)이라 `lastSuccessAt`에 들어가고, collect-fpl·collect-news는 마지막 실행이 실패해도 `lastSuccessAt`은 그 전 성공 시각이다. dev-seed 행은 `details`가 없어(V7 전 모양) `lastStatus`는 마지막 실행의 상태다.

```json
{
  "items": [
    {
      "source": "collect-clubelo",
      "lastSuccessAt": null,
      "lastStatus": "failed",
      "lastRunAt": "2026-11-05T01:00:03Z"
    },
    {
      "source": "collect-football-data",
      "lastSuccessAt": "2026-11-05T00:00:11Z",
      "lastStatus": "success",
      "lastRunAt": "2026-11-05T00:00:11Z"
    },
    {
      "source": "collect-fpl",
      "lastSuccessAt": "2026-11-04T23:00:30Z",
      "lastStatus": "failed",
      "lastRunAt": "2026-11-05T05:00:05Z"
    },
    {
      "source": "collect-match-stats",
      "lastSuccessAt": "2026-11-05T07:00:40Z",
      "lastStatus": "partial",
      "lastRunAt": "2026-11-05T07:00:40Z"
    },
    {
      "source": "collect-news",
      "lastSuccessAt": "2026-11-05T04:01:10Z",
      "lastStatus": "failed",
      "lastRunAt": "2026-11-05T06:00:20Z"
    }
  ],
  "oldestSuccessAt": "2026-11-04T23:00:30Z"
}
```

## 없는 /api 경로

`GET /api/nope` → 404 (`application/problem+json`)

```json
{
  "detail": "No static resource api/nope.",
  "instance": "/api/nope",
  "status": 404,
  "title": "Not Found"
}
```
