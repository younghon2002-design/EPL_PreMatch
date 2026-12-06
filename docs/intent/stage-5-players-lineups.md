# B + 5단계: 선수 상세·핵심 선수 + 예상 선발 (rule-v1)

## 누가 쓰나
- 사용자: 경기 상세에서 공식 발표 전에도 **예상 선발**을 본다('자체 계산 예상 선발 · 공식 발표 아님', 공식 선발은 킥오프 약 25분 전 반영). 공식이 오면 예상과 바뀐 선수가 강조된다. 팀 상세에서 **핵심 선수**와 결장 영향을, 선수 페이지에서 시즌 기록·경기별 기록·사진을 본다
- 발표: '외부 라인업을 사 오지 않고 FPL 데이터로 직접 계산한 예상 선발 → 공식 → 실제 3단계, 경기 후 적중 수(예: 9/11)'
- 팀원: 프론트(PR #1)의 팀 상세 `keyPlayers`, 선수 페이지, 라인업 화면이 실제 API로 돈다

## 무엇을 만드나 (12-14 발표, 이번 주 구현 목표)
1. **예상 선발 계산 (5단계, PLAN 6-1 rule-v1 그대로)**
   - 직전 경기 선발 11명(`player_match_stats.started`) → FPL 상태로 i·s·u 제외, d는 `chance_of_playing_next_round` 50% 이상이면 남기고 경고 배지·미만이면 제외 → 빈자리는 같은 포지션 시즌 출전 시간 상위 가용 선수. 시즌 첫 경기처럼 기록이 없으면 포지션별 출전 시간 상위
   - `lineups`에 kind = predicted, method = rule-v1. 포메이션 이름 없음, 줄은 FPL 포지션(GKP→FWD)
   - 12-06 변경: 기준 경기 실제 라인업에서 11명 자리(`grid`)를 모두 물려받으면 그 경기 `formation`도 저장하고 API로 준다(못 물려받으면 null, 화면 표시는 프론트 판단. `docs/api/conventions.md` '예상 선발 rule-v1')
   - 어디서 도는지: 6단계 Elo처럼 **load_to_rds 적재 뒤 계산**(FPL 적재가 끝나 상태가 바뀌었을 때, 수동 모드도). 별도 Lambda를 새로 만들지 않는 쪽을 먼저 검토하고 계획에서 비교
   - 범위: 앞으로 7일 안에 킥오프하는 SCHEDULED 경기. **킥오프 뒤에는 바꾸지 않는다**(적중 수의 기준이 되므로). 같은 입력이면 같은 결과, 다시 돌려도 행이 늘지 않는다
   - 적중 수: actual(또는 official)이 들어오면 predicted와 겹치는 인원을 `hit_count`에. 기존 `inPredicted`가 이 예상 선발을 기준으로 맞게 나오는지 확인
2. **선수 상세·핵심 선수 (B, frontend/API_PROPOSAL.md 2·3절)**
   - `GET /api/teams/{id}`에 `keyPlayers` 추가: `[{id, name, position, status, xg, xa, attShare, dfnShare, photoUrl}]`. **attShare·dfnShare의 정의는 팀원(모델 담당)이 정한다**(아래 물을 것)
   - `GET /api/players/{id}`: 지금 응답 `{player, seasonStats, upcoming, matchLog}`과 프론트(PR #1 `PlayerPage.jsx`)가 기대하는 모양(`games`, `nextMatch`, `player.shareRank`·`appearances`, `rating`)을 대조해서, **기존 필드는 그대로 두고 필요한 필드만 추가**하는 안과 **프론트가 매핑**하는 안을 비교·추천
   - `photoUrl`: API-Football 선수 사진. `players.apifootball_id`(V6)로 주소를 만들 수 있으면 마이그레이션 없이, 아니면 원본에서 저장. 없으면 null(프론트가 이니셜)
   - `shots`(경기별 슈팅): API-Football 경기 원본의 선수 통계에 있으면 저장할지(V10) 뺄지 계획에서 제안
3. **문서**: conventions·예시 문서(새 필드, null 의미), PLAN 6-1·10·11·17절, lambdas README(계산 시점·범위)

## 완성 기준
- 로컬(dev-seed): rule-v1 경우별 테스트 — 부상·징계·이적 제외, d 50% 경계(49/50/51), 빈자리 채우기, 시즌 첫 경기, 선수가 모자란 팀, 킥오프 뒤 불변, 두 번 돌려도 같음, 적중 수
- `/api/matches/{id}/lineups`가 예정 경기에서 predicted를 돌려주고, official·actual이 오면 그쪽이 우선이며 `inPredicted`가 맞음(테스트)
- `/api/teams/{id}` `keyPlayers`, `/api/players/{id}` 새 필드 테스트 + 예시 문서
- AWS(다음 배포 세션): 12·13라운드 예정 경기에 predicted 행, 경기 상세 라인업 화면(ALB)에서 확인
- lambdas pytest 전체, `.\gradlew.bat test --rerun-tasks`, 변형 실험
- PR #1 프론트로 실제 API 모드 확인(Playwright로 390·1280 캡처: 팀 상세, 선수 페이지, 경기 상세 라인업)

## 반드시 지킬 제약
- CLAUDE.md 반드시 규칙. Claude Code는 외부 사이트·AWS를 직접 호출하지 않는다
- 외부 라인업·크롤링 없음(PLAN 6-1). 선수 사진은 API-Football 것만, 다른 사이트 사진 없음
- 기존 API 응답 필드는 지우거나 뜻을 바꾸지 않는다(프론트 PR #1이 쓰는 중). 추가만
- 기존 수집·적재·7-1·8-b 동작 그대로. 마이그레이션이 필요하면 V10부터, `deploy-asg.ps1 -AllowMigration`(runbook 10절)
- 구조 변경과 로직 변경은 커밋을 나눈다

## 계획에서 정해 영훈에게 물을 것
- 예상 선발 계산 위치(적재 뒤 계산 vs 새 Lambda)와 실행 시점·범위(7일·킥오프 뒤 고정)
- `/api/players/{id}`: 백엔드 필드 추가 vs 프론트 매핑
- `photoUrl` 만드는 방법, `shots` 저장 여부(V10 필요 여부)
- `keyPlayers` 고르는 기준(몇 명, 정렬)과 attShare·dfnShare 계산 위치(백엔드 계산 vs 모델 배치 결과 파일). 정의는 팀원 답을 따른다

## 참고
- PLAN 6-1(라인업과 선수 상세, rule-v1, 화면 규칙), 10-1(lineups·player_match_stats), 11절, 17절 5단계 행
- frontend/API_PROPOSAL.md 2절 `keyPlayers`, 3절 `/api/players/{id}` (PR #1 브랜치), `frontend/src/pages/PlayerPage.jsx`·`TeamPage.jsx`·`src/lib/players.js`
- 6단계 Elo 적재 뒤 계산 구조(`load_to_rds/elo_baseline.py`), 기존 `LineupController`·`PlayerDetailController`
- 라인업 시각 결정(11-23 ① + ④): collect-lineups 창 35분·5분 간격, 화면은 공식 전까지 예상 선발 + '공식 라인업은 킥오프 약 25분 전 반영' 안내 + 공식 도착 시 바뀐 선수 강조(프론트)
