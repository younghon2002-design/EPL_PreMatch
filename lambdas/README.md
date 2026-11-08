# lambdas

수집·적재·예측 Lambda 함수를 함수별 폴더로 둔다.

- 폴더 이름은 함수 이름을 snake_case로 쓴다 (예: `lambdas/collect_fpl/`)
- 언어는 Python이다 (Lambda 런타임 Python 3.12)
- DB 드라이버는 pg8000을 쓴다
- API 키는 환경변수 또는 Secrets Manager에서 읽고, 코드·커밋에 넣지 않는다

## 구성

| 폴더 | 내용 |
| --- | --- |
| `common/` | 함수들이 같이 쓰는 모듈: `config`(환경변수), `storage`(원본 저장), `db`(pg8000 연결·트랜잭션), `runs`(collection_runs 기록), `http`(외부 API GET), `fpl`(FPL 호출 설정과 '경기별로 나눌 수 있는 기록인가' 판단) |
| `collect_football_data/` | football-data.org 시즌 전체 경기·순위 |
| `collect_fpl/` | FPL bootstrap-static(선수·부상·팀·라운드), fixtures |
| `collect_fpl_history/` | FPL 라운드별 선수 기록(live) + 필요한 선수만 element-summary. `collect_fpl`의 최근 원본을 읽으므로 그 뒤에 실행 |
| `collect_football_data_uk/` | football-data.co.uk 이번 시즌 E0.csv (경기별 xG) |
| `collect_match_stats/` | API-Football 끝난 EPL 경기의 경기 정보·통계·실제 라인업 (경기 ID 조회 1회 = 경기 1개). PLAN 9절 collect-match-stats |
| `tools/import_api_football_manual.py` | 일회성: 수동 저장한 API-Football 원본(`data/apifootball/season2026`)을 표준 원본 묶음으로 바꿔 `data/raw/`에 넣는다 (외부 호출 없음) |
| `load_to_rds/` | 원본 → RDS upsert. VPC 안 |
| `tests/` | pytest. `fixtures/`는 실제 응답을 줄인 사본 (`data/`는 커밋 금지라서) |
| `run_local.py` | 함수를 로컬에서 한 번 실행 |

수집 함수는 모두 VPC 밖이라 DB에 접근하지 않는다.

**원본 키**: `raw/{source}/{YYYY-MM-DD}/{HHmm}.json` (UTC, PLAN 9절). CSV 원본만 받은 그대로 두려고 확장자가 `.csv`다. `STORAGE=local`이면 리포 루트 `data/` 아래, `s3`면 `S3_BUCKET`에 같은 키로 둔다. 키가 분 단위라 같은 source를 같은 분에 두 번 저장하면 덮어쓰지 않고 오류를 낸다. 1분 뒤 다시 실행한다.

**collection_runs**: 수집 함수는 DB에 닿지 않으므로 load-to-rds가 쓴다. `source`는 데이터를 만든 수집 함수 이름이라 `/api/meta/freshness`의 '마지막 성공'은 적재까지 끝난 시각이다.

| 원본 source | 수집 함수 (collection_runs.source) | 적재 대상 |
| --- | --- | --- |
| `football-data-matches` | collect-football-data | matches |
| `football-data-standings` | collect-football-data | standings (TOTAL 표) |
| `fpl-bootstrap` | collect-fpl | players (팀은 `teams.fpl_id`로 매핑, aliases는 그대로) |
| `fpl-fixtures` | collect-fpl | `matches.fpl_fixture_id`만 (시즌 안의 홈·원정 팀 쌍으로 매칭) |
| `fpl-history` | collect-fpl-history | player_match_stats (끝난 경기만, 출전 0분은 저장 안 함) |
| `football-data-uk-e0` (.csv) | collect-football-data-uk | `matches.home_xg`, `away_xg`, `xg_source`만 (팀 이름은 `teams.fduk_name`, 배당은 원본에만) |
| `api-football-fixtures` | collect-match-stats | `matches.apifootball_fixture_id`, match_stats(팀별 통계 원본), lineups(kind=actual), `players.apifootball_id` |

**API-Football 선발 매핑**: 저장된 `players.apifootball_id`가 있으면 그것을 쓰고, 없으면 그 경기·그 팀의 FPL 선발(`player_match_stats.started`) 안에서 이름(악센트·대소문자 무시: 전체 → 성 → 마지막 단어 → 겹치는 단어) → 포지션 → 남은 후보가 하나씩이면 짝을 짓는다. 찾은 짝은 `players.apifootball_id`에 저장한다. 같은 FPL 선수에 다른 API 선수가 붙는 충돌은 저장하지 않고 `conflicts`로, 못 찾은 선발은 `player_id` null로 남기고 `unmapped`로 돌려준다. 적재 결과의 `lineupCheck`에 매핑률과 FPL 선발과의 일치 수가 나온다. 라인업 `players`는 backend `Lineup.Slot` 형식 `{player_id, line, order, badge}` 그대로다(키를 더 넣으면 backend가 읽지 못한다). 원래 자리(`grid`)는 원본에만 있다.

**경기별 선수 기록 나누기**: FPL live는 라운드 합계라, 그 라운드에 경기가 둘이거나(더블 게임위크) 지금 소속 팀이 그 경기 팀이 아니면(이적. 합류일이 킥오프보다 늦은 경우 포함) 경기 하나에 붙일 수 없다. 이런 선수만 `collect_fpl_history`가 element-summary를 받아 두고, load-to-rds는 그 경기별 기록과 그때 소속(`was_home`)을 쓴다. 판단 규칙은 `common/fpl.py` 하나를 수집·적재가 같이 쓴다.

## 환경변수

| 이름 | 쓰는 함수 | 설명 |
| --- | --- | --- |
| `FOOTBALL_DATA_TOKEN` | collect_football_data | football-data.org 키 (`X-Auth-Token`). FPL·football-data.co.uk는 키가 없다 |
| `APIFOOTBALL_KEY` | collect_match_stats | API-Football 키 (`x-apisports-key`). 무료 플랜 하루 100회, UTC 00:00(한국 오전 9시) 초기화 |
| `DB_URL`, `DB_USER`, `DB_PASSWORD` | load_to_rds | `DB_URL`은 `jdbc:postgresql://host:port/db`, 비우면 `localhost:5432/epl` |
| `STORAGE` | 공통 | `local`(기본) 또는 `s3` |
| `LOCAL_DATA_DIR` | 공통 | `STORAGE=local`일 때 저장 위치, 기본은 리포 루트 `data/` |
| `S3_BUCKET` | 공통 | `STORAGE=s3`일 때 버킷 |

## 로컬 실행

처음 한 번 (리포 루트에서):

```powershell
py -3.12 -m venv lambdas\.venv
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
```

`collect_match_stats`는 event가 없으면 UTC 어제·오늘 날짜 조회로 끝난 EPL 경기를 찾고, 저장소에 아직 없는 경기만 경기 ID로 받는다(호출 사이 6.5초, 기본 최대 15회). 무료 플랜의 날짜 조회는 UTC 어제·오늘·내일만 되므로, 그보다 지난 경기는 `--set fixtureIds=[1557465]`처럼 경기 ID로 받는다. 최대 호출 수는 `--set limit=5`. 끝나지 않은 경기는 저장하지 않는다.

수동 저장 원본은 처음 한 번만 가져온다(다시 실행해도 이미 있는 경기는 넣지 않는다):

```powershell
lambdas\.venv\Scripts\python.exe lambdas\tools\import_api_football_manual.py --dry-run
lambdas\.venv\Scripts\python.exe lambdas\tools\import_api_football_manual.py
```

`collect_fpl_history`는 event가 없으면 끝난 마지막 라운드와 진행 중인 라운드를 받는다. 개막전부터 다시 받으려면 `--set rounds=all`, 특정 라운드는 `--set rounds=[3,4]`(쉼표 뒤에 공백 없이).

**적재 순서** (가장 최근 원본을 `.env`의 DB에. 로컬 개발 DB에는 시드 데이터를 지운 뒤에만)

앞 단계 데이터가 없으면 그 행은 실패가 아니라 건너뛰고, 결과의 `skippedBy`에 이유별 건수가 나온다(`matchNotFound`, `unknownPlayer`, `unknownTeam` 등). 순서를 틀렸으면 앞 단계를 적재한 뒤 같은 source를 다시 적재하면 된다.

1. `football-data-matches` (경기), `football-data-standings` (순위)
2. `fpl-bootstrap` (선수. 팀만 있으면 된다)
3. `fpl-fixtures` (1의 경기에 FPL 경기 번호 연결)
4. `fpl-history` (2의 선수와 3의 연결이 필요)
5. `football-data-uk-e0` (1의 경기와 V5의 `teams.fduk_name`이 필요)
6. `api-football-fixtures` (1의 경기, 2의 선수, 4의 FPL 선발이 필요. V6의 `players.apifootball_id`에 매핑을 저장한다. 원본 묶음이 여럿이면 `--set key=...`로 하나씩)

```powershell
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-matches
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-standings
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-bootstrap
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-fixtures
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=fpl-history
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=football-data-uk-e0
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --set source=api-football-fixtures
```

`--set KEY=VALUE`는 따옴표 없이 event 필드를 넣는다(여러 번 쓸 수 있고, 값은 JSON으로 읽히면 숫자·목록, 아니면 문자열). JSON을 그대로 넘기려면 `--event`나 `--event-file event.json`을 쓴다. Windows PowerShell 5.1은 인자 안의 큰따옴표를 지우므로 `--event`에는 `'{\"season\": 2026}'`처럼 `\"`를 써야 한다.

load_to_rds의 event는 `{"source": ...}`(가장 최근 원본, `--set source=...`), `{"source": ..., "key": "raw/.../1425.json"}`(지정한 원본, `--set key=...`도 함께), S3 업로드 이벤트(`Records[0].s3.object.key`) 중 하나다.

## 테스트

```powershell
cd lambdas
.venv\Scripts\python.exe -m pytest
```

DB 테스트는 Testcontainers로 PostgreSQL 16을 띄우고 `backend/src/main/resources/db/migration`의 V1부터 순서대로 적용한다. Docker Desktop이 켜져 있어야 하고, 로컬 개발 DB는 쓰지 않는다.

## 배포용 zip (8단계)

함수마다 zip 하나에 그 함수 폴더, `common/`, 런타임 패키지를 함께 넣는다. 폴더 구조를 그대로 두므로 핸들러는 `<함수폴더>.handler.handler`다(예: `load_to_rds.handler.handler`).

```
build/load_to_rds/
  common/            ← lambdas/common 복사
  load_to_rds/       ← lambdas/load_to_rds 복사
  pg8000/ ...        ← pip install -r lambdas/requirements.txt -t build/load_to_rds
```

boto3는 Lambda 런타임에 있어 넣지 않는다. 런타임은 Python 3.12로 맞춘다.
