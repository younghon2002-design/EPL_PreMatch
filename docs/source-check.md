# 데이터 소스 확인 기록 (1단계)

2026-11-03 실행 결과. 샘플은 `scripts/fetch_samples.py`로 받아 `data/samples/{소스}/`에 저장했다(커밋 제외). 범위 문서가 아니라 확인 기록이다.

## football-data.org

| 구분 | 내용 |
| --- | --- |
| 확인된 사실 | 팀 목록·시즌 전체 경기(380)·순위표 모두 HTTP 200. `season=2026`(시작 연도)으로 조회되고 시즌은 2026-08-21~2027-05-30, `currentMatchday` 9 |
| 확인된 사실 | 경기 시각 `utcDate`는 UTC(`2026-08-21T19:00:00Z` 형식). 상태값은 이번 조회에서 `TIMED` 290, `FINISHED` 90 |
| 확인된 사실 | 순위표는 TOTAL·HOME·AWAY 3종, `form`(예: `W,W,W,W,L`) 포함 |
| 확인된 사실 | head2head는 무료 플랜에서 조회됨(`/matches/560622/head2head?limit=5`, 200). 경기 목록은 2025-05-25 이후 4경기만 반환 |
| 안 되는 것 | head2head의 `aggregates`는 승·무·패가 모두 0으로 와서 쓸 수 없다. 맞대결 성적은 반환된 경기 목록으로 직접 계산해야 한다 |
| 경기일 확인 | 경기 중 상태값(`IN_PLAY`·`PAUSED`)과 스코어 갱신 지연 |

## FPL

| 구분 | 내용 |
| --- | --- |
| 확인된 사실 | `bootstrap-static`(팀 20·선수 670·라운드 38), `fixtures`(380), `element-summary`, `event/{라운드}/live` 모두 HTTP 200, 키 없이 조회 |
| 확인된 사실 | 선수 필드: `starts`(시즌 선발 수), `status`, `chance_of_playing_next_round`, `chance_of_playing_this_round`, `news`, `news_added`, `expected_goals`·`expected_assists` 있음 |
| 확인된 사실 | `status` 값은 a 478, u 106, i 63, d 16, s 7 (n은 이번에 없음). 출전 가능성은 null·0·50·75·100 (25는 이번에 없음) |
| 확인된 사실 | `element-summary`의 경기별 기록(`history`)에 `starts`(0/1), `minutes`, `goals_scored`, `assists`, `expected_goals`(문자열, 예 `"0.00"`), `bps`, `fixture`, `kickoff_time`(UTC) 있음 |
| 확인된 사실 | `event/{라운드}/live`는 선수별 `stats`(starts·minutes·xG·bps 등)와 경기별 점수 내역 `explain`(fixture ID 포함) |
| 확인된 사실 | 포지션 약칭은 GKP·DEF·MID·FWD (GK가 아니라 GKP) |
| 안 되는 것 | `squad_number`(등번호) 필드는 있지만 670명 모두 null |
| 안 되는 것 | 팀 `strength`는 null. `strength_overall_home/away`는 값이 있지만 `strength_attack_*`·`strength_defence_*`는 0 |
| 경기일 확인 | `event/{라운드}/live`의 경기 중 갱신 여부와 지연 |
| 경기일 확인 | 라운드 종료 판정 시점: football-data는 9라운드 경기가 끝났다고 보는데 FPL은 9라운드 `finished: false`(종료 경기 80개, 마지막 10-25) |

## ClubElo

| 구분 | 내용 |
| --- | --- |
| 안 되는 것 | `/Fixtures`는 HTTP 200이지만 본문이 `Fixtures API deactivated`. 예정 경기별 확률을 받을 수 없다 |
| 안 되는 것 | 날짜별 Elo(`/2026-11-03`, `/2026-11-02`)와 팀별 이력(`/Arsenal`)은 HTTP 502 (11-03에 세 번 시도) |
| 다시 확인 | 레이팅 API가 복구되는지, 팀 이름 표기(teams.csv `clubelo_name`은 비워 둠) |
| 재확인 기록 | 11-03 오후 재확인: 날짜별·팀별 API 모두 502, 사이트(clubelo.com)는 응답함(301). 11-04 재확인 예정 |

## API-Football

| 구분 | 내용 |
| --- | --- |
| 확인된 사실 | `/status`는 Free 플랜, 하루 100회. 조회 시점 사용량은 두 번 모두 95/100으로 같아 집계가 늦게 반영되는 것으로 보인다 |
| 확인된 사실 | `/fixtures?date=2026-11-02`로 이번 시즌(`season` 2026) EPL 경기와 팀 ID가 나온다(Newcastle 34 vs Everton 45, fixture 1557455). 시각은 `2026-11-02T20:00:00+00:00`, `timezone` UTC |
| 확인된 사실 | `/teams?country=England`는 시즌 조건 없이 무료로 조회된다(1,694팀, 여자·U21 등 포함). 1군 팀 코드(`code`)가 football-data `tla`와 대부분 같다(Brighton만 BRI) |
| 확인된 사실 | 팀 ID는 2023·2024 시즌 EPL 경기 파일(`data/apifootball/`)의 ID와 이번 시즌 조회 결과가 같다(예: Newcastle 34, Everton 45) |
| 안 되는 것 | 무료 플랜의 날짜 조회는 오늘 기준 앞뒤 하루만 된다. `/fixtures?date=2027-05-30`은 "Free plans do not have access to this date, try from 2026-11-02 to 2026-11-04." 오류 |
| 다시 확인 | 밀린 경기의 경기 통계를 하루 넘게 지나서 경기 ID로 조회할 수 있는지 (날짜 조회는 앞뒤 하루로 막힘) |

## RSS

| 피드 | 상태 | 항목 수 | description | 발행 시각 형식 |
| --- | --- | --- | --- | --- |
| BBC 축구 (`feeds.bbci.co.uk/sport/football/rss.xml`) | 200 | 81 | 81/81 | `Mon, 02 Nov 2026 23:53:46 GMT` |
| BBC 프리미어리그 (`.../football/premier-league/rss.xml`) | 200 | 45 | 45/45 | 같은 형식 |
| Sky 11095 축구 | 200 | 20 | 8/20 | `Mon, 02 Nov 2026 22:35:00 GMT` |
| Sky 11661 프리미어리그 | 200 | 20 | 10/20 | 같은 형식 |
| The Athletic news | 200 | 100 | 100/100 | `Tue, 03 Nov 2026 06:20:12 GMT` |
| The Athletic 아스널 (`/athletic/rss/football/arsenal/`) | 200 | 200 | 200/200 | 같은 형식 |

| 구분 | 내용 |
| --- | --- |
| 확인된 사실 | 6개 피드 모두 살아 있고 발행 시각은 모두 RFC 822 GMT 형식 |
| 안 되는 것 | Sky는 항목의 절반 이상에 description이 없고, 있는 것에도 HTML 태그(`<em>`)가 섞여 있다. `guid`가 없어 링크로 중복을 구분해야 한다 |
| 안 되는 것 | Sky 피드는 최근 20건만 담는다. 11095는 약 3시간 20분, 11661은 약 27시간 분량이었다 |
| 안 되는 것 | The Athletic news 피드는 전 종목(NBA 등) 기사이고, 카테고리나 URL에 종목 구분이 없다. 축구 기사는 구단별 피드로 받아야 한다 |
| 확인된 사실 | The Athletic 구단 피드에는 리그 전체 기사도 섞여 있다(예: 20개 팀 순위 기사). `media:content`는 이미지라 쓰지 않는다 |

## 팀 ID 매핑

`backend/src/main/resources/seed/teams.csv`에 football-data 기준 20개 팀을 저장했다.

| 대상 | 방법 | 결과 |
| --- | --- | --- |
| FPL `fpl_code`·`fpl_id` | football-data `tla` = FPL `short_name` | 19팀 일치. Nottingham Forest만 tla가 달라(NOT/NFO) 이름 유사도로 매칭 |
| ClubElo `clubelo_name` | 날짜별 Elo CSV의 ENG 1부 팀 이름 | 응답 502로 비워 둠 |
| API-Football `apifootball_id` | ① 2023·2024 시즌과 11-02 EPL 경기 파일의 팀 이름 ② 없으면 `/teams?country=England`의 1군 팀 중 코드가 tla와 같은 팀 | 20팀 모두 채움. ①로 16팀(Brighton·Ipswich는 이름 유사도), ②로 Leeds·Sunderland·Hull·Coventry. Leeds는 코드 LEE가 Leek Town과 겹쳐 이름으로 걸렀다 |
| `name_ko` | 스크립트의 한글 이름 표 (사람 검토 필요) | 20팀 모두 채움 |
