# C2 예측 게임 API 응답 예시

C2(닉네임 프로필·포인트·예측·정산·랭킹·꾸미기 상점)에서 새로 생긴 응답이다. 5·9-a와 같은 방법으로 만들었다(2026-11-27): 임시 PostgreSQL 컨테이너(로컬 개발 DB가 아님)에 backend `bootRun`으로 Flyway V1~V11을 적용하고 `backend/src/test/resources/dev-seed.sql`(개발용 가짜 데이터)을 넣은 뒤 `curl`로 실제로 호출했다. 시즌 선택지를 보이려고 시즌 시뮬레이션 한 행(아스널 0.40, 리버풀 0.30, 맨시티 0.15, 토트넘 0.06, 첼시 0.05)을 `model_results`에 넣었고, 990007은 킥오프가 지난 상태로 바꿨다. 같은 서버에서 앞서 다른 확인을 한 두 프로필(시연팬·두번째참가자)이 랭킹에 있다. 팀은 실제 20개 팀이고 경기·확률은 가짜다. 예정 경기의 킥오프는 시드를 넣은 시각 기준이라 실행할 때마다 다르다.

**11-30 규칙 변경**(시즌 상위 7팀·그 외 팀 없음·배수 상한 ×50, 참여 포인트 10~500P 10P 단위, 랭킹 상위 50명)은 다시 호출하지 않고 바뀐 줄만 손으로 고쳤다(값은 같은 식으로 계산했고, 실제 응답은 `GamePicksApiTests`·`GameLeaderboardApiTests`가 확인한다). 고친 곳에는 '(11-30)'을 붙였다. 12-1에 더한 `rules.seasonMaxMultiplier`도 같은 식으로 손으로 넣고 '(12-1)'을 붙였다.

응답 규칙은 [conventions.md](conventions.md)의 'C2 예측 게임'에 있다. 응답 모양은 프론트 C1(`frontend/src/api/local/game.js`, 브라우저 저장)과 같다(다른 점은 conventions의 'C1과 다른 점'). 쿠키 토큰은 `<토큰 43자>`로 가렸고, 복구 코드는 이 임시 DB와 함께 지워진 값이다. 긴 목록은 `…`로 줄였다.

## 1. 프로필 만들기

`POST /api/profile  {"nickname":"예시팬","teamId":"57","agreements":{"age":true,"terms":true,"alerts":false}}` → 200 (`application/json`)

```
Set-Cookie: epl_game=<토큰 43자>; Path=/api; Max-Age=7776000; Expires=Thu, 25 Feb 2027 07:57:26 GMT; HttpOnly; SameSite=Lax
X-Served-By: 18535d18
```

```json
{
  "nickname": "예시팬",
  "admin": false,
  "teamId": 57,
  "team": {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널", "crestUrl": "https://crests.football-data.org/57.png"},
  "createdAt": "2026-11-27T07:57:26.255133Z",
  "storage": "server",
  "equipped": {"frame": null, "emblem": null, "title": null, "name": null},
  "stats": {"picks": 0, "hits": 0, "settled": 0, "bestMultiplier": null, "profit": 0},
  "recoveryCode": "EYA3-JDRZ-WHNG-B1W6"
}
```

- `me` 필드를 감싸지 않고 그대로 두고 `recoveryCode`만 더한다(프론트 `AuthProvider`가 응답을 그대로 사용자로 쓴다). 토큰은 쿠키로만 간다
- `teamId`는 SignupPage의 select 값처럼 문자열 `"57"`도 받는다. `GET /api/profile`은 같은 모양에서 `recoveryCode`만 없다

같은 닉네임(대소문자 무시) → 409

```json
{"title": "Conflict", "status": 409, "detail": "nickname: taken", "instance": "/api/profile"}
```

## 2. 닉네임 확인

`GET /api/profile/nicknames/check?nickname=예시팬` → 200

```json
{"available": false, "nickname": "예시팬"}
```

## 3. 출석

`POST /api/me/check-in` → 200 `{"balance": 1050}`. 같은 KST 날짜에 다시 → 409

```json
{"title": "Conflict", "status": 409, "detail": "check-in: already today", "instance": "/api/me/check-in"}
```

## 4. 예측 저장

`PUT /api/game/picks  {"picks":{"990008":{"choice":"AWAY","stake":100}}}` → 200

```json
{"balance": 950, "picks": {"990008": {"choice": "AWAY", "stake": 100, "multiplier": 2.16, "status": "pending", "at": "2026-11-27T07:57:27.611547Z"}}}
```

- `multiplier`는 저장한 순간의 표시용 예측(0.44)으로 서버가 계산해 고정한 값이다. `picks`는 지난 예측까지 내 예측 전부

참여 포인트가 10~500의 10 단위가 아니면(예: 75) → 400 (11-30)

```json
{"title": "Bad Request", "status": 400, "detail": "stake must be 10-500 in steps of 10", "instance": "/api/game/picks"}
```

킥오프가 지난 경기(990007) → 409

```json
{"title": "Conflict", "status": 409, "detail": "match 990007: closed", "instance": "/api/game/picks"}
```

프로필 없이 → 401

```json
{"title": "Unauthorized", "status": 401, "detail": "profile required", "instance": "/api/game/picks"}
```

## 5. 시즌 특별 예측

`PUT /api/game/season-pick  {"teamId":57,"stake":100}` → 200

```json
{"balance": 850, "seasonPick": {"teamId": 57, "name": "아스널", "stake": 100, "multiplier": 2.38, "status": "pending", "at": "2026-11-27T07:57:28.124762Z"}}
```

- (11-30) 선택지에 없는 팀(옛 '그 외 팀' `teamId` 0 포함)은 400 `teamId: invalid`. 단 저장된 것과 같은 팀·같은 포인트면 그 팀이 선택지 밖으로 밀려났어도 위처럼 200(그대로)
- (11-30) V13 배포 때 대기 중이던 '그 외 팀' 예측은 돌려받았다. 지갑 `history`에 한 줄 `{"type": "refund", "text": "규칙 변경으로 환불 · 시즌 특별 예측(그 외 팀) 참여 포인트 반환", "delta": 300, …}`, `seasonPick`은 `null`

## 6. 지갑

`GET /api/me/wallet` → 200

```json
{
  "balance": 850,
  "inPlay": 200,
  "potential": 454,
  "profit": 0,
  "checkedInToday": true,
  "history": [
    {"at": "2026-11-27T07:57:28.124762Z", "type": "pick", "text": "시즌 특별 예측 · 아스널 우승", "delta": -100, "balance": 850},
    {"at": "2026-11-27T07:57:27.611547Z", "type": "pick", "text": "예측 · 에버턴 vs 맨체스터 유나이티드", "delta": -100, "balance": 950},
    {"at": "2026-11-27T07:57:27.103369Z", "type": "checkin", "text": "출석 보상", "delta": 50, "balance": 1050},
    {"at": "2026-11-27T07:57:26.255133Z", "type": "join", "text": "시작 보상", "delta": 1000, "balance": 1000}
  ]
}
```

- `inPlay`·`potential`에 시즌 예측도 들어간다(216 + 238 = 454). 정산되면 `win`(`적중 · 브라이턴 vs 리버풀 (100P × 3.07)`)·`miss`(`빗나감 · … (참여 50P)`, delta 0), 연기·취소면 `refund`(`경기 연기·취소 · … 참여 포인트 반환`) 줄이 더해진다

## 7. 예측 게임

`GET /api/game` → 200

```json
{
  "participants": 3,
  "round": {
    "matchday": 11,
    "matches": [
      {
        "id": 990007, "season": 2026, "matchday": 11, "kickoffAt": "2026-11-27T07:55:15.144533Z", "status": "TIMED",
        "home": {"id": 73, "name": "Tottenham Hotspur FC", "shortName": "Tottenham", "tla": "TOT", "nameKo": "토트넘 홋스퍼", "crestUrl": "https://crests.football-data.org/73.png"},
        "away": {"id": 61, "name": "Chelsea FC", "shortName": "Chelsea", "tla": "CHE", "nameKo": "첼시", "crestUrl": "https://crests.football-data.org/61.png"},
        "homeScore": null, "awayScore": null,
        "prediction": {"modelVersion": "elo-baseline-v1", "pHome": 0.3800, "pDraw": 0.2800, "pAway": 0.3400, "predictedAt": "2026-11-27T06:51:21.148462Z", "features": null, "multiplier": {"home": 2.51, "draw": 3.40, "away": 2.80}},
        "multiplier": {"home": 2.51, "draw": 3.40, "away": 2.80}
      },
      …
    ]
  },
  "myPicks": {"990008": {"choice": "AWAY", "stake": 100, "multiplier": 2.16, "status": "pending", "at": "2026-11-27T07:57:27.611547Z"}},
  "seasonPick": {"teamId": 57, "name": "아스널", "stake": 100, "multiplier": 2.38, "status": "pending", "at": "2026-11-27T07:57:28.124762Z"},
  "seasonOptions": [
    {"teamId": 57, "team": {"id": 57, "name": "Arsenal FC", "shortName": "Arsenal", "tla": "ARS", "nameKo": "아스널", "crestUrl": "https://crests.football-data.org/57.png"}, "p": 0.4, "multiplier": 2.38, "label": null},
    …,
    {"teamId": 61, "team": {"id": 61, "name": "Chelsea FC", "shortName": "Chelsea", "tla": "CHE", "nameKo": "첼시", "crestUrl": "https://crests.football-data.org/61.png"}, "p": 0.05, "multiplier": 19.05, "label": null}
  ],
  "seasonDeadline": "2027-01-31T23:59:00Z",
  "balance": 850,
  "rules": {"stakes": [50, 100, 300, 500], "minStake": 10, "maxStake": 500, "stakeStep": 10, "seasonStakes": [100, 300, 500, 1000], "seasonMaxMultiplier": 50.00},
  "leaderboard": {"scope": "server", "participants": 3, "top": […], "model": {…}, "me": {…}, "aboveModel": 2, "meAboveModel": true},
  "stats": null
}
```

- 990005·990006은 이 호출 전에 끝나(FINISHED) 주요 매치에서 빠졌다. 990007은 킥오프가 지나 화면에서 '마감'이다(상태는 아직 TIMED)
- 경기 요약의 `prediction`에도 `multiplier`가 생겼다(모든 경기 API 공통). 경기 단위 `multiplier`는 C1 모양 그대로
- 프로필 없이 부르면 `myPicks` `{}`, `seasonPick`·`balance` `null`
- (11-30) `seasonOptions`는 상위 7팀까지(이 시뮬레이션은 5팀이라 5개: 아스널 ×2.38, 리버풀 ×3.17, 맨시티 ×6.35, 토트넘 ×15.87, 첼시 ×19.05), '그 외 팀'은 없다. 배수 상한은 ×50(확률 0.001인 팀이면 ×952.38이 아니라 ×50.00), `p`는 그대로. `label`은 늘 `null`
- (11-30) `rules`: `stakes`는 화면의 빠른 선택, 고를 수 있는 값은 `minStake`~`maxStake`의 `stakeStep` 단위
- (12-1) `rules.seasonMaxMultiplier`: 시즌 예측 배수 상한(`SeasonOptions.MAX_MULTIPLIER`). 다른 배수처럼 소수 둘째 자리 숫자 `50.00`이다(JSON 숫자라 화면에서는 50과 같다)

## 8. 랭킹

`GET /api/game/leaderboard` → 200

```json
{
  "scope": "server",
  "participants": 3,
  "top": [{"rank": 1, "name": "시연팬", "profit": 333}, {"rank": 2, "name": "예시팬", "profit": 0}, {"rank": 3, "name": "두번째참가자", "profit": -100}],
  "model": {"name": "모델 (기준선)", "profit": -43, "stake": 50, "rank": 3},
  "me": {"name": "예시팬", "profit": 0, "rank": 2},
  "aboveModel": 2,
  "meAboveModel": true
}
```

- 모델 기준선 −43 = dev-seed 끝난 경기 +57에 이 서버에서 끝낸 990005(모델 원정 예측, 홈 승) −50, 990006(모델 홈 예측, 무승부) −50
- (11-30) `top`은 상위 50명까지(전에는 10명). 공동 순위·같으면 먼저 시작한 사람은 그대로

## 9. 내 기록

`GET /api/game/me` → 200

```json
{
  "user": {"nickname": "예시팬"},
  "balance": 850, "profit": 0, "rank": 2, "participants": 3, "modelProfit": -43,
  "picks": [
    {"match": {"id": 990008, "season": 2026, "matchday": 11, "kickoffAt": "2026-12-01T07:00:00Z", "status": "TIMED", "home": {…}, "away": {…}, "homeScore": null, "awayScore": null, "prediction": {"modelVersion": "elo-baseline-v1", "pHome": 0.2900, "pDraw": 0.2700, "pAway": 0.4400, "predictedAt": "2026-11-27T06:51:21.148462Z", "features": null, "multiplier": {"home": 3.28, "draw": 3.53, "away": 2.16}}},
     "choice": "AWAY", "stake": 100, "multiplier": 2.16, "status": "pending", "at": "2026-11-27T07:57:27.611547Z", "payout": 216}
  ],
  "seasonPick": {"teamId": 57, "name": "아스널", "stake": 100, "multiplier": 2.38, "status": "pending", "at": "2026-11-27T07:57:28.124762Z"}
}
```

- `payout`은 상태와 관계없이 '맞히면 받는 포인트'(floor(100 × 2.16) = 216)다(C1과 같다)

## 10. 꾸미기 상점

`GET /api/shop` → 200

```json
{"balance": 850, "items": [{"id": "f-silver", "category": "frame", "name": "실버 링", "price": 300, "color": "#C3CAD5", "shape": null, "tag": null, "achievement": null, "owned": false, "equipped": false}, …]}
```

`POST /api/shop/e-hex/purchase` → 200 (사면 바로 장착)

```json
{"balance": 650, "owned": ["e-hex"], "equipped": {"frame": null, "emblem": "e-hex", "title": null, "name": null}}
```

`PUT /api/me/equipped  {"category":"emblem","itemId":null}` → 200

```json
{"equipped": {"frame": null, "emblem": null, "title": null, "name": null}}
```

## 11. 알림 설정 (저장만)

`GET /api/me/alerts` → 200 (저장한 적이 없으면 C1 기본값, 응원 팀 아스널)

```json
{"teamIds": [57], "lineup": true, "bigChange": true, "result": false, "gameDeadline": true}
```

## 12. 다른 사이트에서 온 쓰기

`POST /api/me/check-in` (`Origin: http://evil.example`) → 403

```json
{"title": "Forbidden", "status": 403, "detail": "Origin is not this site", "instance": "/api/me/check-in"}
```
