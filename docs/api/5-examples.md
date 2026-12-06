# 5단계 API 응답 예시

5단계(예상 선발 rule-v1, 핵심 선수·기여 비중, 선수 사진, gzip)에서 바뀌거나 새로 생긴 응답이다. 9-a와 같은 방법으로 만들었다(2026-11-26): 임시 PostgreSQL 컨테이너(로컬 개발 DB가 아님)에 backend `bootRun`으로 Flyway V1~V9를 적용하고 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣은 뒤, `lambdas\run_local.py load_to_rds --set mode=lineups`로 예상 선발을 계산하고 실제로 호출했다. 팀은 실제 20개 팀이고 선수·경기는 가짜다. 예정 경기의 킥오프는 시드를 넣은 시각 기준이라 실행할 때마다 다르다.

응답 규칙은 [conventions.md](conventions.md)의 '예상 선발 rule-v1'과 '핵심 선수와 기여 비중'에 있다. `attShare`·`dfnShare`·`keyPlayers`·`shareRank`는 11-26 팀원 정의(반감기 10경기 가중)로 다시 계산한 값이다(같은 dev-seed, `TeamPlayerApiTests`가 같은 값을 확인한다). 긴 목록은 `…`로 줄였다.

## 1. 예상 선발 계산 (`{"mode": "lineups"}`)

`run_local.py load_to_rds --set mode=lineups`의 결과. 앞으로 7일 안의 예정 경기 4개 × 2팀이 대상이다. 직전 경기 선발이 있는 4팀은 `previous`, 이번 시즌 유효 경기(선발 11명·GKP 1명)가 없는 4팀은 `seasonTop`(GKP 1 + 4-3-3)이다. dev-seed는 팀마다 선수가 몇 명뿐이라 `short`(같은 포지션에서 채우지 못한 자리)가 많다. 연기 경기(990015)·킥오프가 지난 경기(990016)·9일 뒤 경기(990009·990010)·선수가 없는 팀의 경기(990014)는 대상이 아니다.

```json
{
  "mode": "lineups",
  "status": "success",
  "runId": 9,
  "trigger": "manual",
  "method": "rule-v1",
  "lineups": {
    "written": 8,
    "unchanged": 0,
    "notWritten": 0
  },
  "hitCount": {
    "updated": 0
  },
  "targets": 8,
  "basis": {
    "previous": 4,
    "seasonTop": 4,
    "gapMax": 0
  },
  "notReady": [],
  "skipped": {},
  "short": [
    {
      "matchId": 990005,
      "teamId": 64,
      "short": {
        "DEF": 1,
        "FWD": 1
      }
    },
    {
      "matchId": 990007,
      "teamId": 61,
      "short": {
        "GKP": 1,
        "DEF": 4,
        "MID": 2,
        "FWD": 3
      }
    },
    {
      "matchId": 990007,
      "teamId": 73,
      "short": {
        "GKP": 1,
        "DEF": 3,
        "MID": 3,
        "FWD": 2
      }
    },
    {
      "matchId": 990008,
      "teamId": 62,
      "short": {
        "GKP": 1,
        "DEF": 4,
        "MID": 3,
        "FWD": 2
      }
    },
    {
      "matchId": 990008,
      "teamId": 66,
      "short": {
        "GKP": 1,
        "DEF": 4,
        "MID": 2,
        "FWD": 2
      }
    }
  ]
}
```

공식 선발을 넣고(아래 3) 다시 돌린 결과. 바뀐 입력이 없어 쓴 행은 0이다(`unchanged` 7). 아스널은 공식 선발이 들어와 고정돼 대상에서 빠졌고(`targets` 7), 그 공식 행에 `hit_count`를 채웠다(`hitCount.updated` 1). 첼시·토트넘·에버턴·맨유는 직전 끝난 경기(990003·990004)에 FPL 기록이 없지만, 그 경기가 48시간보다 오래돼 기다리지 않고(`notReady` 빈 목록) 다시 계산했다. 결과가 같아 쓰지는 않았다.

```json
{
  "mode": "lineups",
  "status": "success",
  "runId": 10,
  "trigger": "manual",
  "method": "rule-v1",
  "lineups": {
    "written": 0,
    "unchanged": 7,
    "notWritten": 0
  },
  "hitCount": {
    "updated": 1
  },
  "targets": 7,
  "basis": {
    "previous": 3,
    "seasonTop": 4,
    "gapMax": 0
  },
  "notReady": [],
  "skipped": {},
  "short": [
    {
      "matchId": 990005,
      "teamId": 64,
      "short": {
        "DEF": 1,
        "FWD": 1
      }
    },
    "…(4개 더, 위와 같음)"
  ]
}
```

## 2. 라인업: 예상 선발 (`predicted`)

`GET /api/matches/990006/lineups` → 200. 990006 맨시티(홈) vs 아스널(원정), 3일 뒤. 홈 `players` 11개 중 앞 2개만 표시.

아스널의 직전 유효 경기는 990012(뉴캐슬 원정, 4-4-2)다. 11명이 모두 가용이고, Novak은 FPL `d`·출전 가능성 75%라 남으면서 `badge: "doubtful"`이 붙었다. `formation`·`grid`는 `null`이고 `order`는 줄 안 선수 id 순이다(왼쪽→오른쪽 뜻 없음). 시드의 예상 행은 SQL로 넣은 값이라 자리가 없다. 12-06부터 계산된 예상 행은 기준 경기 실제 라인업에서 자리를 물려받으면 `formation`·`grid`가 있다(`predicted-grid-examples.md`). 공식·실제가 아직 없어 `inPredicted`·`hitCount`는 `null`이다.

```json
{
  "home": {
    "team": {
      "id": 65,
      "name": "Manchester City FC",
      "shortName": "Man City",
      "tla": "MCI",
      "nameKo": "맨체스터 시티",
      "crestUrl": "https://crests.football-data.org/65.png"
    },
    "kind": "predicted",
    "formation": null,
    "method": "rule-v1",
    "hitCount": null,
    "available": [
      "predicted"
    ],
    "players": [
      {
        "id": 99303,
        "webName": "Dubois",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99304,
        "webName": "Lund",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": null,
        "badge": "doubtful",
        "inPredicted": null
      },
      "…(9개 더)"
    ]
  },
  "away": {
    "team": {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    },
    "kind": "predicted",
    "formation": null,
    "method": "rule-v1",
    "hitCount": null,
    "available": [
      "predicted"
    ],
    "players": [
      {
        "id": 99001,
        "webName": "Holt",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99003,
        "webName": "Okafor",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99004,
        "webName": "Lindqvist",
        "position": "DEF",
        "line": "DEF",
        "order": 2,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99006,
        "webName": "Tanaka",
        "position": "DEF",
        "line": "DEF",
        "order": 3,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99007,
        "webName": "Reyes",
        "position": "DEF",
        "line": "DEF",
        "order": 4,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99008,
        "webName": "Carter",
        "position": "MID",
        "line": "MID",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99009,
        "webName": "Novak",
        "position": "MID",
        "line": "MID",
        "order": 2,
        "grid": null,
        "badge": "doubtful",
        "inPredicted": null
      },
      {
        "id": 99010,
        "webName": "Brennan",
        "position": "MID",
        "line": "MID",
        "order": 3,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99011,
        "webName": "Sato",
        "position": "MID",
        "line": "MID",
        "order": 4,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99013,
        "webName": "Adams",
        "position": "FWD",
        "line": "FWD",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99014,
        "webName": "Ilic",
        "position": "FWD",
        "line": "FWD",
        "order": 2,
        "grid": null,
        "badge": null,
        "inPredicted": null
      }
    ]
  }
}
```

## 3. 라인업: 공식 선발이 온 뒤 (`official`, `inPredicted`·`hitCount`)

API-Football 공식 선발을 흉내 낸 행(아스널 4-3-3, 예상과 다른 선수 Duarte, 매핑에 실패한 자리 하나)을 `lineups`에 넣고 예상 선발 계산을 다시 돌린 뒤의 `GET /api/matches/990006/lineups`. 맨시티는 위와 같아 줄였다.

보여 주는 단계는 `official`이고, `available`은 `["predicted", "official"]`이다. 예상에 있던 9명은 `inPredicted: true`, Duarte는 `false`(화면의 '바뀐 선수 강조'), 매핑 실패 자리는 `null`이다. `hitCount` 9는 `true`인 자리 수와 같다(분모 11). 이 뒤로 아스널 예상 행은 바뀌지 않는다.

```json
{
  "home": "…(맨시티: 위와 같은 predicted)",
  "away": {
    "team": {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    },
    "kind": "official",
    "formation": "4-3-3",
    "method": "api-football",
    "hitCount": 9,
    "available": [
      "predicted",
      "official"
    ],
    "players": [
      {
        "id": 99001,
        "webName": "Holt",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": "1:1",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99004,
        "webName": "Lindqvist",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": "2:4",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99003,
        "webName": "Okafor",
        "position": "DEF",
        "line": "DEF",
        "order": 2,
        "grid": "2:3",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99006,
        "webName": "Tanaka",
        "position": "DEF",
        "line": "DEF",
        "order": 3,
        "grid": "2:2",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99007,
        "webName": "Reyes",
        "position": "DEF",
        "line": "DEF",
        "order": 4,
        "grid": "2:1",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99010,
        "webName": "Brennan",
        "position": "MID",
        "line": "MID",
        "order": 1,
        "grid": "3:3",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99008,
        "webName": "Carter",
        "position": "MID",
        "line": "MID",
        "order": 2,
        "grid": "3:2",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99012,
        "webName": "Duarte",
        "position": "MID",
        "line": "MID",
        "order": 3,
        "grid": "3:1",
        "badge": null,
        "inPredicted": false
      },
      {
        "id": 99014,
        "webName": "Ilic",
        "position": "FWD",
        "line": "FWD",
        "order": 1,
        "grid": "4:3",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99013,
        "webName": "Adams",
        "position": "FWD",
        "line": "FWD",
        "order": 2,
        "grid": "4:2",
        "badge": null,
        "inPredicted": true
      },
      {
        "id": null,
        "webName": null,
        "position": null,
        "line": "FWD",
        "order": 3,
        "grid": "4:1",
        "badge": null,
        "inPredicted": null
      }
    ]
  }
}
```

## 4. 팀 상세 (`keyPlayers`, `unavailable`의 비중)

`GET /api/teams/57` → 200. `startingXI`·`squad`·`upcomingMatches`는 2-2b와 같아 줄였다.

`keyPlayers`는 u·n(Fontaine·Kerr)만 뺀 스쿼드에서 `attShare + dfnShare`가 큰 6명이다. GK(Holt)와 부상(Moreau `i`)도 들어간다. 아스널의 끝난 경기는 킥오프가 늦은 순으로 990012(가중치 1), 990011(0.933), 990001(0.871)이다. Carter는 가중 Σ(xg + xa)의 0.2321, 미드필더라 출전 시간의 절반(pw 0.5)이 수비 쪽 0.0755다. Okafor·Lindqvist는 수비 몫이 같고(0.1509), Okafor의 도움이 더 최근 경기(990011)라 att가 조금 크다. 비중은 소수 4자리다. `xg`·`xa`는 가중치 없는 그 팀 소속 시즌 합이라 선수 페이지 `seasonStats.xg`(FPL 시즌 누적)와 다를 수 있다. `photoUrl`은 API-Football 짝이 있는 Carter·Adams만 있고 나머지는 `null`(프론트 이니셜)이다. `unavailable`에도 같은 비중이 붙는다(Novak은 미드필더라 `dfnShare`가 0이 아니다).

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
  "startingXI": "…(생략, 2-2b와 같음)",
  "squad": "…(생략)",
  "unavailable": [
    {
      "id": 99009,
      "webName": "Novak",
      "position": "MID",
      "status": "d",
      "news": "Knock - 75% chance of playing",
      "newsAddedAt": "2026-11-03T18:30:00Z",
      "chanceOfPlayingNext": 75,
      "attShare": 0.0419,
      "dfnShare": 0.0755
    },
    {
      "id": 99005,
      "webName": "Moreau",
      "position": "DEF",
      "status": "i",
      "news": "Hamstring injury - Expected back 22 Nov",
      "newsAddedAt": "2026-11-02T09:00:00Z",
      "chanceOfPlayingNext": 0,
      "attShare": 0.027,
      "dfnShare": 0.0971
    }
  ],
  "upcomingMatches": "…(생략)",
  "keyPlayers": [
    {
      "id": 99008,
      "webName": "Carter",
      "position": "MID",
      "status": "a",
      "chanceOfPlayingNext": null,
      "xg": 0.5,
      "xa": 1.02,
      "attShare": 0.2321,
      "dfnShare": 0.0755,
      "photoUrl": "https://media.api-sports.io/football/players/910008.png"
    },
    {
      "id": 99003,
      "webName": "Okafor",
      "position": "DEF",
      "status": "a",
      "chanceOfPlayingNext": null,
      "xg": 0.15,
      "xa": 0.42,
      "attShare": 0.0884,
      "dfnShare": 0.1509,
      "photoUrl": null
    },
    {
      "id": 99004,
      "webName": "Lindqvist",
      "position": "DEF",
      "status": "a",
      "chanceOfPlayingNext": null,
      "xg": 0.15,
      "xa": 0.42,
      "attShare": 0.0853,
      "dfnShare": 0.1509,
      "photoUrl": null
    },
    {
      "id": 99013,
      "webName": "Adams",
      "position": "FWD",
      "status": "a",
      "chanceOfPlayingNext": null,
      "xg": 1.2,
      "xa": 0.12,
      "attShare": 0.2009,
      "dfnShare": 0.0,
      "photoUrl": "https://media.api-sports.io/football/players/910013.png"
    },
    {
      "id": 99001,
      "webName": "Holt",
      "position": "GKP",
      "status": "a",
      "chanceOfPlayingNext": null,
      "xg": 0.15,
      "xa": 0.12,
      "attShare": 0.0419,
      "dfnShare": 0.1509,
      "photoUrl": null
    },
    {
      "id": 99005,
      "webName": "Moreau",
      "position": "DEF",
      "status": "i",
      "chanceOfPlayingNext": 0,
      "xg": 0.1,
      "xa": 0.08,
      "attShare": 0.027,
      "dfnShare": 0.0971,
      "photoUrl": null
    }
  ]
}
```

## 5. 선수 페이지 (`photoUrl`, 비중·순위, `appearances`)

`GET /api/players/99013` → 200 (Adams). `upcoming`은 줄였고 `matchLog`는 3개 중 앞 1개만 표시.

`appearances` 3은 이번 시즌 경기 기록 수(= `matchLog` 길이)이고, `minutes`·`starts`·`xg` 등은 기존처럼 FPL 시즌 누적이다. `shareRank` 4는 아스널 스쿼드(u·n 제외, GK 포함) 안에서 `keyPlayers`와 같은 순서의 자리다(Carter·Okafor·Lindqvist 다음). 공동 순위는 없고, 1~6이면 `keyPlayers`에 있다.

```json
{
  "player": {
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
    "status": "a",
    "news": "",
    "newsAddedAt": null,
    "chanceOfPlayingNext": null,
    "photoUrl": "https://media.api-sports.io/football/players/910013.png",
    "attShare": 0.2009,
    "dfnShare": 0.0,
    "shareRank": 4
  },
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
    "xg": 8.4,
    "xa": 1.9
  },
  "upcoming": "…(생략, 팀 상세 upcomingMatches와 같음)",
  "matchLog": [
    {
      "matchId": 990001,
      "matchday": 10,
      "kickoffAt": "2026-10-31T15:30:00Z",
      "status": "FINISHED",
      "opponent": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "homeAway": "HOME",
      "homeScore": 2,
      "awayScore": 1,
      "stats": {
        "started": true,
        "minutes": 90,
        "goals": 1,
        "assists": 0,
        "yellowCards": 0,
        "redCards": 0,
        "saves": 0,
        "bps": 22,
        "xg": 0.4,
        "xa": 0.04
      }
    },
    "…(2개 더)"
  ]
}
```

스쿼드 밖(u) 선수는 비중은 있어도 순위가 없다. `GET /api/players/99016` (Fontaine, 계약 해지 `u`):

```json
{
  "player": {
    "id": 99016,
    "webName": "Fontaine",
    "position": "DEF",
    "team": {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    },
    "status": "u",
    "news": "Contract terminated by mutual consent",
    "newsAddedAt": "2026-11-03T12:00:00Z",
    "chanceOfPlayingNext": 0,
    "photoUrl": null,
    "attShare": 0.027,
    "dfnShare": 0.0971,
    "shareRank": null
  },
  "seasonStats": {
    "appearances": 2,
    "…": "…"
  }
}
```

## 6. gzip 압축

`Accept-Encoding: gzip`을 보낸 `GET /api/matches`의 응답 헤더(본문 1438바이트):

```text
HTTP/1.1 200 
vary: accept-encoding
Content-Encoding: gzip
Content-Type: application/json
Transfer-Encoding: chunked
Date: Thu, 26 Nov 2026 07:05:44 GMT
```

보내지 않으면 압축하지 않는다(본문 9085바이트). 압축 대상은 JSON(`application/json`, `application/problem+json`)·JS·CSS·HTML이다. 1KB 최소 크기는 길이를 아는 응답(정적 파일)에만 걸린다. API JSON은 Spring이 길이 없이(chunked) 보내므로 작아도 압축된다(`CompressionTests`).

```text
HTTP/1.1 200 
vary: accept-encoding
Content-Type: application/json
Transfer-Encoding: chunked
Date: Thu, 26 Nov 2026 07:05:44 GMT
```
