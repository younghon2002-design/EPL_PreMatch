# EPL_PreMatch
클라우드 컴퓨팅 팀 프로젝트

## 폴더 구조

```
backend/    Spring Boot API (Java 17, Gradle)
frontend/   React (Vite)
lambdas/    수집·적재·예측 Lambda 함수 (함수별 폴더)
model/      예측 모델 학습 코드 (collect_xg.py 등)
data/       학습용 원본 데이터 (커밋 금지)
infra/      배포 스크립트, AWS 설정 메모
docs/       기획 문서
```

## 로컬 실행

JDK 17과 Node.js(`^20.19.0` 또는 `>=22.12.0`)가 필요하다. API 키 등 환경변수의 이름은 `.env.example`에 있다.

**로컬 DB** (Docker Desktop 필요)

1. 리포 루트 `.env`에 `DB_USER`와 `DB_PASSWORD`를 넣는다
2. 리포 루트에서 `docker compose up -d`를 실행한다
3. `backend`에서 `.\gradlew.bat bootRun`을 실행한다

Java가 없어도 `docker compose up -d`만 하면 PostgreSQL이 뜨고, Flyway 컨테이너가 스키마와 20개 팀 데이터까지 만든다. 백엔드 테스트(`.\gradlew.bat build`)는 Testcontainers로 별도 PostgreSQL을 띄우므로 Docker가 켜져 있어야 한다.

> 주의: `docker compose down -v`는 볼륨까지 지워서 DB 데이터가 전부 사라진다. 컨테이너만 멈추려면 `docker compose down`(볼륨 유지)을 쓴다.

**개발용 데이터** (가짜 경기·선수·뉴스·순위, 실제 기록 아님)

화면을 만들 때 쓸 데이터를 로컬 DB에 넣는다. 테스트가 쓰는 파일과 같고, 여러 번 실행해도 중복되지 않는다. 리포 루트에서 실행한다.

```powershell
docker compose cp backend/src/test/resources/dev-seed.sql db:/tmp/dev-seed.sql
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /tmp/dev-seed.sql'
```

시드 파일이 바뀌면(2-2b: 선수 경기 기록·라인업·투표 추가) 위 두 명령을 다시 실행한다. 새 행만 들어가고 이미 있는 행(투표 수 등)은 그대로 둔다.

API 응답 규칙은 [docs/api/conventions.md](docs/api/conventions.md), 실제 응답 예시는 [docs/api/2-2a-examples.md](docs/api/2-2a-examples.md)·[docs/api/2-2b-examples.md](docs/api/2-2b-examples.md)에 있다.

**백엔드** (http://localhost:8080, 헬스 체크 `/actuator/health`)

```powershell
cd backend
.\gradlew.bat bootRun
```

**프론트엔드** (http://localhost:5173)

```powershell
cd frontend
npm install
npm run dev
```

개발 서버는 `/api`와 `/actuator` 요청을 백엔드로 넘긴다. 백엔드를 켜 두면 첫 화면에 "백엔드 연결됨"이 표시된다.

## 문서

기준 문서는 docs/PLAN.md와 docs/MODEL_PLAN.md이다.

- [docs/PLAN.md](docs/PLAN.md): 서비스 구현 기획서
- [docs/MODEL_PLAN.md](docs/MODEL_PLAN.md): 예측 모델 기획서
- [docs/intent/mvp-scope.md](docs/intent/mvp-scope.md): 12월 평가까지의 범위 합의
