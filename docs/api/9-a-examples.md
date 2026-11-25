# 9-a API 응답 예시

9-a(팀원 모델 연동)에서 바뀌거나 새로 생긴 응답이다. 2-2b와 같은 방식으로 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣고 jar를 실행해 실제로 호출했다(2026-11-20). 다만 dev-seed는 로컬 개발 DB에 넣지 않으므로(CLAUDE.md) 임시 PostgreSQL 컨테이너에서 했다. 모델 결과 API(4~6절)는 같은 DB에 `lambdas/tests/fixtures/model/`의 합성 파일(팀원 브랜치 `model-outputs`의 실제 파일 모양을 줄인 것: 팀은 `{apifootballId, name}`, 경기는 `fixtureId`)을 업로드 도구와 `run_local.py` pending으로 적재한 뒤 불렀다. 4~6절은 팀원 실제 형식에 맞춘 뒤 같은 방법으로 다시 만들었다(2026-11-23). 예정 경기의 킥오프·예측 시각은 시드를 넣은 시각 기준이라 실행할 때마다 다르다.

응답 규칙은 [conventions.md](conventions.md)('예측 표시와 인정 규칙', '예측 이력', '9-a API 요약')에 있다. 2-2a·2-2b 예시는 그때 호출한 기록이라 고치지 않았다. 지금은 그 예시의 `prediction`마다 `features`가, 경기 상세에는 `predictionHistory`가, 모델 성적에는 `basis`가 더 있다.

## 1. 경기 목록 (`prediction.features`)

`GET /api/matches?team=397&matchday=11` → 200. 화면 모델은 기본값 `elo-baseline-v1`이고, Elo 기준선 features 키는 `eloHome`·`eloAway`·`eloDiff`다(V9가 예전 `homeElo`·`awayElo`를 바꿨다). features가 없는 행은 `"features": null`이다.

```json
{
  "items": [
    {
      "id": 990005,
      "season": 2026,
      "matchday": 11,
      "kickoffAt": "2026-11-22T12:00:00Z",
      "status": "TIMED",
      "home": {
        "id": 397,
        "name": "Brighton & Hove Albion FC",
        "shortName": "Brighton Hove",
        "tla": "BHA",
        "nameKo": "브라이턴",
        "crestUrl": "https://crests.football-data.org/397.png"
      },
      "away": {
        "id": 64,
        "name": "Liverpool FC",
        "shortName": "Liverpool",
        "tla": "LIV",
        "nameKo": "리버풀",
        "crestUrl": "https://crests.football-data.org/64.png"
      },
      "homeScore": null,
      "awayScore": null,
      "prediction": {
        "modelVersion": "elo-baseline-v1",
        "pHome": 0.3100,
        "pDraw": 0.2600,
        "pAway": 0.4300,
        "predictedAt": "2026-11-20T11:19:24.834964Z",
        "features": {
          "eloAway": 1842.12,
          "eloDiff": -1.2982,
          "eloHome": 1712.3
        }
      }
    }
  ]
}
```

## 2. 경기 상세 (`predictionHistory`, 종료 경기)

`GET /api/matches/990001` → 200. `match`·`predictionHistory`·`modelScore`만 남겼다(나머지는 2-2b 예시 3과 같다). 이력은 표시 모델(elo)의 인정되는 행이다. 10-29 행은 10-28과 확률이 같아 접혔고, 킥오프(10-31 15:30) 뒤 16:00 행은 빠졌다. 마지막 기록의 확률은 `match.prediction`과 같다. `modelScore.basis`는 `"live"`다.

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
      "pHome": 0.5500,
      "pDraw": 0.2500,
      "pAway": 0.2000,
      "predictedAt": "2026-10-31T13:30:00Z",
      "features": {
        "eloAway": 1650.0,
        "eloDiff": 2.5212,
        "eloHome": 1842.12
      }
    },
    "updatedAt": "2026-11-20T12:19:24.825830Z"
  },
  "predictionHistory": [
    {
      "predictedAt": "2026-10-28T09:00:00Z",
      "pHome": 0.5200,
      "pDraw": 0.2600,
      "pAway": 0.2200,
      "reason": "FIRST"
    },
    {
      "predictedAt": "2026-10-31T13:30:00Z",
      "pHome": 0.5500,
      "pDraw": 0.2500,
      "pAway": 0.2000,
      "reason": "UPDATE"
    }
  ],
  "modelScore": {
    "modelVersion": "elo-baseline-v1",
    "baselineVersion": "elo-baseline-v1",
    "season": 2026,
    "basis": "live",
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
}
```

## 3. 표시 모델을 `xg-poisson-v1`로 바꾼 경우 (`PREDICTION_MODEL_VERSION=xg-poisson-v1`)

`GET /api/matches/990005` → 200. `match`·`predictionHistory`만 남겼다. 990005에는 팀원 모델 행이 있어 그것을 보이고, features는 팀원 CSV 열을 camelCase로 바꾼 값이다. 이력도 팀원 모델 것이다(2일 전·1일 전은 같은 값이라 하나로 접혔다). 같은 설정에서 팀원 행이 없는 990006은 기준선(`elo-baseline-v1`)으로 대신 보이고, 이력도 기준선 것이다.

```json
{
  "match": {
    "id": 990005,
    "season": 2026,
    "matchday": 11,
    "kickoffAt": "2026-11-22T12:00:00Z",
    "status": "TIMED",
    "home": {
      "id": 397,
      "name": "Brighton & Hove Albion FC",
      "shortName": "Brighton Hove",
      "tla": "BHA",
      "nameKo": "브라이턴",
      "crestUrl": "https://crests.football-data.org/397.png"
    },
    "away": {
      "id": 64,
      "name": "Liverpool FC",
      "shortName": "Liverpool",
      "tla": "LIV",
      "nameKo": "리버풀",
      "crestUrl": "https://crests.football-data.org/64.png"
    },
    "homeScore": null,
    "awayScore": null,
    "prediction": {
      "modelVersion": "xg-poisson-v1",
      "pHome": 0.2800,
      "pDraw": 0.2400,
      "pAway": 0.4800,
      "predictedAt": "2026-11-20T11:49:24.842067Z",
      "features": {
        "xgAway": 1.71,
        "xgHome": 1.12,
        "attAway": 1.62,
        "attHome": 1.21,
        "dfnAway": 1.01,
        "dfnHome": 1.33,
        "eloAway": 1780.5,
        "eloHome": 1650.2,
        "pOver25": 0.52,
        "likelyScore": "1-1"
      }
    },
    "updatedAt": "2026-11-20T12:19:24.825830Z"
  },
  "predictionHistory": [
    {
      "predictedAt": "2026-11-18T12:19:24.846671Z",
      "pHome": 0.3000,
      "pDraw": 0.2500,
      "pAway": 0.4500,
      "reason": "FIRST"
    },
    {
      "predictedAt": "2026-11-20T11:49:24.842067Z",
      "pHome": 0.2800,
      "pDraw": 0.2400,
      "pAway": 0.4800,
      "reason": "UPDATE"
    }
  ]
}
```

## 4. 팀 레이팅

`GET /api/ratings` → 200. 팀원 파일 그대로에 서버가 `generatedAt`(파일 이름의 계산 시각, 초까지)만 더했다. 그래서 파일의 `asOf`와 같다. 팀 객체는 팀원 파일의 `{apifootballId, name}`을 적재가 `teams.apifootball_id`로 찾아 우리 팀 요약으로 바꾼 것이다. `items` 2개 중 앞 1개만 남겼다.

```json
{
  "asOf": "2026-11-20T01:02:03Z",
  "items": [
    {
      "att": 1.651,
      "dfn": 0.846,
      "elo": 1842,
      "team": {
        "id": 57,
        "tla": "ARS",
        "name": "Arsenal FC",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png",
        "shortName": "Arsenal"
      },
      "trend": [
        {
          "att": 1.683,
          "dfn": 0.851,
          "elo": 1841,
          "date": "2026-11-07"
        },
        {
          "att": 1.651,
          "dfn": 0.846,
          "elo": 1842,
          "date": "2026-11-20"
        }
      ],
      "attRank": 5,
      "dfnRank": 1,
      "eloRank": 1
    }
  ],
  "model": {
    "maxGoals": 10,
    "awayGoals": {
      "coef": [
        0.17,
        0.13,
        0.12
      ],
      "mean": [
        0.34,
        0.35,
        -0.16
      ],
      "scale": [
        0.26,
        0.22,
        169.2
      ],
      "intercept": 0.193
    },
    "homeGoals": {
      "coef": [
        0.18,
        0.12,
        0.12
      ],
      "mean": [
        0.33,
        0.34,
        0.16
      ],
      "scale": [
        0.26,
        0.22,
        169.2
      ],
      "intercept": 0.387
    },
    "oddsMargin": 0.05
  },
  "modelVersion": "xg-poisson-v1",
  "generatedAt": "2026-11-20T01:02:03Z"
}
```

## 5. 시즌 시뮬레이션

`GET /api/simulation` → 200. 팀 객체는 `items`, `titleTrend[].items`, `keyMatch` 모두 우리 팀 요약이다. `titleTrend`는 라운드마다 `{afterRound, items: [{team, p}]}`다. `keyMatch.fixtureId`(API-Football)는 이 DB에서 찾을 경기가 없어 `matchId`가 `null`이다(적재 결과 `warnings.unknownFixture`, partial).

```json
{
  "asOf": "2026-11-20T01:02:03Z",
  "items": [
    {
      "team": {
        "id": 57,
        "tla": "ARS",
        "name": "Arsenal FC",
        "nameKo": "아스널",
        "crestUrl": "https://crests.football-data.org/57.png",
        "shortName": "Arsenal"
      },
      "top4": 0.9971,
      "title": 0.7534,
      "points": 27,
      "relegation": 0.0,
      "expectedPoints": 84.0
    },
    {
      "team": {
        "id": 65,
        "tla": "MCI",
        "name": "Manchester City FC",
        "nameKo": "맨체스터 시티",
        "crestUrl": "https://crests.football-data.org/65.png",
        "shortName": "Man City"
      },
      "top4": 0.9512,
      "title": 0.1725,
      "points": 21,
      "relegation": 0.0,
      "expectedPoints": 75.4
    }
  ],
  "keyMatch": {
    "base": 0.7534,
    "team": {
      "id": 57,
      "tla": "ARS",
      "name": "Arsenal FC",
      "nameKo": "아스널",
      "crestUrl": "https://crests.football-data.org/57.png",
      "shortName": "Arsenal"
    },
    "ifWin": 0.7944,
    "swing": 0.1281,
    "ifLose": 0.6663,
    "matchId": null,
    "fixtureId": 1557472
  },
  "remaining": 270,
  "afterRound": 11,
  "titleTrend": [
    {
      "items": [
        {
          "p": 0.7534,
          "team": {
            "id": 57,
            "tla": "ARS",
            "name": "Arsenal FC",
            "nameKo": "아스널",
            "crestUrl": "https://crests.football-data.org/57.png",
            "shortName": "Arsenal"
          }
        },
        {
          "p": 0.1725,
          "team": {
            "id": 65,
            "tla": "MCI",
            "name": "Manchester City FC",
            "nameKo": "맨체스터 시티",
            "crestUrl": "https://crests.football-data.org/65.png",
            "shortName": "Man City"
          }
        }
      ],
      "afterRound": 10
    },
    {
      "items": [
        {
          "p": 0.76,
          "team": {
            "id": 57,
            "tla": "ARS",
            "name": "Arsenal FC",
            "nameKo": "아스널",
            "crestUrl": "https://crests.football-data.org/57.png",
            "shortName": "Arsenal"
          }
        },
        {
          "p": 0.17,
          "team": {
            "id": 65,
            "tla": "MCI",
            "name": "Manchester City FC",
            "nameKo": "맨체스터 시티",
            "crestUrl": "https://crests.football-data.org/65.png",
            "shortName": "Man City"
          }
        }
      ],
      "afterRound": 11
    }
  ],
  "simulations": 10000,
  "modelVersion": "xg-poisson-v1",
  "generatedAt": "2026-11-20T01:02:03Z"
}
```

## 6. 모델 성적 (재현)

`GET /api/predictions/performance` → 200. `basis: "replay"`: 팀원이 경기 전 예측을 다시 계산한 재현 성적이다. 팀원 파일에도 `basis: "replay"`가 있고(그 값만 받는다), 응답 값은 서버가 정한다. 첫 경기는 `matches.apifootball_fixture_id`로 우리 `matchId`를 찾았고(이 예시에서는 dev-seed 경기 990001에 API-Football 경기 ID 1557461을 넣어 두었다), 둘째 경기는 찾지 못해 `null`이다.

```json
{
  "asOf": "2026-11-20T01:02:03Z",
  "hits": 1,
  "basis": "replay",
  "rounds": {
    "11": {
      "hits": 1,
      "upsets": 1,
      "logLoss": 1.0383,
      "matches": [
        {
          "hit": true,
          "xgReal": [
            1.46,
            1.23
          ],
          "lossElo": 0.4824,
          "matchId": 990001,
          "pActual": 0.5611,
          "fixtureId": 1557461,
          "lossModel": 0.5779
        },
        {
          "hit": false,
          "xgReal": [
            0.8,
            1.9
          ],
          "lossElo": 1.41,
          "matchId": null,
          "pActual": 0.2234,
          "fixtureId": 1557471,
          "lossModel": 1.4987
        }
      ],
      "logLossElo": 0.9462
    }
  },
  "season": 2026,
  "logLoss": {
    "elo": 1.0273,
    "odds": null,
    "model": 1.0136
  },
  "accuracy": 0.5,
  "bootstrap": {
    "hi": 0.0393,
    "lo": -0.0108,
    "diff": 0.0137,
    "significant": false
  },
  "cumulative": [
    {
      "elo": 1.0273,
      "model": 1.0136,
      "round": 11
    }
  ],
  "matchCount": 2,
  "calibration": [
    {
      "n": 2,
      "to": 0.5,
      "from": 0.4,
      "actual": 0.5,
      "predicted": 0.44
    }
  ],
  "walkForward": [
    {
      "elo": 0.982,
      "model": 0.9641,
      "season": "2024/25"
    }
  ],
  "modelVersion": "xg-poisson-v1",
  "throughRound": 11,
  "generatedAt": "2026-11-20T01:02:03Z"
}
```

## 7. 모델 성적 (실전)

`GET /api/predictions/accuracy` → 200. `basis: "live"`: DB에 킥오프 전 계산으로 인정된 예측만 채점한 실전 기록이다. 나머지는 2-2b 예시 12와 같다.

```json
{
  "modelVersion": "elo-baseline-v1",
  "baselineVersion": "elo-baseline-v1",
  "season": 2026,
  "basis": "live",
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

## 8. 결과가 아직 없을 때

모델 결과를 적재하기 전 `GET /api/ratings` → 404 (`application/problem+json`). `/api/simulation`·`/api/predictions/performance`도 같다.

```json
{"detail": "No ratings result loaded yet", "instance": "/api/ratings", "status": 404, "title": "Not Found"}
```

## 9. 갱신 상태 (`oldestSuccessAt`에서 `model-batch` 제외)

`GET /api/meta/freshness` → 200. `model-batch`(팀원 모델 결과 적재)는 `items`에 있다. 다만 `oldestSuccessAt` 계산에서는 빠진다. 이 DB에서는 `model-batch`가 가장 늦어 결과가 같지만, 팀원 배치가 하루 쉬어 가장 오래돼도 `oldestSuccessAt`은 다른 소스 기준이다. `elo-baseline`이 failed인 것은 이 DB에 과거 시즌 표(`fduk_results`)가 없어서다.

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
    },
    {
      "source": "elo-baseline",
      "lastSuccessAt": null,
      "lastStatus": "failed",
      "lastRunAt": "2026-11-20T12:19:46.780762Z"
    },
    {
      "source": "model-batch",
      "lastSuccessAt": "2026-11-20T12:19:46.723084Z",
      "lastStatus": "partial",
      "lastRunAt": "2026-11-20T12:19:46.723084Z"
    }
  ],
  "oldestSuccessAt": "2026-11-04T23:00:30Z"
}
```
