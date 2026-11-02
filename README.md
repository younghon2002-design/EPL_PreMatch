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
