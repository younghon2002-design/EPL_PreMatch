# 베스트 11(FPL 기준) + 선수 평점 (stage: best-xi-ratings)

상태: 확정 (12-5, 영훈)
브랜치: `feature/best-xi-ratings` (main `e38dbe8`에서)
범위: 백엔드·수집·적재. 프론트는 범위 밖(영훈이 따로 함, 응답 모양은 계획 6절 초안으로 먼저 시작).

## 1. 의도 (12-5 영훈 확정)
1. 베스트 11 출처 = FPL 공식 `https://fantasy.premierleague.com/api/dream-team/{event}/`. 응답은 top_player {id, points}, team [{element, points, position}] 11명이고 element = 우리 players.player_id(FPL id)다. position(1~11)은 화면 자리 순서일 뿐이므로 포메이션은 11명의 포지션(GKP·DEF·MID·FWD)을 세어 만든다.
2. 화면·API 이름은 '베스트 11'(best-xi). '드림팀'이라는 말은 쓰지 않는다. 선정 기준은 응답에 basis 같은 필드로 'FPL 라운드 점수'임을 밝히고, 데이터 출처 문서에도 적는다.
3. 저장 시점: FPL 라운드(event)가 finished이고 data_checked일 때 한 번 저장하고 그 뒤로는 고정(다시 받아도 바꾸지 않음). 다음 라운드가 확정될 때까지 직전 확정 라운드가 '최신'이다. 선정 당시 선수 포지션·점수를 함께 저장한다(스냅숏). 이름은 저장하지 않고 players에서 읽는다.
4. 이번 시즌 1라운드부터 백필한다.
5. top_player는 라운드 최고 선수(MVP) 표시용으로 저장한다.
6. 선정 횟수 순위: 저장된 베스트 11 기준, 포지션 필터 gkp·def·mid·fwd, 공동 순위는 기존 규칙(1,1,3).
7. 평점 = 이미 수집 중인 API-Football /fixtures?id= 원본(api-football-fixtures)의 players[].statistics[].games.rating. API-Football 추가 호출 0. 경기·선수별로 저장하고, 같은 경기의 더 새 원본이 오면 덮어쓴다. 선수 짝은 apifootball_id(사진과 같은 키), 짝이 없는 선수도 원본 이름으로 행은 남긴다.
   - 한 팀에서 평점이 있는 선수가 11명 미만인 응답은 그 팀을 쓰지 않고 저장된 값을 둔다(통계·라인업의 '나쁜 응답은 덮지 않음'과 같은 생각, 12-5 리뷰 뒤 영훈).
8. 평점 표시(API): 경기 상세 라인업의 선수별 평점, 선수 페이지 matchLog 경기별 평점 + 시즌 평균.
9. 이미 저장된 이번 시즌 api-football-fixtures 원본으로 평점을 백필한다.
10. API: GET /api/best-xi(최신 라운드 + 저장된 라운드 목록, 화면에서 옆으로 넘기기용), GET /api/best-xi/rounds/{round}, GET /api/best-xi/selections?position=gkp|def|mid|fwd(선정 횟수 순위). 선수 객체는 기존 선수 요약 모양(nameKo·photoUrl·shirtNumber 포함)을 따른다.

## 2. 계획 검토에서 더한 결정 (12-5, 영훈)
- **팀도 스냅숏**: 베스트 11 선수의 팀은 선정 당시 값으로 저장한다(1월 이적 뒤에도 지난 라운드는 그때 팀으로 보인다).
- **fpl_code도 저장**: `best_xi_players`와 `best_xi_rounds`(top player)에 선정 당시 FPL `code`(players.fpl_code와 같은 값)를 함께 저장한다. players.player_id는 시즌마다 바뀌는 FPL id라, 다음 시즌 전환 때 이 값으로 기록을 잇는다(전환 작업 자체는 이번 범위 밖).
- 하지 않는 것(기록만): 라인업 평점을 자리의 API-Football id로 찾기, collect_match_stats의 '덜 받은 응답' 판정에 players[] 넣기.

## 3. 반드시 지킬 것
- CLAUDE.md '반드시' 규칙. 마이그레이션은 V17부터(V1~V16은 RDS 적용됨, 수정 금지). 적재 계정 epl_loader는 DELETE 권한이 없다.
- FPL 호출은 꼭 필요할 때만: 저장된 라운드는 다시 부르지 않고, 확정 안 된 라운드는 부르지 않는다. 기존 FPL 호출 간격 규칙을 따른다. AWS에서 FPL이 가끔 403을 주므로 실패는 기존 수집 함수처럼 status로 드러내고 멈추지 않는다.
- 외부 사이트·AWS 호출 없음. 실제 FPL 응답은 영훈이 PC에서 받은 예시(아래)를 테스트 자료로 쓴다.
- docs/api/conventions.md와 예시 문서, runbook(배포 절차), README를 같이 갱신.
- 구조 변경과 로직 변경은 커밋을 나눈다.
- 예시 문서를 만들 때 띄운 임시 컨테이너·bootRun 등은 끝나면 모두 끈다. 영훈의 로컬 개발 DB 컨테이너는 건드리지 않는다.

## 4. 실제 응답 예시 (영훈 PC, 13라운드)
top_player {id 453, points 15}, team: (109,10,1) (113,10,2) (232,10,3) (656,9,4) (566,9,5) (453,15,6) (155,11,7) (366,10,8) (183,10,9) (95,10,10) (194,13,11) — (element, points, position)

## 5. 완성 기준
- 13라운드 예시가 4-5-1로 적재되고 다시 받아도 바뀌지 않는다.
- 실제 원본(로컬 `data/raw/api-football-fixtures`)으로 평점 행 수·평점 있는 비율·짝 비율을 보고한다.
- 응답 모양이 계획 6절 초안과 달라지면 보고 맨 앞 '바뀐 응답' 절에 적는다.
- backend `.\gradlew.bat test --rerun-tasks`, lambdas pytest 전체 통과, 변형 실험.
