# 팀 시즌 기록 API 응답 예시 (12-10)

> **테스트 데이터다.** 실제 경기·기록이 아니다. 백엔드 테스트 시드 `backend/src/test/resources/team-season-seed.sql`(시즌 2030, 4팀·대상 경기 9개, 선수·평점은 가짜)을 Testcontainers PostgreSQL 16(로컬 개발 DB가 아님)에 넣고 `app.season=2030`으로 실제로 호출한 응답이다(2026-12-10). 팀은 V2 시드의 실제 팀(아스널 57, 리버풀 64, 맨시티 65, 맨유 66)이고 나머지 16팀은 경기가 없다. 숫자의 손계산은 시드 파일 주석에 있다.

응답 규칙은 [conventions.md](conventions.md)의 '팀 시즌 기록' 절에 있다. 되풀이되는 팀 요약은 `{"id", "tla", …}`로 줄였다. 숫자는 서버가 정한 자릿수 그대로다(`3.70`, `14.00`, `58.0`. JSON 숫자라 `3.7`, `14`, `58`과 같다).

## 1. 경기가 있는 팀 (`GET /api/teams/57/season-stats`)

시드에서 아스널은 6경기(AWARDED 3-0 하나 포함)를 했고, 그중 4경기에 통계가 있으며, 5경기에 평점이 있다. 그래서 점수 항목은 `matches` 6, 통계 항목은 4다. `home.xg`·`away.xg`는 통계가 있는 그쪽 2경기씩의 합이다. `redCards`는 리버풀·맨시티가 0.00으로 공동 1위라 아스널이 3위다(1, 1, 3). `rating.top` 1위 Delta는 시즌 중 리버풀에서 옮겨 온 선수라 리버풀 소속 경기 평점(9.00)도 들어간다(선수 페이지 `averageRating`과 같은 값). 평점 8.50인 Charlie는 평점 경기가 4경기라 빠지고, Alpha·Bravo는 7.25 동률이라 이름순으로 Alpha가 들어간다.

```json
// 200 GET /api/teams/57/season-stats
{
  "team": {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널", "crestUrl": "https://crests.football-data.org/57.png"},
  "asOf": "2030-09-28T14:00:00Z",
  "record": {"played": 6, "won": 4, "draw": 2, "lost": 0, "points": 14},
  "metrics": {
    "goalsFor":      {"value": 10,   "perMatch": 1.67,  "leagueAvg": 1.04,  "rank": 1, "lowerIsBetter": false, "matches": 6},
    "goalsAgainst":  {"value": 4,    "perMatch": 0.67,  "leagueAvg": 1.17,  "rank": 1, "lowerIsBetter": true,  "matches": 6},
    "xg":            {"value": 6.55, "perMatch": 1.64,  "leagueAvg": 1.27,  "rank": 2, "lowerIsBetter": false, "matches": 4},
    "xga":           {"value": 3.70, "perMatch": 0.93,  "leagueAvg": 1.31,  "rank": 1, "lowerIsBetter": true,  "matches": 4},
    "shots":         {"value": 56,   "perMatch": 14.00, "leagueAvg": 11.08, "rank": 1, "lowerIsBetter": false, "matches": 4},
    "shotsOnTarget": {"value": 22,   "perMatch": 5.50,  "leagueAvg": 4.04,  "rank": 1, "lowerIsBetter": false, "matches": 4},
    "shotsAgainst":  {"value": 36,   "perMatch": 9.00,  "leagueAvg": 11.44, "rank": 1, "lowerIsBetter": true,  "matches": 4},
    "possession":    {"value": 58.0, "perMatch": 58.0,  "leagueAvg": 49.5,  "rank": 1, "lowerIsBetter": false, "matches": 4},
    "passAccuracy":  {"value": 90.0, "perMatch": 90.0,  "leagueAvg": 85.4,  "rank": 1, "lowerIsBetter": false, "matches": 4},
    "corners":       {"value": 23,   "perMatch": 5.75,  "leagueAvg": 4.58,  "rank": 1, "lowerIsBetter": false, "matches": 4},
    "fouls":         {"value": 33,   "perMatch": 8.25,  "leagueAvg": 9.94,  "rank": 1, "lowerIsBetter": true,  "matches": 4},
    "yellowCards":   {"value": 4,    "perMatch": 1.00,  "leagueAvg": 1.58,  "rank": 2, "lowerIsBetter": true,  "matches": 4},
    "redCards":      {"value": 1,    "perMatch": 0.25,  "leagueAvg": 0.15,  "rank": 3, "lowerIsBetter": true,  "matches": 4},
    "cleanSheets":   {"value": 3,    "perMatch": 0.50,  "leagueAvg": 0.31,  "rank": 1, "lowerIsBetter": false, "matches": 6}
  },
  "home": {"played": 3, "won": 3, "draw": 0, "lost": 0, "points": 9, "goalsFor": 6, "goalsAgainst": 1, "xg": 3.90, "xgMatches": 2},
  "away": {"played": 3, "won": 1, "draw": 2, "lost": 0, "points": 5, "goalsFor": 4, "goalsAgainst": 3, "xg": 2.65, "xgMatches": 2},
  "recent": [
    {"matchId": 995010, "opponent": {"id": 64, "name": "Liverpool FC", "shortName": "Liverpool", "tla": "LIV", "nameKo": "리버풀", "crestUrl": "https://crests.football-data.org/64.png"},
     "venue": "AWAY", "goalsFor": 1, "goalsAgainst": 0, "result": "W", "kickoffAt": "2030-09-28T14:00:00Z"},
    {"matchId": 995009, "opponent": {"id": 66, "tla": "MUN", …}, "venue": "HOME", "goalsFor": 1, "goalsAgainst": 0, "result": "W", "kickoffAt": "2030-09-21T14:00:00Z"},
    {"matchId": 995007, "opponent": {"id": 65, "tla": "MCI", …}, "venue": "AWAY", "goalsFor": 2, "goalsAgainst": 2, "result": "D", "kickoffAt": "2030-09-14T14:00:00Z"},
    {"matchId": 995005, "opponent": {"id": 65, "tla": "MCI", …}, "venue": "HOME", "goalsFor": 3, "goalsAgainst": 0, "result": "W", "kickoffAt": "2030-08-31T14:00:00Z"},
    {"matchId": 995004, "opponent": {"id": 66, "tla": "MUN", …}, "venue": "AWAY", "goalsFor": 1, "goalsAgainst": 1, "result": "D", "kickoffAt": "2030-08-24T16:30:00Z"}
  ],
  "rating": {
    "value": 7.74,
    "ratedMatches": 5,
    "leagueAvg": 7.16,
    "rank": 1,
    "top": [
      {"player": {"id": 99904, "webName": "Delta", "nameKo": "델타", "position": "MID", "team": {"id": 57, "tla": "ARS", …},
                  "photoUrl": "https://media.api-sports.io/football/players/930004.png"},
       "rating": 7.80, "ratedMatches": 5},
      {"player": {"id": 99905, "webName": "Echo", "nameKo": "에코", "position": "GKP", "team": {"id": 57, "tla": "ARS", …},
                  "photoUrl": "https://media.api-sports.io/football/players/930005.png"},
       "rating": 7.40, "ratedMatches": 5},
      {"player": {"id": 99901, "webName": "Alpha", "nameKo": "알파", "position": "MID", "team": {"id": 57, "tla": "ARS", …},
                  "photoUrl": "https://media.api-sports.io/football/players/930001.png"},
       "rating": 7.25, "ratedMatches": 5}
    ]
  }
}
```

## 2. 경기가 없는 팀 (`GET /api/teams/61/season-stats`)

200이다. 성적은 0, 항목의 `value`·`perMatch`·`rank`는 `null`, `matches`는 0이다. `leagueAvg`·`asOf`는 리그 기준이라 그대로 나온다. 14개 항목과 `away`는 같은 모양이라 줄였다.

```json
// 200 GET /api/teams/61/season-stats
{
  "team": {"id": 61, "tla": "CHE", …},
  "asOf": "2030-09-28T14:00:00Z",
  "record": {"played": 0, "won": 0, "draw": 0, "lost": 0, "points": 0},
  "metrics": {
    "goalsFor":   {"value": null, "perMatch": null, "leagueAvg": 1.04, "rank": null, "lowerIsBetter": false, "matches": 0},
    "possession": {"value": null, "perMatch": null, "leagueAvg": 49.5, "rank": null, "lowerIsBetter": false, "matches": 0},
    …
  },
  "home": {"played": 0, "won": 0, "draw": 0, "lost": 0, "points": 0, "goalsFor": 0, "goalsAgainst": 0, "xg": null, "xgMatches": 0},
  "away": {…},
  "recent": [],
  "rating": {"value": null, "ratedMatches": 0, "leagueAvg": 7.16, "rank": null, "top": []}
}
```

## 3. 없는 팀 (`GET /api/teams/999/season-stats`)

```json
// 404 application/problem+json
{"title": "Not Found", "status": 404, "detail": "Team 999 not found", "instance": "/api/teams/999/season-stats"}
```
