# 9-a단계: 팀원 모델 연동 (백엔드 A)

## 누가 쓰나
- 사용자: 경기 카드·상세에서 팀원 모델(`xg-poisson-v1`) 확률을 본다(없으면 Elo 기준선). 경기 상세에서 예상 득점·최다 스코어·확률의 근거(Elo·공격·수비), 확률 변화 기록을 본다. 모델 메뉴에서 팀 레이팅·시즌 예측·모델 성적을 본다
- 팀원: 매일 배치 결과를 브랜치에 push하면 다음 세션에 서비스에 들어간다
- 발표: 팀원 모델 → 클라우드 → 화면이 한 흐름으로 이어진다. 최종 목표(predict-batch Lambda, 9-b)로 가는 다리

## 무엇을 만드나 (11-20 영훈 확정: 전달 방식 = 가)
1. **Elo 기준선 features 키 이름 통일**: `homeElo`·`awayElo` → `eloHome`·`eloAway` (`eloDiff`는 그대로). 이미 저장된 행(킥오프 지난 행 포함)은 새 마이그레이션(V9 이상)의 데이터 변경으로 키만 바꾼다(값·`predicted_at`은 그대로)
2. **API에 `prediction.features`**: 경기 목록·상세의 `match.prediction`에 `predictions.features`(jsonb)를 그대로 넣는다. 키는 camelCase, 끝에 Home/Away(접미사 없는 값은 그대로, 예 `likelyScore`·`pOver25`). 없으면 `null`. `docs/api/conventions.md`와 예시 문서도 고친다
3. **예측 이력**: 새 테이블. `(match_id, model_version, predicted_at)`마다 확률·features를 남긴다. 확률이 바뀐 시점만 남기는지 모든 계산을 남기는지는 계획에서 정한다. Elo 기준선 쓰기와 팀원 예측 적재 모두 여기에 남긴다. 경기 상세 API에 `predictionHistory`(표시 모델 기준)를 더한다. 팀원 mock의 `reason` 필드를 서버가 만들 수 있는지(예: '첫 예측', '확률 변화')는 계획에서 제안한다
4. **팀원 결과 전달 (가)**: 팀원이 결과 파일을 전용 브랜치(이름 제안 `model-outputs`, main과 섞이지 않는 브랜치)에 push → 영훈이 세션을 시작할 때 스크립트가 그 브랜치의 새 파일을 S3 원본 저장소로 올린다 → 적재
   - 파일: `predictions.csv`(매 배치, 이력 사본 포함), `ratings.json`·`simulation.json`·`performance.json`(모양은 `frontend/API_PROPOSAL.md` 3절과 `frontend/src/api/mock/*.json`)
   - 브랜치 안 폴더 구조, S3 원본 종류 이름과 키(같은 파일을 다시 올려도 같은 키가 되게, 덮어쓰기 금지 규칙 유지), 이미 올린 파일을 다시 올리지 않는 방법은 계획에서 정한다
   - 업로드는 `session-start.ps1` 안의 한 단계 또는 별도 스크립트. 브랜치 받기(`git fetch`)는 영훈이 실행하는 스크립트에서만 한다(Claude Code는 push·pull·fetch를 직접 하지 않는다)
   - 11-19부터 쌓인 팀원 `predictions_history/` 사본으로 이력을 처음 채운다
5. **적재**: 새 원본 종류들. 팀원 예측 → `predictions`(`xg-poisson-v1`)·예측 이력. 모델 결과 JSON → 새 테이블(종류·모델 버전·기준 시각·jsonb). 모두 기존 적재 규칙(파싱 먼저, 한 트랜잭션, `collection_runs` 기록, pending 순서)을 따른다
   - **경기 찾기**: `matches.apifootball_fixture_id`는 공식 라인업·경기 후 통계를 적재할 때만 채워진다. 예정 경기에는 비어 있으므로 `fixture_id`만으로는 못 찾는다. 기존 API-Football 적재처럼 **시즌 안의 (홈, 원정) 팀 쌍**(`teams.apifootball_id`)으로 찾는다 → 팀원 CSV에 홈·원정 API-Football 팀 ID 열이 필요하다(팀원에게 요청)
   - **킥오프 전 규칙**: `predicted_at`은 파일의 값(팀원 배치가 실제로 계산한 시각)을 쓴다. `predicted_at >= kickoff_at`인 줄은 쓰지 않는다. 표시용 `predictions` 행은 킥오프 전 줄 중 가장 늦은 것. 늦게 올라와도 킥오프 전 계산이면 인정
   - 검사: 확률 합, 모델 버전 이름(허용 목록), 팀 매핑 실패·없는 경기는 실패로 드러낸다(조용히 건너뛰지 않는다)
6. **새 API**: `GET /api/ratings`, `GET /api/simulation`, `GET /api/predictions/performance` — 적재된 최신 결과를 그대로 준다(모양은 API_PROPOSAL 3절). 팀 객체는 우리 `teams`와 같은 모양인지 검사한다
7. **성적 두 종류 구분**: `/api/predictions/performance`(팀원 파일: 1라운드부터 경기 전 예측을 다시 계산한 **재현** 성적)와 `/api/predictions/accuracy`(DB: 실제로 킥오프 전에 저장된 **실전** 기록). 응답과 문서에 어느 쪽인지 드러낸다
8. **표시 모델 전환**: 백엔드 설정 `PREDICTION_MODEL_VERSION`을 `xg-poisson-v1`로 바꾸는 시점과 방법(EC2 환경 파일)을 계획에 적는다. 바꾼 뒤에도 Elo 기준선은 계속 계산한다(성적 비교)

## 완성 기준
- 로컬: 팀원 샘플 파일(브랜치 또는 테스트 픽스처)로 적재 → 남은 경기에 `xg-poisson-v1` 예측과 이력, 레이팅·시뮬레이션·성적 API가 응답한다. 설정을 바꾸면 경기 API가 팀원 확률을 보여 준다
- Elo 기준선의 기존 행과 새 행 모두 `eloHome`·`eloAway` 키
- 킥오프 지난 경기: 팀원 파일의 킥오프 뒤 줄은 쓰지 않는다(테스트). 늦게 올라온 킥오프 전 줄은 인정한다(테스트)
- 팀 쌍 매핑 실패·확률 합 오류·모르는 모델 버전 → 적재 실패, DB 그대로(테스트)
- 같은 파일을 두 번 올려도 결과가 같다(테스트)
- `lambdas` pytest 전체, `.\gradlew.bat test --rerun-tasks` 통과, 변형 실험
- AWS(다음 세션): 업로드 스크립트 → 적재 → API 확인 절차를 runbook에

## 반드시 지킬 제약
- CLAUDE.md 반드시 규칙. 마이그레이션은 V9부터
- `model/`·`frontend/`는 고치지 않는다(팀원 영역). 필요한 것은 제안만
- Claude Code는 AWS와 원격 git(push·pull·fetch)을 직접 쓰지 않는다. 스크립트·절차를 만들고 실행은 영훈
- API 응답 규칙은 `docs/api/conventions.md`. 바꾼 응답은 예시 문서와 함께
- 8-b가 다음이므로 범위를 넓히지 않는다. B(선수 상세·keyPlayers)·C2(닉네임 게임)·predict-batch Lambda(9-b)는 이번에 하지 않는다
- 기존 수집·적재·Elo 동작은 그대로. 바꾼 곳은 테스트와 변형 실험

## 팀원에게 확인할 것
- `predictions.csv`에 홈·원정 API-Football 팀 ID 열 추가(경기 찾기용)
- 전용 브랜치 이름·폴더 구조 합의, 배치 끝에 push 한 줄
- `predictionHistory`의 `reason`을 꼭 써야 하는지

## 참고
- `docs/progress/2026-11-20-summary.md` 5·7절, `frontend/API_PROPOSAL.md` 2·3절, `frontend/src/api/mock/{ratings,simulation,performance,prediction-history}.json` (브랜치 feature/frontend-skeleton)
- PLAN 5절(연동 명세·예측 확정 시점), 9절(적재), 11절(API)
- `lambdas/load_to_rds/api_football.py`(팀 쌍으로 경기 찾기), `lambdas/load_to_rds/elo_baseline.py`(features·킥오프 전 쓰기)
