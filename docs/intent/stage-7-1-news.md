# 7-1단계: 뉴스 수집·한국어 요약 (collect-news)

## 누가 쓰나
- 사용자: 홈·뉴스·팀 상세·경기 상세에서 팀별 EPL 뉴스를 본다. 한국어 제목과 1~2문장 요약(`[AI 번역 요약]` 표시), 원문 제목·매체·발행 시각·원문 링크를 함께 본다
- 발표: 수집 Lambda가 하나 더 늘고, 외부 AI는 서버 쪽에서 기사마다 한 번만 부른다. 사용자가 늘어도 AI 호출 수는 기사 수만큼이다
- 팀원: 프론트 뉴스 화면이 실제 `/api/news`를 쓴다

## 무엇을 만드나 (PLAN 7절 그대로. 12-14 발표)
1. **collect-news Lambda** (VPC 밖, 다른 수집 함수와 같은 규칙: 원본은 S3, DB 접근 없음, 실패는 status로)
   - 출처: BBC Sport · Sky Sports · The Athletic RSS만 (PLAN 7절). 네이버 뉴스·X·본문 크롤링은 하지 않는다
   - 피드 표: Sky 구단별 번호·Athletic 구단별 주소·BBC 축구 피드를 리포의 설정 파일 하나에 둔다(20팀). 주소 후보는 Claude Code가 만들고, 실제로 응답하는지는 영훈이 확인 스크립트로 한 번 돌린다
   - 새 기사만: URL 해시(article_id)로 이미 처리한 기사는 다시 요약하지 않는다
   - **AI 요약**: Gemini(Flash 계열, AI Studio 무료 키). 입력은 기사 제목 + RSS 요약문(description)만. 출력은 한국어 제목 1줄 + 한국어 요약 1~2문장(원문 요약문보다 길지 않게). 요약문이 없으면 제목만 번역한다. 프롬프트 규칙은 PLAN 7절
   - AI가 실패하거나 한도에 걸려도 기사는 저장한다(title_ko·summary_ko는 null). 다시 시도 규칙은 계획에서
   - 무료 티어 한도(분당·하루)를 넘지 않게 한 실행의 요약 수 상한을 둔다
   - 키: Gemini 키는 기존 API 키와 같은 방식(Secrets Manager `epl/api-keys`, 로컬은 `.env`). 키는 로그·출력·원본에 남기지 않는다
2. **적재**(load_to_rds): 뉴스 원본 → `news_articles` upsert (테이블은 V1에 있음). pending 적재 순서에 넣는다
   - team_ids: 구단별 피드면 그 팀. BBC처럼 공통 피드면 팀 이름·별칭(`teams.aliases`)이 제목·요약문에 나올 때 그 팀으로. 규칙은 계획에서 제안
3. **예약 실행**: EventBridge, 세션 중 1시간마다(PLAN은 1~2시간. 계획에서 비용·한도와 함께 정한다)
4. **API**: `/api/news?team=`는 이미 있다. 응답이 화면 규칙(한국어 제목·요약 + 원문 제목·출처·링크·발행 시각, 요약이 null일 때)을 다 담는지 확인하고, 필요하면 고친다. conventions·예시 문서와 함께
5. **보관**: 오래된 기사 정리 규칙(예: 발행 30일 지난 행 삭제)을 계획에서 제안

## 완성 기준
- 로컬: 저장해 둔 RSS 픽스처 + 가짜 Gemini로 수집 → 적재 → `/api/news?team=57`이 응답한다(네트워크 없이 테스트)
- 같은 기사를 두 번 수집해도 AI 호출·행이 늘지 않는다(테스트)
- AI 실패·한도 초과면 기사는 남고 요약은 null, 수집 status는 partial(테스트)
- 확인 스크립트(영훈 실행) 결과로 20팀 피드 표를 확정한다
- AWS(다음 세션): 수집 실행 → `news_articles`에 한국어 제목·요약이 있는 행, 팀 필터 동작
- lambdas pytest 전체, `.\gradlew.bat test --rerun-tasks` 통과, 변형 실험
- 비용: Gemini 무료 티어(0원)인지와 Lambda 증가분

## 반드시 지킬 제약
- CLAUDE.md 반드시 규칙. Claude Code는 외부 사이트·AI API·AWS를 직접 호출하지 않는다(픽스처·가짜로 테스트, 실제 호출은 영훈이 스크립트로)
- RSS 제목·요약문만 쓴다. 본문·기사 사진을 저장하거나 AI에 넣지 않는다. 원문 링크·출처·고지문(PLAN 7절)
- 기존 수집·적재·8-b(ALB·ASG) 동작은 그대로. 바꾼 곳은 테스트와 변형 실험
- app.yaml이 바뀌면 다음 세션의 deploy-app.ps1로 반영. 마이그레이션이 필요하면 V10부터, deploy-asg.ps1 -AllowMigration 절차(runbook 10절)

## 계획에서 정해 영훈에게 물을 것
- Gemini 키 발급·저장(영훈이 AI Studio에서 발급), 무료 티어 입력이 Google 제품 개선에 쓰일 수 있다는 점(RSS 공개 문장만 보내므로 괜찮다는 게 Claude 의견)
- 수집 주기와 한 실행의 기사·요약 상한
- 공통 피드 팀 태깅 규칙
- 요약 실패 다시 시도 규칙
- 오래된 기사 보관 기간

## 같은 작업 기간의 별도 커밋 (팀원 요청 11-25)
- collect-match-stats: 킥오프 24시간이 지났고 통계를 킥오프 6시간 안에 받은 경기는 한 번 더 받는다(API-Football이 xG를 나중에 고치는 경우가 있음. 11-07 아스널-헐·풀럼-뉴캐슬 사례, 예측 차이 최대 0.3%p). 앞으로 경기와 최근 7일만. 적재는 지금처럼 더 새 원본이면 덮어쓴다. API-Football 하루 호출 예산에 미치는 영향을 계획에 적는다

## 참고
- PLAN 7절(뉴스 기능 설계), 4절(출처 표 BBC·Sky·Athletic·Gemini), 9절(collect-news 행), 10절(news_articles)
- 기존 수집 함수(lambdas/collect_*)와 load_to_rds 구조, infra/aws/app.yaml, backend news 패키지(NewsController)
