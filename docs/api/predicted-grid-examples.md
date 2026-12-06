# 예상 선발 자리 물려받기 예시 (12-06)

예상 선발(rule-v1)이 기준 경기 실제 라인업에서 자리(`grid`)와 포메이션(`formation`)을 물려받게 한 뒤의 계산 결과와 응답이다. 응답 모양은 2-2b 그대로이고, `predicted`의 `formation`·`players[].grid`에 값이 들어갈 수 있게 됐다. 규칙은 [conventions.md](conventions.md)의 '예상 선발 rule-v1' 표 `grid`·`formation` 행과 `lambdas/README.md`의 '자리'에 있다.

**만든 방법** (2026-12-06): 임시 PostgreSQL 16 컨테이너(로컬 개발 DB가 아님)에 backend `bootRun`으로 Flyway V1~V17을 적용했다. 그다음 로컬 `data/raw`의 실제 원본을 `run_local.py load_to_rds`로 key를 지정해 적재했다(football-data 경기, FPL 일정·bootstrap·경기 기록, API-Football 경기·명단). 외부 호출은 없다. 원본이 11-08~11-13까지라 끝난 경기는 10라운드까지다. '오늘'(12-06) 기준 대상은 7일 안의 15라운드 예정 경기이고, 선수 상태는 11-10 bootstrap 값이다(실제 12월 상태와 다르다). 그 뒤 `{"mode": "lineups"}`를 돌리고 `bootRun`으로 호출했다. 같은 팀 요약이 되풀이되는 곳과 바뀌지 않은 필드는 `…`로 줄였다. 선수 `nameKo`·`shirtNumber`는 이 적재에 그 원본이 없어 `null`이다.

## 1. 예상 선발 계산 (`{"mode": "lineups"}`)

`targets` 14는 7일 안 예정 경기 7개의 두 팀이다. 14팀 모두 기준 경기(10라운드)의 실제 라인업에서 11명 자리를 물려받았다(`grid.placed` 14). 못 물려받은 팀이 있으면 `grid.notPlaced`에 이유별 수(`seasonTop`·`short`·`noActual`·`unmatched`·`noGrid`), `gridMissing`에 `{matchId, teamId, reason}` 목록이 붙는다.

```json
{
  "mode": "lineups",
  "status": "success",
  "runId": 40,
  "trigger": "manual",
  "method": "rule-v1",
  "lineups": {"written": 14, "unchanged": 0, "notWritten": 0},
  "hitCount": {"updated": 0},
  "targets": 14,
  "basis": {"previous": 14, "seasonTop": 0, "gapMax": 0},
  "notReady": [],
  "skipped": {},
  "short": [],
  "grid": {"placed": 14, "notPlaced": {}},
  "gridMissing": []
}
```

이 실행 뒤(12-06 리뷰 반영) `grid`에 `viaApiId`(기준 경기 실제 라인업에서 `players.apifootball_id`로 찾은 자리 수)·`unresolved`(못 찾은 자리 수)·`teams`(그런 (경기, 팀) 목록)가 더해졌고, 못 정한 이유에 생기면 안 되는 `ruleMismatch`가 생겼다. 이 적재는 4절대로 실제 라인업 자리가 모두 `player_id`로 풀렸으므로, 같은 입력이면 `"viaApiId": 0, "unresolved": 0, "teams": []`가 붙는다.

## 2. 대체 선수가 뺀 선수 자리를 받는다 (`GET /api/matches/560691/lineups`)

→ 200. 560691은 풀럼(홈) vs 브렌트퍼드(원정), 15라운드(12-12 15:00Z)다. 두 팀 모두 공식·실제가 아직 없어 `predicted`다.

브렌트퍼드의 기준 경기는 560638(11-08 브라이턴 원정, 실제 라인업 4-2-3-1)이다. 그 경기 선발 중 Thiago(FWD)가 FPL `s`(출장 정지)·출전 가능성 0이라 빠지고, 같은 포지션의 Wilson이 채워졌다. Wilson은 Thiago 자리 `"5:1"`을 받고, 나머지 10명은 그 경기에서 선 자리 그대로다. `formation`은 그 경기 값 `"4-2-3-1"`이다. `order`는 줄(`line`) 안에서 `grid`(행, 열) 순이다. 그래서 MID 다섯 명이 `"3:1"`·`"3:2"`(수비형 둘) 다음 `"4:1"`~`"4:3"`(공격형 셋) 순이다.

풀럼도 기준 경기에서 빠진 선수가 없어 11명이 그 경기 자리(4-2-3-1)를 그대로 받았다.

```json
{
  "home": {
    "team": {"id": 63, "name": "Fulham FC", "shortName": "Fulham", "tla": "FUL", "nameKo": "풀럼", "crestUrl": "https://crests.football-data.org/63.png"},
    "kind": "predicted",
    "formation": "4-2-3-1",
    "method": "rule-v1",
    "hitCount": null,
    "available": ["predicted"],
    "players": ["…(11명, Leno \"1:1\" ~ Gonzalo \"5:1\")"]
  },
  "away": {
    "team": {"id": 402, "name": "Brentford FC", "shortName": "Brentford", "tla": "BRE", "nameKo": "브렌트퍼드", "crestUrl": "https://crests.football-data.org/402.png"},
    "kind": "predicted",
    "formation": "4-2-3-1",
    "method": "rule-v1",
    "hitCount": null,
    "available": ["predicted"],
    "players": [
      {"id": 82, "webName": "Kelleher", "position": "GKP", "line": "GKP", "order": 1, "grid": "1:1", "badge": null, "inPredicted": null, "nameKo": null, "photoUrl": "https://media.api-sports.io/football/players/281.png", "shirtNumber": null, "rating": null},
      {"id": 90, "webName": "Hickey", "line": "DEF", "order": 1, "grid": "2:1", "…": "…"},
      {"id": 85, "webName": "Van den Berg", "line": "DEF", "order": 2, "grid": "2:2", "…": "…"},
      {"id": 87, "webName": "Ajer", "line": "DEF", "order": 3, "grid": "2:3", "…": "…"},
      {"id": 88, "webName": "Kayode", "line": "DEF", "order": 4, "grid": "2:4", "…": "…"},
      {"id": 98, "webName": "Janelt", "line": "MID", "order": 1, "grid": "3:1", "…": "…"},
      {"id": 565, "webName": "M.Sangaré", "line": "MID", "order": 2, "grid": "3:2", "…": "…"},
      {"id": 86, "webName": "Lewis-Potter", "line": "MID", "order": 3, "grid": "4:1", "…": "…"},
      {"id": 94, "webName": "Schade", "line": "MID", "order": 4, "grid": "4:2", "…": "…"},
      {"id": 95, "webName": "O.Dango", "line": "MID", "order": 5, "grid": "4:3", "…": "…"},
      {"id": 108, "webName": "Wilson", "position": "FWD", "line": "FWD", "order": 1, "grid": "5:1", "badge": null, "inPredicted": null, "nameKo": null, "photoUrl": null, "shirtNumber": null, "rating": null}
    ]
  }
}
```

`pick`(`kept`·`filled`)은 DB 슬롯에만 있고 응답에는 없다. 공식 선발이 들어오면 화면은 `official`을 보여 주고, 그 행의 `inPredicted`·`hitCount`는 지금처럼 선수 기준으로 센다(자리는 세지 않는다).

## 3. 화면 줄: 전과 후

화면(`frontend/src/lib/lineup.js`의 `lineupRows`)은 11명 모두 `grid`가 있으면 행별로, 하나라도 없으면 줄(GKP·DEF·MID·FWD) 기준으로 그린다. 위가 앞줄이다.

브렌트퍼드(위 2):

| | 전 (12-06 전: `grid` 없음 → 줄 기준, MID는 id 순 2 + 3) | 후 (`grid` 행별) |
| --- | --- | --- |
| 앞 | Wilson | Wilson `5:1` |
| | O.Dango · Janelt · M.Sangaré | Lewis-Potter `4:1` · Schade `4:2` · O.Dango `4:3` |
| | Lewis-Potter · Schade | Janelt `3:1` · M.Sangaré `3:2` |
| | Van den Berg · Ajer · Kayode · Hickey | Hickey `2:1` · Van den Berg `2:2` · Ajer `2:3` · Kayode `2:4` |
| 뒤 | Kelleher | Kelleher `1:1` |

맨유(560683, 12-13 크리스털 팰리스 원정)는 이 임시 DB의 7일 창 밖이라 행이 없어, 같은 계산 경로(`lineup_rule.predict` → `predicted_lineups.place`)를 스크립트로 불렀다. 기준 경기 560639(11-08 애스턴 빌라전, 4-2-3-1)에서 빠진 선수가 없다. FPL 포지션으로는 공격 쪽 여섯 명(Mainoo·Tielemans·Cunha·B.Fernandes·Amad·Mbeumo)이 모두 MID라, 전에는 id 순으로 3 + 3으로 나뉘고 FWD 줄이 없었다.

| | 전 | 후 |
| --- | --- | --- |
| 앞 | Cunha · Amad · Mainoo | Mbeumo `5:1` |
| | Tielemans · B.Fernandes · Mbeumo | Cunha `4:1` · B.Fernandes `4:2` · Amad `4:3` |
| | | Mainoo `3:1` · Tielemans `3:2` |
| | Dalot · Maguire · Yoro · Mazraoui | Dalot `2:1` · Maguire `2:2` · Yoro `2:3` · Mazraoui `2:4` |
| 뒤 | Lammens | Lammens `1:1` |

B.Fernandes는 전에는 수비형 미드필더 줄의 가운데였고, 후에는 그 경기에서 선 공격형 미드필더 가운데(`4:2`)다.

## 4. 자리를 못 물려받으면

모양은 12-06 전과 같다: `formation` `null`, 11명 모두 `grid` `null`, `order`는 줄 안 선수 id 순이다([5-examples.md](5-examples.md) 2절). 일부만 `grid`가 있는 행은 없다.

같은 임시 DB에서 팀마다 끝난 경기(1~10라운드, 200팀-경기) 하나하나를 대상으로 삼아 그 전 경기로 다시 계산해 보면 이렇다. 180건(90%)이 자리를 받았다. 못 받은 20건은 모두 1라운드(기준 경기가 없는 `seasonTop`)라, 기준 경기가 있으면 100%다. 이 적재는 FPL 경기 기록을 API-Football 경기보다 먼저 넣어 실제 라인업 자리가 모두 `player_id`로 풀렸다. AWS에서는 적재 순서가 섞여 `players.apifootball_id`로 찾아야 하는 자리가 생길 수 있다. 실제 라인업의 `player_id`를 모두 지우고 `apifootball_id` 짝(이 DB에서 672명 중 368명)만으로 찾게 한 최악의 경우에는 기준 경기가 있는 180건 중 140건(78%)이 자리를 받았다. 나머지 40건(`unmatched`)은 모두 '못 찾은 선발 1명 ↔ 주인 없는 자리 1개'였다.
