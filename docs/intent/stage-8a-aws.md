# 8-a단계: 작은 AWS 배포 (수집·적재·DB)

## 누가 쓰나
- 영훈: Learner Lab 세션을 켜면 수집이 예약 실행으로 돌고, 백엔드가 RDS의 데이터를 보여 준다. 노트북은 개발에만 쓴다
- 팀원: 9단계에서 predict-batch를 같은 방식(zip, 환경변수, VPC)으로 올린다
- 발표: 3단계에서 만든 수집·적재 파이프라인이 실제 클라우드에서 도는 것을 보여 준다

## 무엇을 만드나
1. **배포물**: Lambda 함수별 zip을 만드는 스크립트. 공통 모듈과 RDS CA 파일(global-bundle.pem)을 넣는다. 런타임 boto3가 IfNoneMatch를 모르면 boto3를 함께 넣는다(README 8단계 메모). zip 내용물은 테스트로 확인한다
2. **배포 방법**: 리소스를 만들고 고치는 방법을 계획에서 제안한다(콘솔 + 기록한 절차 / AWS CLI 스크립트 / CloudFormation 등). Learner Lab 제약(역할 생성 불가, 세션마다 바뀌는 자격 증명)을 고려하고, 지워도 같은 절차로 다시 만들 수 있어야 한다
3. **AWS 구성** (us-east-1, LabRole)
   - S3 버킷: 퍼블릭 접근 차단, reservations/ 수명 주기 규칙
   - RDS PostgreSQL 16: db.t3.micro 수준, 향상된 모니터링 끔, 퍼블릭 접근 없음. Flyway V1~V7 적용. 접속은 verify-full TLS
   - VPC: 적재 함수는 VPC 안(RDS 접근) + S3 게이트웨이 엔드포인트. 수집 함수는 VPC 밖
   - Lambda: 수집 6개 + 적재 1개. 제한 시간은 함수별로 계산해 60초보다 길게, 비동기 재시도 0회, 적재 동시 실행 1개, STORAGE=s3, 런타임 Python 버전은 로컬(3.13)과 맞추거나 그 버전으로 테스트
   - 적재 트리거: S3 업로드 이벤트와 '수집 뒤 호출' 중 계획에서 고른다. S3 이벤트는 README의 적재 순서를 지키지 않는다는 리뷰 지적과, fpl-history 적재 뒤 그날 API-Football 원본을 다시 적재해야 하는 규칙을 함께 풀어야 한다
   - EventBridge 예약 실행: 함수별 주기를 API-Football 하루 100회 안에서 정한다. 세션이 꺼지면 예약 실행도 멈춘다(11-01 실측)
   - CloudWatch: 수집 결과 status failed 로그 필터 + Lambda Errors 알람. collection_runs에 running으로 남은 행을 확인하는 방법
4. **키·비밀번호**: Secrets Manager를 LabRole로 읽을 수 있는지 먼저 확인한다. 되면 쓰고(그때만 common/config.py를 바꾼다), 안 되면 Lambda 환경변수로 넣는다
5. **백엔드**: RDS가 준비된 뒤 새 app.jar를 EC2에 재배포한다. DB_URL에 sslmode=verify-full과 sslrootcert를 넣는다
6. **세션 절차(runbook)**: 세션 시작 때 할 일(자격 증명, 밀린 수집 수동 실행 + 7일 백필), 끝날 때 할 일(RDS·EC2 중지, 예약 실행 상태, 크레딧 기록)
7. 8단계로 미룬 리뷰 항목 2개(S3 쓰기 응답 유실 시 재시도의 412, 409 재시도)는 AWS 문서로 확인하고 처리 방법을 보고에 적는다

## 완성 기준
- 세션 하나 안에서: 예약 실행 수집 → S3 → 적재 → RDS → 백엔드 `/api/meta/freshness`의 lastStatus가 success
- Lambda와 backend 모두 RDS에 verify-full로 접속하고, TLS 없는 접속은 거절되는 것을 실제로 확인
- 일부러 실패시킨 실행 1회가 CloudWatch 알람과 collection_runs에 드러남
- 세션을 끄고 다시 켠 뒤 세션 시작 절차로 밀린 데이터가 채워짐
- 기획서 17절 '8단계에서 반드시 할 것' 항목마다 완료 또는 '8-b·9단계로'를 표시
- 세션마다 크레딧 사용량을 기록한다. 8-a 전체 목표는 $5 이하(제안값)

## 반드시 지킬 제약
- CLAUDE.md의 반드시 규칙(push·pull 금지, 키 출력 금지, data/ 커밋 금지, 적용된 마이그레이션 수정 금지)
- Claude Code는 AWS를 직접 호출하지 않는다. 스크립트·설정·절차를 만들고 실행은 영훈이 한다. 확인이 필요한 AWS 사실은 영훈이 확인할 명령이나 화면 경로로 계획에 적는다
- 키·비밀번호는 스크립트·로그·커밋·보고에 나오지 않는다. 값은 .env나 Secrets Manager에서 읽어 넘기고 출력하지 않는다
- RDS 퍼블릭 접근 없음, S3 퍼블릭 차단, 보안 그룹은 필요한 출처만 연다
- Learner Lab 제약: 역할을 만들지 않는다(LabRole·LabInstanceProfile), us-east-1, ALB·Auto Scaling은 만들지 않는다(8-b)
- lambdas의 동작 변경은 꼭 필요할 때만(키 관리 결정 등). 바꾸면 테스트와 변형 실험을 한다. 로컬 동작(run_local)은 그대로
- 같은 날 로컬 수집과 AWS 수집을 함께 돌리지 않는다(하루 100회 한도). 11-21 경기일 실측은 로컬로 한다
- 켜져 있는 동안 과금되는 리소스(RDS·EC2)는 작업이 끝나면 중지한다
- 마이그레이션이 필요하면 V8 새 파일로 만든다

## 참고 PLAN 절
- 8절(아키텍처), 9절(수집 파이프라인과 리뷰 반영 규칙), 10절(DB), 12절(Learner Lab 실측·제약), 13절(비용·작업 종료 체크리스트), 14절(리스크), 17절(8단계에서 반드시 할 것)
