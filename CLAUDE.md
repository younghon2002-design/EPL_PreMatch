# CLAUDE.md

EPL 프리매치. Spring Boot 4.1.2(Java 17, Gradle) 백엔드 + React(Vite) 프론트. 로컬 DB는 Docker PostgreSQL 16 + Flyway, 배포는 AWS Learner Lab.

## 문서 우선순위 (위가 이긴다)

1. 이번 프롬프트
2. 그 단계의 `docs/intent/stage-*.md` (있으면)
3. `docs/api/conventions.md` (API 응답 규칙의 기준)
4. `docs/PLAN.md` (서비스 기획서 사본, 날짜가 지났을 수 있음)

예측 모델 내부(피처·학습)는 팀원이 `docs/`에 올리는 모델 문서를 그대로 따른다. `docs/MODEL_PLAN.md`는 갱신하지 않는 보관본

문서끼리 다르면 위를 따르고, 다른 점을 보고에 적는다.

## 반드시 지킬 것 (예외 없음)

- 로컬 커밋까지만. push·pull 하지 않는다
- `.env`는 읽기만. 키·비밀번호를 로그·보고·커밋에 출력하지 않는다
- `data/` 폴더는 커밋하지 않는다
- 적용된 Flyway 마이그레이션은 수정하지 않는다. 변경은 새 번호 파일로
- 이번 작업에서 Claude가 만들지 않은 커밋 안 된 변경은 건드리지도, 커밋하지도 않는다

## 기본값 (이유가 있으면 벗어나도 된다. 벗어나면 보고에 이유를 적는다)

- 프롬프트에 적힌 범위(파일·폴더) 안에서 작업한다
- 팀원 영역(`model/`, `lambdas/predict-batch/`, `docs/`의 모델 문서)은 프롬프트에 없으면 수정하지 않는다
- 커밋 전 backend 테스트는 `.\gradlew.bat test --rerun-tasks`로 확인한다 (Testcontainers라 Docker Desktop 필요)
- 개발용 데이터는 `backend/src/test/resources/dev-seed.sql` (jar에 들어가지 않음). 테스트 전용, 로컬 개발 DB에는 넣지 않는다
- 보고에는 바뀐 파일, 문서와 다르게 한 점과 이유, 테스트 결과를 넣는다
- 보고는 한국어로 쓴다

## 제안은 언제든 환영

- 더 나은 설계·방법이 보이거나, 문서가 틀렸거나 서로 어긋나 보이면 범위 밖이라도 보고에 제안한다
- 제안을 실제로 적용할지는 영훈이 정한다. 범위 밖 변경은 제안만 하고 직접 하지 않는다
