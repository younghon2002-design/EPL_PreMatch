# 2-2b API 응답 예시

로컬 DB에 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣고 `bootRun`으로 실제 호출한 응답이다(2026-11-05, 예측이 들어 있는 1·3·4·5·12·13은 2-2b 보완 후 2026-11-07 재호출, 7은 2026-11-08 재호출, 6·7의 라인업 `grid`는 3-3b에서 추가). 팀은 실제 20개 팀이고, 경기·선수·라인업·투표는 가짜다(6-1만 실제 데이터). 예정 경기의 킥오프는 시드를 넣은 시각 기준이라 실행할 때마다 다르다. 화면 모델은 기본값 `elo-baseline-v1`이다.

응답 규칙은 [conventions.md](conventions.md), 2-2a 목록 API 예시는 [2-2a-examples.md](2-2a-examples.md)에 있다. 긴 목록은 앞부분만 남겼고, 잘린 곳은 각 예시 위에 적었다.

> 9-a(2026-11-20)부터 `prediction`마다 `features`(없으면 `null`)가 붙는다. 경기 상세에는 `match` 다음에 `predictionHistory`가, 모델 성적(`/api/predictions/accuracy`, `modelScore`)에는 `basis: "live"`가 생긴다. 아래는 그 전에 호출한 기록이라 고치지 않았다. 바뀐 모양과 새 API는 [9-a-examples.md](9-a-examples.md)에 있다.

## 1. 팀 상세 (startingXI 추가)

`GET /api/teams/57` → 200 (`application/json`). `squad.def` 5개 중 앞 1개만 표시. `squad.mid` 5개 중 앞 1개만 표시. `squad.fwd` 3개 중 앞 1개만 표시. `upcomingMatches` 2개 중 앞 1개만 표시.

아스널은 4-3-3이 두 경기(990001, 990011), 4-4-2가 한 경기(990012, 가장 최근)라 대표 줄 구성은 4-3-3이다. Fontaine(status `u`)은 선발 2회지만 후보와 `squad`에서 빠졌다. `unavailable`은 status `i`·`s`·`d`만이다.

> 12-11부터 `startingXI` 선수마다 `usualX`·`usualY`(평소 자리, conventions '시즌 주요 선발')가 붙는다. 이 호출 때는 없던 필드라 값은 이 예시의 선발 기록(4-3-3 두 경기, 4-4-2 한 경기)에 맞춰 넣은 설명용이다. 줄이 넷이라 DEF y = 0.333, MID y = 0.667, FWD y = 1.0이고, x는 경기마다 (열 - 0.5) / 그 줄 인원의 평균이다(예: Carter 오른쪽 미드 3:3·3:3·3:4 → (0.833 + 0.833 + 0.875) / 3 = 0.847). 선발 3경기 미만인 Moreau·Tanaka·Brennan·Mensah는 `null`. 시드의 실제 라인업에는 `grid`가 없어 지금 시드로 호출하면 모두 `null`이다.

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
  "startingXI": {
    "basis": "fpl-starts",
    "formation": null,
    "lineConfig": "4-3-3",
    "configMatches": 2,
    "matchCount": 3,
    "lines": {
      "gkp": [
        {
          "id": 99001,
          "webName": "Holt",
          "position": "GKP",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.5,
          "usualY": 0.0
        }
      ],
      "def": [
        {
          "id": 99004,
          "webName": "Lindqvist",
          "position": "DEF",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.125,
          "usualY": 0.333
        },
        {
          "id": 99003,
          "webName": "Okafor",
          "position": "DEF",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.375,
          "usualY": 0.333
        },
        {
          "id": 99005,
          "webName": "Moreau",
          "position": "DEF",
          "status": "i",
          "starts": 2,
          "minutes": 180,
          "usualX": null,
          "usualY": null
        },
        {
          "id": 99006,
          "webName": "Tanaka",
          "position": "DEF",
          "status": "a",
          "starts": 1,
          "minutes": 90,
          "usualX": null,
          "usualY": null
        }
      ],
      "mid": [
        {
          "id": 99008,
          "webName": "Carter",
          "position": "MID",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.847,
          "usualY": 0.667
        },
        {
          "id": 99009,
          "webName": "Novak",
          "position": "MID",
          "status": "d",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.458,
          "usualY": 0.667
        },
        {
          "id": 99010,
          "webName": "Brennan",
          "position": "MID",
          "status": "a",
          "starts": 2,
          "minutes": 180,
          "usualX": null,
          "usualY": null
        }
      ],
      "fwd": [
        {
          "id": 99013,
          "webName": "Adams",
          "position": "FWD",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "usualX": 0.417,
          "usualY": 1.0
        },
        {
          "id": 99014,
          "webName": "Ilic",
          "position": "FWD",
          "status": "a",
          "starts": 3,
          "minutes": 255,
          "usualX": 0.806,
          "usualY": 1.0
        },
        {
          "id": 99015,
          "webName": "Mensah",
          "position": "FWD",
          "status": "a",
          "starts": 2,
          "minutes": 195,
          "usualX": null,
          "usualY": null
        }
      ]
    }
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

## 2. 선수 순위 (공동 순위)

`GET /api/players?sort=points&limit=5` → 200 (`application/json`).

공격포인트 12가 셋이라 `rank`는 1, 1, 1이고 다음은 4다. 표시 순서는 2-2a와 같다.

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
    },
    {
      "rank": 4,
      "id": 99301,
      "webName": "Berg",
      "position": "FWD",
      "team": {
        "id": 65,
        "name": "Manchester City FC",
        "shortName": "Man City",
        "tla": "MCI",
        "nameKo": "맨체스터 시티",
        "crestUrl": "https://crests.football-data.org/65.png"
      },
      "goals": 8,
      "assists": 3,
      "points": 11,
      "minutes": 860
    },
    {
      "rank": 4,
      "id": 99201,
      "webName": "Silva",
      "position": "FWD",
      "team": {
        "id": 64,
        "name": "Liverpool FC",
        "shortName": "Liverpool",
        "tla": "LIV",
        "nameKo": "리버풀",
        "crestUrl": "https://crests.football-data.org/64.png"
      },
      "goals": 9,
      "assists": 2,
      "points": 11,
      "minutes": 880
    }
  ]
}
```

## 3. 경기 상세 (종료 경기)

`GET /api/matches/990001` → 200 (`application/json`). `headToHead.matches` 5개 중 앞 1개만 표시. `unavailable.away` 3개 중 앞 1개만 표시. `stats.home` 7개 중 앞 3개만 표시. `stats.away` 7개 중 앞 3개만 표시.

확률은 `match.prediction`(표시용 예측) 하나뿐이고 `result.aiPick`도 이 값으로 판정한다. `headToHead`의 `homeWins`·`awayWins`는 이 경기의 홈팀(아스널)·원정팀 기준이다. `stats`는 `match_stats`의 jsonb 원본 그대로다.

`headToHead`는 12-01 변경(이 경기 시즌은 `matches`, 지난 시즌은 `fduk_results`) 뒤의 값이다. 이 부분만 `bootRun` 재호출이 아니라 `MatchCenterApiTests`가 응답 원문으로 확인하는 값이다(dev-seed에 같은 6경기를 `fduk_results`로도 넣었다). 이번 시즌 맞대결이 없어 5개 모두 지난 시즌 행이다. 지난 시즌 행은 링크할 경기 상세가 없어 `id`·`matchday`·`prediction`이 `null`이고, `kickoffAt`은 그 날짜의 00:00Z라 날짜만 의미가 있다.

```json
{
  "match": {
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
    },
    "updatedAt": "2026-11-05T07:41:02.314878Z"
  },
  "scorers": {
    "home": [
      {
        "id": 99013,
        "webName": "Adams",
        "goals": 1
      },
      {
        "id": 99008,
        "webName": "Carter",
        "goals": 1
      }
    ],
    "away": [
      {
        "id": 99108,
        "webName": "Baker",
        "goals": 1
      }
    ]
  },
  "comparison": {
    "home": {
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
    "away": {
      "position": 5,
      "team": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "played": 10,
      "won": 5,
      "draw": 3,
      "lost": 2,
      "goalsFor": 17,
      "goalsAgainst": 13,
      "goalDiff": 4,
      "points": 18,
      "form": "L,W,D,W,W",
      "updatedAt": "2026-11-05T07:41:02.358080Z"
    }
  },
  "headToHead": {
    "matches": [
      {
        "id": null,
        "season": 2025,
        "matchday": null,
        "kickoffAt": "2026-01-10T00:00:00Z",
        "status": "FINISHED",
        "home": {
          "id": 397,
          "name": "Brighton & Hove Albion FC",
          "shortName": "Brighton Hove",
          "tla": "BHA",
          "nameKo": "브라이턴",
          "crestUrl": "https://crests.football-data.org/397.png"
        },
        "away": {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        },
        "homeScore": 1,
        "awayScore": 1,
        "prediction": null
      }
    ],
    "homeWins": 3,
    "draws": 1,
    "awayWins": 1
  },
  "unavailable": {
    "home": [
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
    "away": [
      {
        "id": 99105,
        "webName": "Ndiaye",
        "position": "DEF",
        "status": "s",
        "news": "Suspended until 9 Nov",
        "newsAddedAt": "2026-11-01T17:00:00Z",
        "chanceOfPlayingNext": 0
      }
    ]
  },
  "stats": {
    "home": [
      {
        "type": "Shots on Goal",
        "value": 6
      },
      {
        "type": "Total Shots",
        "value": 14
      },
      {
        "type": "Ball Possession",
        "value": "58%"
      }
    ],
    "away": [
      {
        "type": "Shots on Goal",
        "value": 3
      },
      {
        "type": "Total Shots",
        "value": 9
      },
      {
        "type": "Ball Possession",
        "value": "42%"
      }
    ],
    "fetchedAt": "2026-11-01T01:00:00Z"
  },
  "modelScore": {
    "modelVersion": "elo-baseline-v1",
    "baselineVersion": "elo-baseline-v1",
    "season": 2026,
    "accuracy": {
      "matchCount": 6,
      "hits": 4,
      "rate": 0.6666666666666666
    },
    "logLoss": {
      "model": 0.8475480255225692,
      "baseline": 0.8475480255225692,
      "betterThanBaseline": null
    },
    "vsFans": {
      "matchCount": 2,
      "aiHits": 1,
      "aiRate": 0.5,
      "fanHits": 1,
      "fanRate": 0.5
    }
  },
  "vote": {
    "home": 12,
    "draw": 3,
    "away": 5,
    "total": 20,
    "open": false
  },
  "result": {
    "actual": "HOME",
    "aiPick": "HOME",
    "aiHit": true,
    "fanPick": "HOME",
    "fanHit": true
  }
}
```

## 4. 경기 상세 (인정되는 예측이 없는 종료 경기)

`GET /api/matches/990002` → 200 (`application/json`).

elo·logreg 행이 모두 킥오프 뒤에 계산돼 인정되지 않으므로 `match.prediction`이 `null`이고 `result.aiPick`·`aiHit`도 `null`이다. 경기 통계가 없어 `stats`도 `null`이다.

```json
{
  "match": {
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
    "prediction": null,
    "updatedAt": "2026-11-05T07:41:02.314878Z"
  },
  "scorers": {
    "home": [
      {
        "id": 99201,
        "webName": "Silva",
        "goals": 1
      }
    ],
    "away": [
      {
        "id": 99301,
        "webName": "Berg",
        "goals": 1
      }
    ]
  },
  "comparison": {
    "home": {
      "position": 3,
      "team": {
        "id": 64,
        "name": "Liverpool FC",
        "shortName": "Liverpool",
        "tla": "LIV",
        "nameKo": "리버풀",
        "crestUrl": "https://crests.football-data.org/64.png"
      },
      "played": 10,
      "won": 6,
      "draw": 3,
      "lost": 1,
      "goalsFor": 19,
      "goalsAgainst": 10,
      "goalDiff": 9,
      "points": 21,
      "form": "D,W,W,D,W",
      "updatedAt": "2026-11-05T07:41:02.358080Z"
    },
    "away": {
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
  },
  "headToHead": {
    "matches": [],
    "homeWins": 0,
    "draws": 0,
    "awayWins": 0
  },
  "unavailable": {
    "home": [
      {
        "id": 99203,
        "webName": "Mertens",
        "position": "DEF",
        "status": "i",
        "news": "Ankle injury - Expected back 30 Nov",
        "newsAddedAt": "2026-11-01T08:00:00Z",
        "chanceOfPlayingNext": 0
      }
    ],
    "away": [
      {
        "id": 99304,
        "webName": "Lund",
        "position": "DEF",
        "status": "d",
        "news": "Calf - 50% chance of playing",
        "newsAddedAt": "2026-11-04T16:00:00Z",
        "chanceOfPlayingNext": 50
      }
    ]
  },
  "stats": null,
  "modelScore": {
    "modelVersion": "elo-baseline-v1",
    "baselineVersion": "elo-baseline-v1",
    "season": 2026,
    "accuracy": {
      "matchCount": 6,
      "hits": 4,
      "rate": 0.6666666666666666
    },
    "logLoss": {
      "model": 0.8475480255225692,
      "baseline": 0.8475480255225692,
      "betterThanBaseline": null
    },
    "vsFans": {
      "matchCount": 2,
      "aiHits": 1,
      "aiRate": 0.5,
      "fanHits": 1,
      "fanRate": 0.5
    }
  },
  "vote": {
    "home": 3,
    "draw": 5,
    "away": 2,
    "total": 10,
    "open": false
  },
  "result": {
    "actual": "DRAW",
    "aiPick": null,
    "aiHit": null,
    "fanPick": "DRAW",
    "fanHit": true
  }
}
```

## 5. 경기 상세 (예정 경기)

`GET /api/matches/990006` → 200 (`application/json`). `unavailable.away` 2개 중 앞 1개만 표시.

`result`는 `null`, `vote.open`은 `true`다. (11-05 판의 990005는 로컬 DB에서 킥오프가 지나 990006으로 바꿨다)

```json
{
  "match": {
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
    },
    "updatedAt": "2026-11-05T07:41:02.314878Z"
  },
  "scorers": {
    "home": [],
    "away": []
  },
  "comparison": {
    "home": {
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
    },
    "away": {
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
    }
  },
  "headToHead": {
    "matches": [],
    "homeWins": 0,
    "draws": 0,
    "awayWins": 0
  },
  "unavailable": {
    "home": [
      {
        "id": 99304,
        "webName": "Lund",
        "position": "DEF",
        "status": "d",
        "news": "Calf - 50% chance of playing",
        "newsAddedAt": "2026-11-04T16:00:00Z",
        "chanceOfPlayingNext": 50
      }
    ],
    "away": [
      {
        "id": 99009,
        "webName": "Novak",
        "position": "MID",
        "status": "d",
        "news": "Knock - 75% chance of playing",
        "newsAddedAt": "2026-11-03T18:30:00Z",
        "chanceOfPlayingNext": 75
      }
    ]
  },
  "stats": null,
  "modelScore": {
    "modelVersion": "elo-baseline-v1",
    "baselineVersion": "elo-baseline-v1",
    "season": 2026,
    "accuracy": {
      "matchCount": 6,
      "hits": 4,
      "rate": 0.6666666666666666
    },
    "logLoss": {
      "model": 0.8475480255225692,
      "baseline": 0.8475480255225692,
      "betterThanBaseline": null
    },
    "vsFans": {
      "matchCount": 2,
      "aiHits": 1,
      "aiRate": 0.5,
      "fanHits": 1,
      "fanRate": 0.5
    }
  },
  "vote": {
    "home": 0,
    "draw": 0,
    "away": 0,
    "total": 0,
    "open": true
  },
  "result": null
}
```

## 6. 라인업 (예상 + 실제)

`GET /api/matches/990001/lineups` → 200 (`application/json`). `home.players` 11개 중 앞 3개만 표시. `away.players` 11개 중 앞 2개만 표시.

아스널은 `actual`을 보여주고 `inPredicted`로 예상 선발 포함 여부를 붙인다(Fontaine·Mensah가 `false`, `hitCount` 9). 브라이턴은 `actual`만 있어 `inPredicted`가 `null`이다.

```json
{
  "home": {
    "team": {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    },
    "kind": "actual",
    "formation": "4-3-3",
    "method": "fpl-actual",
    "hitCount": 9,
    "available": [
      "predicted",
      "actual"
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
        "inPredicted": true
      },
      {
        "id": 99003,
        "webName": "Okafor",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": true
      },
      {
        "id": 99004,
        "webName": "Lindqvist",
        "position": "DEF",
        "line": "DEF",
        "order": 2,
        "grid": null,
        "badge": null,
        "inPredicted": true
      }
    ]
  },
  "away": {
    "team": {
      "id": 397,
      "name": "Brighton & Hove Albion FC",
      "shortName": "Brighton Hove",
      "tla": "BHA",
      "nameKo": "브라이턴",
      "crestUrl": "https://crests.football-data.org/397.png"
    },
    "kind": "actual",
    "formation": "4-4-2",
    "method": "fpl-actual",
    "hitCount": null,
    "available": [
      "actual"
    ],
    "players": [
      {
        "id": 99101,
        "webName": "Vermeer",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 99103,
        "webName": "Haddad",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": null,
        "badge": null,
        "inPredicted": null
      }
    ]
  }
}
```

## 6-1. 라인업 (API-Football 실제 선발, grid 있음)

`GET /api/matches/560542/lineups` → 200 (`application/json`). `home.players` 11개 중 앞 3개만 표시. `away.players` 11개 중 앞 2개만 표시.

3-3b에서 추가한 예시다. 위 예시들과 달리 가짜 시드가 아니라, 일회용 DB에 실제 1~10라운드(football-data·FPL·API-Football 원본)를 적재하고 `bootRun`으로 호출했다(2026-11-09). `official`·`actual`은 `grid`(`"행:열"`)가 있다. 행 1이 골키퍼이고 열 1이 그 팀의 왼쪽이라 Calafiori(왼쪽 풀백)가 `"2:1"`이다. 4-2-3-1은 행이 5개(`"5:1"`까지)지만 `line`은 4줄이다. 6·7의 가짜 시드 행처럼 grid가 없는 행은 `null`이다. 이 예시를 만든 11-09에는 `predicted`도 늘 `null`이었다. 12-06부터는 기준 경기 실제 라인업에서 자리를 물려받으면 `predicted`에도 `grid`·`formation`이 있다(`predicted-grid-examples.md`).

```json
{
  "home": {
    "team": {
      "id": 57,
      "name": "Arsenal FC",
      "shortName": "Arsenal",
      "tla": "ARS",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png"
    },
    "kind": "actual",
    "formation": "4-2-3-1",
    "method": "api-football",
    "hitCount": null,
    "available": [
      "actual"
    ],
    "players": [
      {
        "id": 1,
        "webName": "Raya",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": "1:1",
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 8,
        "webName": "Calafiori",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": "2:1",
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 4,
        "webName": "Gabriel",
        "position": "DEF",
        "line": "DEF",
        "order": 2,
        "grid": "2:2",
        "badge": null,
        "inPredicted": null
      }
    ]
  },
  "away": {
    "team": {
      "id": 1076,
      "name": "Coventry City FC",
      "shortName": "Coventry City",
      "tla": "COV",
      "nameKo": "코번트리 시티",
      "crestUrl": "https://crests.football-data.org/1076.png"
    },
    "kind": "actual",
    "formation": "4-1-4-1",
    "method": "api-football",
    "hitCount": null,
    "available": [
      "actual"
    ],
    "players": [
      {
        "id": 110,
        "webName": "Rushworth",
        "position": "GKP",
        "line": "GKP",
        "order": 1,
        "grid": "1:1",
        "badge": null,
        "inPredicted": null
      },
      {
        "id": 176,
        "webName": "Dasilva",
        "position": "DEF",
        "line": "DEF",
        "order": 1,
        "grid": "2:1",
        "badge": null,
        "inPredicted": null
      }
    ]
  }
}
```

## 7. 라인업 (예상만)

`GET /api/matches/990006/lineups` → 200 (`application/json`). `away.players` 11개 중 앞 3개만 표시.

이 예상 행은 시드에 SQL로 넣은 값이라 자리를 물려받지 않아 `formation`이 `null`이다(2026-11-08 재호출. 그때는 예상 선발에 포메이션 이름을 붙이지 않는 규칙이었다). 12-06부터 계산된 예상 행은 기준 경기 실제 라인업에서 11명 자리를 모두 물려받으면 `formation`·`grid`가 있다([predicted-grid-examples.md](predicted-grid-examples.md)).

```json
{
  "home": null,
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
      }
    ]
  }
}
```

## 8. 라인업 (없음)

`GET /api/matches/990005/lineups` → 200 (`application/json`).

경기는 있지만 라인업이 없으면 404가 아니라 양쪽 `null`이다.

```json
{
  "home": null,
  "away": null
}
```

## 9. 라인업 선수 서랍 (경기 전)

`GET /api/matches/990006/players/99013` → 200 (`application/json`). `recent` 3개 중 앞 2개만 표시.

`recent`는 그 경기 킥오프 이전의 종료 경기만, 최신순 최대 5개다. 아직 치르지 않은 경기라 `thisMatch`는 `null`이다.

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
    "chanceOfPlayingNext": null
  },
  "thisMatch": null,
  "recent": [
    {
      "matchId": 990012,
      "matchday": 8,
      "kickoffAt": "2026-11-04T19:45:00Z",
      "status": "FINISHED",
      "opponent": {
        "id": 67,
        "name": "Newcastle United FC",
        "shortName": "Newcastle",
        "tla": "NEW",
        "nameKo": "뉴캐슬 유나이티드",
        "crestUrl": "https://crests.football-data.org/67.png"
      },
      "homeAway": "AWAY",
      "homeScore": 1,
      "awayScore": 1,
      "stats": {
        "started": true,
        "minutes": 90,
        "goals": 0,
        "assists": 0,
        "yellowCards": 0,
        "redCards": 0,
        "saves": 0,
        "bps": 10,
        "xg": 0.05,
        "xa": 0.04
      }
    },
    {
      "matchId": 990011,
      "matchday": 7,
      "kickoffAt": "2026-11-02T19:30:00Z",
      "status": "FINISHED",
      "opponent": {
        "id": 58,
        "name": "Aston Villa FC",
        "shortName": "Aston Villa",
        "tla": "AVL",
        "nameKo": "애스턴 빌라",
        "crestUrl": "https://crests.football-data.org/58.png"
      },
      "homeAway": "HOME",
      "homeScore": 2,
      "awayScore": 0,
      "stats": {
        "started": true,
        "minutes": 90,
        "goals": 2,
        "assists": 0,
        "yellowCards": 0,
        "redCards": 0,
        "saves": 0,
        "bps": 34,
        "xg": 0.75,
        "xa": 0.04
      }
    }
  ]
}
```

## 10. 라인업 선수 서랍 (교체 출전)

`GET /api/matches/990001/players/99011` → 200 (`application/json`).

```json
{
  "player": {
    "id": 99011,
    "webName": "Sato",
    "position": "MID",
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
    "chanceOfPlayingNext": null
  },
  "thisMatch": {
    "started": false,
    "minutes": 15,
    "goals": 0,
    "assists": 0,
    "yellowCards": 0,
    "redCards": 0,
    "saves": 0,
    "bps": 10,
    "xg": 0.05,
    "xa": 0.04
  },
  "recent": []
}
```

## 11. 투표

`POST /api/matches/990014/vote  {"choice":"HOME"}` → 200 (`application/json`).

```json
{
  "home": 1,
  "draw": 0,
  "away": 0,
  "total": 1
}
```

## 12. 모델 성적

`GET /api/predictions/accuracy` → 200 (`application/json`).

화면 모델이 기준선 자신이라 `betterThanBaseline`은 `null`이다. 손 계산: 대상 6경기 중 적중 4 (0.6667), Log Loss = (−ln .55 − ln .27 − ln .50 − ln .62 − ln .28 − ln .48) / 6 = 0.8475. AI vs 팬은 990001(둘 다 적중)·990003(둘 다 비적중) 2경기.

```json
{
  "modelVersion": "elo-baseline-v1",
  "baselineVersion": "elo-baseline-v1",
  "season": 2026,
  "accuracy": {
    "matchCount": 6,
    "hits": 4,
    "rate": 0.6666666666666666
  },
  "logLoss": {
    "model": 0.8475480255225692,
    "baseline": 0.8475480255225692,
    "betterThanBaseline": null
  },
  "vsFans": {
    "matchCount": 2,
    "aiHits": 1,
    "aiRate": 0.5,
    "fanHits": 1,
    "fanRate": 0.5
  }
}
```

## 13. 선수 페이지

`GET /api/players/99013` → 200 (`application/json`). `upcoming` 2개 중 앞 1개만 표시.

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
    "chanceOfPlayingNext": null
  },
  "seasonStats": {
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
  "upcoming": [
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
  ],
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
    {
      "matchId": 990011,
      "matchday": 7,
      "kickoffAt": "2026-11-02T19:30:00Z",
      "status": "FINISHED",
      "opponent": {
        "id": 58,
        "name": "Aston Villa FC",
        "shortName": "Aston Villa",
        "tla": "AVL",
        "nameKo": "애스턴 빌라",
        "crestUrl": "https://crests.football-data.org/58.png"
      },
      "homeAway": "HOME",
      "homeScore": 2,
      "awayScore": 0,
      "stats": {
        "started": true,
        "minutes": 90,
        "goals": 2,
        "assists": 0,
        "yellowCards": 0,
        "redCards": 0,
        "saves": 0,
        "bps": 34,
        "xg": 0.75,
        "xa": 0.04
      }
    },
    {
      "matchId": 990012,
      "matchday": 8,
      "kickoffAt": "2026-11-04T19:45:00Z",
      "status": "FINISHED",
      "opponent": {
        "id": 67,
        "name": "Newcastle United FC",
        "shortName": "Newcastle",
        "tla": "NEW",
        "nameKo": "뉴캐슬 유나이티드",
        "crestUrl": "https://crests.football-data.org/67.png"
      },
      "homeAway": "AWAY",
      "homeScore": 1,
      "awayScore": 1,
      "stats": {
        "started": true,
        "minutes": 90,
        "goals": 0,
        "assists": 0,
        "yellowCards": 0,
        "redCards": 0,
        "saves": 0,
        "bps": 10,
        "xg": 0.05,
        "xa": 0.04
      }
    }
  ]
}
```

## 14. 오류

모두 `application/problem+json`이다.

`GET /api/matches/999` → 404

```json
{"detail": "Match 999 not found", "instance": "/api/matches/999", "status": 404, "title": "Not Found"}
```

`GET /api/matches/990002/players/99013` → 404

```json
{"detail": "Player 99013 is not in match 990002", "instance": "/api/matches/990002/players/99013", "status": 404, "title": "Not Found"}
```

`GET /api/players/999` → 404

```json
{"detail": "Player 999 not found", "instance": "/api/players/999", "status": 404, "title": "Not Found"}
```

`POST /api/matches/990014/vote  {"choice":"WIN"}` → 400

```json
{"detail": "choice must be one of HOME, DRAW, AWAY", "instance": "/api/matches/990014/vote", "status": 400, "title": "Bad Request"}
```

`POST /api/matches/999/vote` → 404

```json
{"detail": "Match 999 not found", "instance": "/api/matches/999/vote", "status": 404, "title": "Not Found"}
```

`POST /api/matches/990015/vote (POSTPONED)` → 409

```json
{"detail": "Voting is closed: match status is POSTPONED", "instance": "/api/matches/990015/vote", "status": 409, "title": "Conflict"}
```

`POST /api/matches/990016/vote (킥오프 지남)` → 409

```json
{"detail": "Voting is closed: kickoff has passed", "instance": "/api/matches/990016/vote", "status": 409, "title": "Conflict"}
```

`POST /api/matches/990001/vote (FINISHED)` → 409

```json
{"detail": "Voting is closed: match status is FINISHED", "instance": "/api/matches/990001/vote", "status": 409, "title": "Conflict"}
```
