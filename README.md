# EPL_PreMatch
클라우드 컴퓨팅 팀 프로젝트

## 폴더 구조

```
backend/    Spring Boot API (Java 17, Gradle)
frontend/   React (Vite)
lambdas/    수집·적재·예측 Lambda 함수 (함수별 폴더)
model/      예측 모델 학습 코드 (collect_xg.py 등)
data/       수집 원본(raw/)·샘플·학습용 데이터 (커밋 금지)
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

**개발용 데이터** (`backend/src/test/resources/dev-seed.sql`, 가짜 경기·선수·뉴스·순위)

dev-seed.sql은 테스트 전용이다. 로컬 DB에는 넣지 않는다. 넣으면 실제 수집 데이터와 섞이고, 시드 경기가 실제 경기와 같은 팀 쌍이라 FPL 경기 연결(`fpl-fixtures` 적재)에서 `matches.fpl_fixture_id`의 UNIQUE 제약 위반이 난다.

로컬 DB는 실제 데이터로 채운다. 수집·적재 순서는 [lambdas/README.md](lambdas/README.md)의 '로컬 실행'에 있다.

API 응답 규칙은 [docs/api/conventions.md](docs/api/conventions.md), 실제 응답 예시는 `docs/api/`의 `*-examples.md`(예: [2-2a](docs/api/2-2a-examples.md)·[2-2b](docs/api/2-2b-examples.md), 12-5 베스트 11·선수 평점 [best-xi-ratings](docs/api/best-xi-ratings-examples.md))에 있다.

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

기준 문서는 docs/PLAN.md이다(범위·우선순위는 2절).

- [docs/PLAN.md](docs/PLAN.md): 서비스 구현 기획서 (기준)
- [docs/api/conventions.md](docs/api/conventions.md): API 응답 규칙. 응답 예시는 `docs/api/*-examples.md` (단계마다 하나, 예: [2-2a](docs/api/2-2a-examples.md)·[2-2b](docs/api/2-2b-examples.md)·[best-xi-ratings](docs/api/best-xi-ratings-examples.md))
- [lambdas/README.md](lambdas/README.md): 수집·적재 함수와 실행 순서 (12-5 베스트 11·선수 평점은 '베스트 11·선수 평점')
- [infra/runbook.md](infra/runbook.md): AWS 운영·배포 절차 (12-5 베스트 11·선수 평점 배포는 1-j)
- [docs/intent/](docs/intent/README.md): 단계별 intent (4단계부터 설계 선택이 많은 단계)
- [docs/MODEL_PLAN.md](docs/MODEL_PLAN.md): 갱신하지 않는 보관본. 예측 모델의 기준은 팀원이 올리는 모델 문서
