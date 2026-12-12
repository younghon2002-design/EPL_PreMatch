# lambdas

수집·적재·예측 Lambda 함수를 함수별 폴더로 둔다.

- 폴더 이름은 함수 이름을 snake_case로 쓴다 (예: `lambdas/collect_fpl/`)
- 언어는 Python이다 (Lambda 런타임 python3.13, 로컬 venv도 3.13)
- DB 드라이버는 pg8000을 쓴다
- API 키·DB 비밀번호는 환경변수에서 읽는다(로컬은 `run_local.py`가 리포 루트 `.env`를 읽는다). 8-a의 수집 함수는 환경변수에 API 키가 없으면 `SECRET_ID`의 Secrets Manager 비밀에서 읽는다(아래 '환경변수'). VPC 안 load_to_rds의 DB 비밀번호는 환경변수다(인터페이스 엔드포인트 비용, 8-a 계획). 코드·커밋에는 넣지 않는다
- 외부 API 호출(`common/http.py`)은 리디렉션을 따라가지 않는다. 따라가면 API 키 헤더가 다른 호스트로도 가기 때문이다. 3xx는 `Location`을 담은 오류가 되므로 URL을 고친다(아래 '운영 메모')

## 구성

| 폴더 | 내용 |
| --- | --- |
| `common/` | 함수들이 같이 쓰는 모듈: `config`(환경변수), `storage`(원본 저장), `db`(pg8000 연결·트랜잭션), `runs`(collection_runs 기록), `http`(외부 API GET·POST), `fpl`(FPL 호출 설정과 '경기별로 나눌 수 있는 기록인가' 판단), `teams`(football-data 팀 ID → API-Football 팀 ID·영어 위키백과 문서 제목, backend seed와 같은 값), 12-1부터 `names_ko`(선수 한글 이름·국적 사전 `names_ko.json`), `transfer_windows`(이적 시장 기간), `wiki`(위키백과·위키데이터 주소·User-Agent) |
| `collect_football_data/` | football-data.org 시즌 전체 경기·순위 |
| `collect_fpl/` | FPL bootstrap-static(선수·부상·팀·라운드), fixtures |
| `collect_fpl_history/` | FPL 라운드별 선수 기록(live) + 필요한 선수만 element-summary. 12-05부터 그 앞에 확정 라운드의 FPL 베스트 11(`dream-team`, 아래 '베스트 11·선수 평점'). `collect_fpl`의 최근 원본을 읽으므로 그 뒤에 실행 |
| `collect_football_data_uk/` | football-data.co.uk 이번 시즌 E0.csv (경기별 xG) |
| `collect_match_stats/` | API-Football 끝난 EPL 경기의 경기 정보·통계·실제 라인업 (경기 ID 조회 1회 = 경기 1개) + 지난 7일 놓친 경기 백필(`backfill.py`). PLAN 9절 collect-match-stats |
| `collect_lineups/` | API-Football 킥오프 전 EPL 공식 선발 (킥오프까지 35분 안의 경기만, 5분마다, 경기 ID 조회 1회 = 경기 1개). PLAN 9절 collect-lineups |
| `collect_player_info/` | 12-1 선수 정보: football-data·API-Football 팀 명단, 위키백과 이적, 위키데이터 경력 (모드 4개). 아래 '선수 정보' |
| `collect_news/` | 7-1 뉴스: BBC·Sky·Athletic RSS 62개(`feeds.json`) → 새 기사만 Gemini 한국어 제목·요약 → 원본 `news`. 아래 '뉴스 수집'. PLAN 7절·9절 collect-news |
| `tools/import_api_football_manual.py` | 일회성: 수동 저장한 API-Football 원본(`data/apifootball/season2026`)을 표준 원본 묶음으로 바꿔 `data/raw/`에 넣는다 (외부 호출 없음) |
| `tools/upload_model_outputs.py` | 9-a: 팀원 모델 결과(전용 브랜치 `model-outputs`)를 원본 저장소(S3 또는 `data/raw/`)에 올린다. 보통은 `infra/aws/upload-model-outputs.ps1`이 부른다(아래 '팀원 모델 결과') |
| `tools/measure_lineup_timing.py` | 실측: 경기 하나를 킥오프 60분 전부터 10분마다 확인해 라인업이 킥오프 몇 분 전에 들어오는지 잰다. 결과는 화면과 `data/lineup-timing/` (DB에 쓰지 않음) |
| `load_to_rds/` | 원본 → RDS upsert. VPC 안 |
| `predict_batch/` | 9-b: 팀원 모델(xg-poisson-v1)을 RDS 입력으로 돌려 모델 원본 4종을 쓴다. VPC 안, 읽기 전용 DB 사용자. 아래 '예측 배치' |
| `tests/` | pytest. `fixtures/`는 실제 응답을 줄인 사본 (`data/`는 커밋 금지라서) |
| `run_local.py` | 함수를 로컬에서 한 번 실행 |

수집 함수는 모두 VPC 밖이라 DB에 접근하지 않는다.

**원본 키**: `raw/{source}/{YYYY-MM-DD}/{HHmm}.json` (UTC, PLAN 9절). CSV 원본만 받은 그대로 두려고 확장자가 `.csv`다. `STORAGE=local`이면 리포 루트 `data/` 아래, `s3`면 `S3_BUCKET`에 같은 키로 둔다. 키가 분 단위라 같은 source를 같은 분에 두 번 저장하면 덮어쓰지 않고 오류를 낸다. 1분 뒤 다시 실행한다. 팀원 모델 결과(`model-*`)만 `{HHmmss}`로 초까지 쓴다(아래 '팀원 모델 결과'). source마다 시각 자리 수가 하나라 다른 자리 수의 키는 목록에서 빠진다.

**자리 잡기**: 수집 함수는 외부 API를 부르기 전에 이번 실행의 저장 자리 `reservations/{source}/{날짜}/{HHmm}.{확장자}.lock`(빈 파일)을 원본과 같은 덮어쓰기 금지 방식(로컬 `'xb'`, S3 `IfNoneMatch`)으로 먼저 만들고, 그다음 그 분의 원본이 이미 있는지 본다. 같은 분에 두 번째 실행이 오면 호출 없이 멈춘다(자리를 먼저 잡으므로, 다른 실행이 막 저장하고 자리를 지운 경우에도 원본이 보여 멈춘다). 실행이 끝나면(성공·실패 모두) 지우므로 빈 원본이나 자리 파일이 남지 않는다. 지우기가 실패하면(예: 실행 역할에 삭제 권한이 없음) 경고 로그만 남기고 실행 결과는 바꾸지 않는다. Learner Lab은 역할을 만들 수 없고 LabRole만 쓰므로(PLAN 12절) 권한은 정하지 않고 확인만 한다: 8단계에서 LabRole이 그 버킷에 `GetObject`·`PutObject`·`ListBucket`·`DeleteObject`를 할 수 있는지 본다. 권한을 `reservations/*`로 좁힐 수 없으므로, 원본을 지우지 않는 것은 코드(지우는 것은 `reservations/`의 자리 파일뿐)가 지킨다. `raw/` 밖이라 원본 목록과 S3 `raw/` 이벤트에 걸리지 않는다. Lambda가 시간 초과로 죽으면 자리 파일이 남을 수 있지만 그 분에만 영향이 있다(S3 수명 주기 규칙으로 지우면 된다).

**collection_runs**: 수집 함수는 DB에 닿지 않으므로 load-to-rds가 쓴다. `source`는 데이터를 만든 수집 함수 이름이라 `/api/meta/freshness`의 '마지막 성공'은 적재까지 끝난 시각이다. 상태(V7):

| status | 언제 |
| --- | --- |
| `success` | 데이터를 넣었고 문제 없음. 예상된 건너뛰기(`notFinished`·`notEpl`·`alreadyStarted`·`notScheduled`·`incompleteLineup`·`noXg`·`olderThanStored`, football-data의 `unknownTeam`)와 매핑 품질 경고(`unmappedStarters`·`linkConflicts`·`noFplStarters`·`noSquad`)만 있어도 success다 |
| `partial` | 원본 묶음의 `run.status`가 `failed`인데 일부 넣음, `run.status`가 `partial`(수집 함수가 일부만 못 했다고 남김: collect-match-stats의 늦은 재수집 실패, collect-news의 피드 일부 실패·요약 못 함. 넣은 것이 없어도 partial이고 error는 `collector run partial: <run.problem>`), 예상 밖 이유로 건너뛴 행(`matchNotFound`, `unknownPlayer`, 아래 '적재 결과 모양' 표의 값 등), 또는 데이터가 빠진 `warnings`(매핑 품질 경고를 뺀 나머지: 선발 한 명·통계·라인업 한 팀이 빠짐, `noRounds` 등)가 있음 |
| `failed` | 적재 실패(롤백), 또는 `run.status`가 `failed`인데 넣은 것이 없음(run만 담은 묶음 등) |

`error`에는 partial·failed의 한 줄 요약, `details`(jsonb)에는 `{key, skippedBy, warnings, collectorRun}`이 남는다. 수집 실행이 failed면 error에 그 이유만 적는다: `collector run failed: failed calls N, failed dates N, stopped by <API 오류 120자까지>, over time {이유: 건수}, backfill problems {이유: 건수}, backfill missing {실패를 만든 이유: 건수}`(빈 부분은 뺌, 이유 이름과 건수만이라 비밀값은 없다, 500자에서 자름, error 전체는 1000자). 모든 건너뜀 건수는 `details.collectorRun.skipped`, 백필 요약은 `details.collectorRun.backfill`에 있다. 적재 결과에도 같은 `status`가 들어가 `run_local.py`는 `failed`면 종료 코드 1로 끝난다. `/api/meta/freshness`는 `success`·`partial`로 끝난 마지막 실행을 '마지막으로 정상 확인한 시각'(`lastSuccessAt`, 0행 실행 포함)으로 보여 준다. `lastStatus`는 원본 종류(`details.key`)별 마지막 실행 중 가장 나쁜 상태다(collect-fpl은 `fpl-bootstrap`·`fpl-fixtures`, collect-football-data는 matches·standings).

적재 순서가 꼬여 조용히 비는 경우는 warnings로 남는다: API-Football 실제 선발의 그 경기·팀 FPL 선발 기록이 없음 `noFplStarters`, 공식 선발의 그 팀 스쿼드가 비어 있음 `noSquad`, 못 찾은 선발(players에 아직 없는 새 선수 포함) `unmappedStarters`, 짝 충돌 `linkConflicts`. 이 넷은 매핑 품질 경고(`load_to_rds/handler.py`의 `MAPPING_WARNINGS`)라 결과와 `details.warnings`에만 남고 status를 바꾸지 않는다. 철자가 다른 선수 한 명(Tuterov/Tutierov 등)이 그 팀의 모든 적재를 partial로 만들지 않게 하려는 것이다. 확인은 `details`로 한다.

**collection_runs에 남지 않는 실패 (한계)**: collection_runs는 load-to-rds가 원본을 적재할 때만 생긴다. 그래서 아래 경우는 행이 없거나 `running`으로 남고, `/api/meta/freshness`는 직전 실행을 그대로 보여 준다.

| 경우 | 남는 것 |
| --- | --- |
| 수집 함수가 예외로 끝남(키·`STORAGE` 없음, 잘못된 event, 같은 분의 두 번째 실행, 저장소 읽기·쓰기 실패, 코드 오류) | 원본이 없어 행 없음 |
| collect-fpl·collect-football-data·collect-football-data-uk가 시간 부족(`overTime`)이나 호출 실패(`failed`, HTTP 오류·연결·응답 형식)로 원본 일부를 못 받음 | 받은 원본만 적재된다(그 원본에는 `run`이 없어 success). 못 받은 원본 종류는 행 없음. collect-fpl은 fixtures만 받아도 그 적재가 success라 `lastSuccessAt`이 새로 보인다. bootstrap 실패는 FailedRuns 알람과 runbook 5절 확인으로 본다 |
| API-Football 수집이 하루 한도(`overQuota`)·실행 상한(`overLimit`)으로 아무것도 받지 못함 | 실패가 아니라 원본을 만들지 않아 행 없음(다음 실행이 이어 받는다) |
| collect-lineups에 새로 얻은 것이 없음 | 원본을 만들지 않아 행 없음(정상) |
| load-to-rds가 `runs.start` 전에 멈춤(잘못된 event·키, DB 연결 실패, V7 미적용) | 행 없음 |
| 예측 배치(predict_batch)가 실패함 | 행 없음(DB 사용자가 읽기 전용). predict 단계나 검사가 실패하면 원본도 없다. export 단계만 실패하면 예측 CSV 원본만 있고 적재 예약이 그것을 적재한다(`model-batch` success 1줄). ERROR 로그와 Errors 지표로 본다 |
| load-to-rds가 적재 중 Lambda 시간 초과·강제 종료 | `running` 행이 끝나지 않고 남음(`lastStatus`·`lastRunAt`에 나오지 않음) |
| load-to-rds가 적재 중 네트워크 끊김(TCP는 붙어 있는데 응답이 안 옴) | 소켓 대기(`statement_timeout` + 10초) 뒤 원래 오류(시간 초과)로 실패하고 로그에 먼저 남는다. 끊긴 연결로는 실패를 기록할 수 없어 `running` 행이 남는다. 서버 쪽 세션은 트랜잭션 안에서 30초 동안 아무것도 오지 않으면 끝나 잠금이 풀린다 |

8-a에서는 알람 두 개를 둔다(`infra/aws/app.yaml`).

- `epl-lambda-errors`: **우리 함수 8개**의 Lambda `Errors`(예외·시간 초과) 합을 보는 수식 알람. 11-18까지는 계정 전체 지표라 같은 Learner Lab 계정의 다른 Lambda 오류에도 울렸다. 수식은 지표 10개까지라 12-1에 더한 `collect_player_info`는 `epl-lambda-errors-2`가 본다
- `epl-failed-runs`: 모든 함수 로그 그룹의 ERROR 줄을 세는 `EplPreMatch/FailedRuns`(수집 실행 `failed`, 적재 묶음의 적재 예외)

 대응은 `infra/runbook.md` 5절. 그 밖(아무것도 받지 못했지만 실패가 아닌 실행)은 `lastSuccessAt`이 오래되는 것으로 드러난다.

| 원본 source | 수집 함수 (collection_runs.source) | 적재 대상 |
| --- | --- | --- |
| `football-data-matches` | collect-football-data | matches |
| `football-data-standings` | collect-football-data | standings (TOTAL 표) |
| `fpl-bootstrap` | collect-fpl | players (팀은 `teams.fpl_id`로 매핑, aliases는 그대로) |
| `fpl-fixtures` | collect-fpl | `matches.fpl_fixture_id`만 (시즌 안의 홈·원정 팀 쌍으로 매칭) |
| `fpl-best-xi` | collect-fpl-history | best_xi_rounds·best_xi_players (V17, 12-05). 새 라운드만 넣고 고치지 않는다(아래 '베스트 11·선수 평점') |
| `fpl-history` | collect-fpl-history | player_match_stats (끝난 경기만, 출전 0분은 저장 안 함) |
| `football-data-uk-e0` (.csv) | collect-football-data-uk | `matches.home_xg`, `away_xg`, `xg_source`만 (팀 이름은 `teams.fduk_name`, 배당은 원본에만) |
| `football-data-uk-history` | collect-football-data-uk (`{"mode": "history"}`) | fduk_results(V8): 2011/12~2025/26 결과. 15시즌 CSV를 JSON 묶음 하나에 담는다(아래 'Elo 기준선') |
| `api-football-fixtures` | collect-match-stats | `matches.apifootball_fixture_id`, match_stats(팀별 통계 원본), lineups(kind=actual), `players.apifootball_id`, 12-05부터 match_player_ratings(V17 선수 평점) |
| `api-football-lineups` | collect-lineups | `matches.apifootball_fixture_id`, lineups(kind=official), `players.apifootball_id` (시작 전 원본만. actual과 따로 둔다) |
| `football-data-teams` | collect-player-info (`fd-squads`) | players.footballdata_id·fd_birth_date·nationality, 이어서 사전 → name_ko·nationality_ko (12-1, 아래 '선수 정보') |
| `api-football-squads` | collect-player-info (`af-squads`) | players.apifootball_id·apifootball_match·shirt_number (12-1) |
| `wikidata-careers` | collect-player-info (`wikidata`) | players.wikidata_id·wikidata_birth_date·wikidata_label_ko, player_careers (V16) |
| `wiki-transfers` | collect-player-info (`wiki-transfers`) | transfers (V15) |
| `news` | collect-news | news_articles (V1): 새 기사 insert, 같은 기사는 team_ids만 바꾸고 한국어 제목·요약은 비었을 때만 채운다. 사진 주소(V10 `thumbnail_url`)는 새 값이면 바꾸고 null이면 그대로, `click_count`는 건드리지 않는다. 지우지 않고 계속 보관한다(11-26, 아래 '뉴스 수집') |
| `model-predictions` (.csv) | model-batch (팀원 모델 배치, 업로드 도구가 올림) | prediction_history(모든 계산), predictions(`xg-poisson-v1` 표시 행). 경기는 시즌 + 홈·원정 API-Football 팀 ID로 찾는다(아래 '팀원 모델 결과') |
| `model-ratings` · `model-simulation` · `model-performance` | model-batch | model_results(종류·모델·계산 시각마다 JSON 한 행). 팀원 팀 객체 `{apifootballId, name}`을 `teams.apifootball_id`로 찾아 우리 팀 요약으로 바꾸고, `fixtureId` 옆에 우리 `matchId`를 붙인다 |

**적재 결과 모양 (모든 source 같음)**: `{source, key, collector, runId, upserted, skipped, skippedBy, warnings, ...source별 정보}`. `skippedBy`는 DB에 넣지 않은 입력 단위(API-Football은 경기, FPL bootstrap은 선수, history는 선수×경기, CSV는 줄, football-data는 경기·순위 행)의 이유별 건수이고 `skipped`는 그 합이다. `warnings`는 넣었지만 일부가 빠진 것(선발 한 명, 통계, 라인업 한 팀)의 이유별 건수다. 키가 없거나 타입이 다른 원본은 지금처럼 파일 전체가 실패하고, 키·타입은 맞는데 값이 이상한 행은 그 행만 건너뛴다(모든 행을 건너뛰면 실패).

| source | 그 행만 건너뛰는 값 (skippedBy / warnings) |
| --- | --- |
| football-data | status 빈 값 `noStatus`, form에 W·D·L 밖 글자 `badForm` |
| fpl-bootstrap | 모르는 element_type `unknownElementType`, status `unknownStatus`, 출전 가능성 `badChance` |
| fpl-history | element-summary에 그 라운드 항목이 없음 `noRoundInSummary` |
| football-data-uk-e0 | 쉼표만 있는 줄 `blankLine`, 날짜 `badDate`, 빈 팀 이름 `noTeamName`, xG가 숫자 아님 `badXg` |
| football-data-uk-history | 쉼표만 있는 줄 `blankLine`(예상된 건너뛰기). 그 밖의 이상한 값은 행을 건너뛰지 않고 묶음 전체가 실패한다(시즌 하나가 틀리면 Elo가 틀리므로) |
| api-football-* | warnings: 선발 pos 없음 `noPosition`·모르는 값 `unknownPosition`(그 선수만 뺌), grid 형식 `badGrid`(grid만 null), 경기에 없는 팀의 라인업 `lineupTeamNotInMatch`. 실제 선발 원본에서 빠진 부분은 쓰지 않고 저장된 값을 둔다(수집 쪽 '다 온 응답'과 같은 기준): 두 팀 통계가 다 없거나 빈 배열 `noStatistics`, 한 팀만 `incompleteStatistics`, 선발(`startXI`)이 11명이 아닌 팀 `incompleteTeamLineup`, 라인업이 없는 팀 `noTeamLineup`. 그래서 다시 받은 응답이 더 나빠도(`fetchedAt`이 더 새로워도) 좋은 값을 덮지 않는다. 선수 평점(12-05)의 이상한 값은 warnings가 아니라 결과의 `ratingCheck`에 남고 status를 바꾸지 않는다. 평점 쓰기 실패만 warnings `ratingsFailed`(partial) |
| fpl-best-xi | 그 라운드만 건너뛴다(partial. DB 상태 때문인 `unknownPlayer`·`unknownTeam`만 다음 누적 묶음 적재 때 다시 시도되고, 원본 내용 때문인 나머지 셋은 수집이 같은 내용을 옮기므로 다음 묶음에서도 같다): 라운드 번호 `badRound`, finished·data_checked가 아님 `notChecked`, 11명·자리·포지션·포메이션(GKP 1·DEF 3~5·MID 2~5·FWD 1~3)이 이상함 `badTeam`, 12명 중 players에 없는 선수 `unknownPlayer`, 모르는 FPL 팀 `unknownTeam`. 이미 저장된 라운드는 `alreadyStored`(예상된 건너뛰기, 값이 달라도 그대로) |
| fpl-history | warnings: live가 비어 받은 라운드가 없음 `noRounds` |
| model-predictions | 킥오프 뒤에 계산한 줄 `afterKickoff`(예상된 건너뛰기, 이력에도 쓰지 않음). warnings: CSV 킥오프가 DB와 다름 `kickoffDiffers`, `matches.apifootball_fixture_id`가 CSV `fixture_id`와 다름 `fixtureIdMismatch`(둘 다 partial, 적재는 함). 팀 ID를 모름·경기가 없음·같은 쌍이 둘·같은 계산에 다른 값이면 파일 전체가 실패한다 |
| model-ratings·simulation·performance | warnings: `fixtureId`로 경기를 못 찾음 `unknownFixture`·이력이 두 경기를 가리킴 `ambiguousFixture`(모두 partial, `matchId`는 null). 결과의 `teams`는 우리 팀 요약으로 바꾼 팀 객체 수다(파일 형식이 응답 형식과 늘 달라 바꾸는 것이 정상이라 경고가 아니다). `modelVersion`이 없거나 모름, 팀 객체에 정수 `apifootballId`가 없음, 그 ID가 `teams.apifootball_id`에 없음, simulation `titleTrend`가 `[{afterRound, items: [{team, p}]}]`가 아님, `matchId` 키가 있음이면 파일 전체가 실패한다 |

V4 마이그레이션 주석의 'xG 값은 3-2(football-data.co.uk)·3-3(API-Football) 수집에서 채운다'는 사실과 다르다. `matches.home_xg`·`away_xg`는 football-data.co.uk만 채우고, API-Football 통계의 `expected_goals`는 match_stats 원본에만 있다(적용된 마이그레이션이라 주석은 고치지 않는다).

**API-Football 선발 매핑**: 저장된 `players.apifootball_id`가 있으면 그것을 쓴다. 없으면 후보 안에서 이름(악센트·대소문자 무시: 전체 → 성 → 마지막 단어 → 겹치는 단어) → 포지션으로 짝을 짓는다.

- 실제 선발(actual): 후보는 그 경기·그 팀의 FPL 선발(`player_match_stats.started`)이다. 남은 후보가 하나씩이면 그 둘도 짝을 짓는다.
- 공식 선발(official): 경기 전이라 FPL 기록이 없으므로, 후보는 그 팀 지금 소속 선수(`players.team_id`, status `u`·`n` 제외)다. 후보가 많아 더 엄격하게 매핑한다.
  - 포지션이 맞지 않는 후보는 뺀다(골키퍼↔필드 등). 여러 단어 전체 이름이 그대로 같은 후보는 빼지 않는다.
  - 마지막 단어·겹치는 단어 단계는 포지션이 같아야 한다.
  - 남은 한 쌍 규칙은 쓰지 않는다.
  - 1~10라운드 실제 선발 2,200명으로 확인했다(3-3b, 저장된 짝 없이 매핑): 맞음 2,184, 틀림 0, 못 찾음 16. 못 찾은 16명 가운데 6명은 이적·u 선수, 10명은 철자 차이(Tuterov/Tutierov 등)였다.

짝은 단계가 있다(리뷰 반영 ②, ② 보완). **strong**은 셋 중 하나다.

- 여러 단어 전체 이름이 그대로 같음(`Martin Ødegaard`, web_name `B.Fernandes` ↔ `B. Fernandes`). 포지션은 보지 않는다.
- 한 단어 이름이 web_name과 같고(`Gabriel`, `Rodri`) 포지션도 같음. COMPATIBLE(M↔DEF 등)로는 부족하다. 다른 단서가 없어서다.
- 성 일치 + 포지션이 COMPATIBLE(풀백·윙백 DEF↔MID 등) + API 이름의 첫 글자가 FPL `first_name` 첫 글자와 같음. 이니셜(`D. Henderson`)이든 다 적힌 이름(`Dean Henderson`)이든 같다. 성 한 단어뿐인 API 이름은 첫 글자를 볼 수 없어 포지션만 본다.

**weak** = 그 밖의 이름 일치(한 단어 이름인데 포지션이 다름, 성 일치인데 포지션·첫 글자가 다름, 마지막 단어, 겹치는 단어), **leftover** = 남은 한 쌍(actual만). `players.apifootball_id`에는 strong만 저장한다(라인업 적재). weak·leftover는 그 라인업에만 쓰고 다음 적재에서 다시 찾는다. 12-1부터 API-Football 팀 명단 적재(아래 '선수 정보')는 weak도 나이 ±1·포지션이 같을 때 저장한다(결정 ①). 성만 같고 이름 첫 글자와 포지션이 둘 다 다르면(D. Henderson GK ↔ Jordan Henderson MID) 어느 단계에서도 짝이 아니다. 같은 선수에 다른 API 선수가 strong으로 붙는 충돌은 저장하지 않고 `conflicts`로 돌려준다. 못 찾은 선발은 `player_id` null로 남기고 `unmapped`로 돌려준다(줄·순서·grid는 남는다). 적재 결과의 `lineupCheck`에 매핑률과 단계별 수 `byStage: {saved, strong, weak, leftover}`가 나온다(actual은 단계마다 FPL 선발과의 일치 수 `agreeWithFpl`도). saved는 적재 전 저장된 짝과 이번 적재 앞 경기에서 strong으로 저장한 짝이다.

라인업 `players`는 backend `Lineup.Slot` 형식 `{player_id, line, order, badge, grid}`에 매핑 흔적 `{apifootball_id, apifootball_name, mapped_by}`를 더한 것이다. `grid`는 API-Football 경기장 위치 `"행:열"` 그대로다(행 1 = 골키퍼, 열 1 = 그 팀의 왼쪽). `mapped_by`는 그 적재에서 짝을 찾은 단계(`saved`·`strong`·`weak`·`leftover`, 못 찾았으면 null)라, 처음 strong으로 찾은 선수는 다시 적재하면 `saved`가 된다. 매핑에 실패한 자리도 API 선수 이름·ID가 남는다. backend는 모르는 키를 무시한다(3-3b). `badge`는 이 적재가 정하는 값(지금은 null)이고 이전 값을 이어받지 않는다. 다시 적재해도 `hit_count`는 지우지 않는다.

오래된 원본이 새 데이터를 덮지 않게 match_stats·lineups는 기준 시각(묶음의 경기별 `fetchedAt`, 없으면 원본 키의 저장 시각)이 저장된 `fetched_at`보다 새롭거나 같을 때만 덮는다(`lineups.fetched_at`은 V7, NULL인 예전 행은 덮는다). 통계·라인업이 모두 막힌 경기는 `skippedBy.olderThanStored`(예상된 건너뛰기), 막힌 쓰기 수는 결과의 `stale: {stats, lineups}`에 나온다. `matches.apifootball_fixture_id`는 막지 않는다.

**경기별 선수 기록 나누기**: FPL live는 라운드 합계라, 그 라운드에 경기가 둘이거나(더블 게임위크) 지금 소속 팀이 그 경기 팀이 아니면(이적. 합류일이 킥오프보다 늦은 경우 포함) 경기 하나에 붙일 수 없다. 이런 선수만 `collect_fpl_history`가 element-summary를 받아 두고, load-to-rds는 그 경기별 기록과 그때 소속(`was_home`)을 쓴다. 판단 규칙은 `common/fpl.py` 하나를 수집·적재가 같이 쓴다.

## 선수 정보 (12-1)

intent `docs/intent/stage-player-info.md`, 응답은 `docs/api/conventions.md` '선수 정보', 배포·첫 실행은 `infra/runbook.md` 1-i.

**수집** `collect_player_info` (VPC 밖, 예약 동시성 1, event의 `mode` 필수):

| 모드 | 받는 것 | 원본 | 언제 |
| --- | --- | --- | --- |
| `fd-squads` | football-data 대회 팀 명단 1회(이름·생년월일·국적) | `football-data-teams` (응답 그대로) | session-start마다 |
| `af-squads` | API-Football 팀 명단 팀마다 1회(`teams`로 고름). 한 실행 최대 20회, 응답의 남은 하루 호출이 30 이하면 멈추고 `partial`(`skipped.keepRemaining`) | `api-football-squads` | 수동만 |
| `wiki-transfers` | 위키백과 이적 문서(`action=parse`, wikitext·revid) 창마다 1회, 응답 5MB·30초까지. `windows`가 없으면 이적 시장 기간(`common/transfer_windows.py`, 여는 날 ~ 마감 + 7일)에만, 그날 `run.status` success 원본이 없을 때만(실패한 실행 뒤에는 다음 예약이 다시 받는다) | `wiki-transfers` | 예약 2시간마다·session-start, 수동(`windows`) |
| `wikidata` | 위키데이터 SPARQL 팀마다 1회(출생 1980 이후, 한국어 라벨, deprecated 뺌), 호출당 90초·10MB까지 | `wikidata-careers` (SPARQL JSON 글자 그대로) | 수동만 |

위키백과·위키데이터 User-Agent는 프로젝트 이름 + 저장소 주소(이메일 없음, `common/wiki.py`). 우리 팀 ↔ 위키 문서 제목은 `common/teams.WIKIPEDIA_TITLES`.

**적재** (적재 순서: fpl-bootstrap → … → football-data-teams → api-football-squads → wikidata-careers → wiki-transfers):
- `football-data-teams`(스냅숏, `load_to_rds/player_info.py`): 팀 안 1:1 이름 매칭(`load_to_rds/player_match.py`: 정확 → 악센트(순서 바뀐 이름 포함) → 성만(같은 생년월일, 1월 1일 아님) → 생년월일 단독(양쪽 모두 하나뿐)). 저장된 `footballdata_id`를 먼저 쓴다. `nationality`·`fd_birth_date`. 이어서 한글 사전(`common/names_ko.json`, 키 `fpl_code`)을 모든 선수에 옮긴다(`name_ko`·`nationality_ko`, 사전에 없으면 NULL)
- `api-football-squads`(증분): 공식 선발 매핑(`match_starters`, squad=True). **strong은 저장, weak는 나이 ±1(API age ↔ FPL·football-data 생년월일)과 포지션이 같을 때만 저장**(`apifootball_match` = `squad-strong`·`squad-weak`). 빈 칸만 채운다. 등번호는 짝이 있고 지금 팀 명단일 때만(FPL 적재는 팀이 바뀐 선수의 등번호를 비운다)
- `wikidata-careers`(증분, `load_to_rds/wikidata_careers.py`): 이름(정확·악센트) + 위키데이터 생년월일(일)이 FPL 또는 football-data와 같을 때만 짝(그 구단 결과 안에서는 성만 + 생년월일도). `wikidata_id`·`wikidata_birth_date`·`wikidata_label_ko`(대조용). 경력은 국가대표·여자 팀을 빼고 유스·임대 표시. 끝 날짜는 정밀도 기간의 마지막 날로 견주어, 시작보다 앞설 때만 버리고(`badEnd`) 같은 해·같은 달이면 `ends_on`을 시작 날짜로 올린다(`endRaised`). (선수, 문장 id) UPSERT, 사라진 문장은 `removed_at`
- `wiki-transfers`(증분, `load_to_rds/wiki_transfers.py`): Player·Moving from·Moving to 열이 있는 표가 정해진 두 모양(이적·임대)이 아니면 파일 전체 실패, 날짜·이름 없는 행과 colspan이 20을 넘는 행은 `badRow`(partial), 우리 팀이 안 낀 행은 `notOurTeams`(예상), 칸의 모르는 틀은 `unknownTemplate`(partial). 선수 짝은 받은 팀 안 정확 → 악센트 → 성만(FPL 합류일 = 이적 날짜), 다음 보낸 팀 안 정확·악센트, 못 찾으면 전체 정확·악센트. (창, row_key) UPSERT, 사라진 행은 `removed_at`(그 창에서 우리 팀 행이 0개면 찍지 않고 `emptyPage`, partial), 오래된 원본은 창 단위로 건너뜀
- 매칭 실패 목록 `unmatched`(최대 200)·단계별 수 `matchStages`·생년월일 충돌 `birthDateConflicts` 등은 결과와 `collection_runs.details`에 남는다. `unmatchedPlayers`·`weakRejected`·`birthDateConflicts`는 매핑 품질 경고라 status를 바꾸지 않는다

**보일 생년월일**은 backend `PlayerInfo`가 출처별 값(FPL·football-data·위키데이터)에서 고른다(conventions '생년월일').

**로컬 확인** (외부 호출 없음): `scripts\research_to_raw.py`가 12-1 조사 원본(`data/research/`)을 수집 형식으로 `data/raw/`에 옮기고, `run_local.py load_to_rds --set source=<원본>`으로 로컬 DB에 적재한다. 검수 도구: `scripts\names_review_list.py`(주요 100명), `scripts\names_ko_vs_wikidata.py`(사전 ↔ 위키데이터 한국어 라벨).

## 베스트 11·선수 평점 (12-05)

intent `docs/intent/stage-best-xi-ratings.md`, 응답은 `docs/api/conventions.md` '베스트 11과 선수 평점', 배포·첫 실행은 `infra/runbook.md` 1-j.

**베스트 11 수집** (`collect_fpl_history`의 첫 단계, 라운드 기록 수집 앞. 새 함수·예약이 없다)
- 후보: 가장 최근 `fpl-bootstrap` 원본 `events[]`에서 `finished`이고 `data_checked`인 라운드(`common/fpl.checked_rounds`). 시즌은 라운드 마감일로 정한다(`season_of_events`)
- 이미 받은 라운드: 가장 최근 `fpl-best-xi` 원본 하나만 읽는다. 묶음이 누적 스냅숏이라 거기에 지금까지 받은 라운드가 다 있다. 시즌이 다르면 빈 것으로 본다
- 남은 라운드를 오래된 순으로 `/api/dream-team/{event}/`, 한 실행 최대 20회(`MAX_BEST_XI_CALLS`), 1.5초 간격(라운드 기록 수집과 같이 센다). 할 일이 없으면 자리 잡기·호출·원본 저장이 모두 0이다(평소 4시간 예약 대부분)
- 응답 확인(`dream_team_problem`): 11명, element가 서로 다름, 자리 1~11이 한 번씩, 정수 점수, `top_player {id, points}`, 12명이 bootstrap에 있음. 다르면(빈 `team` 포함) `run.failed`에 남기고 묶음에 넣지 않는다(다음 실행이 다시 부른다, 아래 재시도 상한)
- 재시도 상한: 라운드별 실패 횟수(호출 실패·모양이 다른 응답, 시간 부족·호출 수 초과는 세지 않음)를 묶음 `failedRounds {"N": {attempts, error}}`에 옮겨 적고, 받은 라운드는 지운다. 3번(`MAX_BEST_XI_ATTEMPTS`, pending `MAX_ATTEMPTS`와 같다) 실패한 라운드는 더 부르지 않는다: 결과 `gaveUp`과 WARNING 한 줄만이고 함수 `status`는 바꾸지 않는다(끝내 실패하는 라운드가 4시간마다 알람을 울리지 않게. 세 번째 실패 실행까지는 지금처럼 failed·ERROR). 손으로 한 번 더: event `{"bestXiRetry": [N]}`(결과 `retried`, 또 실패하면 계속 포기, runbook 1-j 5). 시즌이 바뀌면 기록도 없는 것으로 본다
- 스냅숏: 12명(11명 + top)의 `element_type`·`code`는 bootstrap에서, 팀은 그 라운드 FPL fixtures의 `stats.bps` 홈/원정 선수 목록에서 읽는다(`teams_by_round`, 그 라운드 당시 팀). 거기 없으면 bootstrap의 지금 팀이고 `teamFrom: "bootstrap"`으로 표시한다(결과 `teamFromBootstrap` 수)
- 원본 `fpl-best-xi`: `{season, previousKey, bootstrapKey, fixturesKey, newRounds, rounds: {"N": {event, dreamTeam, elements, fetchedAt}}, failedRounds, run}`. 부를 라운드가 있을 때만 저장한다(포기한 라운드만 남았으면 저장하지 않는다). 앞 묶음의 라운드는 그대로 옮긴다
- 결과 `bestXi {status, key, newRounds, alreadySaved, calls, failed, skipped, gaveUp, retried, teamFromBootstrap}`(단계가 예외로 멈췄으면 `error`도). 베스트 11과 라운드 기록 중 하나라도 호출 실패·시간 부족이면 함수 `status`가 failed(ERROR 한 줄)다. 403은 그 라운드만 빠지고 다음 실행이 다시 부른다. 상한(`skipped.roundsOverLimit`)은 실패가 아니다. 베스트 11 단계의 예외(앞 원본을 못 읽음, 저장 실패 등)는 잡아서 `bestXi.status` failed·`error`와 ERROR 한 줄로 남기고 라운드 기록 수집은 그대로 한다

**베스트 11 적재** (`load_to_rds/best_xi.py`, 스냅숏 source라 가장 새 묶음 하나만)
- 시즌은 묶음의 `season`(수집이 '같은 시즌'을 판단한 값)이다. 2000~2100 정수가 아니면 원본 전체가 ParseError
- 라운드마다 `INSERT INTO best_xi_rounds ... ON CONFLICT DO NOTHING RETURNING round`. 새로 들어간 라운드만 11명을 넣는다. 이미 있으면 `alreadyStored`로 세고 값이 달라도 바꾸지 않는다. 두 표에는 UPDATE 문이 없고 `epl_loader`에도 UPDATE 권한이 없다(`infra/sql/loader-role.sql`)
- 넣지 않는 라운드는 위 '그 행만 건너뛰는 값' 표의 `fpl-best-xi` 행. `unknownPlayer`·`unknownTeam`(DB 상태)만 다음 누적 묶음을 적재할 때(새 확정 라운드가 생겨 새 묶음이 저장될 때) 다시 시도된다. 기다리지 않으려면 선수·팀을 적재한 뒤 `{"source": "fpl-best-xi"}`. `badRound`·`notChecked`·`badTeam`은 원본 내용이라 다음 묶음에서도 같다
- 결과 `upserted` = 새로 넣은 라운드 수, `details.bestXiRounds {new: [라운드], alreadyStored: 수, skipped: {라운드: 이유}}`

**선수 평점** (`load_to_rds/player_ratings.py`, `api-football-fixtures` 적재 안에서)
- `players[].statistics[0].games`의 `minutes`·`rating`. 뛴 선수(`minutes` 1 이상)만 `match_player_ratings`에 한 행이다. 선수 짝(`players.apifootball_id`)은 저장하지 않고 읽을 때 잇는다(팀 명단 적재로 짝이 나중에 생겨도 다시 적재 없이 붙는다)
- 값: null → NULL, 숫자 문자열 → 소수 둘째 자리 반올림, `"0"` → NULL(`zeroRating`. 8라운드쯤부터 미출전 교체가 `"0"`·`minutes 0`으로 오지만 그들은 뛰지 않아 행이 없다. 뛴 선수의 `"0"`은 로컬 원본 100경기에 1건), 숫자가 아님·0 미만·10 초과(반올림하면 0인 아주 작은 값도) → NULL(`badRating`, WARNING 로그 한 줄. 범위는 반올림 전에 본다). `minutes`가 없는데 평점이 있으면 행을 만들지 않는다(`issues.ratingWithoutMinutes`)
- 뛴 선수 가운데 DB 열에 넣을 수 없는 항목은 그 항목만 뺀다(`issues.outOfRange`): 선수 id 1~2^31-1 밖, `minutes` 32767 초과, 100자로 자른 이름에 NUL이나 UTF-8로 바꿀 수 없는 문자. 미출전 항목은 행이 아니라 보지 않는다(로컬 원본에 미출전 선수 id 0 항목이 1건 있다)
- 팀 단위: 그 팀에 뛴 선수가 11명 이상이고(아니면 `issues.incompleteTeam`) 평점이 있는 선수도 11명 이상일 때만 쓴다(아니면 `issues.fewRatings`). 통계·라인업처럼 덜 채워진 응답은 저장된 값을 덮지 않는다(로컬 원본 100경기 192팀은 모두 평점 있는 선수가 13명 이상이라 빠지는 팀이 없다). `players[]`가 비면 쓰지 않고 저장된 값을 둔다(`issues.noPlayers`, 늦은 재수집이 채운다)
- 덮어쓰기: 같은 (경기, 선수)는 기준 시각(match_stats·lineups와 같은 경기별 `fetchedAt`)이 저장된 값보다 새롭거나 같을 때만 덮는다(아니면 `stale`). 새 원본에서 빠진 선수 행은 표에 남지만(DELETE 없음) 뷰 `current_match_player_ratings`(경기·팀별 가장 새 원본의 행만)가 숨긴다. 읽는 쪽(backend `RatingQuery`)은 뷰만 쓴다
- SAVEPOINT 안에서 쓰고 짝 수(`paired`)도 그 안에서 센다: 평점 쓰기 오류(예: V17 전 배포라 표가 없음, CHECK 위반)는 평점만 되돌리고 통계·라인업은 그대로 넣는다. 그때만 warnings `ratingsFailed`(partial)와 `details.ratingsError`
- 결과와 `details.ratingCheck`: `{teams, rows, rated, nullRating, zeroRating, badRating, notPlayed, paired, unpaired, stale, issues}`. `rows` = `rated` + `nullRating`이고 `nullRating`은 `zeroRating`·`badRating`을 포함한다. `paired`는 쓴 시점의 짝 수다(뒤에 팀 명단 적재로 짝이 늘 수 있다). `issues`(이상한 선수 항목 `badPlayerEntry`, `ratingWithoutMinutes`, 같은 선수 두 번 `duplicatePlayer`, `noPlayers`, 한 팀의 선수 목록이 없음 `noTeam`(그 팀은 저장된 값을 둔다), DB 열 범위 밖 `outOfRange`, 뛴 선수 11명 미만 `incompleteTeam`·평점 있는 선수 11명 미만 `fewRatings`(두 경우 모두 그 팀은 저장된 값을 둔다), 경기에 없는 팀 `teamNotInMatch`)는 status를 바꾸지 않는다(화면용 보조 값이 경기 통계 적재를 partial로 만들지 않게)
- `api-football-lineups`(경기 전 원본)는 평점을 쓰지 않는다

**평점 백필 `{"mode": "ratings"}`** (`load_to_rds/ratings_backfill.py`, 수동. 배포 때 한 번)
- 저장된 `api-football-fixtures` 원본 전부를 오래된 것부터 읽어 평점 표만 쓴다. 경기는 읽기만 해서 찾는다: `matches.apifootball_fixture_id`·match_stats·lineups·`players.apifootball_id`를 바꾸지 않고 예상 선발 재계산도 돌지 않는다. 쓰기 규칙이 평소와 같아 다시 돌려도 결과가 같다
- 원본마다 자기 트랜잭션 + 적재 잠금. 읽을 수 없는 원본은 건너뛰고 `badKeys`로 알린다(partial). 남은 시간이 120초보다 적으면(pending과 같다) 멈추고 `next`(예: `{"mode": "ratings", "after": "<마지막 키>"}`)를 돌려준다. 그 event로 이어 한다
- `collection_runs`에 실행 한 행(source `load-ratings`). details에 `key`·`skippedBy`를 넣지 않아 pending의 '완료' 판정·noFplStarters 다시 적재·예상 선발 입력 판정에 영향이 없다. `/api/meta/freshness`의 `oldestSuccessAt` 계산에서는 빠진다(한 번만 도는 실행이라)

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set mode=ratings
```

## 환경변수

| 이름 | 쓰는 함수 | 설명 |
| --- | --- | --- |
| `FOOTBALL_DATA_TOKEN` | collect_football_data | football-data.org 키 (`X-Auth-Token`). FPL·football-data.co.uk는 키가 없다 |
| `APIFOOTBALL_KEY` | collect_match_stats, collect_lineups, `tools/measure_lineup_timing.py` | API-Football 키 (`x-apisports-key`). 무료 플랜 하루 100회, UTC 00:00(한국 오전 9시) 초기화 |
| `SECRET_ID` | collect_football_data, collect_match_stats, collect_lineups, collect_news | 8-a Lambda: API 키를 담은 Secrets Manager 비밀 이름(`epl/api-keys`, JSON 키/값 `FOOTBALL_DATA_TOKEN`·`APIFOOTBALL_KEY`·7-1부터 `GEMINI_API_KEY`). 환경변수에 키가 있으면 그것이 먼저다(로컬 동작 그대로). 컨테이너마다 한 번 읽어 두고(실패는 담지 않음), 연결 2초·응답 4초·2번 시도로 제한한다. 오류에는 설정 이름·비밀 이름·AWS 오류 코드만 넣는다. botocore는 DEBUG 로그에 응답 본문(비밀값 포함)을 남기므로 Lambda 로그 레벨을 DEBUG로 올리지 않는다 |
| `GEMINI_API_KEY` | collect_news, `scripts/check_news_feeds.py` | Gemini 키(AI Studio 무료 티어, 결제를 연결하지 않은 프로젝트). `x-goog-api-key` 헤더로만 보내고 URL·로그·원본·결과에 남기지 않는다. 한도는 키가 아니라 프로젝트 단위다. 앞뒤 공백·줄바꿈·제어 문자가 든 값은 거부한다(모든 키 같음, 7-1 리뷰 M4: 그런 값은 http.client 오류 문장에 키 전체를 실었다) |
| `GEMINI_MODEL` | collect_news | 기본 `gemini-3.5-flash-lite`(11-25 확인: 2.5 계열은 새 사용자에게 404, 3.8-flash는 503). AWS는 `app.yaml`의 `GeminiModel`(`deploy-app.ps1 -GeminiModel`) |
| `NEWS_AI_BATCH_SIZE`, `NEWS_AI_MAX_REQUESTS`, `NEWS_AI_DAILY_REQUESTS`, `NEWS_AI_INTERVAL_SECONDS` | collect_news | 요청 1번의 기사 수 10(1..20), 한 실행 요청 상한 12(0..60), 최근 24시간 요청 상한 400(0..500), 요청 간격 5초(5..120). 범위도 무료 한도를 넘지 않게 둔다(7-1 리뷰 L6: 간격 5초 이상이면 분당 12번 이하, 하루 500 = RPD). gemini-3.5-flash-lite 무료 한도 RPM 15·TPM 250K·RPD 500(11-25 AI Studio)에서: 400 = RPD의 80%, 5초 = 60/RPM + 1, 12 × 10건 = 첫 실행의 72시간치(11-25 확인 109건) |
| `DB_URL`, `DB_USER`, `DB_PASSWORD` | load_to_rds | `DB_URL`은 `jdbc:postgresql://host:port/db`, 비우면 `localhost:5432/epl` |
| `DB_SSLMODE` | load_to_rds | DB 접속 TLS. `disable`(기본, 평문) 또는 `verify-full`(서버 인증서·호스트 이름 확인, TLS 1.2 이상). 다른 값은 오류. `DB_URL`이 TLS를 말하면(`sslmode=`, `ssl=true`) 이 값과 같아야 하고, `verify-full`이면 `DB_URL`에도 `sslmode=verify-full`이 있어야 한다(아래 'DB 접속') |
| `DB_SSLROOTCERT` | load_to_rds | `verify-full`일 때 CA 묶음 파일 경로. 비우면 시스템 신뢰 저장소. RDS는 `global-bundle.pem`을 zip에 넣고 그 경로를 준다(8단계). `disable`인데 주면 오류 |
| `DB_CONNECT_TIMEOUT_SECONDS` | load_to_rds | TCP 접속 시간 제한, 기본 10 (1..60) |
| `DB_STATEMENT_TIMEOUT_SECONDS` | load_to_rds | SQL 한 문장 시간 제한(서버 `statement_timeout`), 기본 60 (1..600) |
| `STORAGE` | 공통 | `local`(기본) 또는 `s3`. Lambda 안(`AWS_LAMBDA_FUNCTION_NAME`이 있음)에서는 반드시 지정한다. 없으면 호출 전에 실패한다 |
| `LOCAL_DATA_DIR` | 공통 | `STORAGE=local`일 때 저장 위치, 기본은 리포 루트 `data/` |
| `S3_BUCKET` | 공통 | `STORAGE=s3`일 때 버킷 |

**DB 접속 (`common/db.py`)**

- TLS: 로컬 Docker DB는 TLS가 없으므로 기본값(`disable`)으로 평문 접속한다. `verify-full`은 서버가 TLS를 거절하면 평문으로 내려가지 않고 실패한다. 검증 없는 TLS(`require`)는 중간자를 막지 못해 두지 않는다. pg8000 기본값(서버가 되면 검증 없이 TLS)도 쓰지 않는다
- `DB_URL`과 어긋남: backend(Spring Boot, pgjdbc)와 lambdas가 같은 `DB_URL`을 읽으므로 둘의 TLS가 어긋나지 않게 접속 전에 확인한다(메시지에는 변수 이름만).
  - `DB_URL`이 TLS 모드를 말하면 `DB_SSLMODE`와 같아야 한다. pgjdbc 규칙대로 `sslmode=` 값, 또는 `sslmode`가 없을 때 `ssl=true`(대소문자 무시)나 값 없는 `ssl`은 verify-full로 본다. 그래서 `?ssl=true`만 넣고 `DB_SSLMODE`를 빠뜨려 lambdas만 평문이 되는 일을 막는다.
  - `DB_SSLMODE=verify-full`이면 `DB_URL`에도 `sslmode=verify-full`(또는 `ssl=true`)이 있어야 한다. 없으면 backend는 pgjdbc 기본값 prefer(검증 없는 TLS 또는 평문)로 붙기 때문이다. 8단계 RDS의 `DB_URL`은 `jdbc:postgresql://<RDS 주소>:5432/epl?sslmode=verify-full`이고, backend용 CA는 `sslrootcert=`로 따로 준다(backend 설정).
  - 로컬 기본값(`DB_SSLMODE` 없음, `DB_URL`에 TLS 설정 없음)은 그대로 평문이다.
- 시간 제한: TCP 접속은 `DB_CONNECT_TIMEOUT_SECONDS`, SQL 한 문장은 서버 `statement_timeout`(`DB_STATEMENT_TIMEOUT_SECONDS`)이 끊는다. 트랜잭션 안에서 30초 동안 문장이 오지 않으면 서버가 세션을 끝낸다(`idle_in_transaction_session_timeout`, `config.IDLE_IN_TRANSACTION_SECONDS`, 환경변수 없음). 적재의 문장 사이 공백은 1초 안팎이라 정상 적재는 끊기지 않고, 적재 Lambda가 트랜잭션 도중 죽으면 30초 안에 잠금이 풀려 다음 적재(비동기 재시도 포함)가 막히지 않는다. 클라이언트 소켓 대기는 `statement_timeout + 10초`(기본 70초)로, 네트워크가 끊겼을 때의 안전장치다
- 적재가 실패하면 원래 오류를 먼저 로그(`error`)에 남기고 롤백·실패 기록을 시도한다. 끊긴 연결이라 롤백·기록·닫기가 실패해도 경고만 남기고 원래 오류를 던진다.
- 접속 실패 메시지는 원인대로 나뉜다: 시간 초과(`DB_CONNECT_TIMEOUT_SECONDS`), 이름 풀이 실패·거절(`DB_URL`을 확인), 그 밖(오류 종류). 접속 제한은 주소 하나마다다: DB 이름이 주소 여럿으로 풀리면(IPv4·IPv6 등) 주소마다 기다린다. DNS 조회는 제한 밖이다: 표준 라이브러리의 이름 풀이(`getaddrinfo`)에는 시간 제한이 없고, 막으려면 스레드로 감싸거나(시간이 지나도 스레드는 남는다) 새 의존성(dnspython)이 필요해 두지 않았다. OS 설정을 따른다.
- **TLS 핸드셰이크와 인증은 접속 제한 밖이다.** pg8000 공개 API로는 접속 뒤 소켓 대기를 바꿀 수 없어, TCP 접속만 짧게 제한하고 그 뒤는 소켓 대기(기본 70초) 안에서 끝난다. TCP는 붙는데 답이 없는 서버면 10초가 아니라 약 70초 뒤 실패한다(Lambda 제한 시간이 더 짧으면 Lambda 시간 초과)

## 로컬 실행

처음 한 번 (리포 루트에서):

```powershell
py -3.13 -m venv lambdas\.venv
lambdas\.venv\Scripts\python.exe -m pip install -r lambdas\requirements-dev.txt
```

`run_local.py`는 리포 루트 `.env`를 읽어 환경변수로 넣는다(값은 출력하지 않는다).

**수집** (`collect_fpl`을 `collect_fpl_history`보다 먼저)

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_football_data --set season=2026
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_fpl
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_fpl_history
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_football_data_uk
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_match_stats
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_lineups
```

`collect_match_stats`는 event가 없으면 UTC 어제·오늘 날짜 조회로 끝난 EPL 경기를 찾고, 저장소에 아직 없는 경기만 경기 ID로 받는다(호출 사이 6.5초, 기본 최대 15회). 무료 플랜의 날짜 조회는 UTC 어제·오늘·내일만 되므로, 그보다 지난 7일 안의 경기는 아래 7일 백필이 받고, 더 지난 경기는 `--set fixtureIds=[1557465]`처럼 경기 ID로 받는다. 최대 호출 수는 `--set limit=5`. 끝나지 않은 경기는 저장하지 않는다.

- **다 온 경기만 '받음'**: 두 팀 통계와 두 팀 선발 11명씩이 다 와야 받은 것으로 친다. 모자란 응답도 원본에 넣고 `incomplete`에 빠진 것(`statistics`·`lineups`)을 적는다. 마지막으로 받은 지 1시간이 지나면 다시 받고(그 전에는 `incompleteWaiting`), 처음 포함 3번 받아도 모자라면 더 부르지 않는다(`incompleteGaveUp`). 경기별 호출이 실패한 경기(원본 `run.failed`)도 같은 규칙이다: 실패한 시각부터 1시간 뒤에 다시 부르고, 받은 것과 실패를 합쳐 3번이면 멈춘다. 응답은 받았지만 저장하지 않은 경기(빈 응답 `notFound`, 아직 끝나지 않은 경기 `notFinished`, 번호 추정의 확인 실패)도 원본의 `unsaved`에 남겨 같은 규칙으로 센다. 그래서 같은 ID는 한 실행에 한 번, 읽는 원본 범위(아래) 안에서 최대 3번 불린다. 하루 한도·키 오류처럼 실행 전체를 멈춘 실패(`stoppedRun`)는 그 경기 탓이 아니라 세지 않는다. 수동 `fixtureIds` 실행에도 같은 규칙이 걸린다(끝나지 않은 경기를 확인한 뒤 1시간 안에 다시 확인하면 부르지 않는다). 다시 받게 하려면 `--set refetch=true`. 다 왔는지는 저장된 응답으로 다시 계산하므로 예전 원본에도 같은 규칙이 적용된다.
- **킥오프 24시간 뒤 다시 받기** (팀원 요청 11-25): API-Football이 xG를 나중에 고치는 경우가 있어(11-07 아스널-헐·풀럼-뉴캐슬, 예측 차이 최대 0.3%p), 다 온 통계를 **킥오프 6시간 안에** 받았고 그 뒤로 다 온 응답이 없는 경기를 **킥오프 24시간~7일 사이에** 한 번 더 받는다. 날짜 조회로 찾은 경기와 백필(ID를 아는 경기, 세션이 꺼져 있던 날) 모두에 걸린다. 처음 받는 경기(날짜 조회·ID를 아는 경기·번호 추정, 7-1 리뷰 L2)를 먼저 부르고 남은 호출(`limit`·하루 호출 수)로 뒤에 부르므로, 모자라면 다음 실행으로 밀린다(`overLimit`, 실패 아님). 다시 받은 응답이 모자라면 먼저 받은 완전한 통계를 덮지 않게 저장하지 않는다(`unsaved`의 `lateIncomplete`, 결과 `skipped.lateIncomplete`). 먼저 받은 다 온 응답에 두 팀 xG(`expected_goals`)가 있었는데 다시 받은 응답에 없어도 저장하지 않는다(`lateNoXg`, 7-1 리뷰 L1: 통계 목록만 있고 xG가 빠진 응답이 xG를 지웠다). 늦은 시도(받기·실패·모자란 응답)는 2번까지, 1시간 간격이고, 그 뒤에는 먼저 받은 통계로 둔다. 늦은 재수집 호출만 실패한 실행은 이미 완전한 통계가 있으므로 `failed`가 아니라 `partial`이다(WARNING 로그, 알람 없음, 원본 `run.problem` = `late re-fetch failed: [ID] …`, collection_runs도 partial). 같은 실행의 다른 호출 실패·날짜 조회 실패·멈춤·시간 부족·백필 문제가 있으면 지금처럼 `failed`다. 다시 받아 저장한 경기는 결과와 원본의 `refetchedLate`. 적재는 지금처럼 `fetched_at`이 더 새 원본이 덮는다. `refetch=true` 수동 실행은 이 규칙과 상관없이 지금처럼 받는다. API-Football 호출은 경기당 최대 1회(실패하면 2회) 늘어 라운드 10경기면 +10회이고, 경기 다음날로 나뉜다.
- **읽는 원본 범위**: 기본 실행은 UTC 오늘부터 8일 전까지의 날짜 폴더(`raw/api-football-fixtures/{날짜}/`)만 읽는다. S3 전체 목록과 원본 전부를 매번 읽지 않기 위해서다. 7일 안의 경기는 날짜 조회·받기·실패·저장하지 않은 응답(`unsaved`)이 모두 이 폴더들에 있다('내일' 날짜 조회는 경기 전날 폴더라 7 + 1일). 백필은 같은 기간의 `api-football-lineups` 폴더도 읽는다. `fixtureIds`·`refetch`(옛 경기 수동 재수집)일 때만 전체를 읽는다. 받은 경기 목록 파일을 따로 두지 않는 것은 매번 덮어쓰는 객체가 원본 덮어쓰기 금지 규칙과 맞지 않고, 원본과 목록이 어긋날 수 있어서다.
- **7일 백필** (`backfill.py`, 기본으로 켜짐): 며칠 돌리지 못해도 놓친 경기를 채운다. 수집 함수는 DB에 닿지 않으므로 저장소만 본다.
  - 놓친 경기: 기간 폴더 안의 가장 최근 **2026 시즌** `football-data-matches` 원본(지난 시즌 원본은 건너뜀)에서 킥오프가 `[지금 - 7일, 지금 - 150분]`이고 연기·취소·중단·몰수가 아닌 경기. football-data 원본이 오래돼 아직 `TIMED`로 남은 경기도 넣는다. 원본이 24시간보다 오래되면 경고만 남기므로(`footballDataAgeHours`) 세션 시작 때는 `collect_football_data`를 먼저 돌린다. 8일 안에 football-data 원본이 없으면 백필을 하지 않고 실패다(`backfill.skipped: noFootballData`, `problems`에 `noFootballData`, 실행 `failed`). 백필이 꺼진 채 정상처럼 보이지 않게 하려는 것이다. `collect_football_data`를 먼저 돌리면 풀린다.
  - 시즌: `backfill.py`의 `SEASON`(2026)·`SEASON_FIRST_FIXTURE_ID`·`common/teams.py`는 시즌마다 고친다. 고치지 않으면 백필이 조용히 꺼지므로, 오늘이 `SEASON_LAST_DAY`(2027-06-30)보다 뒤이거나 가장 최근 2026 원본보다 나중에 받은 football-data 원본의 시즌이 2026보다 크면 백필하지 않고 실패다(`seasonChanged`, 실행 `failed`). 지난 시즌(2025) 원본은 상관없다.
  - 팀은 `common/teams.py`(football-data ID → API-Football ID)로 맞춘다. seed(`backend/.../seed/teams.csv`)와 같은지 테스트가 확인한다. 대응이 없는 팀이 나오면(시즌이 바뀌어 승격팀) `unknownTeam`으로 실패한다 → 두 곳을 함께 고친다.
  - 경기 ID 찾는 순서: ① 저장된 API-Football 원본(같은 기간 폴더의 `api-football-fixtures`·`api-football-lineups`: 받은 응답, 날짜 조회 요약, 최신 상태, 백필 기록 `estimates`)과 이번 실행의 날짜 조회 ② 번호 추정. 이번 실행의 날짜 조회로 찾은 경기는 'ID를 아는 경기'라 추정하지 않고, 이번 실행에서 받거나 실패한 ID는 같은 실행에서 다시 부르지 않는다. 26/27 경기 ID는 1557367부터 라운드 순서로 10개씩 빈 번호 없이 이어져 있다(11-11 관찰, 1~10라운드 = 1557367~1557466, **보장 아님**). 라운드 r의 블록 `[1557367 + 10(r-1), +9]`에서 아직 정체를 모르는 ID를 오름차순으로 부른다. 라운드는 그 라운드 대상 중 킥오프가 가장 이른 것부터 본다(라운드 번호 순이면 이번 주에 열린 연기 경기의 옛 라운드가 추정 상한을 먼저 쓴다).
  - 추정 ID 응답 확인: league 39, season 2026, 라운드 `Regular Season - r`, 두 팀이 그 라운드의 놓친 경기, 킥오프가 football-data와 24시간 안, 끝난 상태. 다 맞아야 저장한다. 그 라운드의 다른 경기면(`estimateOther`) 응답은 저장하지 않고 요약만 묶음의 `estimates`에 남겨 다음 실행이 다시 부르지 않는다. 아직 끝나지 않았으면 요약만 남기고 다음 실행이 그 ID로 부른다.
  - 번호 규칙이 깨진 것으로 보는 경우(실행 `failed`): 응답의 리그·시즌·라운드가 다름(`estimateBroken`, 남은 추정을 멈춤), 저장된 경기가 자기 라운드 블록 밖(`estimateDisabled`, 추정하지 않음. ID를 아는 경기 백필은 그대로), 블록을 다 봤는데 없음(`notInBlock`). 이때는 경기 ID를 직접 찾아 `--set fixtureIds=[...]`로 받는다.
  - 두 팀은 맞는데 킥오프가 football-data와 24시간 넘게 다름(`estimateMismatch`, 그 실행은 `failed`): 확인을 통과하지 못했으므로 응답을 저장하지 않고 '아는 경기'(`estimates`)로도 남기지 않는다. 원본의 `unsaved`에 시도로만 남기고, 다음 실행부터 그 두 팀 대상은 블록을 다시 훑지 않고 그 ID만 1시간 뒤 같은 확인으로 다시 본다(그 전 실행은 `estimateMismatchWaiting`, 실패 아님). 3번 모두 다르면 더 부르지 않는다(`estimateMismatchGaveUp`, 실행 `failed`, 아래 '포기한 경기'). football-data 원본이 오래돼 킥오프가 틀렸으면 `collect_football_data`를 먼저 돌린다.
  - 상한: 확인 안 된 ID를 부르는 호출은 `estimateLimit`(기본 10 = 한 라운드 블록, 0..30)까지만 한다. 넘으면 `estimateOverLimit`(실패 아님, 다음 실행이 이어 본다). 전체 `limit`·남은 하루 호출 수·남은 시간 규칙이 그 위에 걸린다. 호출 순서는 날짜 조회 → 날짜 조회로 찾은 경기 → 백필(ID를 아는 경기, 킥오프 순) → 번호 추정.
  - 창 끝: 킥오프가 `지금 - backfillDays + 24시간`보다 이른 대상(다음 날이면 창 밖)을 이번 실행에서 받지 못하면, 이유가 `estimateOverLimit`·`overLimit`처럼 실패가 아닌 것이어도 `problems`에 `expiresSoon`을 넣고 실행 `failed`다. 다음 실행이 이어 받을 수 없기 때문이다. `backfillDays`를 줄이면 그 창이 기준이다.
  - 추정 ID도 다시 받기 규칙을 따른다: 호출 실패, 빈 응답, 번호 규칙이 깨진 응답(`estimateBroken`)을 시도로 세어 마지막 시도 뒤 1시간이 지나야 다시 부르고(그 전에는 `estimateWaiting`, 못 찾은 경기는 `probeWaiting`), 3번이면 더 부르지 않는다(`estimateGaveUp`, 못 찾은 경기는 `probeGaveUp`으로 실행 `failed`, 아래 '포기한 경기'). 번호 규칙이 깨졌던 ID를 아직 다시 볼 수 없으면(1시간 전, 또는 3번) 부르지 않고 그 자리에서 추정을 멈춘다(`estimateBroken`, 실행 `failed`). 그래서 같은 ID는 한 실행에 한 번, 읽는 원본 범위 안에서 최대 3번 불린다. 하루 한도·키 오류로 실행 전체가 멈춘 실패는 세지 않는다.
  - 결과와 묶음의 `backfill`: `targets`(놓친 경기 후보 수), `stored`(이미 다 받은 경기), `fetching`(ID를 아는 대상 중 이번 실행에서 실제로 부른 경기), `estimateCalls`, `found`(이번 실행의 번호 추정으로 ID를 새로 알게 된 경기), `missing`(실행이 끝났을 때 저장된 응답이 하나도 없는 대상과 이유), `problems`(실패 이유). 모자란 응답만 있는 대상은 `missing`이 아니라 다시 받기 규칙을 따른다. ID를 아는 대상의 `missing` 이유는 `fetchFailed`(이번 호출 실패), `notFinished`, `notFound`(빈 응답), `fetchWaiting`(마지막 시도 뒤 1시간 전), `fetchGaveUp`(저장된 응답 없이 3번 시도: 호출 실패·빈 응답·끝나지 않음, 실행 `failed`), `overLimit`·`overQuota`·`overTime`·`afterStop`이다. 모자란 응답이 있는 경기를 3번 받고 멈추는 것(`incompleteGaveUp`)은 실패가 아니다.
  - **포기한 경기** (`fetchGaveUp`·`probeGaveUp`·`estimateMismatchGaveUp`, 실행 `failed`): 결과의 그 `missing` 항목에 포기한 ID(`fixtures`)와 복구 명령(`recover`)이 있고 경고 로그에도 남는다. 복구는 모두 `--set fixtureIds=[ID] --set refetch=true`다(`lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_match_stats --set fixtureIds=[1557477] --set refetch=true`). 수동 `fixtureIds`에도 다시 받기 규칙이 걸려 `refetch=true` 없이는 포기한 ID를 부르지 않는다. 수동 실행은 추정 확인 없이 끝난 경기를 저장하므로, `probeGaveUp`(추정 후보일 뿐인 ID)·`estimateMismatchGaveUp`(킥오프가 다른 ID)은 그 ID가 그 경기인지 먼저 확인한다.
  - 날짜 조회 남기기: 받은 것이 없는 실행도 날짜 조회에 저장소(기간 폴더의 두 API-Football 원본)에 없던 EPL 경기 ID가 있으면 원본을 남긴다(예: 경기 전 토요일 오전 실행). 며칠 뒤 백필이 그 ID를 알아 추정하지 않는다. 이 묶음은 `fixtures {}`·`run.status` success라 load-to-rds가 0행 success로 적재한다(collection_runs에 success·item_count 0 행, `lastSuccessAt` 갱신). 경기가 있는 날 하루 1회 안팎 늘어난다. 새 ID가 없거나 백필이 꺼진 실행은 지금처럼 남기지 않는다. 키 규칙·자리 잡기·덮어쓰기 금지는 같다.
  - 끄기: `--set backfillDays=0`. `fixtureIds`·`refetch` 실행에는 백필이 없다. 기간은 `--set backfillDays=3`처럼 줄일 수 있다(최대 7).
  - 세션을 며칠 만에 켰으면: 먼저 `collect_football_data`를 돌리고(원본이 없으면 `noFootballData`로 실패), 한 번에 다 받도록 `--set limit=40 --set estimateLimit=30`으로 돌린다. ID를 모르는 경기(저장된 날짜 조회가 없는 경기)는 실행 상한 `limit`과 따로 `estimateLimit`(기본 10 = 한 라운드 블록)까지만 추정하므로, `limit`만 올리면 두 라운드 이상 빈 경우 한 번에 받지 못한다(나머지는 `estimateOverLimit`). 필요한 호출은 대략 `날짜 조회 2 + ID를 아는 경기 수 + 비어 있는 라운드 수 × 10`이고, 하루 100회(collect_lineups 몫 포함)를 넘지 않게 정한다. 남은 하루 호출 수는 결과의 `quota.dayRemaining`이다. 다 못 받은 경기는 다음 실행이 이어 받는다(창 끝 24시간 안이면 `expiresSoon`으로 실패).

`collect_lineups`는 킥오프 전 공식 선발을 받는다. AWS에서는 EventBridge로 5분마다 실행한다(`infra/aws/app.yaml` `cron(0/5)`). 적재 예약은 같은 간격으로 3분 뒤(`cron(3/5)`)라 찾은 선발은 3분 뒤 적재된다.

- **대상**: 시작 전(NS)이고 킥오프가 '지금 ~ 지금 + 35분' 안인 EPL 경기다. 창은 `--set windowMinutes=60`처럼 바꾼다. PL 공식 발표는 킥오프 75분 전이지만 API-Football에는 더 늦게 들어온다: 11-21·22 실측에서 로컬 2경기는 30분 전엔 없고 25분 전 처음 보였고, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장됐다(API-Football 문서는 20~40분 전). 그래서 35분으로 확정했다(PLAN 9절, 11-23).
- **경기 목록**:
  - UTC 날짜 조회로 받되, 창이 걸친 날짜만 본다(보통 오늘만, 창이 자정을 넘으면 내일도).
  - 저장해 둔 그 날짜 조회가 6시간 안이면 다시 부르지 않는다(`--set reuseHours=0`이면 매번 부른다).
  - 경기 ID 응답의 상태·킥오프가 날짜 조회와 다르면(연기·시간 변경) 그 최신 상태를 원본에 남긴다. 다음 실행부터는 그것을 쓰므로 연기된 경기를 계속 부르지 않는다.
  - 킥오프가 앞당겨져 새로 창에 들어온 경기는 다음 날짜 조회(최대 6시간 뒤) 때 안다.
- **저장**:
  - 두 팀 선발 11명씩이 다 온 경기만 저장한다. 라인업이 비었거나 한 팀만 있으면 저장하지 않고 다음 실행 때 다시 확인한다.
  - 이미 공식 선발을 저장한 경기는 다시 부르지 않는다.
  - 새로 얻은 것(날짜 조회·공식 선발·최신 상태)이 없는 실행은 원본을 만들지 않는다.
- **경기당 최대 확인 횟수**: 이 함수가 아니라 스케줄이 정한다. 창 35분 ÷ 간격 5분이라 킥오프 35·30·…·5분 전 7회이고(킥오프 정각 실행은 몇 초 늦게 돌아 창에서 빠진다), 공식 선발이 오면 그 뒤로는 부르지 않는다. 실측대로면 경기당 3~4회다(`tests/test_infra_app_template.py`가 창 ÷ 간격 = 7을 확인한다).
- **이번 실행의 최대 호출 수**: 날짜 조회를 포함해 `limit` 기본 12회다(같은 시각 경기 최대 10개 + 날짜 조회 2회, 호출 간격 6.5초라 약 72초). 넘친 경기는 다음 실행에서 확인한다.
- **실패 처리** (`collect_match_stats`도 같다):
  - 경기별 호출이 실패하면(API `errors`, HTTP 오류, 시간 초과, 응답 형식) 그 경기만 결과의 `failed`에 이유와 함께 남기고 다음 경기로 간다.
  - 하루 한도(`requests`), 키(`token`), 분당 한도(`rateLimit`), 접근(`access`), HTTP 401·403·429처럼 다음 호출도 실패할 오류면 남은 호출을 멈춘다(`stoppedBy`, 남은 경기는 `afterStop`).
  - 날짜 조회가 실패해도 같은 규칙이다. 그 날짜만 `failedDates`에 남기고, 성공한 날짜(collect_lineups는 재사용한 날짜 조회도)로 계속한다. 실패한 날짜 조회는 원본에 넣지 않아 다음 실행이 다시 조회한다.
  - 받은 것은 저장하고, 실패·멈춤·시간 부족(`overTime`)이 하나라도 있으면 결과의 `status`가 `failed`다.
  - **실패 기록**: 원본 묶음의 `run`에 이번 실행의 결과(`status`, `calls`, `quota`, `failed`, `failedDates`, `stoppedBy`, `skipped`)를 함께 남긴다(모양은 `common/api_football.py` 맨 위). 받은 것이 없어도 `status`가 `failed`면 `run`만 담은 묶음(`fixtures: {}`)을 저장한다. load-to-rds는 이 `run`을 읽어 `collection_runs`에 남긴다: DB에 넣은 것이 있으면 `partial`, 넣은 것이 없으면(run만 담은 묶음, 받은 경기가 모두 `matchNotFound`·`olderThanStored` 등) `failed`(위 'collection_runs'). `--set source=...`로 '가장 최근 원본'을 적재하면 run만 담은 묶음이 골라질 수 있으니 그때는 `--set key=...`로 고른다.
  - `run_local.py`는 결과의 `status`가 `failed`면 결과를 출력한 뒤 종료 코드 1로 끝난다.
  - 호출 오류(API `errors`, HTTP 오류, 연결·시간 초과, 응답 형식)로는 예외를 던지지 않는다. 그래서 그런 실패로 Lambda 비동기 재시도가 같은 호출을 되풀이하지 않는다. 예외로 끝나는 것은 호출 전 설정 오류(키·`STORAGE` 없음, 잘못된 event, 같은 분의 두 번째 실행)와 저장소 읽기·쓰기 실패, 코드 오류뿐이다. 저장 실패 때는 재시도가 호출을 반복할 수 있으니 8단계에서 비동기 재시도 횟수를 0으로 둘지 정한다.
- **남은 호출 수**: 응답 헤더(하루 `x-ratelimit-requests-remaining`, 분당 `x-ratelimit-remaining`)를 결과의 `quota`에 남긴다. 남은 하루 호출 수가 `limit`보다 적으면 그만큼만 쓴다(넘친 경기는 `overQuota`). 한계: 헤더가 없는 오류 응답(예: plan 오류) 뒤에는 남은 하루 호출 수가 줄지 않는다(마지막 헤더 값 그대로). 오류 응답이 하루 한도에 세는지는 확인하지 않았다.
- **수동 확인**: 경기 ID로 바로 확인하려면 `--set fixtureIds=[경기 ID]`를 쓴다(날짜 조회와 창 없이, 시작 전 EPL 경기만 저장). 경기 ID는 결과의 `checked`나 원본의 `dateQueries`에 있다.

**라인업 실측** (API-Football이 킥오프 몇 분 전에 라인업을 주는지, DB에 쓰지 않음). 킥오프 60분 전부터 10분마다 확인하므로, 라인업을 볼 때까지(늦어도 킥오프 직후) 창을 켜 둔다:

```powershell
lambdas\.venv\Scripts\python.exe lambdas\tools\measure_lineup_timing.py
lambdas\.venv\Scripts\python.exe lambdas\tools\measure_lineup_timing.py --league 39
```

- 두 번째 줄(`--league 39`)은 EPL에서 킥오프까지 60분 이상 남은 가장 이른 경기를 고른다. 경기 ID를 알면 `--fixture 경기ID`로 날짜 조회 없이 바로 잰다.
- 경기 ID가 없으면 UTC 오늘 날짜 조회 1회로, 킥오프까지 60분 이상 남은 시작 전 경기 중 가장 이른 것을 고른다. 주요 리그를 먼저 보고, 없으면 리그와 상관없이 고른다. `--league 262`로 리그를 정할 수 있다.
- 두 팀 선발이 처음 보이면 멈춘다.
- 최대 호출 수는 날짜 조회를 포함해 `--max-calls 8`(기본)이다. 시작 시점과 간격은 `--start-before 60`, `--interval 10`으로 바꾼다.
- 결과는 화면과 `data/lineup-timing/{경기 ID}_{시작 시각}.json`에 남는다. `firstSeen`이 라인업을 처음 본 확인(킥오프 몇 분 전)이고, 실제 발표는 그 직전 확인(`previousCheckMinutesBefore`)과의 사이다.

수동 저장 원본은 처음 한 번만 가져온다(다시 실행해도 이미 있는 경기는 넣지 않는다):

```powershell
lambdas\.venv\Scripts\python.exe lambdas\tools\import_api_football_manual.py --dry-run
lambdas\.venv\Scripts\python.exe lambdas\tools\import_api_football_manual.py
```

`collect_fpl_history`는 event가 없으면 끝난 마지막 라운드와 진행 중인 라운드를 받는다. 개막전부터 다시 받으려면 `--set rounds=all`, 특정 라운드는 `--set rounds=[3,4]`(쉼표 뒤에 공백 없이). element-summary는 한 번에 최대 150명(`--set maxSummaries=200`으로 바꿈)이다. 넘는 선수는 받지 않고 결과와 원본의 `summariesNotFetched`에 남는다(그 선수의 그 라운드 기록은 적재에서 빠진다). 라운드를 나눠 다시 실행하면 받을 수 있다.

**FPL·football-data·football-data.co.uk 수집의 실패 처리 (8-a)**: API-Football 함수와 같은 규칙이다.

- 호출 오류(HTTP 오류, 연결·시간 초과, 응답 형식 = `common/http.FetchError`)로 예외를 던지지 않는다. 그 호출을 결과의 `failed`에 남기고 받은 것은 저장한다
  - 모양: collect_fpl·collect_football_data·collect_football_data_uk는 `{source, error}`, collect_fpl_history는 `{path, error}`이고 `error`는 300자까지다
- 실패나 시간 부족이 하나라도 있으면 `status`가 `failed`이고, ERROR 로그를 실행당 한 줄 남긴다(FailedRuns 알람이 센다)
- 함수별
  - collect_fpl·collect_fpl_history: 실패해도 남은 호출을 계속한다. 8-a 실측에서 bootstrap-static의 403이 간헐적이었고, 같은 시각에 다른 경로는 성공했다
  - collect_fpl_history: 실패한 호출은 묶음의 `run.failed`에, 받지 못한 선수는 `summariesNotFetched`에 들어간다. 받은 것이 없어도 묶음을 저장해 load-to-rds가 partial·failed로 남긴다
  - collect_football_data: HTTP 401·403·429(키, 플랜·시즌 제한, 분당 한도)면 남은 호출을 멈춘다(`skipped.afterStop`). 그 밖의 실패는 다음 source로 간다
  - collect_football_data_uk: 호출 실패나 빈 CSV면 `key`가 null이다
- 스냅숏 원본은 `run`을 담을 자리가 없다. 실패한 원본은 원본도 collection_runs 행도 없다(위 '한계' 표). API-Football의 run만 담은 묶음과 다른 점이다
- 예외로 끝나는 것은 지금처럼 호출 전 오류(잘못된 event, 키·`STORAGE` 없음, collect_fpl 원본 없음, 같은 분의 두 번째 실행)와 저장소 오류, 코드 오류다. runbook 6절 실패 연습 1번(`{"season": "abc"}` → 예외 → `epl-lambda-errors`)이 이것에 기대고, 테스트가 고정한다
- 200 응답인데 모양이 다른 경우(예: FPL live에 `elements`가 없음)는 잡지 않는다

**뉴스 수집 (collect_news, 7-1)**: BBC·Sky·Athletic RSS → 새 기사만 → Gemini 한국어 제목·요약 → 원본 `news` → load_to_rds → `news_articles` → `/api/news`. 규칙 전부는 `collect_news/handler.py` 맨 위, 결정은 `docs/intent/stage-7-1-news.md`와 PLAN 7절.

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_news --set summarize=false
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_news
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=news
```

- **피드 표** `collect_news/feeds.json`: 팀마다 BBC·Athletic·Sky 구단 피드 + 공통 피드 BBC 프리미어리그·Sky 11661, 모두 62개(11-25 `scripts/check_news_feeds.py`로 확인. Sky 구단 번호는 15팀이 채널 이름으로, 본머스 11743·브렌트퍼드 11748·브라이턴 11741·리즈 11715·노팅엄 11727은 채널 이름이 'SkySports'뿐이라 항목 제목의 팀 횟수로 골랐다. 같은 팀의 옛 채널 11772와 스컨소프 11725는 쓰지 않는다). 팀 한국어 표기(`nameKo`)는 backend seed의 `name_ko`와 같아야 한다(테스트). 피드를 다시 확인할 때는 영훈 PC에서 `check_news_feeds.py feeds`·`probe-sky`·`gemini`
- **피드 받기** (7-1 리뷰 M1·M2·H2): 본문은 다 받기 전에 3MB에서 멈추고(`TooLarge`), 읽기 한 번 10초·전체 20초다(조금씩 흘려 보내는 응답도 끊는다). DOCTYPE·ENTITY 선언은 expat가 문서 인코딩을 푼 뒤 선언을 읽는 순간 거부한다(UTF-16으로도 못 피하고, 엔티티를 펼치기 전이다). 읽을 수 없는 인코딩(EUC-KR 등)·범위 밖 발행 시각 같은 피드 내용의 어떤 예외도 그 피드만 실패다
- **기사**: 제목·링크·요약문(description)·발행 시각과 사진 주소 하나(11-26)를 쓴다(본문은 읽지 않고 사진 파일은 받지 않는다). 발행 72시간 안만. 주소는 정규화해(https, 쿼리·조각·userinfo·포트 제거, 경로의 따옴표·`<>`·공백은 `%XX`, Sky는 구역 번호를 뺀 `/football/news/{번호}/{slug}`) `article_id = sha256(url)`. 매체별 호스트(`feeds.json` `paths.*.hosts`: www.bbc.co.uk·www.bbc.com, www.skysports.com, www.nytimes.com의 `/athletic/`)가 아니면 뺀다(`badHost`, 7-1 리뷰 M3: 화면의 '원문 보기' 링크). 라이브 블로그·영상·Sky 경기 페이지는 뺀다
- **썸네일** (`rss.select_thumbnail`, 11-26): item 안(media:group 안 포함)의 `media:thumbnail`·`media:content`(medium="image" 또는 type image/*)·`enclosure`(type image/*) 가운데 검사를 통과한 것 하나. 검사는 https만, 500자 이하(`rss.MAX_THUMBNAIL_URL`, V10 CHECK 2048자는 안전망), userinfo·포트·따옴표·`<>`·공백·백틱·백슬래시 없음, 호스트가 매체별 `feeds.json` `paths.*.imageHosts`(BBC `ichef.bbci.co.uk`, Sky `e0`·`e1`·`e2.365dm.com`, Athletic `static01.nyt.com`. Sky는 11-27 `check_news_feeds.py feeds --images`로 e0 53·e1 34·e2 50을 보고 셋으로 넓혔다)와 정확히 같아야 한다. 여러 개면 가로 폭이 640에 가장 가까운 것(폭을 모르면 뒤로) → media:content → enclosure → media:thumbnail → 문서 순서. 없으면 `thumbnailUrl` null
- **팀 태깅**(11-25 결정): 구단 피드에 나온 기사는 그 팀(여러 구단 피드면 모두, 이전 원본과도 합친다), 공통 피드는 제목·요약문의 팀 이름·별칭(대소문자 구분, 단어 경계, `United`·`City`·`Manchester` 단독과 다른 뜻으로도 흔한 `Forest`·`Palace`는 쓰지 않음). 여자 팀 구간(별칭 + `United`·`City`·`Hotspur`·`FC` 같은 구단 이름 단어 0~3개 + `Women`·`WFC`·`Ladies`)은 먼저 지우고 찾는다(7-1 리뷰 M10: `Newcastle United Women`이 뉴캐슬로 잡혔다). 5팀 이상이거나 없으면 리그 전체 `[]`
- **상태**: DB에 닿지 않으므로 최근 73시간 자기 원본을 읽어 기사별로 접는다(본 적 있음·요약 성공·실패 횟수·팀·한 건씩 보낼 기사), 최근 24시간 보낸 요청 수와 피드별 연속 실패 횟수도 여기서 센다. 원본에는 새 기사·이번에 요약을 시도한 기사·팀이 바뀐 기사·한 건씩 보내려고 미룬 기사·사진 주소가 새로 생기거나 바뀐 기사(11-26)만 넣고, 같은 기사를 다시 받으면 넣지 않는다(원본 자체는 매번 남긴다). 사진이 없어진 것은 '바뀜'이 아니다(적재가 옛 주소를 지킨다). 그래서 썸네일 배포 뒤 첫 실행은 72시간 안의 사진 있는 기사를 한 번씩 다시 내보낸다(요약 후보는 그대로라 Gemini 요청은 늘지 않는다). 72시간이 지난 옛 기사는 사진 없이 남는다
  - 최근 24시간은 원본 키 시각(실행 시작) 기준으로 24시간 + 8분이다(제한 420초 동안 요청이 나가므로, 7-1 리뷰 L4)
  - 깨진 원본·모양이 틀린 항목은 그것만 건너뛰고 결과·원본 `run.stateSkipped`(`raws`, `items`)와 WARNING 한 줄로 남긴다. 요청 수를 읽을 수 없는 원본은 한 실행 상한(12)만큼 보냈다고 센다(7-1 리뷰 M8)
  - 원본마다 남은 시간을 보고, 외부 호출 전에 모자라면 `StateTooSlow`로 끝난다(7-1 리뷰 L5)
- **요약**: 이번 피드에 있고 성공한 적 없고 실패 3번 미만인 기사, 최신 발행 순, 요청 1번에 10건(차단·번호 중복 묶음에 있던 기사는 1건씩). 한 실행 요청 수 = min(12, 400 − 최근 24시간 요청 수), 요청 사이 5초(위 환경변수 표). 하루 사용량은 성공·실패와 관계없이 보낸 요청(다시 보낸 것 포함)으로 센다(11-25 확인: 실패한 요청도 AI Studio 사용량). 요청을 보낸 뒤 예상 밖 예외가 나면 요청 수만 담은 최소 원본(failed, 기사 없음)을 남기고 예외를 다시 던진다(7-1 리뷰 M9)
  - 출력 검사 (7-1 리뷰 H1·M5, 출력은 믿을 수 없는 입력): 한국어 제목 1줄·80자, 요약 1~2문장·원문보다 짧게에 더해, 제어 문자(NUL 등)·짝 없는 서로게이트·`<`·`>`·URL이 든 제목은 그 기사 실패(`titleBadChars`·`titleMarkup`·`titleUrl`), 요약에 있으면 요약만 버린다. 양방향 제어·폭 없는 문자는 지운다. 보낸 기사 번호가 출력에 두 번 나오면 그 묶음을 '하나씩'으로 돌린다(`repeatedId`)
  - 미룸(시도로 안 셈, 72시간 안이면 다음 실행에서 이어서): 한 실행 상한 `requestLimit`, 하루 예산 `dailyBudget`, 요약 끔 `off`, 429 `rateLimited`(분당이고 retryDelay 60초 안이면 한 번 기다려 다시, 요청 간격보다 짧게 기다리지 않는다), 503 과부하 `overloaded`, 그 밖의 5xx·408·연결·시간 초과 `serverError`(간격 뒤 한 번 다시 보낸 뒤, 7-1 리뷰 M7). 429 본문 모양은 아직 못 봤다: 못 읽으면 하루 한도로 본다
  - 하나씩(시도로 안 셈, 7-1 리뷰 M7): 안전 필터에 막힌 묶음(`blocked`)·번호 중복 묶음(`repeatedId`)은 원본에 미룸으로 남기고 다음 실행에서 한 건씩 보낸다. 한 건으로 보낸 요청이 막히면 그 기사만 실패 +1이고 계속 한 건씩 보낸다
  - 실패(시도 +1, 3번이면 포기 → 영어 제목만): 응답 형식(후보 없음·JSON 아님·배열 아님·1MB 초과, 한 번 다시 보낸 뒤), 기사별 출력 검사 실패. 묶음 3개가 잇따라 통째로 실패하거나 서버 오류로 미뤄지면 남은 요약을 멈춘다(`callFailed`)
  - 설정 오류(요약 멈춤, 기사는 저장, ERROR 한 줄): 키 없음·공백이나 줄바꿈이 든 키 `missingKey`(7-1 리뷰 M4), 키 오류 `auth`(401·403·400 API_KEY_INVALID), 모델 없음·종료 `model`(404), 그 밖의 400·4xx와 보내기 전에 거절된 요청 `badRequest`(7-1 리뷰 M7)
- **status** (11-25 결정, 피드는 서로 독립):

| status | 언제 | 로그 |
| --- | --- | --- |
| `failed` | 성공한 피드 0개 / 공통 피드(BBC PL·Sky 11661)가 받은 것 모두 실패 / 시간 부족(피드·요약) | ERROR 한 줄 (`epl-failed-runs`) |
| `partial` | 피드 일부 실패 / 429·503·서버 오류로 미룸·차단 묶음·AI 실패·설정 오류로 요약 못 한 기사 | WARNING (설정 오류만 ERROR) |
| `success` | 그 밖. 우리 상한·하루 예산·요약 끔으로 미룬 것만 있어도 | INFO |

  `run.problem`이 partial·failed의 한 줄이다: 실패한 피드와 연속 실패 횟수(`failed feeds: sky-57 (6 runs)`), 요약을 멈춘 이유(`summaries stopped: rateLimited (…)`), 서버 오류로 미룬 건수(`summaries deferred after server errors: 10 (HTTP 500 …)`), 한 건씩 돌린 건수(`blocked batches, one by one next run: 10`), 실패 건수. load-to-rds가 collection_runs `error`에 `collector run partial: …`(또는 failed)로 남긴다. 연속 실패는 그 피드를 받은 실행에서 되면 처음부터, 그 피드를 부르지 않은 실행(event `feeds`)은 세지도 끊지도 않는다
- **적재** (`load_to_rds/news.py`): 같은 기사는 `team_ids`만 원본 값으로, `title_ko`·`summary_ko`는 비었을 때만 채운다(좋은 요약을 나중 원본이 지우지 않게), 제목·요약문·발행 시각은 처음 값. **기사는 지우지 않는다**(11-26 결정): 적재 사용자 `epl_loader`에는 DELETE 권한이 없고(최소 권한), 11-25에 넣은 '30일 지난 기사 지우기'가 11-26 첫 AWS 적재를 `permission denied for table news_articles`로 모두 실패시켰다. 30일 넘은 기사를 거르는 것(`olderThanRetention`)과 미래 `fetchedAt` 거절(7-1 리뷰 L3, 삭제 기준을 지키려던 것)도 함께 뺐다. `test_loader_role.py`가 epl_loader로 뉴스를 적재하고, 적재 코드에 DELETE·TRUNCATE 문장이 없는지 본다. 사진 주소는 수집과 같은 규칙으로 다시 본다(`news.IMAGE_HOSTS`·`news.MAX_THUMBNAIL_URL` = feeds.json·`rss.MAX_THUMBNAIL_URL`, 테스트): 못 넘으면 그 사진만 null과 `badThumbnail` 경고(partial), 원본이 null이면 저장된 주소를 지킨다. **끄는 스위치** `NEWS_THUMBNAILS=off`(app.yaml `NewsThumbnails`, `deploy-app.ps1 -NewsThumbnails off`, runbook 1-d)면 사진을 쓰지 않고 같은 트랜잭션에서 저장된 사진을 모두 null로 바꾼다(`thumbnailsCleared`, UPDATE라 epl_loader로 된다). 켜져 있을 때도 적재마다 그 매체의 `IMAGE_HOSTS` 밖 호스트로 저장된 사진을 null로 바꾼다(`thumbnailsNotAllowed`, 있을 때만, 11-27). 그래서 매체 하나를 빼면 다음 뉴스 적재가 그 매체 사진을 지운다(runbook 1-d). V10 전 DB에서는 뉴스 적재만 실패한다(확인 버전 9 그대로, 웹 V10 다음 Lambda 배포). teams에 없는 팀 ID는 빼고 `unknownTeam` 경고. url은 매체 호스트(`news.HOSTS`, feeds.json과 같다)이고 따옴표·`<>`·공백이 없어야 한다(아니면 ParseError). 제어 문자·서로게이트가 든 한국어 제목·요약은 그 값만 null로 두고 `badAiText` 경고(원본 전체를 막지 않게, 7-1 리뷰 H1). 마이그레이션은 없다(V1 열 그대로)
- **알려진 한계** (7-1 리뷰에서 기록만 한 것):
  - 출력 검사는 모양만 본다. 묶음 10건 안에서 한 기사의 인젝션이 다른 기사의 번역을 그럴듯하게 바꾸면 잡지 못한다(기사별 대조·묶음 크기 줄이기는 하지 않았다). 화면은 `titleKo`·`summaryKo`·`title`을 글자로만 그려야 한다(HTML로 그리지 않는다)
  - LabRole을 모든 함수가 같이 쓰므로 최소 권한이 아니다. collect-news도 `epl/api-keys` 전체(`APIFOOTBALL_KEY` 포함)를 읽어 둔다
  - `deploy-app.ps1 -ApiKeySource env`면 `GEMINI_API_KEY`가 Lambda 환경변수에 평문으로 들어간다(runbook 7절 대안, 콘솔 구성 화면을 캡처하지 않는다)
  - 수집 예약은 늘 ENABLED이고 세션 밖에서는 Learner Lab이 EventBridge를 멈추는 것(11-01 실측)에 기댄다. session-end 뒤 End Lab 전까지는 계속 돈다
- **event**: `{"summarize": false}`(기사만), `{"feeds": ["bbc-pl"]}`(그 피드만), `{"aiMaxRequests": 3}`(이번 실행 요청 상한). AWS는 `epl-collect-news`, `cron(20 * * * ? *)`(1시간마다 :20, 3분 뒤 적재가 받는다), 420초, 예약 동시성 1(겹친 호출은 throttle: 예약 이벤트는 60초 안에 못 돌면 버리고, session-start는 `skipped: already running`, 7-1 리뷰 M6)

**V9 적용 먼저**: load-to-rds는 `collection_runs.details`·`partial`과 `lineups.fetched_at`(V7), `fduk_results`(V8), Elo features 키 `eloHome`·`eloAway`와 `prediction_history`·`model_results`(V9)를 쓴다. 그래서 연결하자마자 `flyway_schema_history`에서 V9 이상이 적용됐는지 확인하고, 아니면 아무것도 쓰지 않고 `LoadError`로 끝난다. 로컬 개발 DB는 적재 전에 리포 루트에서 `docker compose run --rm flyway`(또는 backend `bootRun`)로 마이그레이션을 적용한다. RDS는 V8까지는 backend 배포(Flyway)가 Lambda 배포보다 먼저면 됐다(옛 코드가 새 DB에서도 돌았다). **V9는 다르다**: V9 DB에서 옛 코드(V8 요구)가 Elo를 계산하면 키가 다른 features를 '바뀐 값'으로 보고 열린 경기를 옛 키와 새 `predicted_at`으로 다시 쓴다. 그래서 예약 적재를 끈 채 backend(V9) → Lambda를 잇달아 배포하고 다시 켠다(`infra/runbook.md` 1-b).

**적재 순서** (가장 최근 원본을 `.env`의 DB에. 로컬 개발 DB에는 시드 데이터를 지운 뒤에만)

앞 단계 데이터가 없으면 그 행은 실패가 아니라 건너뛰고, 결과의 `skippedBy`에 이유별 건수가 나온다(`matchNotFound`, `unknownPlayer`, `unknownTeam` 등). 순서를 틀렸으면 앞 단계를 적재한 뒤 같은 source를 다시 적재하면 된다.

1. `football-data-matches` (경기), `football-data-standings` (순위)
2. `fpl-bootstrap` (선수. 팀만 있으면 된다)
3. `fpl-fixtures` (1의 경기에 FPL 경기 번호 연결), `fpl-best-xi` (12-05 베스트 11. 2의 선수와 팀이 필요)
4. `fpl-history` (2의 선수와 3의 연결이 필요)
5. `football-data-uk-e0` (1의 경기와 V5의 `teams.fduk_name`이 필요), `football-data-uk-history` (과거 시즌, 한 번만. 앞 단계가 필요 없다)
6. `api-football-fixtures` (1의 경기, 2의 선수, 4의 FPL 선발이 필요. V6의 `players.apifootball_id`에 매핑을 저장한다. 원본 묶음이 여럿이면 `--set key=...`로 하나씩. 3-3a에 적재한 묶음을 다시 적재하면 `grid`가 채워진다)
7. `api-football-lineups` (1의 경기, 2의 선수가 필요. FPL 기록은 필요 없다. 킥오프 전에 적재해야 화면이 예상 → 공식으로 바뀐다)
8. `news` (앞 단계가 필요 없다. 팀 ID는 teams에 있는 것만 남긴다)
9. `model-predictions` (1의 경기가 필요. 원본이 계산마다 하나라 `--set key=...`로 하나씩, 또는 pending `sources`), 그다음 `model-ratings`·`model-simulation`·`model-performance` (예정 경기의 `fixtureId`는 9의 예측 이력으로 찾는다)

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-matches
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-standings
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-bootstrap
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-fixtures
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-best-xi
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-history
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-uk-e0
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-uk-history
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=api-football-fixtures
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=api-football-lineups
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=news
```

`--set KEY=VALUE`는 따옴표 없이 event 필드를 넣는다(여러 번 쓸 수 있고, 값은 JSON으로 읽히면 숫자·목록, 아니면 문자열. `true`·`false`는 대소문자와 관계없이 불리언이라 `--set refetch=False`도 거짓이다). `collect_match_stats`의 `refetch`는 불리언만 받는다(문자열 `"false"`는 오류). JSON을 그대로 넘기려면 `--event`나 `--event-file event.json`을 쓴다. Windows PowerShell 5.1은 인자 안의 큰따옴표를 지우므로 `--event`에는 `'{\"season\": 2026}'`처럼 `\"`를 써야 한다.

load_to_rds의 event는 `{"source": ...}`(가장 최근 원본, `--set source=...`), `{"source": ..., "key": "raw/.../1425.json"}`(지정한 원본, `--set key=...`도 함께), S3 업로드 이벤트(`Records[0].s3.object.key`), `{"mode": "pending"}`(밀린 원본 모두, 아래), `{"mode": "elo"}`(Elo 기준선만 다시 계산, 아래), `{"mode": "lineups"}`(예상 선발 rule-v1만 다시 계산, 아래), `{"mode": "ratings"}`(12-05, 저장된 API-Football 원본으로 선수 평점만 다시 쓰기, 아래 '베스트 11·선수 평점') 중 하나다. 적재가 커밋된 뒤에는 같은 실행에서 Elo 기준선 → 예상 선발 순으로 필요할 때만 계산한다(`handler.AFTER_LOAD_STEPS`, 하나가 실패해도 다른 것과 적재 결과는 그대로).

**밀린 원본 적재 (`pending` 모드, 5분마다 예약 실행(`cron(3/5)`, 라인업 수집 3분 뒤)·세션 시작)**: `{"mode": "pending", "days": 2, "entryPoint": "schedule"}`는 최근 `days`일(UTC 날짜 폴더, 1~60, 기본 2) 원본 가운데 아직 적재하지 않은 것을 위 적재 순서대로 한 연결에서 적재한다. `entryPoint`(`manual`·`schedule`·`session-start`, 기본 `manual`)는 요약 로그에만 쓴다.

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set mode=pending --set days=8
```

- 원본마다 `collection_runs.details.key`로 상태를 본다. 적재가 시작할 때 `{key}`를 먼저 넣고, 끝까지 돈 적재만 `details.skippedBy`를 남긴다. 그것이 '완료'다(success·partial, 수집 실패 묶음이라 넣은 것이 없는 failed 포함)
- 스냅숏 source(`football-data-*`, `fpl-bootstrap`, `fpl-fixtures`, `fpl-best-xi`(누적 묶음), `football-data-uk-e0`, `football-data-uk-history`, 매번 전체를 받는다)는 마지막 완료보다 새 원본 가운데 가장 최근 하나만, 증분 source(`fpl-history`, `api-football-*`)는 완료되지 않은 원본을 모두 시각 순으로 적재한다
- **fpl-history 뒤 다시 적재**: 마지막 완료에 `warnings.noFplStarters`가 있던 `api-football-fixtures` 원본은 그 뒤에 `fpl-history` 적재가 끝났으면 다시 적재한다. PLAN 9절 '그날 API 원본 다시 적재'를 실제로 FPL 선발이 비었던 묶음으로 좁힌 것이다
- 적재 예외로 끝난 실패와 15분 넘게 `running`인 행(시간 초과·강제 종료)은 시도로 센다. 마지막 완료 뒤 3번이면 포기하고(`gaveUp`, `gaveUpKeys`) `--set source=... --set key=...`로 직접 적재한다. 15분 안의 `running`은 다른 적재가 하는 중이라 건너뛴다
- 원본 하나가 실패해도 다음 원본으로 넘어간다. 연결이 끊기면(`InterfaceError`) 멈추고 다음 실행이 이어 받는다
- Lambda 남은 시간이 120초보다 적으면 새 원본을 시작하지 않고 남은 수를 `pendingLeft`로 알린다
- 끝나면 요약 로그 한 줄 `load_batch {...}`(JSON 로그에서는 `loadBatch` 필드)를 남긴다: 적재 예외가 있으면 ERROR(결과 `status` failed), 포기·남은 원본·오래된 `running`이 있으면 WARNING(partial), 아니면 INFO
- **원본 종류 고르기 `sources`** (9-a): `{"mode": "pending", "days": 30, "sources": ["model-predictions", "model-ratings"]}`처럼 주면 그 원본 종류만 본다(순서는 위 적재 순서). 이름은 적재 순서에 있는 것만, 같은 이름은 한 번만 받는다. 팀원 모델 결과는 키 날짜가 계산 날짜라 며칠 늦게 올리면 기본 창(예약 2일, 세션 8일) 밖이다. 창을 넓혀야 하는데, 모든 원본의 창을 넓히면 다른 증분 원본(`fpl-history`, `api-football-*`)의 오래된 미적재 키까지 적재된다. 그래서 업로드 스크립트는 모델 원본만 넓은 창으로 적재한다(아래 '팀원 모델 결과')

**Elo 기준선 `elo-baseline-v1`** (6단계, `load_to_rds/elo.py`·`elo_baseline.py`, `docs/intent/stage-6-elo-baseline.md`)

- 계산은 팀원 코드 `model/evaluation.py`의 `elo_baseline_probs`를 순수 파이썬으로 옮긴 것이다(K=30, 홈 60, 시작 1500, 점수 차 가중 없음, 승격팀은 직전 시즌 강등팀 평균). 확률은 (홈 Elo − 원정 Elo)/100 하나를 넣는 다항 로지스틱이고, 계수 6개는 `tools/train_elo_baseline.py`가 `evaluation.elo_baseline_probs`를 그대로 불러 한 번 학습해 `load_to_rds/elo_baseline_v1.json`에 고정했다(zip에 함께 들어간다). 계수를 바꾸면 `model_version`도 바꾼다
- 입력: 2011~2025는 `fduk_results`, 이번 시즌(`max(matches.season)`)은 `matches`(`FINISHED`만 반영). 두 출처는 `teams.fduk_name`으로 잇는다. 이번 시즌 팀의 `fduk_name`이 비었거나, 과거 시즌이 380경기가 아니거나, 시즌 경계마다 새 팀이 3팀이 아니면(표기 불일치) 계산하지 않고 실패한다
- 쓰기: `predictions`는 이번 시즌 `SCHEDULED`·`TIMED`이고 쓰는 순간 킥오프 전인 경기만 넣거나 덮는다(지난 경기·연기 경기는 쓰지도 덮지도 않는다). 값이 같으면 덮지 않아 `predicted_at`은 그 값을 낸 계산 시각이다. `features`는 `{eloHome, eloAway, eloDiff}`(팀원 모델과 같은 키 규칙: 끝에 Home/Away. V9 전의 `homeElo`·`awayElo` 행은 V9가 키만 바꿨다). 넣거나 바꾼 행은 같은 문장에서 `prediction_history`에도 같은 값·`predicted_at`으로 남는다(값이 바뀐 시점만). `team_elo`는 `teams` 팀의 경기일(영국 날짜)마다 그 날 경기를 반영한 뒤 값이다
- 언제: 적재가 커밋된 뒤 같은 실행에서, (1) 결과 적재(`football-data-matches`·`football-data-uk-history`)가 마지막 성공한 계산보다 늦게 끝났거나 (2) 기준선 행이 없는 예정 경기가 있을 때만. 마지막 계산이 실패했고 60분 안이고 그 뒤 새 결과가 없으면 다시 시도하지 않는다(ERROR가 예약 실행(5분)마다 쌓이지 않게). Lambda 남은 시간이 60초보다 적으면 다음 실행에 넘긴다. `{"mode": "elo"}`는 언제나 계산한다
- 기록: `collection_runs`의 `source = 'elo-baseline'`(그래서 `/api/meta/freshness`에 항목이 하나 생긴다). 실패는 ERROR 로그(`epl-failed-runs`)와 failed 행으로 남고, 같은 실행의 적재 결과·status는 그대로다. 결과에는 `"elo": {...}`로 붙는다

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_football_data_uk --set mode=history   # 과거 15시즌 묶음 (외부 호출 15회)
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-uk-history
lambdas\.venv\Scripts\python.exe lambdas\tools\train_elo_baseline.py      # 계수 JSON (한 번)
lambdas\.venv\Scripts\python.exe lambdas\tools\compare_elo_baseline.py    # evaluation.py와 실데이터 대조
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set mode=elo
```

AWS에서는 과거 시즌을 Lambda로 받지 않고, 로컬에서 받은 묶음 파일을 S3의 같은 키로 올린 뒤 `{"source": "football-data-uk-history"}`로 적재한다(학습한 바이트와 같게, `infra/runbook.md` 1절).

**예상 선발 rule-v2** (5단계 rule-v1에 12-12 '다시 고르기'를 더함. `load_to_rds/lineup_rule.py`(출전 시간 순 선정과 예비 후보, 순수 파이썬)·`lineup_grid.py`(자리 12-06, 다시 고르기 12-12, 순수 파이썬)·`predicted_lineups.py`(DB), `docs/intent/stage-5-players-lineups.md`, PLAN 6-1)

- 대상: 이번 시즌 `SCHEDULED`·`TIMED`이고 쓰는 순간 킥오프 전, 킥오프가 7일 안인 경기의 두 팀(그 팀 `players`가 있을 때). 그 팀 `official`·`actual` 행이 들어오면 쓰지 않는다: 킥오프가 지나거나 공식 선발이 오면 고정된다(적중 수의 기준). collect-fpl이 2시간마다 돌아 공식 발표 뒤에 고쳐진 FPL 상태가 예상에 섞이는 것을 막는다. 세션을 늦게 켜 공식이 먼저 들어온 팀은 예상 없이 '예상 → 실제'가 아닌 '공식 → 실제'로 간다. 예상 행이 이미 있는 경기는 7일 창 밖으로 밀려도(일정 변경) 킥오프 전·열린 경기인 동안 계속 고친다. 연기·중단·취소된 경기의 행은 쓰지도 지우지도 않는다
- 규칙(팀 하나): 대상 킥오프 전에 끝난 그 팀 경기 중 가장 최근 '유효' 경기(FPL 선발 11명, 지금 포지션으로 GKP 1명, backend `StartingXiCalculator`와 같은 기준)의 선발 → 지금 그 팀 소속이 아님(이적)·status `i`·`s`·`u`·`n`·`chance_of_playing_next` 50 미만은 뺀다. `d`는 50 이상이거나 모르면 남기고 `badge: "doubtful"` → 빈자리는 같은 포지션에서 지금 그 팀·가용·아직 안 뽑힌 선수 중 그 팀 소속 이번 시즌 출전 시간 → FPL 누적 출전 시간 → 선발 수(모두 많은 순) → 이름 → id 순. 후보가 없으면 그 자리는 비운다(다른 포지션으로 채우지 않음). 빈자리가 있는 포지션은 같은 순서의 다음 후보 1명을 예비 후보로 둔다(`SPARES`, 아래 '다시 고르기'). 유효 경기가 없으면(시즌 첫 경기) GKP 1 + 4-3-3을 같은 순서로, 후보 출전 시간이 모두 0이면 만들지 않는다(`skipped.noMinutes`). 후보 GK는 보통 0분이라 이름순이 된다
- 같은 주 두 경기(예: 12라운드 11-27~29와 13라운드 12-01~03): 둘 다 같은 직전 경기·지금 상태로 만든다. 첫 경기가 끝나 fpl-history·bootstrap이 들어오면 둘째 경기는 아직 고정 전이라 다시 계산된다. 직전 끝난 경기의 fpl-history가 아직 없으면(`notReady`) 이미 있는 예상 행은 그대로 둔다(옛 경기로 오락가락하지 않게). 그 경기 킥오프 뒤 48시간(`NOT_READY_HOURS`)이 지나도 없으면 기록이 오지 않는 것으로 보고 그 전 유효 경기로 다시 계산한다
- 슬롯: `{player_id, line, order, badge, grid, pick}`. `line` = 지금 FPL 포지션, `pick` = `kept`·`filled`·`seasonTop`(API에는 내리지 않음). `grid`·`order`와 행의 `formation`은 아래 '자리'. 행은 `method` `rule-v2`(12-12 전 계산은 `rule-v1`. 고정된 행은 다시 쓰지 않아 그대로 남는다), `fetched_at` = 그 값을 낸 계산 시각. 슬롯·method·formation이 모두 같으면 쓰지 않는다(다시 돌려도 행이 늘거나 바뀌지 않음)
- 자리(12-06, `lineup_grid.py`): 뽑힌 선수는 그대로 두고 기준 경기(위 규칙의 가장 최근 유효 경기)의 그 팀 `actual` 행에서 자리를 물려받는다. 남은 선수는 그 경기 `grid`, 대체 선수는 뺀 선수의 `grid`(같은 포지션끼리. 한 포지션에서 둘 이상 빠지면 대체 선수의 평소 자리와 빈 자리의 비용 합이 가장 작은 짝, 같으면 후보 순 ↔ (행, 열) 순. 자리는 경기 안에서 정규화한 앞뒤 y(행)·좌우 x(열, 0~1)와 넓이 w = |x − 0.5|이고, 평소 자리는 그 팀 이번 시즌 실제 라인업에서 선 자리의 항목별 평균이다. 넓이는 경기마다 구해 평균한다(좌우를 오가는 윙어가 가운데로 평균되지 않게). 비용 = 1·Δy² + 0.5·Δw² + 0.05·Δx²(12-07, 앞뒤 > 넓이 > 좌우. 좌우는 앞뒤·넓이가 같은 자리를 가르는 정도라 좌우 풀백이 함께 빠지면 평소 쪽으로 간다. 무게 근거는 `lineup_grid.py` 상수 주석)). 실제 라인업 자리는 `player_id`, 비었으면 `players.apifootball_id`로 찾고 두 자리가 한 선수로 풀리면 못 찾은 것으로 둔다. 11명이고 모두 정해지고 서로 다를 때만 `grid`와 그 경기 `formation`을 쓰고 `order`는 줄 안 grid (행, 열) 순, 하나라도 못 정하면 `grid`·`formation` 모두 null이고 `order`는 줄 안 선수 id 순(뜻 없음, 같은 11명이면 같은 jsonb). 못 정한 이유는 details `grid.notPlaced`·`gridMissing`(`seasonTop`·`short`·`noActual`·`unmatched`·`noGrid`, 그리고 생기면 안 되는 `ruleMismatch`: 포지션마다 뺀 선수 수와 대체 선수 수가 다름, WARNING 로그). 같은 FPL 포지션끼리만 짝을 지으므로 FPL 포지션이 실제 자리와 다른 선수(FPL MID인 풀백·윙백 등)가 빠지면 그 포지션 대체 선수가 엉뚱한 자리를 받는다(예: FPL MID 오른쪽 풀백 `"2:4"`가 빠지면 출전 시간 1위 중앙 미드필더가 `"2:4"`. 다시 고르기도 같은 포지션 안에서만 고르므로 자리만의 한계다). 12-06엔 누구를 뽑는지가 그대로라 method도 `rule-v1` 그대로였다. 예시 `docs/api/predicted-grid-examples.md`, 배포는 `infra/runbook.md` 1-k
- 다시 고르기(12-12, `lineup_grid.refill`, 이때부터 `rule-v2`): 위 '자리'에서 11명 자리를 모두 알 때만, 포지션마다 대체 선수 n명(출전 시간 순)과 예비 후보 1명을 놓고 고른다. 평소 자리는 그 팀 이번 시즌 실제 라인업에서 grid가 있는 선발 2경기 이상일 때만 인정한다(`REFILL_MIN_STARTS`). 평소 자리를 모르는 대체 선수는 그대로 두고, 모르는 예비 후보는 고르지 않는다(기록이 없어 비용 0으로 유리해지지 않게). 아는 선수끼리 n명을 골라 빈 자리 전체에 함께 배정한 짝 비용(위 '자리'와 같은 식) 합이 가장 작은 조합(같으면 후보 순위가 앞선 조합)이 대체 선수 그대로의 최소 비용보다 0.04 이상 작을 때만 바꾼다(`REFILL_MIN_GAIN`: 줄 한 칸·가운데 ↔ 측면은 바꾸고 왼쪽 ↔ 오른쪽만 다르면 안 바꾼다). 같은 포지션 빈 자리가 5개보다 많으면 고르지 않는다(`REFILL_MAX_OPEN`). 고른 뒤 자리는 위 짝짓기 그대로이고, 들어온 선수 슬롯은 `badge`를 다시 매기고 `pick` `filled`. 자리를 못 정하면(`grid.notPlaced`의 모든 이유) 선수도 출전 시간 순 그대로다. 예: 리버풀 15R 560690에서 맥알리스터(3:2)·바르콜라(4:1)가 빠지면 출전 시간 순 학포·응구모하(둘 다 윙) 대신 학포 4:1·뇨니(평소 수비형) 3:2. 값의 근거는 `lineup_grid.py` 상수 주석과 로컬 백테스트(1~14R 실제 선발로 빈자리 채우기만 재현)
- 적중 수: 같은 트랜잭션에서 `official`·`actual` 행 중 그 (경기, 팀) predicted가 있는 것의 `hit_count` = 두 목록에 모두 있는 null 아닌 선수 수. 값이 같으면 쓰지 않고 그 행의 `fetched_at`은 건드리지 않는다. 공식·실제가 다시 적재돼 선수가 바뀌면 그 적재 뒤에 고쳐진다
- 언제: (1) `fpl-bootstrap`·`fpl-history`·`football-data-matches`·`api-football-fixtures`·`api-football-lineups`·`api-football-squads`(12-06, 자리 짝) 적재(넣은 행 > 0)가 마지막 성공한 계산보다 늦게 끝났거나 (2) 대상 중 예상 행이 없는 (경기, 팀)이 있을 때(시간이 지나 창에 새로 들어온 경기). 적재는 값이 같아도 행 수를 세므로 실제로는 2시간마다, 라인업 창에서는 5분마다 돈다(쿼리 몇 번, 1초 안). 실패 뒤 60분 백오프, 15분 안의 `running`은 건너뜀, Lambda 남은 시간 20초 미만이면 다음 실행에 넘긴다. `{"mode": "lineups"}`는 언제나 계산한다
- 기록: `collection_runs`의 `source = 'predicted-lineups'`(`/api/meta/freshness`에 항목 하나). status는 success·failed만이고, 11명을 못 채운 팀(`short`)·`notReady`·`basis`(previous·seasonTop·gapMax)·`skipped`·`grid`(`placed`·`notPlaced`, 기준 경기 실제 라인업에서 `players.apifootball_id`로 찾은 자리 수 `viaApiId`·못 찾은 자리 수 `unresolved`의 대상별 합, 그런 대상 목록 `teams`, 다시 고른 (경기, 팀) 수 `refilled`)·`gridMissing`·`refills`(다시 고른 대상과 빠진·들어온 선수 `{matchId, teamId, out, in}`)는 details에 둔다(`key`·`skippedBy`는 넣지 않는다: pending·Elo·freshness가 그 키로 적재 행을 가려낸다). 결과에는 `"lineups": {...}`로 붙는다
- 테스트는 `@pytest.mark.lineups`에서만 적재 뒤에 돈다(`tests/conftest.py`의 `no_lineups_unless_marked`, Elo와 같은 방식)

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set mode=lineups
```

**팀원 모델 결과** (9-a, `docs/intent/stage-9a-model-link.md`, `load_to_rds/model_predictions.py`·`model_results.py`, `tools/upload_model_outputs.py`)

- 전달: 팀원이 배치 결과를 전용 브랜치 `model-outputs`(main과 이력을 나누지 않는 orphan 브랜치)에 push하면, 영훈이 `infra/aws/upload-model-outputs.ps1`(세션 시작 때는 `session-start.ps1` 6b단계)로 그 브랜치를 fetch해 원본 저장소에 올리고 적재한다. Claude Code는 fetch·push하지 않는다
- 브랜치 구조 (파일 이름의 시각 = 계산 시각 UTC, 올린 파일은 고치거나 지우지 않는다). 다른 경로(README 등)는 무시한다

```
predictions/predictions_20261120T010203Z.csv     ← 팀원 predictions_history 사본 이름 그대로
ratings/ratings_20261120T010203Z.json
simulation/simulation_20261120T010203Z.json
performance/performance_20261120T010203Z.json
```

- 키: `raw/model-{종류}/{계산 날짜}/{계산 시각 HHmmss}.{csv|json}` (초까지. 11-19에 배치가 같은 분에 두 번 돌았다: 15:54:28·15:54:45). 같은 파일은 언제 올려도 같은 키다. 키가 이미 있으면 내용을 비교해 같으면 건너뛰고(`unchanged`), 다르면 덮지 않고 `conflict`로 알린다(같은 초에 다른 파일이 생긴 경우: 뒤의 것이 빠진다. 팀원이 다시 돌린 결과를 새 시각의 파일로 올리면 된다). S3는 목록의 ETag(SSE-S3 단일 PUT = 본문 MD5)로, 로컬은 바이트로 비교한다
- 바이트: git 저장소의 blob을 그대로 읽는다(`git cat-file --batch`). 이 PC의 `core.autocrlf` 같은 설정과 관계없이 S3 바이트가 같다
- 올리기 전 검사: 적재와 같은 파싱 함수(DB 없이). 형식이 틀린 파일은 올리지 않는다(`invalid`, 종료 코드 1, 적재 ERROR 알람이 나지 않게). 파일 이름 시각 = 키 시각(초까지) = 파일 안 시각이어야 한다: 예측 CSV는 `predicted_at`, 결과 JSON은 `asOf`(필수). 적재 파싱도 키 시각과 비교하므로 다른 경로로 들어온 파일도 같은 규칙을 지킨다
- 예측 CSV 열: 팀원 `predictions.csv` 열 + `home_apifootball_id`·`away_apifootball_id`(API-Football 팀 ID, 11-20 요청. 답이 오면 `model_predictions.HOME_TEAM`·`AWAY_TEAM`만 바꾼다). 경기는 시즌(`kickoff_utc`로 계산) + 팀 쌍으로 찾는다. `matches.apifootball_fixture_id`는 예정 경기에 비어 있어 `fixture_id`로는 못 찾는다. 경기 키 열은 `fixture_id`(API-Football, 팀원 PC 배치)·`match_id`(우리 `matches.match_id`, 9-b 예측 배치 Lambda의 `MODEL_SOURCE=rds`) 중 정확히 하나다. `match_id` 파일은 팀 쌍으로 찾은 경기가 그 `match_id`여야 하고(다르면 파일 실패), 이력의 `fixture_id`는 NULL이다(그래서 `fixture_id IS NULL`이면 Lambda가 만든 행). 허용 모델 버전은 `model_predictions.ALLOWED_MODEL_VERSIONS`(`xg-poisson-v1`)
- 킥오프 전 규칙: 파일의 `predicted_at`(팀원 배치가 계산한 시각)과 DB `kickoff_at`을 비교한다. 킥오프 뒤 줄은 이력에도 쓰지 않는다(`afterKickoff`). 늦게 올라와도 킥오프 전 계산이면 인정하고, 표시 행은 킥오프 전 줄 중 가장 늦은 것이다(적재마다 그 모델의 시즌 전체를 다시 고른다). 킥오프가 미뤄져 예전에 `afterKickoff`로 버린 줄을 살리려면 그 키를 `--set key=...`로 다시 적재한다
- 이력: 팀원 파일은 모든 계산, Elo 기준선은 값이 바뀐 계산을 `prediction_history`에 남긴다. API는 확률이 바뀐 시점만 보인다
- 결과 JSON: 최상위 `modelVersion`이 있어야 하고, 경기는 `fixtureId`(API-Football), 팀은 `{apifootballId, name}`(API-Football 팀 ID)으로 적는다. 팀원 배치는 API-Football 데이터만 써서 우리 `teams.team_id`(football-data 팀 ID)를 모르기 때문이다. 적재가 우리 `matchId`를 붙이고(9-b Lambda 파일은 처음부터 `matchId`: 한 파일에 한 종류만, 모든 `matchId`가 `matches`에 있어야 하고, 적재가 옆에 `fixtureId`(`matches.apifootball_fixture_id`, 없으면 null)를 붙여 응답 모양이 같다), 팀 객체를 `teams.apifootball_id`로 찾아 우리 팀 요약 `{id, name, shortName, tla, nameKo, crestUrl}`으로 바꾼다(모든 깊이: `items[].team`, `titleTrend[].items[].team`, `keyMatch.team`)
- 적재 창: 키 날짜가 계산 날짜라 며칠 늦게 올리면 기본 창(예약 2일, 세션 8일) 밖이다. 도구 결과의 `days`(브랜치에서 가장 오래된 파일부터 오늘까지, 2~60)와 `sources`(모델 원본 넷)로 pending을 부른다

```powershell
# 로컬 (data/raw): 팀원 브랜치를 fetch한 뒤
lambdas\.venv\Scripts\python.exe lambdas\tools\upload_model_outputs.py --ref origin/model-outputs --storage local --dry-run
lambdas\.venv\Scripts\python.exe lambdas\tools\upload_model_outputs.py --ref origin/model-outputs --storage local
# 그다음 pending을 days·sources로 (event.json: {"mode": "pending", "days": <결과의 days>, "sources": [<결과의 sources>]})
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --event-file event.json
# fetch부터 적재까지 한 번에: .\infra\aws\upload-model-outputs.ps1 -Local
```

**예측 배치** (9-b, `predict_batch/handler.py`, `infra/runbook.md` 1-g)

- 하는 일: 팀원 `daily_batch.py`의 3·4단계를 그대로 실행한다: `python model/step3_model.py --predict-only` → `python model/export_outputs.py --stamp <계산 시각>`(`MODEL_SOURCE=rds`). 수집·변환·브랜치 올리기는 하지 않는다. 입력은 RDS(`matches`·`teams`·`match_stats` xG·`fduk_results`, 사용자 `epl_predict`)와 고정 파일 둘(538 엑셀, 2025 이하 API-Football CSV)
- 실행마다 새 폴더: 팀원 `DATA_DIR`은 import 때 `MODEL_DATA_DIR`로 한 번 정해지므로 두 단계를 매번 새 자식 프로세스로 돌리고 `MODEL_DATA_DIR = /tmp/predict-batch/run-*/data`를 넘긴다. 끝나면 지우고, 시간 초과로 남은 지난 `run-*`는 다음 실행이 먼저 지운다(핸들러가 만든 것만: 표시 파일 `.epl-predict-batch-run`이 있는 진짜 폴더. 링크·정션·표시 없는 `run-*`는 남기고 경고). warm 컨테이너가 지난 실행 파일을 읽지 않는다
- 결과: `raw/model-{predictions,ratings,simulation,performance}/{날짜}/{HHmmss}`. 시각 = 예측 CSV의 `predicted_at`(예정 경기가 없으면 지금 초, 그때는 결과 3종만) = 결과 JSON `asOf`. rds 입력이라 경기 키는 `match_id`·`matchId`다(위 '팀원 모델 결과'). 적재와 같은 `parse`로 예측 CSV는 export 전에, 결과 3종은 export 뒤에 검사하고, 검사가 하나라도 틀리면 아무것도 쓰지 않는다. 예측 CSV를 먼저 쓴다
- 실패: 예외를 ERROR 한 줄로 남기고 다시 던진다(`epl-failed-runs`·`epl-lambda-errors`). 모델 단계가 실패하면 그 stderr 끝 20줄이, 시간 초과면 그때까지 받은 stdout·stderr 끝 20줄씩이 오류 문장에 들어간다. 자식 제한 시간 = Lambda 남은 시간 − 20초
- export만 실패할 때(H1 보험, 9-b 리뷰): export 단계가 종료 코드 ≠ 0·시간 초과·남은 시간 없음으로 끝나면 검사를 통과한 예측 CSV만 저장하고 `ExportFailed`로 실패한다(알람 둘은 그대로). 오류 첫 줄은 `export failed, saved the predictions only (<키>); ratings, simulation and performance were not written`, 그 뒤가 export의 원래 오류다. 결과 3종(레이팅·시뮬레이션·성적)은 지난 값이 그대로 보이고 경기 예측은 계속 바뀐다. 예정 경기가 없어 CSV가 없으면 아무것도 쓰지 않는다. CSV 저장까지 실패하면 두 오류를 함께 담은 `PredictError`다
- 12-11 문제(해결, 팀원 9f664e4): `export_outputs.state()`가 0라운드 상태의 남은 짝을 오늘 날짜에 두어, 지난 시즌 마지막 경기에서 200일을 넘으면(실제 데이터 **2026-12-11부터**) `check_stints`가 멈추던 문제다. 팀원 수정은 그 날짜를 반영한 마지막 경기 다음 날로 둔다. `tests/test_predict_batch_gap.py`가 201일 간격에서 4종 저장·적재를, 같은 데이터에서 export가 시간 초과로 멈출 때 예측만 저장(위 H1)을 본다(runbook 1-g '해결된 위험')
- 고정 입력: zip 안 `predict_batch/inputs/`(build_zips가 리포 `data/model/`에서 sha256을 확인해 넣는다, 소스 폴더에는 두지 않는다). 로컬에서는 `MODEL_INPUT_DIR`(기본 리포 `data/model`), 작업 폴더는 `PREDICT_WORK_DIR`(기본 임시 폴더). 고정 sha가 없거나 다르면 build_zips가 predict_batch만 건너뛴다
- 패키지: zip에 동봉(레이어 아님, runbook 1-g의 이유). `requirements-predict.txt`(버전·sha256, `--no-deps --require-hashes`). scikit-learn·scipy는 없다(팀원 배치는 numpy 전용, 테스트가 막고 돌린다)
- 로컬 실행: `lambdas\.venv\Scripts\python.exe lambdas\run_local.py predict_batch`(DB·입력 환경변수 필요, `STORAGE=local`이면 리포 `data/raw/`). 시간·메모리 실측은 `lambdas\tools\measure_predict_batch.py --synthetic`(Docker, 합성 전체 크기, 11-29 로컬 17초·자식 최대 133 MB)
- 테스트(`tests/test_predict_batch.py`, 실제 크기 합성 데이터 `tests/predict_batch_data.py`): 핸들러 결과 = 팀원 CLI 결과(숫자 1e-9), `MODEL_DATA_DIR`이 없으면 바꾸기 전 `model/`과 파일 바이트가 같다(실행 시각 `predicted_at` 한 칸 제외, `tests/test_model_data_dir.py`도), 적재까지, 실행 폴더·쓰기 전 검사·실패·S3 순서

**적재는 한 번에 하나**: 모든 적재(원본 하나·pending·run_local)는 트랜잭션 처음에 같은 advisory 잠금 `pg_advisory_xact_lock(LOAD_LOCK_ID)`를 잡고 나서 쓴다(`load_to_rds/handler.py`). 8단계 Lambda는 예약 동시성 1이라 Lambda끼리는 겹치지 않고, 이 잠금은 Lambda 밖(run_local·psql)의 적재와 겹칠 때 DB가 줄 세우는 것이다. 트랜잭션 잠금이라 커밋·롤백하면 바로 풀리고, 클라이언트가 트랜잭션 도중 죽으면 서버가 30초(idle_in_transaction) 뒤 세션을 끝내 풀린다. 기다림은 `statement_timeout`(기본 60초)까지이고 넘으면 그 적재가 실패로 남는다(pending이면 시도 1번).

## 테스트

```powershell
cd lambdas
.venv\Scripts\python.exe -m pytest
```

DB 테스트는 Testcontainers로 PostgreSQL 16을 띄우고 `backend/src/main/resources/db/migration`의 V1부터 순서대로 적용한다. Docker Desktop이 켜져 있어야 하고, 로컬 개발 DB는 쓰지 않는다.

적재 뒤 Elo 기준선은 `@pytest.mark.elo` 테스트에서만 돈다(`tests/conftest.py`). `tests/test_elo_baseline_equivalence.py`는 `model/evaluation.py`를 import해 같은 계산인지 보므로 requirements-dev.txt의 numpy·pandas·scikit-learn이 필요하다.

## 배포용 zip (8단계)

`build_zips.py`가 함수마다 zip 하나를 `lambdas/build/lambda/`(gitignore)에 만든다. AWS는 부르지 않는다(올리기는 `infra/aws` 스크립트).

```powershell
cd lambdas
.venv\Scripts\python.exe build_zips.py                     # 8개 모두
.venv\Scripts\python.exe build_zips.py --only load_to_rds  # 하나만
```

```
collect_fpl.zip            load_to_rds.zip
  collect_fpl/*.py           load_to_rds/*.py
  common/*.py                common/*.py
                             load_to_rds/elo_baseline_v1.json               ← Elo 기준선 계수 (build_zips.DATA_FILES)
                             pg8000/ scramp/ asn1crypto/ dateutil/ six.py   ← requirements.txt (Lambda용 휠)
                             certs/global-bundle.pem                         ← RDS CA (DB_SSLROOTCERT=/var/task/certs/global-bundle.pem)
```

`collect_news.zip`에는 `collect_news/feeds.json`(피드 표)도 들어간다(수집 함수 중 데이터 파일이 있는 것은 이것뿐, `build_zips.DATA_FILES`).

- 폴더 구조를 그대로 두므로 핸들러는 `<함수폴더>.handler.handler`다(예: `load_to_rds.handler.handler`)
- 소스는 `.py`만 넣는다. `tests/`, `tools/`, `run_local.py`, `__pycache__`, `.env*`, 그 밖의 pem은 들어가지 않는다(만들 때 한 번 더 검사한다)
- `.py`가 아닌 파일은 `build_zips.DATA_FILES`에 적은 것만 넣는다(load_to_rds의 계수 JSON). 없으면 빌드가 멈춘다
- 패키지는 `pip install --platform manylinux2014_x86_64 --python-version 3.13 --only-binary=:all:`로 Lambda(python3.13, x86_64)용 휠만 받는다. 수집 함수는 표준 라이브러리와 런타임 boto3만 쓰므로 패키지를 넣지 않는다
- 같은 입력이면 같은 zip이 나온다(항목 정렬, 시각 1980-01-01, 권한 644). 그래서 `requirements.txt`는 pg8000이 쓰는 패키지까지 버전을 고정한다. `manifest.json`에 zip별 sha256·패키지 버전·커밋과 CA 정보를 남긴다
- **CA 파일**: `https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem`을 받아 `infra/certs/global-bundle.pem`에 둔다(`*.pem`은 gitignore라 커밋되지 않는다). 없거나, 인증서로 읽을 수 없거나, 개인 키가 섞였거나, 지금 유효한 인증서가 하나도 없으면 빌드가 멈춘다. 인증서 개수·sha256·가장 이른 만료일을 출력한다
- 50MB가 넘는 zip은 콘솔·CLI로 바로 올릴 수 없다(CloudFormation은 늘 S3를 거친다). `manifest.json`의 `directUploadOk`

**boto3 버전**: 원본 덮어쓰기 금지는 S3 `PutObject`의 `IfNoneMatch`로 하므로 botocore 1.35.2 이상이 필요하다. Lambda 문서에는 런타임의 boto3 버전이 나와 있지 않아 배포 뒤 확인한다. boto3 없이 올린 load_to_rds를 `{"source": "__probe__"}`로 실행하면 `S3Storage`가 시작할 때(외부 호출·DB 접속 전) 버전을 확인한다.

- `Unknown source: '__probe__'` → 런타임 boto3로 충분하다
- `boto3/botocore is too old for S3 IfNoneMatch` → `build_zips.py --bundle-boto3`로 다시 만든다. predict_batch를 뺀 모든 zip에 requirements-dev.txt와 같은 boto3·botocore(1.43.121)를 넣는다(zip이 수십 MB 커진다). predict_batch는 패키지를 해시 고정(`--require-hashes`)으로 받아 해시 없는 boto3를 더할 수 없으므로 런타임 boto3를 쓰고, 빌드는 경고 한 줄을 내고 끝까지 간다(manifest의 함수별 `boto3Bundled`, 9-b 리뷰 L7). 런타임 boto3가 정말 오래됐으면 예측 배치는 시작할 때 이 오류로 멈춘다(알람)

zip 내용 테스트는 `tests/test_build_zips.py`다(pip 대신 가짜 설치기). 실제 PyPI 휠로 확인하려면 `BUILD_ZIPS_REAL_PIP=1`을 주고 돌린다.

**응답을 잃은 재시도의 412·409 (8단계 리뷰 항목)**: boto3 표준 재시도는 연결 오류·5xx 등에서 같은 PUT을 다시 보낸다. 첫 PUT이 저장됐는데 응답만 잃었으면 다시 보낸 PUT은 `IfNoneMatch` 때문에 412를 받는다(AWS 문서: 키가 있으면 412). 그대로 두면 원본은 저장됐는데 실행이 예외로 끝나 거짓 알람이 난다. 그래서 원본(`raw/`) 키에서 412를 받으면 `HeadObject`의 ETag를 보낸 본문의 MD5와 비교해 같으면 저장된 것으로 보고 WARNING을 남긴다. SSE-S3 단일 PUT의 ETag가 본문 MD5라는 데 기대므로 버킷 기본 암호화는 SSE-S3로 둔다(`infra/aws`). 확인하지 못하거나 다르면 지금처럼 `already exists` 오류다. 자리 파일(`reservations/`)은 모두 빈 파일이라 내 것과 다른 실행의 것을 가를 수 없어 412면 지금처럼 '다른 실행'으로 멈춘다(남은 파일은 수명 주기 규칙이 지운다). 409(`ConditionalRequestConflict`)는 조건부 쓰기 도중 충돌하는 작업(예: 그 키의 삭제)이 먼저 끝났을 때 난다. PutObject 문서는 다시 올리라고 한다. 같은 키에 조건부 쓰기가 동시에 오면 409가 아니라 먼저 끝난 쪽만 저장되고 나머지는 412다.

- **자리 파일**: 앞 실행이 `finally`에서 지우는 것과 겹칠 수 있다. 외부 호출 전이라 **한 번 다시 올린다**(저장 여유와 관계없음). 다시 올려 409나 412면 '다른 실행'으로 멈추고, 성공하면 `reserve()`가 원본이 있는지 본다
- **원본**: 지우는 코드도 수명 주기 규칙도 없어 나지 않는다. 마지막 호출 뒤라 다시 올리지 않고 오류로 끝낸다(저장 여유는 PUT·HEAD와 자리 파일마다 DELETE 기준, 아래 '제한 시간')

로컬 테스트는 `requirements-dev.txt`의 boto3와 가짜 S3(moto)로 저장·덮어쓰기 금지(412·409)·응답을 잃은 재시도·자리 파일·목록 페이지를 확인한다(`tests/test_s3_storage.py`, 가짜 자격 증명만 쓰고 AWS에 닿지 않음). 실제 버킷 확인은 8단계.

제한 시간: 수집 함수 8개는 같은 규칙(`common/deadline.py`)으로 남은 실행 시간을 본다(collect_player_info `wikidata`는 호출 한 번이 90초까지라 30초 대신 90초로 센다). 외부 호출마다 먼저 `남은 시간 >= 호출 간격(첫 호출은 0) + HTTP 대기 최대 30초 + 저장 여유`인지 확인하고, 모자라면 남은 호출을 하지 않고 받은 것을 저장한 뒤 결과의 `skipped`에 `overTime`으로 남긴다(`status`는 `failed`). 그래서 Lambda가 시간 초과로 끝나 받은 원본을 버리는 일은 없다. 로컬 실행(`run_local.py`, context 없음)에는 적용하지 않는다.

- 이름: API-Football 수집 함수는 경기 `overTime`, 날짜 조회 `dateQueryOverTime`. collect_fpl·collect_football_data·collect_football_data_uk는 받지 못한 source를 `overTime`에, collect_fpl_history는 `roundsOverTime`·`summariesOverTime`에 남긴다(받지 못한 선수는 `summariesNotFetched`에도 들어간다).
- Lambda 제한 시간은 첫 호출에 필요한 시간(자리 파일 1개면 75초, 2개인 collect_fpl·collect_football_data는 88초)보다 길게 둔다. 그보다 짧으면 한 번도 부르지 않고 `overTime`으로 끝난다.
- 한 번에 다 받으려면 대략 `호출 수 × (호출 간격 + 응답 시간) + 75초`(2개면 88초)가 들게 둔다. collect_lineups 기본 12회·collect_match_stats 기본 15회는 응답이 보통 1초 안이라 2~3분이면 된다. 넘친 경기는 다음 실행에서 받는다. collect_fpl_history는 라운드를 나눠 다시 실행한다(FPL은 호출 한도가 없다).
- 30초는 HTTP 소켓 대기 한 번의 상한이라 응답이 아주 느리게 조금씩 오면 넘을 수 있다. 저장 여유 중 S3 최악 시간을 뺀 6초가 그 일부를 덮는다.
- 저장 여유 (`common/deadline.save_margin_seconds`): 마지막 호출 뒤 S3 호출은 원본 저장(PutObject), 412를 받으면 본문 확인(HeadObject, 아래), 그리고 `reserve()`가 잡은 자리 파일마다 삭제(DeleteObject)다. S3 클라이언트(`common/storage.s3_client`)는 연결 2초·응답 대기 4초·최대 2번 시도(표준 재시도, 재시도 대기 최대 1초)라 한 번에 최악 13초다. 그래서 자리 파일 1개면 3 × 13 + 6 = **45초**(11-16, 30초에서 늘림), 원본 두 종류를 받는 collect_fpl·collect_football_data는 자리 파일 2개라 4 × 13 + 6 = **58초**(11-18 리뷰에서 발견)다. boto3 기본값(연결·응답 각 60초, 5번 시도)이면 저장 한 번이 몇 분 걸릴 수 있어 상한을 뒀다. VPC 안 load-to-rds에 S3 엔드포인트가 없을 때도 같은 상한 안에 실패한다. 서버가 `x-amz-retry-after` 헤더를 주면 재시도 대기가 5초까지 늘 수 있다(S3 PutObject는 주지 않는 것으로 알고 있다, 확인 안 함). 응답 대기 4초는 소켓 한 번 대기의 상한이라 큰 원본(collect_fpl_history 수 MB) 업로드 전체 시간을 자르지 않는다.

## 운영 메모

- **사이트 주소가 바뀌면 리디렉션 오류로 멈춘다.** `common/http.py`는 리디렉션을 따라가지 않으므로(API 키 헤더를 다른 호스트로 보내지 않으려고) 외부 사이트가 주소를 옮기면 수집 함수가 `GET <URL> failed with HTTP 30x: redirect to <Location> (not followed)`로 실패한다. 오류의 `Location`으로 그 함수의 URL 상수(`BASE_URL`·`URL`)와 그 URL을 확인하는 테스트를 고친다. 리디렉션을 따라가게 바꾸지 않는다
- 11-10 실제 호출 확인: football-data.co.uk만 `www.football-data.co.uk` → `football-data.co.uk`로 302 리디렉션되어 `collect_football_data_uk`의 URL을 www 없는 주소로 바꿨다. FPL(`fantasy.premierleague.com/api`)·football-data.org(`api.football-data.org/v4`)는 200, API-Football(`v3.football.api-sports.io`)도 11-10에 따로 확인해 리디렉션 없음
