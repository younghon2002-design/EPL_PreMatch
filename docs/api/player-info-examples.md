# 선수 정보 API 응답 예시 (12-01)

선수 정보 단계(한글 이름·사진·등번호·생년월일·나이·국적, 위키백과 이적, 위키데이터 경력)에서 바뀌거나 새로 생긴 응답이다. 5단계 예시와 같은 방법으로 만들었다(2026-12-01): 임시 PostgreSQL 컨테이너(로컬 개발 DB가 아님)에 backend `bootRun`으로 Flyway V1~V16을 적용하고 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣은 뒤 실제로 호출했다. 팀은 실제 20개 팀이고 선수·이적·경력·한글 이름은 가짜다. `age`는 호출한 날(KST 12-01) 기준이라 날이 지나면 바뀐다.

응답 규칙은 [conventions.md](conventions.md)의 '선수 정보' 절에 있다. 선수 정보 필드는 기존 응답에 **더하기만** 했다. 바뀌지 않은 부분과 긴 목록은 `…`로 줄였다.

## 1. 선수 페이지: 선수 정보·이적·경력 (`GET /api/players/99013`)

Adams. `player`에 선수 정보 7개(`nameKo`부터, `photoUrl`은 5단계부터), 맨 아래에 `transfers`(위키백과 이적, 최신순)와 `career`(위키데이터 경력, 오래된 순)가 더해졌다.
- `transfers[].from.team`이 `null`이면 우리 20팀이 아닌 구단이고, `name`은 위키 표기 원문이다.
- `career`에서 다른 리그 구단은 `team`이 `null`이고 `teamNameKo`는 위키데이터 한국어 라벨이다(없으면 `null`). 우리 팀이면 팀 요약과 `teams.name_ko`다.
- `youth`는 2군·유스 문장, `loan`은 임대, `current`는 지금 FPL 소속 줄 하나다. `toYear`가 `null`이면 끝을 모르거나 지금 소속이다.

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
    "shareRank": 4,
    "nameKo": "애덤스",
    "shirtNumber": 9,
    "birthDate": "2001-09-05",
    "age": 25,
    "nationality": "England",
    "nationalityKo": "잉글랜드"
  },
  "seasonStats": …,
  "upcoming": …,
  "matchLog": …,
  "transfers": [
    {
      "date": "2026-07-01",
      "window": "2026-06",
      "type": "transfer",
      "from": {
        "team": null,
        "name": "Example Town"
      },
      "to": {
        "team": {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        },
        "name": "Arsenal"
      },
      "fee": "£20m",
      "feeType": "amount",
      "loanEndDate": null,
      "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example&oldid=1"
    },
    {
      "date": "2026-01-15",
      "window": "2026-01",
      "type": "transfer",
      "from": {
        "team": null,
        "name": "Example Rovers"
      },
      "to": {
        "team": {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        },
        "name": "Arsenal"
      },
      "fee": "Undisclosed",
      "feeType": "undisclosed",
      "loanEndDate": null,
      "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example2&oldid=2"
    }
  ],
  "career": [
    {
      "fromYear": 2016,
      "toYear": 2018,
      "team": null,
      "teamName": "Example Rovers U21",
      "teamNameKo": null,
      "loan": false,
      "youth": true,
      "current": false
    },
    {
      "fromYear": 2018,
      "toYear": 2026,
      "team": null,
      "teamName": "Example Town F.C.",
      "teamNameKo": "예시 타운",
      "loan": false,
      "youth": false,
      "current": false
    },
    {
      "fromYear": 2020,
      "toYear": 2020,
      "team": null,
      "teamName": "Example City F.C.",
      "teamNameKo": null,
      "loan": true,
      "youth": false,
      "current": false
    },
    {
      "fromYear": 2026,
      "toYear": null,
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "teamName": "Arsenal F.C.",
      "teamNameKo": "아스널",
      "loan": false,
      "youth": false,
      "current": true
    }
  ]
}
```

## 2. 생년월일 규칙과 위키데이터에 아직 없는 지금 소속 (`GET /api/players/99008`)

Carter. FPL 생년월일이 `2002-01-01`(1월 1일)이고 football-data가 같은 해 `2002-06-10`이라 `birthDate`는 football-data 값이다(conventions '생년월일').

경력에는 끝 없는 유스 문장(`youth: true`)만 있고 1군 아스널 문장이 없다. 그래서 지금 소속 줄을 붙였다. 시작 연도는 FPL 합류일(2024-07-01)이다. 위키백과 이적(2026-01-20)도 있지만 합류일이 먼저다. 붙인 줄의 `teamName`은 우리 팀 이름(`teams.name`)이다.

```json
{
  "player": {
    "id": 99008,
    "webName": "Carter",
    "nameKo": "카터",
    "birthDate": "2002-06-10",
    "age": 24
  },
  "seasonStats": …,
  "upcoming": …,
  "matchLog": …,
  "transfers": [
    {
      "date": "2026-01-20",
      "window": "2026-01",
      "type": "transfer",
      "from": {
        "team": null,
        "name": "Example United"
      },
      "to": {
        "team": {
          "id": 57,
          "name": "Arsenal FC",
          "shortName": "Arsenal",
          "tla": "ARS",
          "nameKo": "아스널",
          "crestUrl": "https://crests.football-data.org/57.png"
        },
        "name": "Arsenal"
      },
      "fee": "Undisclosed",
      "feeType": "undisclosed",
      "loanEndDate": null,
      "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example2&oldid=2"
    }
  ],
  "career": [
    {
      "fromYear": 2018,
      "toYear": null,
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "teamName": "Arsenal F.C. Under-21s",
      "teamNameKo": "아스널",
      "loan": false,
      "youth": true,
      "current": false
    },
    {
      "fromYear": 2019,
      "toYear": 2024,
      "team": null,
      "teamName": "Example United",
      "teamNameKo": null,
      "loan": false,
      "youth": false,
      "current": false
    },
    {
      "fromYear": 2024,
      "toYear": null,
      "team": {
        "id": 57,
        "name": "Arsenal FC",
        "shortName": "Arsenal",
        "tla": "ARS",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png"
      },
      "teamName": "Arsenal FC",
      "teamNameKo": "아스널",
      "loan": false,
      "youth": false,
      "current": true
    }
  ]
}
```

## 3. 임대로 들어온 선수의 지금 소속 (`GET /api/players/99211`)

Moss. FPL 합류일이 없고 위키데이터에도 맨유 문장이 없다. 그래서 맨유로 들어온 가장 최근 위키백과 이적(2026-08-20 임대)으로 시작 연도와 `loan`을 정했다. 임대 이적은 `fee`·`feeType`이 `null`이고 `loanEndDate`가 있다.

```json
{
  "player": {
    "id": 99211,
    "webName": "Moss",
    "team": {
      "id": 66,
      "name": "Manchester United FC",
      "shortName": "Man United",
      "tla": "MUN",
      "nameKo": "맨체스터 유나이티드",
      "crestUrl": "https://crests.football-data.org/66.png"
    }
  },
  "seasonStats": …,
  "upcoming": …,
  "matchLog": …,
  "transfers": [
    {
      "date": "2026-08-20",
      "window": "2026-06",
      "type": "loan",
      "from": {
        "team": {
          "id": 64,
          "name": "Liverpool FC",
          "shortName": "Liverpool",
          "tla": "LIV",
          "nameKo": "리버풀",
          "crestUrl": "https://crests.football-data.org/64.png"
        },
        "name": "Liverpool"
      },
      "to": {
        "team": {
          "id": 66,
          "name": "Manchester United FC",
          "shortName": "Man United",
          "tla": "MUN",
          "nameKo": "맨체스터 유나이티드",
          "crestUrl": "https://crests.football-data.org/66.png"
        },
        "name": "Manchester United"
      },
      "fee": null,
      "feeType": null,
      "loanEndDate": "2027-06-30",
      "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example&oldid=1"
    }
  ],
  "career": [
    {
      "fromYear": 2026,
      "toYear": null,
      "team": {
        "id": 66,
        "name": "Manchester United FC",
        "shortName": "Man United",
        "tla": "MUN",
        "nameKo": "맨체스터 유나이티드",
        "crestUrl": "https://crests.football-data.org/66.png"
      },
      "teamName": "Manchester United FC",
      "teamNameKo": "맨체스터 유나이티드",
      "loan": true,
      "youth": false,
      "current": true
    }
  ]
}
```

## 4. 값이 없는 선수 (`GET /api/players/99108`)

Baker. FPL 생년월일만 있다. 선수 정보 필드는 빼지 않고 `null`로 내려준다. 위키데이터와 짝이 없어 `career`는 `[]`이고, 이적도 없어 `transfers`는 `[]`이다.

```json
{
  "player": {
    "id": 99108,
    "webName": "Baker",
    …,
    "photoUrl": null,
    "nameKo": null,
    "shirtNumber": null,
    "birthDate": "1999-12-31",
    "age": 26,
    "nationality": null,
    "nationalityKo": null
  },
  "seasonStats": …,
  "upcoming": …,
  "matchLog": …,
  "transfers": [],
  "career": []
}
```

## 5. 라인업 선수 서랍 (`GET /api/matches/990011/players/99013`)

서랍 `player`에 선수 정보 7개가 더해졌다(선수 페이지와 같은 값).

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
    "chanceOfPlayingNext": null,
    "nameKo": "애덤스",
    "photoUrl": "https://media.api-sports.io/football/players/910013.png",
    "shirtNumber": 9,
    "birthDate": "2001-09-05",
    "age": 25,
    "nationality": "England",
    "nationalityKo": "잉글랜드"
  },
  "thisMatch": …,
  "recent": …
}
```

## 6. 팀 상세 (`GET /api/teams/57`)

아스널. 스쿼드 원소에 7개, 주요 선발 선수에 `nameKo`·`photoUrl`·`shirtNumber`, 결장·핵심 선수에 `nameKo`(·`photoUrl`)가 더해졌다. 맨 아래 `transfers`는 적재된 창 중 가장 최근 창(`2026-06`)에 이 팀으로 들어온(`in`)·나간(`out`) 선수다.
- `team`은 상대 팀이다. 들어온 선수면 보낸 팀, 나간 선수면 받은 팀이다.
- 짝이 없는 선수는 `player`가 `null`이고 `playerName`(위키 원문)만 있다.
- 원본에서 지워진 행은 나오지 않는다(dev-seed의 `Gone Player`).

스쿼드·주요 선발·결장·핵심 선수는 한두 명씩만 보였다.

> 주요 선발 선수의 `usualX`·`usualY`(평소 자리)는 12-11에 더한 필드라 이 호출에는 없었다. 값은 [2-2b-examples.md](2-2b-examples.md) 1절과 같은 설명용 값이다(3경기 미만이면 `null`).

```json
{
  "team": …,
  "startingXI": {
    "basis": "fpl-starts",
    …,
    "lines": {
      "fwd": [
        {
          "id": 99013,
          "webName": "Adams",
          "position": "FWD",
          "status": "a",
          "starts": 3,
          "minutes": 270,
          "nameKo": "애덤스",
          "photoUrl": "https://media.api-sports.io/football/players/910013.png",
          "shirtNumber": 9,
          "usualX": 0.417,
          "usualY": 1.0
        }
      ]
    }
  },
  "squad": {
    "fwd": [
      {
        "id": 99013,
        "webName": "Adams",
        "position": "FWD",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 10,
        "minutes": 850,
        "nameKo": "애덤스",
        "photoUrl": "https://media.api-sports.io/football/players/910013.png",
        "shirtNumber": 9,
        "birthDate": "2001-09-05",
        "age": 25,
        "nationality": "England",
        "nationalityKo": "잉글랜드"
      },
      {
        "id": 99014,
        "webName": "Ilic",
        "position": "FWD",
        "status": "a",
        "chanceOfPlayingNext": null,
        "starts": 3,
        "minutes": 380,
        "nameKo": null,
        "photoUrl": null,
        "shirtNumber": null,
        "birthDate": null,
        "age": null,
        "nationality": null,
        "nationalityKo": null
      }
    ]
  },
  "unavailable": [
    {
      "id": 99005,
      "webName": "Moreau",
      "position": "DEF",
      "status": "i",
      "news": "Hamstring injury - Expected back 22 Nov",
      "newsAddedAt": "2026-11-02T09:00:00Z",
      "chanceOfPlayingNext": 0,
      "attShare": 0.027,
      "dfnShare": 0.0971,
      "nameKo": "모로",
      "photoUrl": null
    }
  ],
  "upcomingMatches": …,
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
      "photoUrl": "https://media.api-sports.io/football/players/910008.png",
      "nameKo": "카터"
    }
  ],
  "transfers": {
    "window": "2026-06",
    "in": [
      {
        "date": "2026-07-01",
        "type": "transfer",
        "player": {
          "id": 99013,
          "webName": "Adams",
          "nameKo": "애덤스",
          "photoUrl": "https://media.api-sports.io/football/players/910013.png"
        },
        "playerName": "Tom Adams",
        "team": {
          "team": null,
          "name": "Example Town"
        },
        "fee": "£20m",
        "feeType": "amount",
        "loanEndDate": null,
        "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example&oldid=1"
      }
    ],
    "out": [
      {
        "date": "2026-08-01",
        "type": "transfer",
        "player": null,
        "playerName": "Youth Player",
        "team": {
          "team": null,
          "name": "Example Rovers"
        },
        "fee": "Free",
        "feeType": "free",
        "loanEndDate": null,
        "sourceUrl": "https://en.wikipedia.org/w/index.php?title=Example&oldid=1"
      }
    ]
  }
}
```

## 7. 라인업 (`GET /api/matches/990001/lineups`)

`players` 원소에 `nameKo`·`photoUrl`·`shirtNumber`가 더해졌다(아스널 실제 선발 중 두 명). 등번호는 API-Football 팀 명단의 번호다.

```json
{
  "home": {
    "kind": "actual",
    "formation": "4-3-3",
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
        "shirtNumber": 1
      },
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
        "shirtNumber": 9
      }
    ]
  },
  "away": …
}
```

## 8. 경기 상세 득점자 (`GET /api/matches/990001`)

`scorers` 원소가 `{id, webName, goals, nameKo, photoUrl}`이 됐다.

```json
{
  "match": …,
  "scorers": {
    "home": [
      {
        "id": 99013,
        "webName": "Adams",
        "goals": 1,
        "nameKo": "애덤스",
        "photoUrl": "https://media.api-sports.io/football/players/910013.png"
      },
      {
        "id": 99008,
        "webName": "Carter",
        "goals": 1,
        "nameKo": "카터",
        "photoUrl": "https://media.api-sports.io/football/players/910008.png"
      }
    ],
    "away": [
      {
        "id": 99108,
        "webName": "Baker",
        "goals": 1,
        "nameKo": null,
        "photoUrl": null
      }
    ]
  },
  …
}
```

## 9. 선수 순위 (`GET /api/players?sort=goals&limit=3`)

순위 행에 `nameKo`·`photoUrl`이 더해졌다.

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
      "minutes": 850,
      "nameKo": "애덤스",
      "photoUrl": "https://media.api-sports.io/football/players/910013.png"
    },
    {
      "rank": 2,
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
      "minutes": 880,
      "nameKo": null,
      "photoUrl": null
    },
    …
  ]
}
```
