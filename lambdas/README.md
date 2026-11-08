# lambdas

수집·적재·예측 Lambda 함수를 함수별 폴더로 둔다.

- 폴더 이름은 함수 이름을 snake_case로 쓴다 (예: `lambdas/collect_fpl/`)
- 언어는 Python이다 (Lambda 런타임 Python 3.12)
- DB 드라이버는 pg8000을 쓴다
- API 키는 환경변수 또는 Secrets Manager에서 읽고, 코드·커밋에 넣지 않는다

## 구성

| 폴더 | 내용 |
| --- | --- |
| `common/` | 함수들이 같이 쓰는 모듈: `config`(환경변수), `storage`(원본 저장), `db`(pg8000 연결·트랜잭션), `runs`(collection_runs 기록), `http`(외부 API GET) |
| `collect_football_data/` | football-data.org 시즌 전체 경기·순위 → 원본 저장. VPC 밖이라 DB에 접근하지 않는다 |
| `load_to_rds/` | 원본 → RDS upsert. VPC 안. 3-1은 football-data 경기·순위만 |
| `tests/` | pytest. `fixtures/`는 실제 응답을 줄인 사본 (`data/`는 커밋 금지라서) |
| `run_local.py` | 함수를 로컬에서 한 번 실행 |

**원본 키**: `raw/{source}/{YYYY-MM-DD}/{HHmm}.json` (UTC, PLAN 9절). `STORAGE=local`이면 리포 루트 `data/` 아래, `s3`면 `S3_BUCKET`에 같은 키로 둔다. 키가 분 단위라 같은 source를 같은 분에 두 번 저장하면 덮어쓰지 않고 오류를 낸다. 1분 뒤 다시 실행한다.

**collection_runs**: 수집 함수는 DB에 닿지 않으므로 load-to-rds가 쓴다. `source`는 데이터를 만든 수집 함수 이름(`collect-football-data`)이라 `/api/meta/freshness`의 '마지막 성공'은 적재까지 끝난 시각이다.

## 환경변수

| 이름 | 쓰는 함수 | 설명 |
| --- | --- | --- |
| `FOOTBALL_DATA_TOKEN` | collect_football_data | football-data.org 키 (`X-Auth-Token`) |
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

```powershell
# 시즌 2026 경기·순위 수집 → data/raw/football-data-matches/..., data/raw/football-data-standings/...
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_football_data --event '{\"season\": 2026}'

# 가장 최근 원본을 .env의 DB에 적재 (로컬 개발 DB에는 시드 데이터를 지운 뒤에만)
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --event '{\"source\": \"football-data-matches\"}'
lambdas\.venv\Scripts\python.exe lambdas\run_local.py load_to_rds --event '{\"source\": \"football-data-standings\"}'
```

Windows PowerShell 5.1은 인자 안의 큰따옴표를 지우므로 위처럼 `\"`로 쓴다. PowerShell 7과 bash는 `--event '{"season": 2026}'` 그대로 된다. 따옴표가 번거로우면 JSON 파일을 만들어 `--event-file event.json`으로 넘긴다.

load_to_rds의 event는 `{"source": ...}`(가장 최근 원본), `{"source": ..., "key": "raw/.../1425.json"}`(지정한 원본), S3 업로드 이벤트(`Records[0].s3.object.key`) 중 하나다.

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
