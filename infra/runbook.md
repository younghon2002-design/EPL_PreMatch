# 8-a·8-b 운영 런북 (Learner Lab)

수집 8개(7-1부터 collect-news, 12-1부터 collect-player-info) + 적재 1개 + 예측 배치 1개(9-b, 1-g) Lambda, S3, RDS, 웹 서버(8-b부터 ALB + Auto Scaling, 예비 EC2 epl-web)를 Learner Lab에서 돌리는 절차다. Claude Code는 AWS를 부르지 않는다. 아래 명령은 영훈이 로컬 PowerShell(리포 루트)이나 EC2에서 실행한다. 비밀번호·API 키는 화면·로그·커밋에 남기지 않는다. 구성 그림은 `infra/README.md`.

| 스크립트 | 하는 일 |
| --- | --- |
| `infra/aws/deploy-base.ps1` | `epl-base` 스택: S3 버킷, S3 게이트웨이 엔드포인트, 보안 그룹, RDS PostgreSQL 16.15 |
| `infra/aws/deploy-app.ps1` | zip 빌드 → `artifacts/` 업로드 → `epl-app` 스택: Lambda 9개(예측 배치 zip이 있으면 10개, 1-g. 12-1부터 `epl-collect-player-info`, 1-i), 예약 실행, 알람 |
| `infra/aws/deploy-asg.ps1` | (8-b) jar 빌드 → `artifacts/web/` 업로드 → `epl-asg` 스택: 보안 그룹, 대상 그룹, Launch Template, ASG. 스택은 시작 템플릿 버전만 바꾸고, 인스턴스 교체는 스크립트가 한다(새 것 먼저, 1-c, 10절) |
| `infra/aws/session-start.ps1` | 세션 시작 (2절). `-Web asg`면 `epl-alb` 스택(ALB·확장 정책·대시보드)을 만들고 ASG를 1대로 |
| `infra/aws/session-end.ps1` | 세션 종료 (3절). ASG 0대, `epl-alb` 삭제, 남은 과금 리소스 확인 |
| `infra/aws/check-leftovers.ps1` | 시간 과금 리소스가 남았는지 확인만 (3절) |
| `infra/aws/upload-model-outputs.ps1` | 팀원 모델 결과(브랜치 `model-outputs`) fetch → S3 업로드 → 모델 원본 적재 (1-b, 2절 6b) |
| `infra/aws/set-credentials.ps1` | Learner Lab 자격 증명을 `~/.aws/credentials`에 (0절) |
| `infra/loadtest/demo.js` | (8-b) k6 부하 '킥오프 35분 전 라인업 공개 → 접속 폭주' (11절). `-e C2_RATE`면 C2 예측 제출도(`c2.js`, 1-f) |

## 0. 준비물

- AWS CLI v2 (`aws --version`). 자격 증명은 세션마다 바뀐다: Learner Lab → AWS Details → AWS CLI → Show의 블록을 통째로 복사하고 `.\infra\aws\set-credentials.ps1`을 실행한다
  - 스크립트는 **실행하는 순간의 클립보드**를 읽는다. 명령을 PowerShell에 먼저 불러 두고(↑ 또는 직접 입력) 블록을 복사한 뒤 Enter. 블록을 복사한 다음 명령을 문서·채팅에서 복사하면 클립보드가 그 명령으로 바뀌어 실패한다(기존 파일은 그대로)
  - 공백·줄바꿈을 정리하고, `[default]` 머리를 맞추고, `aws_` 세 줄을 검사한다. 그다음 다른 프로필은 그대로 두고 ASCII로 쓴다
  - 쓰기 전에 새 내용으로 `sts get-caller-identity`를 해 본다. 실패하면 기존 파일은 그대로다. 출력은 계정 끝 4자리뿐이고 키는 나오지 않는다
  - 끝나면 클립보드를 비운다. Windows 클립보드 기록(Win+V)이나 클라우드 동기화를 켜 두었다면 거기에 남으니 지운다
  - 메모장에 붙였다가 옮기지 않는다(11-17: 순서·공백 문제로 실패했다)
- 리포 루트의 `.env`: 로컬 실행·확인 스크립트용 API 키(`FOOTBALL_DATA_TOKEN`, `APIFOOTBALL_KEY`, 7-1부터 `GEMINI_API_KEY`). `.env.example` 참고, gitignore
- 리포 루트의 `.env.aws`: `infra/aws/env-aws.example`을 복사해 채운다(`.env.*`라 gitignore). 비밀번호 두 개와 EC2 인스턴스 ID
- RDS CA 파일: `https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem`을 `infra/certs/global-bundle.pem`에 받는다(`*.pem`이라 gitignore)
- `lambdas\.venv` (lambdas/README '로컬 실행')
- 스크립트 실행이 막히면 그 창에서만 푼다: `Set-ExecutionPolicy -Scope Process Bypass`

Lambda를 직접 부를 때는 공통 함수를 쓴다(값을 파일로 넘겨 PowerShell 5.1의 따옴표 문제를 피한다).

```powershell
. .\infra\aws\common.ps1
(Invoke-Fn epl-load-to-rds '{"source": "fpl-history"}').Body
```

## 1. 처음 한 번

1. **확인 명령** (11-16 완료): CloudFormation 사용 가능, Lambda 동시 실행 1000(설계는 이용 규칙 10개 안), LabRole 권한(Secrets Manager·S3·Logs·ENI allowed), 기본 VPC·S3 프리픽스 리스트, PostgreSQL 16.15
2. **API 키 비밀**: 콘솔 Secrets Manager → 새 보안 암호 저장 → 다른 유형 → 키/값 `FOOTBALL_DATA_TOKEN`, `APIFOOTBALL_KEY`(7-1부터 `GEMINI_API_KEY`, 1-d) → 이름 `epl/api-keys`. 값은 콘솔에만 넣는다. 확인은 값 없이: `aws secretsmanager describe-secret --secret-id epl/api-keys`
3. **base 스택**: `.\infra\aws\deploy-base.ps1` (RDS 10~20분). 확인: 버킷 퍼블릭 차단 4개 켜짐, RDS `PubliclyAccessible` false, 파라미터 그룹 `rds.force_ssl` 1
4. **백엔드를 RDS로**: `infra/ec2-deploy.md` 'RDS로 옮기기' ①~④ (Flyway V1~V8, verify-full, 평문 거절 확인)
5. **적재용 DB 사용자**: 같은 문서 ⑤ (`infra/sql/loader-role.sql`, `\password epl_loader`)
6. **app 스택**: `.\infra\aws\deploy-app.ps1`. 적재 예약 실행은 꺼진 채로 만들어진다
7. **boto3 확인** (외부 호출·DB 접속 0): `(Invoke-Fn epl-load-to-rds '{"source": "__probe__"}').Body`
   - `Unknown source: '__probe__'` → 그대로 둔다
   - `boto3/botocore is too old for S3 IfNoneMatch` → `.\infra\aws\deploy-app.ps1 -BundleBoto3`
8. **로그 레벨 확인**: CloudWatch Logs `/aws/lambda/epl-collect-fpl`에서 첫 실행 뒤 `Saved` INFO 줄이 보이는지, `level` 값이 `ERROR`·`WARN`인지 본다. INFO가 없으면 보고한다(코드에서 레벨을 맞춘다)
9. **초기 적재**: 로컬 원본을 올린다. API-Football 과거 묶음은 로컬에만 있어 다시 받으면 호출이 수백 회 든다. 먼저 `--dryrun`으로 목록만 본다.

```powershell
aws s3 sync data/raw s3://<BucketName>/raw --exclude "*" --include "*.json" --include "*.csv" --dryrun
aws s3 sync data/raw s3://<BucketName>/raw --exclude "*" --include "*.json" --include "*.csv" --only-show-errors
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "days": 60, "entryPoint": "manual"}').Body
```

`pendingLeft`가 0이 될 때까지 마지막 줄을 되풀이한다.

pending은 스냅숏 source마다 **가장 최근 원본 하나만** 적재하고 시즌은 보지 않는다. 그래서 2025 시즌 경기 일정 파일이 빠진다(11-18 실측). 그 파일은 key를 지정해 적재한다(로컬과 같이 upserted 272).

```powershell
(Invoke-Fn epl-load-to-rds '{"source": "football-data-matches", "key": "raw/football-data-matches/2026-11-08/1425.json"}').Body
```

2025 시즌 순위(`raw/football-data-standings/2026-11-08/1425.json`)는 적재하지 않는다. PLAN 11-09 결정으로 2025/26 경기는 최근 맞대결용으로만 쓰고, 강등팀이 빠진 17팀 순위표는 오해를 부르기 때문이다.

그다음 2절 세션 시작으로 예약 실행을 켠다.

## 1-a. Elo 기준선 배포 (6단계, V8 먼저)

**V8을 RDS에 먼저 적용한다.** 지금 배포된 load_to_rds(V7 요구)는 V8 DB에서도 돌고, 새 load_to_rds(V8 요구)는 V7 DB면 아무것도 쓰지 않고 멈춘다(`DB schema is V7, load-to-rds needs V8`). 그래서 백엔드(Flyway) → Lambda 순서면 적재가 한 번도 멈추지 않는다. 로컬에서 과거 시즌 묶음을 받고 계수를 학습한 뒤에 한다(lambdas/README 'Elo 기준선').

1. 평소처럼 `.\infra\aws\set-credentials.ps1` → `.\infra\aws\session-start.ps1` (옛 코드로 돈다)
2. jar 빌드와 EC2 재배포: `infra/ec2-deploy.md` ③. `journalctl`에 `Migrating schema "public" to version "8"`이 있고 ④의 Flyway 확인이 `8`
3. `.\infra\aws\deploy-app.ps1` (zip 빌드·업로드·스택 갱신). 출력의 `load_to_rds.zip` 크기를 적어 둔다(11-18 빌드 561,002 bytes)
4. 곧바로 로컬의 과거 시즌 묶음을 **같은 키로** S3에 올린다. 계수를 학습한 바이트와 AWS가 적재하는 바이트를 같게 하고, 수집 Lambda의 120초 제한과 AWS에서의 외부 호출을 피한다. 버킷에는 업로드 이벤트 알림이 없어 올려도 적재가 저절로 돌지 않는다

```powershell
. .\infra\aws\common.ps1
$bucket = (Get-StackOutputs 'epl-base')['BucketName']
$file = Get-ChildItem data\raw\football-data-uk-history -Recurse -Filter *.json | Sort-Object FullName | Select-Object -Last 1
$key = 'raw/' + $file.FullName.Substring((Resolve-Path data\raw).Path.Length + 1).Replace('\', '/')
$key; $file.Length
aws s3 ls "s3://$bucket/$key"        # 아무것도 나오지 않아야 한다 (같은 키가 있으면 덮어쓰지 않는다)
aws s3api put-object --bucket $bucket --key $key --body $file.FullName --content-type application/json --if-none-match '*'
```

`--if-none-match`가 없다는 오류가 나면(CLI가 botocore 1.35.2 전) 위 `s3 ls`가 비었음을 확인한 상태에서 같은 줄을 그 옵션 없이 실행한다. 올린 뒤 같은 바이트인지 둘 다 확인한다.

```powershell
# ① ETag = 본문 MD5 (단일 PUT·SSE-S3)
(aws s3api head-object --bucket $bucket --key $key --query ETag --output text).Trim('"')
(Get-FileHash $file.FullName -Algorithm MD5).Hash.ToLower()
# ② 내려받아 sha256
aws s3 cp "s3://$bucket/$key" "$env:TEMP\fduk-history-check.json" --only-show-errors
(Get-FileHash $file.FullName -Algorithm SHA256).Hash; (Get-FileHash "$env:TEMP\fduk-history-check.json" -Algorithm SHA256).Hash
Remove-Item "$env:TEMP\fduk-history-check.json"
```

5. 적재한다. `source`만 주면 그 원본 종류의 가장 최근 키를 고른다. 결과의 `key`가 위 `$key`와 같고 `upserted` 5700, `elo.status` success

```powershell
$r = Invoke-Fn 'epl-load-to-rds' '{"source": "football-data-uk-history"}'; $r.Body | ConvertTo-Json -Depth 6
```

3과 5 사이에 10분 예약 적재가 돌면 과거 표가 비어 Elo가 ERROR를 한 번 낼 수 있다(`epl-failed-runs` 알림, 무시해도 된다). 실패 뒤 60분은 다시 시도하지 않지만 5의 적재가 새 입력이라 바로 다시 계산한다.

6. EC2 psql(`infra/ec2-deploy.md` ④의 접속)로 확인한다

```sql
SELECT season, count(*) FROM fduk_results GROUP BY season ORDER BY season;      -- 15행 모두 380
SELECT m.match_id, m.kickoff_at, p.predicted_at, p.p_home, p.p_draw, p.p_away
FROM matches m JOIN predictions p ON p.match_id = m.match_id AND p.model_version = 'elo-baseline-v1'
WHERE m.kickoff_at::date = DATE '2026-11-21' ORDER BY m.kickoff_at;               -- 모두 predicted_at < kickoff_at
SELECT count(*) FROM predictions p JOIN matches m USING (match_id)
WHERE p.model_version = 'elo-baseline-v1' AND p.predicted_at >= m.kickoff_at;    -- 0
SELECT run_id, status, item_count, started_at, left(error, 200) FROM collection_runs
WHERE source = 'elo-baseline' ORDER BY run_id DESC LIMIT 3;
```

**대안** (로컬 묶음을 잃었을 때만): `(Invoke-Fn 'epl-collect-football-data-uk' '{"mode": "history"}').Body`로 AWS에서 받고 5와 같이 적재한다. 학습한 바이트와 다를 수 있으므로 묶음 `files[].sha256`을 로컬 묶음과 비교해 둔다. 120초 제한에 걸려 failed면 다시 실행한다(새 키).

## 1-b. 9-a 배포와 모델 연동 (V9, 팀원 모델 `xg-poisson-v1`)

**이 절을 하는 조건**
- **11-22 경기일 세션과 따로 한다.** 경기일 세션은 평소대로 `session-start.ps1 -SkipModelOutputs`만 돌린다(옛 코드 그대로, 2절). 아래 2(예약 끄기)~9(예약 켜기) 동안 5분 예약 적재가 멈추므로 경기일과 겹치지 않게 한다
- **5(업로드·적재)~8(표시 모델 전환)은 팀원 브랜치 `model-outputs`가 생긴 뒤에 한다.** 확인: `git ls-remote origin model-outputs`(아무것도 안 나오면 아직이다). 브랜치가 있으면 아래 1~9를 한 세션에 한다. 아직 없으면 9 뒤의 '나눠서 할 때'대로 코드만 먼저 배포하고(세션 A), 브랜치가 생기면 나머지를 한다(세션 B)
- 처음 채우기에 쓸 11-19~ 이력 사본에 팀 ID 열(`home_apifootball_id`·`away_apifootball_id`)과 `model_version`이 들어 있어야 한다(없으면 업로드 도구가 `invalid`로 올리지 않는다)
- 로컬에서 `lambdas` pytest 전체와 `.\gradlew.bat test --rerun-tasks`가 통과한 커밋이다

**V8과 순서가 다른 이유**: V8은 옛 load_to_rds가 새 DB에서도 문제없이 돌아 '백엔드 먼저'면 됐다. V9는 Elo features 키를 `eloHome`·`eloAway`로 바꾼다. V9 DB에서 옛 load_to_rds(V8 요구)가 Elo를 계산하면 키가 달라 '값이 바뀐' 것으로 보고, 열린 경기를 옛 키와 새 `predicted_at`으로 다시 쓴다(킥오프 지난 행은 건드리지 않는다). 그래서 예약 적재를 끈 채 백엔드(V9)와 새 Lambda를 잇달아 배포하고 다시 켠다. 새 load_to_rds(V9 요구)는 V9 전 DB면 아무것도 쓰지 않고 멈춘다.

1. 평소처럼 `.\infra\aws\set-credentials.ps1` → `.\infra\aws\session-start.ps1 -SkipModelOutputs` (아직 옛 Lambda라 6b의 `sources` 필드를 거절한다)
2. 예약 적재를 끈다

```powershell
. .\infra\aws\common.ps1; Invoke-Aws events disable-rule --name epl-load-to-rds; Get-RuleState epl-load-to-rds   # DISABLED
```

3. jar 빌드와 EC2 재배포: `infra/ec2-deploy.md` ③. `journalctl`에 `Migrating schema "public" to version "9 - prediction history model results elo keys"`, ④의 Flyway 확인이 `9`
4. 곧바로 `.\infra\aws\deploy-app.ps1`. 예약은 꺼진 상태로 남는다(스크립트가 지금 상태를 그대로 둔다). 출력의 `load_to_rds.zip` 크기를 적어 둔다. 이 배포로 공식 선발 수집(킥오프 35분 전부터 5분마다)과 적재 예약(5분마다, 수집 3분 뒤)도 바뀐다(`app.yaml`, 11-23). `deploy-app.ps1`은 main의 모든 Lambda를 올리므로 9-a 전에 이것만 따로 돌리지 않는다(V8 RDS에서 새 load_to_rds는 적재를 멈춘다)
5. 팀원 결과를 올리고 적재한다. 결과의 `uploaded`·`unchanged`·`conflicts`·`invalid`와 적재 요약을 본다. 처음에는 11-19부터의 파일이 모두 `uploaded`다

```powershell
.\infra\aws\upload-model-outputs.ps1 -DryRun     # 확인만 (fetch는 한다)
.\infra\aws\upload-model-outputs.ps1
```

6. EC2 psql(`infra/ec2-deploy.md` ④의 접속)로 확인한다

```sql
SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank DESC LIMIT 1;                   -- 9
SELECT count(*) FROM predictions WHERE model_version = 'elo-baseline-v1' AND features ? 'homeElo';              -- 0
SELECT count(*) FROM predictions p WHERE NOT EXISTS (SELECT 1 FROM prediction_history h
  WHERE h.match_id = p.match_id AND h.model_version = p.model_version AND h.predicted_at = p.predicted_at);     -- 0
SELECT count(*) FROM predictions p JOIN matches m USING (match_id)
WHERE p.model_version = 'xg-poisson-v1' AND p.predicted_at >= m.kickoff_at;                                     -- 0
SELECT count(*) FROM matches m WHERE m.status IN ('SCHEDULED', 'TIMED')
  AND m.kickoff_at BETWEEN now() AND now() + interval '14 days' AND NOT EXISTS (SELECT 1 FROM predictions p
  WHERE p.match_id = m.match_id AND p.model_version = 'xg-poisson-v1');                                         -- 0 (8의 조건)
SELECT kind, model_version, generated_at FROM model_results ORDER BY generated_at DESC LIMIT 6;
SELECT run_id, status, item_count, details->'skippedBy', details->'warnings', left(error, 200)
FROM collection_runs WHERE source = 'model-batch' ORDER BY run_id DESC LIMIT 10;
```

`model-batch`가 partial이면 `warnings`를 본다. `kickoffDiffers`(팀원 CSV 킥오프 ≠ DB, DB 기준으로 판단), `fixtureIdMismatch`, `unknownFixture`(결과 JSON 경기를 못 찾아 `matchId` null)는 적재는 된 것이다. failed면 `error`에 팀 ID·경기·확률 문제가 적혀 있다. 그 파일은 3번 시도 뒤 포기하므로 팀원이 고친 새 파일을 올린다.

7. API를 확인한다(PC, `<EC2_IP>`는 session-start 3단계 출력)

```powershell
curl.exe -s "http://<EC2_IP>:8080/api/matches?from=2026-11-21&to=2026-11-23"    # prediction.features (아직 elo 표시)
curl.exe -s "http://<EC2_IP>:8080/api/ratings"                                 # 200, generatedAt
curl.exe -s "http://<EC2_IP>:8080/api/simulation"
curl.exe -s "http://<EC2_IP>:8080/api/predictions/performance"                 # basis replay
```

8. **표시 모델 전환** (`PREDICTION_MODEL_VERSION`). 6의 '14일 안 예정 경기에 xg 행 없는 경기' 0, '킥오프 뒤 xg 표시 행' 0, 7의 응답에 `features`가 보이면 같은 세션에서 바꾼다. EC2에서:

```bash
sudo grep -q '^PREDICTION_MODEL_VERSION=' /etc/epl-app/epl-app.env || echo 'PREDICTION_MODEL_VERSION=xg-poisson-v1' | sudo tee -a /etc/epl-app/epl-app.env >/dev/null
sudo systemctl restart epl-app
sudo journalctl -u epl-app -n 40 --no-pager | grep -i -E "started|error"
curl -s localhost:8080/api/predictions/accuracy | head -c 200     # "modelVersion":"xg-poisson-v1", "basis":"live"
```

환경변수가 `.env` import보다 우선한다(`ec2-deploy.md` ②). 전환 뒤에도 Elo 기준선은 그대로 계산한다(성적 비교용). 팀원은 14일 안 경기만 예측하므로 그보다 먼 경기는 기준선으로 대신 보인다. 모델 성적(`accuracy`)은 xg와 기준선이 모두 있는 끝난 경기부터 쌓인다.

9. 예약 적재를 다시 켠다: `Invoke-Aws events enable-rule --name epl-load-to-rds`

**나눠서 할 때** (브랜치가 아직 없을 때: 코드만 먼저 배포하고, 브랜치가 생기면 업로드·확인·표시 모델 전환)

- **세션 A — 코드만 먼저** (경기일이 아닌 날): 1(`-SkipModelOutputs`) → 2(예약 끄기) → 3(jar, V9) → 4(`deploy-app.ps1`) → 6의 SQL 중 처음 셋(버전 `9`, Elo 행 `homeElo` 0, 이력 없는 `predictions` 행 0) → 9(예약 켜기). 5·7·8은 하지 않는다
- **A와 B 사이의 평소 세션**: 2절대로 `session-start.ps1`만 돌린다. 새 Lambda는 `sources`를 받으므로 `-SkipModelOutputs`는 필요 없다. 브랜치가 없으면 6b는 `Branch model-outputs is not on origin yet` 경고 한 줄로 끝나고 세션 시작은 계속된다. 이 동안 경기 API는 Elo 기준선을 보인다(`prediction.features`는 `eloHome`·`eloAway`·`eloDiff`, `predictionHistory`는 Elo 이력). `/api/ratings`·`/api/simulation`·`/api/predictions/performance`는 404(`No ... result loaded yet`)가 정상이다
- **세션 B — 브랜치가 생긴 뒤** (위 조건의 이력 사본 열도 확인한 뒤): `session-start.ps1`의 6b가 5(업로드·적재)를 대신한다. 올리기 전에 확인부터 하려면 `-SkipModelOutputs`로 켜고 5의 두 명령을 돌린다. 이어서 6(확인) → 7(API) → 8(표시 모델 전환). 예약 적재는 session-start가 켜므로 2·9는 하지 않는다

**되돌리기**
- 표시 모델만: EC2에서 `sudo sed -i '/^PREDICTION_MODEL_VERSION=/d' /etc/epl-app/epl-app.env && sudo systemctl restart epl-app`
- V9 뒤에 옛 load_to_rds로 되돌리면 위 '순서가 다른 이유'대로 열린 경기의 Elo 행이 옛 키와 새 `predicted_at`으로 다시 쓰이고, 그 값으로 이력은 생기지 않는다. 되돌려야 하면 예약을 끈 채 고친 새 코드를 다시 배포한다
- 적용된 V9는 되돌리지 않는다(변경은 새 번호 파일로)

## 1-c. 8-b 처음 한 번 (ALB + Auto Scaling)

**확인 결과** (11-25 CloudShell, 읽기·dry-run만)

| 항목 | 결과 |
| --- | --- |
| 서브넷 | epl-base `SubnetIds` = `subnet-079673b6f9fd8d05c` (us-east-1a), `subnet-08151dcfcf43bb4cc` (us-east-1b). ASG와 ALB가 같은 둘을 쓴다 |
| AMI | AL2023 `ami-0aacbf72109c53c0c` (11-25 SSM 공개 파라미터 값. deploy-asg.ps1이 첫 배포 때 고르고 스택에 고정한다) |
| 인스턴스 종류 | t3.micro·t3.small `run-instances --dry-run`(LabInstanceProfile, 상세 모니터링, IMDSv2 required, unlimited) 둘 다 'would have succeeded', 둘 다 1a·1b 제공 |
| 동시 실행 | `servicequotas:GetServiceQuota` AccessDenied라 값을 못 읽음 → 문서 기준 9대(PLAN 12절)로 둔다. ASG 최대 3. 그때 실행 중 1대(예비 epl-web) |
| Launch Template | `create-launch-template --dry-run` 'would have succeeded' |
| ALB·ASG | 서비스 연결 역할 `AWSServiceRoleForElasticLoadBalancing`·`AWSServiceRoleForAutoScaling` 둘 다 있음. ALB 0개, ASG 한도 500 |
| LabRole | LabInstanceProfile → LabRole. `simulate-principal-policy`로 `secretsmanager:GetSecretValue`·`s3:GetObject`·`ssm:UpdateInstanceInformation`·`ssmmessages:CreateControlChannel`·`ssmmessages:OpenDataChannel`·`ec2messages:GetMessages` 모두 allowed |
| 대시보드 | 0개, 권한 OK |
| instance refresh | **11-26 안 됨**: `autoscaling:StartInstanceRefresh` 권한이 없어 `epl-asg` 업데이트와 롤백이 모두 실패했다(10절 'UPDATE_ROLLBACK_FAILED일 때'). 교체는 `deploy-asg.ps1`이 직접 한다(10절) |
| 11-26 된 것 | `update-auto-scaling-group`(session-start·end), `ec2 terminate-instances`(시연), 목표 추적 확장 1→3·self-healing·축소 3→1 |
| 아직 | `set-instance-protection` 권한(교체가 쓰는 하나뿐인 새 권한, 10절 '권한 확인'), 종료 정책 해석(10절 '선택 실험', 안 해도 됨), SSM 실제 연결, 콘솔 출력 |

**순서**

1. 로컬 확인: `.\backend\gradlew.bat -p backend test --rerun-tasks`, `lambdas\.venv\Scripts\python -m pytest lambdas\tests\test_infra_asg_template.py`, `Invoke-Pester infra\tests`, cfn-lint(아래)
2. 예비 epl-web의 표시 모델 값을 본다(비밀 아님): EC2에서 `sudo grep '^PREDICTION_MODEL_VERSION=' /etc/epl-app/epl-app.env` (없으면 `elo-baseline-v1`). 키 이름 확인은 `sudo sed 's/=.*//' /etc/epl-app/epl-app.env`(값은 안 보임). DB_URL·DB_USER·DB_PASSWORD·PREDICTION_MODEL_VERSION 밖의 키가 있으면 보고한다(부트스트랩에 더해야 함)
3. 첫 배포. 비밀 `epl/web-db`(`.env.aws`의 `RDS_MASTER_PASSWORD`)를 만들고, jar·부트스트랩·서비스 파일·CA 묶음을 올리고, `epl-asg` 스택을 만든다. 인스턴스는 0대라 교체가 없다

```powershell
.\infra\aws\deploy-asg.ps1 -PredictionModelVersion xg-poisson-v1     # 2의 값
```

4. `.\infra\aws\session-start.ps1 -Web asg` (2절). 끝나면 확인한다
   - ALB 주소로 `/`, `/api/matches`, `/actuator/health`가 200 (완성 기준)
   - 부팅 로그: `aws ec2 get-console-output --instance-id <id> --latest --output text`에 `epl-bootstrap ... 6/6 done jar=…` (콘솔 출력 권한 확인)
   - SSM: `aws ssm describe-instance-information --query "InstanceInformationList[].[InstanceId,PingStatus]" --output text`가 `Online`이면 콘솔 EC2 → 인스턴스 선택 → 연결 → 'SSM Session Manager' 카드 → 연결 → 셸이 뜨면 `bash`로 들어간다(11-30: 연결 화면이 탭에서 카드로 바뀌었다). 안 되면 디버깅은 콘솔 출력, psql은 예비 epl-web
   - TLS: 인스턴스 안(SSM)에서 `infra/ec2-deploy.md` ④의 `pg_stat_ssl` 쿼리 → ASG 인스턴스 연결의 `ssl`이 `t`
   - 무중단 교체: 10절의 '무중단 시험'을 한 번 (`http_req_failed` 0%)
5. `.\infra\aws\session-end.ps1` → 마지막 줄이 '남은 과금 리소스 없음'
6. 여기까지 되면 PLAN 12절 표와 이 표의 '아직'을 채운다. ASG가 확인되면 예비 epl-web은 중지한 채 두고(종료하지 않는다), `session-start.ps1`의 기본 `-Web`을 `asg`로 바꾸는 작은 커밋을 한다(intent 8)

**cfn-lint** (한 번 설치, `.venv/`는 gitignore)

```powershell
py -3.13 -m venv infra\.venv
infra\.venv\Scripts\python.exe -m pip install "cfn-lint>=1,<2"
infra\.venv\Scripts\cfn-lint.exe infra\aws\asg.yaml infra\aws\alb.yaml     # 11-25: 1.61.0, 경고 0
```

`base.yaml`은 `W1011`(RDS 마스터 비밀번호를 파라미터 대신 동적 참조로) 하나가 나온다. 8-a 그대로 둔다.

**부트스트랩 테스트** (Docker Desktop): `docker run --rm -v "${PWD}:/repo:ro" amazonlinux:2023 bash /repo/infra/tests/test_web_bootstrap.sh`, `docker run --rm -v "${PWD}:/repo:ro" koalaman/shellcheck:stable /repo/infra/aws/web-bootstrap.sh /repo/infra/tests/test_web_bootstrap.sh`

## 1-d. 7-1 뉴스 배포 (collect-news, Gemini 키)

**이 절을 하는 조건**: 리포가 7-1 커밋을 담고 있다(`lambdas\.venv\Scripts\python.exe -m pytest`, `.\gradlew.bat test --rerun-tasks` 통과). 스키마 변경이 없어(V10 없음) `deploy-asg.ps1`은 쓰지 않는다. 백엔드 jar도 바뀌지 않았다.

**왜 이 순서인가**: 옛 적재는 `news` 원본을 모르고(적재 순서에 없음) 옛 스택에는 `epl-collect-news`가 없어, 무엇을 먼저 배포해도 깨지는 것이 없다. 적재 예약은 그대로 둬도 된다.

1. 세션 전: AI Studio 키(새 프로젝트, 결제 연결 안 함)는 리포 루트 `.env`의 `GEMINI_API_KEY`에 이미 있다(11-25 확인 스크립트). 피드 표를 다시 보려면 `check_news_feeds.py`(lambdas/README '뉴스 수집')
2. 콘솔 Secrets Manager → `epl/api-keys` → 보안 암호 값 검색 → 편집 → 키 `GEMINI_API_KEY` 추가(값은 콘솔에만). 확인은 값 없이: `aws secretsmanager describe-secret --secret-id epl/api-keys`
   - 값 앞뒤에 공백·줄바꿈을 넣지 않는다. 수집 함수는 그런 값을 거부한다(7-1 리뷰 M4: 키 전체가 오류 문장에 실려 로그에 남았기 때문). 거부되면 5의 첫 실행 결과가 `problem: summaries stopped: missingKey (GEMINI_API_KEY in SECRET_ID epl/api-keys has spaces, line breaks or other control characters; …)`이고 ERROR 한 줄(`epl-failed-runs`)이다. 기사는 저장되고 요청은 보내지 않는다. 콘솔에서 값을 지우고 다시 붙여 넣는다(키/값 탭에서, 메모장을 거치지 않는다)
3. 평소처럼 `set-credentials.ps1` → `session-start.ps1`(5단계 catch-up은 `epl-collect-news`가 아직 없다고 출력한다)
4. 배포 (zip 8개, `epl-app` 갱신):

```powershell
.\infra\aws\deploy-app.ps1
aws lambda get-function-configuration --function-name epl-collect-news --query "[Timeout, MemorySize, Environment.Variables.GEMINI_MODEL]" --output text   # 420 256 gemini-3.5-flash-lite
aws events describe-rule --name epl-collect-news --query "[ScheduleExpression, State]" --output text                                                # cron(20 * * * ? *) ENABLED
```

5. 첫 실행(동기, 3~4분, 매시 :17~:25는 피한다): 예약 동시성 1이라 :20 예약 실행이 돌고 있으면 호출이 `TooManyRequestsException`으로 거절된다(session-start는 `epl-collect-news skipped: already running`으로 넘어간다, 7-1 리뷰 M6). 결과의 `status`, `feedsOk`, `ai.summarized`·`ai.requests`·`ai.stoppedBy`, `problem`, `stateSkipped`를 적는다. 72시간치 기사(11-25 확인 109건)가 12번 × 10건 안이면 한 번에 요약된다

```powershell
. .\infra\aws\common.ps1
$r = Invoke-Fn epl-collect-news '{}'; $r.Body | Select-Object status, feedsOk, articles, problem; $r.Body.ai
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "sources": ["news"], "days": 2, "entryPoint": "manual"}').Body
```

6. 확인 (EC2 psql 또는 `infra/ec2-deploy.md` ④):

```sql
SELECT count(*) AS rows, count(title_ko) AS korean_titles, count(summary_ko) AS korean_summaries FROM news_articles;
SELECT title_ko, summary_ko, source, published_at FROM news_articles WHERE team_ids @> ARRAY[57] ORDER BY published_at DESC LIMIT 5;
SELECT status, item_count, left(error, 200) FROM collection_runs WHERE source = 'collect-news' ORDER BY run_id DESC LIMIT 3;
```

   그리고 ALB로 `/api/news?team=57&size=5`(한국어 `titleKo`), `/api/meta/freshness`(collect-news `lastStatus` success), 알람 두 개 OK

7. 다음 :20 예약 실행이 같은 기사를 다시 요약하지 않는지 본다: 두 번째 실행의 `ai.candidates`가 새 기사 수만큼이고 `articles`가 0에 가깝다
8. 비용(8절): Gemini는 무료 티어라 0원(AI Studio 사용량 화면에서 요청 수가 하루 400 안인지), Lambda는 1시간마다 최대 7분 × 256MB(세션 중만)

**대안**: Secrets Manager에서 키를 못 읽으면(`summaries stopped: missingKey (... SECRET_ID ...)`, ERROR) 7절 `deploy-app.ps1 -ApiKeySource env`(`.env`의 `GEMINI_API_KEY`도 넘긴다). 모델을 바꿀 때는 `deploy-app.ps1 -GeminiModel <이름>`(404면 `summaries stopped: model`).

**되돌리기**: `aws events disable-rule --name epl-collect-news`로 예약만 끈다(이미 넣은 기사는 그대로 남는다. 11-26부터 기사는 지우지 않는다).

**실패한 뉴스 원본 다시 적재** (11-26: 적재가 30일 지난 기사를 지우려다 `permission denied for table news_articles`로 실패했다. 원본 `raw/news/2026-11-26/1226.json` 등)

- 고친 적재(`deploy-app.ps1`)를 배포한 **뒤에** 한다
- key를 지정한 적재는 pending의 시도 횟수를 보지 않는다(`handler.resolve` → `load_key`로 바로 간다. `pending.key_states`·`MAX_ATTEMPTS`는 pending 모드에서만 쓴다). 그래서 pending에서 3번 실패해 `gaveUp`이 된 원본도 적재된다. 성공하면 run에 `details.skippedBy`가 남아 그 뒤 pending이 '완료'로 본다
- 그날 다른 뉴스 원본도 같은 이유로 실패했고, 고친 적재를 배포하기 전까지 쌓인 원본도 같다. 같은 기사가 두 원본에 있으면 나중에 적재한 쪽의 `team_ids`가 남으므로, 그 원본을 **모두 시각 순으로** 적재한다(이미 된 것을 다시 해도 결과가 같다)

```powershell
. .\infra\aws\common.ps1
(Invoke-Fn epl-load-to-rds '{"source": "news", "key": "raw/news/2026-11-26/1226.json"}').Body | Select-Object key, status, upserted, summarized
# 여러 개: 날짜 폴더의 키를 시각 순으로 (aws s3 ls 출력의 마지막 칸이 파일 이름)
$bucket = (Get-StackOutputs epl-base)['BucketName']
$keys = foreach ($day in '2026-11-26') { aws s3 ls "s3://$bucket/raw/news/$day/" | ForEach-Object { "raw/news/$day/" + ($_ -split '\s+')[-1] } }
foreach ($k in ($keys | Sort-Object)) { (Invoke-Fn epl-load-to-rds ('{"source": "news", "key": "' + $k + '"}')).Body | Select-Object key, status, upserted }
```

**뉴스 썸네일 (V10, 11-26)**: 수집이 RSS의 사진 주소 하나를 골라 원본에 남기고, 적재가 같은 규칙으로 다시 검사해 `news_articles.thumbnail_url`에 넣는다. `/api/news` 항목의 `thumbnailUrl`. 사진 파일은 받지 않는다(원 매체 서버). 규칙은 lambdas/README '썸네일'.

- **배포 순서**: 새 적재는 V10 열(`thumbnail_url`)을 쓴다. V10보다 먼저 돌면 뉴스 적재만 `column thumbnail_url does not exist`로 실패한다(다른 적재는 V9로 충분해 그대로). 그래서 웹(`deploy-asg.ps1 -AllowMigration`, 첫 새 인스턴스가 V10 적용) **다음에** `deploy-app.ps1`. 순서를 어겼으면 V10 뒤 그 원본을 위 '실패한 뉴스 원본 다시 적재'로 넣는다
- **허용 호스트 확인** (세션 전, PC에서, Lab 필요 없음): `lambdas\.venv\Scripts\python.exe scripts\check_news_feeds.py feeds --images`. '붙여 줄 부분'의 매체별 호스트·사진 비율·가장 긴 주소를 Claude에게 보내면 `feeds.json` `imageHosts`·`news.IMAGE_HOSTS`·상한(500자)을 맞춘다. 상한은 코드에서만 바꾼다(V10 CHECK 2048자는 안전망). 11-27에 한 번 했다: Sky 사진이 `e0` 53·`e1` 34·`e2` 50으로 나뉘어 `e0`만으로는 61%가 허용 밖이었다 → `e1`·`e2.365dm.com`을 더했다(영훈 결정)
- **배포 뒤 확인**: 다음 수집(:20 또는 `Invoke-Fn epl-collect-news '{}'`)이 72시간 안의 사진 있는 기사를 한 번씩 다시 내보낸다(`articles`가 평소보다 크고 `ai.requests`는 늘지 않는다). 그 뒤 `/api/news?size=5`의 `thumbnailUrl`, 그리고

```sql
SELECT source, count(*) AS articles, count(thumbnail_url) AS with_picture FROM news_articles
WHERE published_at > now() - interval '3 days' GROUP BY source;
```

**사진 끄기** (잘못된 사진·항의 등 문제가 생기면. Lambda 설정만 바꾸고 웹은 그대로)

```powershell
.\infra\aws\deploy-app.ps1 -SkipBuild -NewsThumbnails off     # 2~3분: 적재 NEWS_THUMBNAILS=off
. .\infra\aws\common.ps1
(Invoke-Fn epl-load-to-rds '{"source": "news"}').Body | Select-Object status, upserted, thumbnailsCleared   # 바로 지우기
```

- off면 뉴스 적재가 사진을 쓰지 않고, 같은 트랜잭션에서 이미 저장된 사진을 모두 null로 바꾼다(`thumbnailsCleared`). 두 번째 줄은 가장 최근 뉴스 원본을 다시 적재해 바로 지우려는 것이다(안 해도 다음 뉴스 적재 때 지워진다). `/api/news`의 `thumbnailUrl`이 모두 null이면 끝
- 수집은 계속 사진 주소를 S3 원본에 남긴다(비공개). `-SkipBuild`는 이 PC의 마지막 빌드(`lambdas\build\lambda\manifest.json`)를 다시 쓴다. 빌드한 적이 없으면 빼고 돌린다
- 다른 배포에서 `-NewsThumbnails`를 빼면 지금 값(off)이 그대로 남는다
- **다시 켜기**: `.\infra\aws\deploy-app.ps1 -SkipBuild -NewsThumbnails on`. 지운 사진은 수집이 다시 내보내지 않으므로(같은 주소), 최근 3일 뉴스 원본을 시각 순으로 key 적재해 채운다(위 루프의 날짜를 셋으로). 안 하면 새 기사와 사진이 바뀐 기사부터 채워진다

**매체 하나 빼기** (한 매체의 사진만 멈출 때. 다른 매체 사진은 그대로, 스위치는 켠 채)

1. `lambdas/collect_news/feeds.json`의 `paths.<매체>.imageHosts`를 `[]`로, `lambdas/load_to_rds/news.py`의 `IMAGE_HOSTS["<매체>"]`를 `()`로 바꾼다. 둘은 같아야 한다(테스트 `test_loader_picture_rules_match_the_collector`). 테스트 뒤 커밋
2. `.\infra\aws\deploy-app.ps1` (빌드 포함. 수집·적재가 둘 다 바뀐다)
3. 확인: 다음 뉴스 적재가 그 매체의 저장된 사진을 null로 바꾼다. 바로 하려면 `. .\infra\aws\common.ps1; (Invoke-Fn epl-load-to-rds '{"source": "news"}').Body | Select-Object status, upserted, thumbnailsNotAllowed` (`thumbnailsNotAllowed` = 지운 수). 위 SQL에서 그 매체의 `with_picture`가 0이면 끝

- 적재는 매번 '그 매체의 허용 호스트 밖으로 저장된 사진'을 지운다(11-27). 수집도 그 매체 사진을 더는 고르지 않아 다시 생기지 않는다
- 되돌리기: 1의 목록을 되돌리고 2. 지운 사진은 '다시 켜기'처럼 최근 3일 원본을 key 적재하면 채워진다

**확인 (다음 AWS 세션, 7-1 리뷰 M6)**: :20 예약 실행 중에 `session-start.ps1`을 돌리면 5단계가 `skipped: already running`을 출력하는지, 그리고 그 시각의 예약 이벤트가 버려졌는지(`aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name AsyncEventsDropped --dimensions Name=FunctionName,Value=epl-collect-news --start-time <UTC> --end-time <UTC> --period 300 --statistics Sum`) 본다. 비동기 throttle 재시도가 `MaximumEventAgeInSeconds`(60초)까지 간다는 것은 AWS 문서 기준이고 아직 실측하지 않았다

## 1-e. 5단계 배포 (예상 선발 rule-v1, keyPlayers·선수 사진, gzip)

**이 절을 하는 조건**: 리포가 5단계 커밋을 담고 있다(`lambdas\.venv\Scripts\python.exe -m pytest`, `.\gradlew.bat test --rerun-tasks` 통과). 마이그레이션이 없어(V10 없음) `deploy-asg.ps1 -AllowMigration`도, 적재 예약 끄기도 필요 없다: 옛 적재 코드는 새 단계를 모르고, 새 적재 코드는 V9로 충분하다. 웹(새 응답 필드·gzip)과 Lambda(적재 뒤 예상 선발) 중 무엇을 먼저 배포해도 깨지는 것이 없다.

1. 평소처럼 `set-credentials.ps1` → `session-start.ps1 -Web asg`
2. Lambda 배포 후 예상 선발만 한 번 계산 (예정 경기가 있으면 `written`이 0보다 크다):

```powershell
.\infra\aws\deploy-app.ps1
. .\infra\aws\common.ps1
$r = Invoke-Fn 'epl-load-to-rds' '{"mode": "lineups"}'; $r.Body | Select-Object status, trigger, targets, lineups, hitCount, basis
```

3. 웹 배포(끊김 없는 교체, 10절): `.\infra\aws\deploy-asg.ps1`. 11-26 실패 뒤 첫 배포라면 먼저 10절 '스택 기록과 실제 ASG 확인'
4. 확인 (EC2 psql 또는 `infra/ec2-deploy.md` ④):

```sql
SELECT l.match_id, m.matchday, m.kickoff_at, l.team_id, jsonb_array_length(l.players) AS n, l.fetched_at
FROM lineups l JOIN matches m USING (match_id) WHERE l.kind = 'predicted' ORDER BY m.kickoff_at, l.team_id;  -- 앞으로 7일(12·13라운드), 팀당 보통 11
SELECT status, item_count, details->'basis', details->'short', left(error, 200) FROM collection_runs
WHERE source = 'predicted-lineups' ORDER BY run_id DESC LIMIT 3;
```

   ALB로 `/api/matches/{예정 경기 id}/lineups`(`kind` predicted, `method` rule-v1), `/api/teams/57`(`keyPlayers` 6명, GK 포함, 비중 소수 4자리, `photoUrl`), `/api/players/{id}`(`photoUrl`, `attShare`, `seasonStats.appearances`). gzip은 `curl.exe -sI -H "Accept-Encoding: gzip" http://<ALB>/api/matches`에 `Content-Encoding: gzip`
5. 경기 당일: 공식 선발이 들어오면(킥오프 약 25분 전) 그 팀 예상 행이 더는 바뀌지 않고, 공식·실제 행에 `hit_count`가 채워진다:

```sql
SELECT match_id, team_id, kind, hit_count FROM lineups WHERE kind IN ('official', 'actual') AND hit_count IS NOT NULL ORDER BY match_id DESC LIMIT 20;
```

**되돌리기**: Lambda만 옛 zip으로 다시 배포하면(`deploy-app.ps1`을 옛 커밋에서) 예상 선발 계산이 멈춘다. 이미 쓴 predicted 행은 그대로 남는다(화면에 보인다). 웹은 `deploy-asg.ps1 -JarKey artifacts/web/app-<sha12>.jar`(10절).

## 1-f. C2 배포 (V11, 예측 게임 서버)

**이 절을 하는 조건**: 리포가 C2 커밋을 담고 있다(`lambdas\.venv\Scripts\python.exe -m pytest`, `.\gradlew.bat test --rerun-tasks` 통과). 바뀌는 것은 웹(jar)과 DB(V11 게임 테이블 추가만)뿐이다. Lambda 코드는 그대로라 `deploy-app.ps1`은 필요 없고, 적재 예약도 끄지 않는다(옛·새 적재 모두 게임 테이블을 쓰지 않는다). `infra/sql/loader-role.sql`만 바뀌었으므로 DB에서 직접 한 번 다시 실행한다(아래 4). 규칙은 `docs/api/conventions.md` 'C2 예측 게임'.

배포 순서 (10절 규칙 그대로: 부하 시연 중에는 하지 않는다. V11의 FK가 `matches`를 잠깐 잠그므로 세션 시작 직후 백필이 도는 동안도 피한다)

1. PC에서 jar를 만든다. **이때는 `VITE_GAME_SERVER`를 켜지 않는다**: 화면은 C1(브라우저 저장) 그대로이고 서버 C2는 API(k6·curl)로만 확인한다. 화면을 서버로 바꾸는 것은 아래 6(프론트 준비 뒤)

```powershell
.\backend\gradlew.bat -p backend bootJar
```

2. `set-credentials.ps1` → `session-start.ps1 -Web asg` (5의 '서버 2대 확인'을 이 세션에서 할 거면 처음부터 `-MinSize 2`)
3. 웹 배포 **한 번**: 새 jar에 V11이 있어 `-AllowMigration`이 필요하다. 첫 새 인스턴스가 V11을 적용한다(추가만이라 옛 서버와 함께 돌아도 된다. 교체하는 1~3분 동안 옛 서버로 간 게임 API 요청은 404지만, 화면이 아직 C1이라 사용자에게 보이지 않는다)

```powershell
.\infra\aws\deploy-asg.ps1 -SkipBuild -AllowMigration
```

   - 걸리는 시간: 1대면 라운드 1번(7~8분), **2대면 라운드 2번(13~15분)**. 2대로 확인할 거면 배포 전에 늘려 두지 말고 배포 뒤에 늘리는 편이 빠르다(아래 5)
   - 버전 확인: SSM으로 인스턴스에서 `journalctl -u epl-app | grep -i "now at version v11"`, 또는 아래 4의 psql로 `SELECT max(version::int) FROM flyway_schema_history WHERE success` → `11`
   - ⚠️ **배포가 끝나면 다른 일(2대 늘리기·k6·화면 바꾸기)보다 먼저 바로 4를 한다.** V11이 적용되는 순간 `loader-role.sql`의 기본 권한(`ALTER DEFAULT PRIVILEGES`)이 새 `game_` 테이블 읽기·쓰기를 `epl_loader`에 준다. 4를 할 때까지 적재 사용자가 토큰 해시·잔액에 닿을 수 있다(11-29 C2 리뷰)
4. **(3 직후 바로) 적재 사용자에서 게임 테이블 권한 빼기** (`loader-role.sql` 다시 실행). 이 파일은 `epl_loader`의 비밀번호를 건드리지 않는다(역할이 이미 있으면 권한만 다시 준다). 그래서 **`RDS_LOADER_PASSWORD`는 필요 없고**, 마스터 비밀번호도 손으로 치지 않는다: 인스턴스의 env 파일에서 `PGPASSWORD`로 읽고 끝나면 지운다(셸 기록·로그·`~/.pgpass`에 남지 않는다). ASG 인스턴스에는 psql(postgresql16)과 CA 묶음이 있다. SSM(콘솔 EC2 → 인스턴스 선택 → 연결 → 'SSM Session Manager' 카드 → 연결 → 셸이 뜨면 `bash`, 1-c)으로 `epl-asg` 인스턴스에 들어가서, **먼저 CA 파일을 읽을 수 있는지** 본다. Session Manager는 `ssm-user`로 들어오고 `/home/ec2-user`는 기본 700이라 그 아래 CA를 못 읽을 수 있다(배포 전 리뷰 H1, 실측 전)

```bash
ls -ld /home/ec2-user; test -r /home/ec2-user/app/certs/global-bundle.pem && echo readable
```

   - `readable`이 나오면: `export PGSSLROOTCERT=/home/ec2-user/app/certs/global-bundle.pem`
   - 안 나오면(우회. CA 묶음은 공개 파일이라 `/tmp`에 둬도 된다): `sudo install -m 644 /home/ec2-user/app/certs/global-bundle.pem /tmp/rds-ca.pem; export PGSSLROOTCERT=/tmp/rds-ca.pem`
   - 아래 psql은 모두 `PGSSLROOTCERT`로 CA를 찾는다(명령에 경로가 없다). 둘 중 어느 줄을 했든 같은 명령이 그대로 돈다. 결과(readable인지)는 1-c 표 '아직'의 SSM 칸에 적는다

```bash
test -r "$PGSSLROOTCERT" && echo "CA ok: $PGSSLROOTCERT"     # 안 나오면 위의 두 줄 중 하나부터
eval "$(sudo sed -n 's#^DB_URL=jdbc:postgresql://\([^:/]*\).*#PGHOST=\1#p; s/^DB_USER=/PGUSER=/p' /etc/epl-app/epl-app.env | sed 's/^/export /')"
export PGDATABASE=epl PGSSLMODE=verify-full
export PGPASSWORD="$(sudo sed -n 's/^DB_PASSWORD=//p' /etc/epl-app/epl-app.env)"
psql <<'SQL'
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public' AND c.relkind IN ('r', 'S') AND c.relname LIKE 'game\_%'
    LOOP
        EXECUTE format('REVOKE ALL ON %s %I FROM epl_loader',
                       CASE r.relkind WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, r.relname);
    END LOOP;
END
$$;
SELECT has_table_privilege('epl_loader', 'game_profiles', 'SELECT') AS loader_reads_profiles,
       has_table_privilege('epl_loader', 'matches', 'UPDATE') AS loader_updates_matches;
SQL
unset PGPASSWORD
```

   - 기대: `loader_reads_profiles` = `f`, `loader_updates_matches` = `t`
   - **같은 SSM 세션에서 1-g 4-b(예측 사용자)로 이어 갈 때는 블록 끝의 `unset PGPASSWORD` 줄을 빼고 붙인다**(11-30). 1-g 4-a를 건너뛰므로, 지운 채로 가면 4-b의 psql이 마스터 비밀번호를 묻는다(손으로 치지 않는다). 이어서 할 때는 1-g 4-e 끝에서 `unset PGPASSWORD`(그 블록에 있다). 이미 지웠으면 1-g 4-a 둘째 블록의 마지막 `export PGPASSWORD` 줄만 다시 한다
   - 붙여 넣은 `DO` 블록은 `infra/sql/loader-role.sql`의 마지막 블록과 같다. 파일 전체를 다시 실행해도 된다(예비 epl-web에 `scp`로 올려 `psql -f`, `infra/ec2-deploy.md` ⑤에서 `ALTER ROLE ... PASSWORD`와 `LOADERPW` 단계만 빼고). 그 경우에도 적재 비밀번호는 필요 없다
   - 앞으로 Flyway가 `game_` 테이블을 더 만들면(기본 권한 때문에 `epl_loader`에 다시 권한이 간다) 이 단계를 다시 한다
   - SSM이 안 되면 예비 epl-web을 켜서 `infra/ec2-deploy.md` ④처럼 `PGPASSWORD`를 env 파일에서 읽어 같은 heredoc을 실행한다(SSH의 `ec2-user`는 CA를 읽으므로 먼저 `export PGSSLROOTCERT=/home/ec2-user/app/certs/global-bundle.pem`)
5. **서버 2대 이상에서 같은 쿠키로 이어지는지** (완성 기준). 서버마다 `/api` 응답에 `X-Served-By`(서버 이름 해시 8자)가 붙는다
   - 2대로 늘리기: 세션을 `-MinSize 2`로 시작했으면 그대로. 아니면 배포가 끝난 뒤(교체 중에는 하지 않는다)

```powershell
aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --min-size 2 --desired-capacity 2
aws elbv2 describe-target-health --target-group-arn <epl-asg 대상 그룹 ARN> --query "TargetHealthDescriptions[].TargetHealth.State" --output text   # healthy healthy 까지 (부팅 약 3분)
```

   - 확인 (PowerShell, 확인용 프로필은 만들고 바로 지운다. 닉네임은 ASCII라 본문 인코딩 걱정이 없다):

```powershell
$alb = 'http://<ALB 주소>'
$jar = Join-Path $env:TEMP 'c2-check-cookie.txt'; $body = Join-Path $env:TEMP 'c2-check.json'
[IO.File]::WriteAllText($body, '{"nickname":"c2check","agreements":{"age":true,"terms":true}}')
curl.exe -s -c $jar -H "Content-Type: application/json" --data-binary "@$body" "$alb/api/profile" -o NUL -w "%{http_code}`n"   # 200
$seen = 1..20 | ForEach-Object { $h = curl.exe -s -b $jar -o NUL -D - "$alb/api/profile"; ($h | Select-String '^X-Served-By: (\w+)').Matches.Groups[1].Value + ' ' + ($h | Select-Object -First 1) }
$seen | Group-Object | Select-Object Count, Name     # 'HTTP/1.1 200'만, X-Served-By 값이 2개 이상이면 통과
curl.exe -s -b $jar -X DELETE "$alb/api/profile"; Remove-Item $jar, $body
```

   - 중간에 끊겨 마지막 줄(DELETE)이 돌지 않았으면 `c2check` 프로필이 남아 다음 확인의 프로필 만들기가 409(`nickname: taken`)다. 4의 SSM psql(마스터)로 지운다(세션·거래 내역·예측은 연쇄 삭제): `psql -c "DELETE FROM game_profiles WHERE nickname = 'c2check';"`
   - 되돌리기(세션을 `-MinSize 1`로 시작했을 때): `aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --min-size 1 --desired-capacity 1`. 축소 보호는 배포가 끝날 때 풀리므로 ASG가 1대를 지운다(등록 해제 30초). 세션을 끝낼 거면 그냥 `session-end.ps1`(0대)
   - 2대인 채로 다시 `deploy-asg.ps1`을 하면 라운드 2번(13~15분)이다
6. k6 C2 (11절): 먼저 `-e PROFILE=smoke -e C2_RATE=1`, 그다음 시연 `-e PROFILE=demo -e C2_RATE=0.2`. setup이 `k6-…` 프로필을 만들고 teardown이 포인트를 확인하고 지운다
7. **화면을 서버 게임으로 바꾸기** (프론트 준비 뒤: 복구 코드 보여주기·복구 화면 등, C2 보고의 '프론트 전달'). jar를 만들 때만 켜고 바로 끈다. 마이그레이션이 없어 `-AllowMigration`은 필요 없다. `--rerun-tasks`를 꼭 붙인다: `npmBuild`의 입력에 `VITE_*` 환경변수가 없어, 없으면 1에서 플래그 없이 만든 화면이 UP-TO-DATE로 그대로 들어가 같은 jar가 나온다(배포 전 리뷰 M1). 만든 뒤 '묶어서 할 때' P2의 플래그 확인 한 줄로 본다(이 경우 첫 값 `True`). 뉴스 2차(PR #3)도 켜려면 `VITE_NEWS_V2`도 함께(P2)

```powershell
$env:VITE_GAME_SERVER = 'on'; .\backend\gradlew.bat -p backend bootJar --rerun-tasks; Remove-Item Env:VITE_GAME_SERVER
.\infra\aws\deploy-asg.ps1 -SkipBuild
```

   - 이때부터 브라우저(C1)에 있던 기록은 옮기지 않고 서버에서 새로 시작한다('시즌 오픈')

**되돌리기**: 웹은 `deploy-asg.ps1 -JarKey artifacts/web/app-<sha12>.jar`(10절). V11 테이블은 남는다(옛 jar는 쓰지 않고, Flyway는 기본값으로 앞선 버전을 허용해 시작한다). 게임 데이터를 지우려면 마스터로 `DELETE FROM game_profiles;`(나머지는 연쇄 삭제)

## 1-g. 9-b 예측 배치 배포 (`epl-predict-batch`)

**이 절을 하는 조건**: 리포가 9-b 커밋을 담고 있다(`lambdas\.venv\Scripts\python.exe -m pytest`, `.\gradlew.bat test --rerun-tasks`, `Invoke-Pester infra\tests`, cfn-lint 통과). `data/model/`에 고정 입력 둘이 있고 sha256이 `lambdas/build_zips.py`의 `PREDICT_INPUTS`와 같다(`EPL_xG_538_2016-2023.xlsx` = `51fb7e32cb61…e3f0`, `apifootball_matches.csv` = `7406e816…9f8a`(팀원 사본 11-29). data/라 커밋하지 않는다). RDS의 `fduk_results` 2011~2015가 시즌마다 380경기, `teams` 20팀 모두 `apifootball_id`가 있다. 표시 모델이 `xg-poisson-v1`이다(asg.yaml `PredictionModelVersion`, 1-b 8).

**무엇이 바뀌나**: 새 Lambda `epl-predict-batch`(VPC 안, 적재 함수와 같은 서브넷·보안 그룹: S3 게이트웨이 443 + RDS 5432만, 외부 호출 없음) + 예약 `epl-predict-batch`(06:00 UTC = 15:00 KST, 기본 꺼짐) + `epl-lambda-errors` m9 + ERROR 지표 필터. DB는 읽기 전용 사용자 `epl_predict`(`infra/sql/predict-role.sql`: 모델 입력 네 테이블 SELECT만). 웹(jar)·마이그레이션은 바뀌지 않는다. 함수는 팀원 `step3_model.py --predict-only` → `export_outputs.py --stamp`를 `MODEL_SOURCE=rds`로 실행마다 새 `/tmp` 폴더에서 돌리고, 결과 4종을 S3 원본(`raw/model-*/…/HHmmss`)에 쓴다. 적재는 기존 적재 예약(5분)이나 아래 6의 수동 호출이 한다(lambdas/README '예측 배치').

**레이어 대신 zip에 동봉한 이유 (영훈 11-29 결정)**: ① 이 패키지(numpy·pandas·openpyxl·tzdata·pg8000)를 쓰는 함수가 하나뿐이라 레이어로 나눠 얻는 공유 이점이 없다 ② Learner Lab이 레이어 만들기(`PublishLayerVersion`)를 허용하는지 확인한 적이 없다 ③ 막혀 있으면 배포 세션에서 app 스택 갱신 전체가 롤백돼 그 세션의 9-b 배포를 잃는다. 실측(11-29, 실제 휠 + 실제 입력 두 파일): zip **24.0 MiB**(25,145,607바이트), 풀면 **77.8 MiB**(81,554,464바이트) = 한도 250 MB의 **31%**(패키지의 tests 폴더를 뺀 값). 패키지는 `lambdas/requirements-predict.txt`의 버전·sha256으로만 받는다(`--no-deps --require-hashes`).

**실데이터 실측** (11-29, Lambda `python:3.13` 이미지 + 런타임 에뮬레이터, `--cpus 1 --memory 1769m`, 위 zip(실제 엑셀·CSV), 로컬 개발 DB, N_SIM 10,000): 처음 **31.4초**(예측 4.8·내보내기 26.5. 에뮬레이터 REPORT Duration 31,660 ms), 같은 컨테이너 두 번째 **26.7초**(5.1·21.6), 컨테이너 최대 메모리 **185 MB**(cgroup `memory.peak`, 페이지 캐시 포함. 에뮬레이터 REPORT의 Max Memory Used는 메모리 크기를 그대로 적은 값이라 쓰지 않는다), 실행 뒤 `/tmp/predict-batch` 비어 있음. 결과는 같은 입력의 팀원 CLI(`MODEL_SOURCE=rds`)와 숫자 차이 0이다. **로컬 개발 DB는 이번 시즌 끝난 경기가 11-08까지(100경기)라 afterRound 10 기준이다.** 내보내기는 끝난 라운드 수에 비례해 늘어난다: 시즌 우승 확률 추이가 라운드마다 `state()`·`simulate()`를 다시 돈다(호스트 계측에서 한 번에 약 3.0초·0.7초, afterRound + 1번이 내보내기의 거의 전부). 그래서 38라운드면 내보내기가 약 3.5배다(이 이미지 기준 26.5 × 39/11 ≈ 94초, 합계 약 99초). import(numpy 2.5.4·pandas 3.1.1·openpyxl·pg8000)와 `zoneinfo` Europe/London은 합성 데이터 리허설 때 확인했다. → MemorySize 1769(vCPU 1개, pandas는 단일 스레드), Timeout 300. **최종값은 AWS 첫 실행의 REPORT(Duration·Max Memory Used, 아래 6)로 정한다.** 그때 afterRound가 38보다 작으면 6의 `durations.export × 39 / (afterRound + 1)` + `durations.predict`로 시즌 끝 Duration을 어림해 6의 기준을 본다.

1. (PC) 입력 확인과 빌드. 두 입력의 sha256은 `lambdas/build_zips.py`의 `PREDICT_INPUTS`에 고정돼 있다(CSV는 11-29 팀원 사본: 2023~2025 1,140경기 + 2026 110경기. rds 모드의 `RdsSource.api_matches()`가 `season < 2026`만 남기고 이번 시즌은 RDS에서 읽는다). 팀원이 CSV를 새로 주면 그 sha256을 넣고 커밋한다. 값이 `None`이거나 다르면 build_zips가 그 파일의 sha를 출력하며 predict_batch만 건너뛴다(9-b 리뷰 L11)

```powershell
Get-FileHash data\model\EPL_xG_538_2016-2023.xlsx, data\model\apifootball_matches.csv -Algorithm SHA256 | Format-Table Hash, Path
lambdas\.venv\Scripts\python.exe lambdas\build_zips.py     # predict_batch.zip ... unzipped ... = 31% of 250 MB
```

   - 입력이 없거나 sha가 다르면 `WARNING: predict_batch.zip skipped: <이유>`이고 나머지 8개 zip은 그대로 만들어진다. 그 상태로 `deploy-app.ps1`을 돌리면 예측 배치 없이 배포된다(이미 있으면 그 함수의 코드는 그대로). 이 절은 zip이 있을 때만 한다
   - `--rehearsal-inputs`로 만든 zip(입력 sha 확인 없음, 리허설·측정용)은 `deploy-app.ps1`이 올리지 않고 멈춘다
   - 빌드 뒤 manifest를 본다('묶어서 할 때' P5의 한 줄: `True` 두 개). `gitCommit`에 `-dirty`가 붙거나 HEAD와 다르면 다시 빌드한다. 세션에서는 이 빌드를 `deploy-app.ps1 -SkipBuild`로 올린다(5. 세션 중에 PyPI를 부르지 않는다)
2. (PC) `.env.aws`에 `RDS_PREDICT_PASSWORD`. 값을 화면에 내지 않고 파일에 붙인다(명령 문장에는 값이 없다. 영숫자 32자)

```powershell
. .\infra\aws\common.ps1; Add-EnvSecret .env.aws RDS_PREDICT_PASSWORD     # Added ... (not shown)
```

   - 파일 끝에 줄바꿈이 없으면 먼저 넣는다(없이 붙이면 새 줄이 마지막 값 뒤에 이어져 그 값이 망가진다, 9-b 리뷰 L1)
   - `RDS_PREDICT_PASSWORD` 줄이 이미 있으면(빈 값 포함: `env-aws.example`에서 옮긴 빈 줄, 이 단계를 두 번) 아무것도 바꾸지 않고 멈춘다. 그 값을 4에서 DB에 이미 넣었으면 그 줄을 그대로 쓰고, 아니면 줄을 지우고 다시 실행한다. 두 줄이 되면 4의 복사와 `deploy-app.ps1`(마지막 줄)이 다른 값을 읽는다

3. (세션) `set-credentials.ps1` → `session-start.ps1 -Web asg`. 함수가 아직 없어 6c는 '`No epl-predict-batch yet`'으로 건너뛴다. 며칠 만의 세션이면(12-1~2처럼 끝난 라운드의 통계가 아직 없을 때) `-Backfill -MatchStatsLimit 25`를 붙인다(아래 '묶어서 할 때'의 세션 시작 옵션)
4. (세션) DB 사용자 `epl_predict` 만들기. **V11(1-f) 뒤에 실행한다**: 아래 권한 확인 SQL이 V11의 `game_profiles`를 보므로 그 전이면 `relation "game_profiles" does not exist`로 멈춘다(9-b 리뷰 L8). SSM(콘솔 EC2 → 인스턴스 선택 → 연결 → 'SSM Session Manager' 카드 → 연결 → 셸이 뜨면 `bash`, 1-c)으로 `epl-asg` 인스턴스에 들어가 1-f 4처럼 마스터 비밀번호를 env 파일에서 읽는다(손으로 치지 않는다). 같은 SSM 세션에서 1-f 4(적재 사용자의 게임 표 권한 빼기)를 먼저 하면 된다(아래 '묶어서 할 때')

   ⚠️ **아래 a~e는 블록 하나씩 따로 붙여 넣는다. 한꺼번에 붙이지 않는다.** 통째로 붙이면 c의 `\password`가 그 뒤의 줄들을 비밀번호 입력으로 읽어 `Passwords didn't match`로 끝나고(비밀번호는 바뀌지 않는다), 권한 확인과 `unset PGPASSWORD`가 돌지 않아 마스터 비밀번호가 셸에 남는다(배포 전 리뷰 M5)

   **a. CA와 접속** (같은 SSM 세션에서 1-f 4를 끝의 `unset PGPASSWORD` 없이 했으면 건너뛴다. `unset`까지 했으면 아래 둘째 블록의 마지막 `export PGPASSWORD` 줄만 다시). 먼저 CA를 읽을 수 있는지 본다(1-f 4와 같다, 배포 전 리뷰 H1)

```bash
ls -ld /home/ec2-user; test -r /home/ec2-user/app/certs/global-bundle.pem && echo readable
```

   - `readable`이 나오면: `export PGSSLROOTCERT=/home/ec2-user/app/certs/global-bundle.pem`
   - 안 나오면(우회): `sudo install -m 644 /home/ec2-user/app/certs/global-bundle.pem /tmp/rds-ca.pem; export PGSSLROOTCERT=/tmp/rds-ca.pem`

```bash
test -r "$PGSSLROOTCERT" && echo "CA ok: $PGSSLROOTCERT"     # 안 나오면 위의 두 줄 중 하나부터
eval "$(sudo sed -n 's#^DB_URL=jdbc:postgresql://\([^:/]*\).*#PGHOST=\1#p; s/^DB_USER=/PGUSER=/p' /etc/epl-app/epl-app.env | sed 's/^/export /')"
export PGDATABASE=epl PGSSLMODE=verify-full
export PGPASSWORD="$(sudo sed -n 's/^DB_PASSWORD=//p' /etc/epl-app/epl-app.env)"
```

   **b. 역할과 권한** (heredoc: 첫 줄부터 끝의 `SQL` 줄까지가 한 블록)

```bash
psql <<'SQL'
-- 여기에 infra/sql/predict-role.sql 내용을 그대로 붙여 넣는다 (비밀번호는 들어 있지 않다)
SQL
```

   **c. 비밀번호** (이 한 줄만). ⚠️ **순서가 중요하다**: `Copy-EnvSecret` 뒤에 채팅이나 문서에서 명령을 복사하면 클립보드가 덮어써져 **그 명령 글자가 비밀번호로 들어간다**(11-30 실제로 겪음: 그 뒤 Lambda가 `28P01` password authentication failed). 그래서 명령을 먼저 붙이고 비밀번호는 맨 나중에 클립보드로 옮긴다
   1. PC PowerShell에 `. .\infra\aws\common.ps1; Copy-EnvSecret .env.aws RDS_PREDICT_PASSWORD`를 한 번 실행해 둔다(3에서 ↑로 다시 부른다)
   2. SSM에 아래 한 줄을 붙인다 → `Enter new password:`에서 기다리게 둔다
   3. PC에서 ↑로 `Copy-EnvSecret` 줄을 다시 불러 Enter. **이때부터 아무것도 복사하지 않는다**
   4. SSM에 붙여넣기 → Enter, `Enter it again:`에 붙여넣기 → Enter(입력이 보이지 않는다). 끝나면 PC에서 바로 `Set-Clipboard -Value ' '`

```bash
psql -c '\password epl_predict'
```

   - 붙여넣기가 맞는지 먼저 보려면(값은 화면에 나오지 않는다): 2 전에 SSM에 `read -rs X; echo "${#X} chars"; unset X`를 붙여 기다리게 하고 → 3 → SSM에 붙여넣기 → Enter로 나온 글자 수를 PC의 `(Get-Clipboard -Raw).Length`와 비교한다. 이 PC 명령도 직접 친다(복사하면 클립보드가 바뀐다). 같으면 2로 간다. 2의 명령을 복사해 붙였으면 3을 다시 한다
   - 잘못 들어갔으면(Lambda `28P01`) 4-c만 같은 순서로 다시 한다(`.env.aws` 값과 Lambda 설정은 그대로라 `deploy-app.ps1`은 필요 없다)
   - `Copy-EnvSecret`은 `deploy-app.ps1`과 같은 읽기(`Read-KeyValueFile`)로 값을 꺼내고, 그 줄이 정확히 하나이고 값이 있을 때만 복사한다. Windows 클립보드 기록(Win+V)이 켜져 있으면 비워도 기록에 남으므로 끄고 한다(설정 → 시스템 → 클립보드). `\password`는 psql이 SCRAM으로 해시해 보내므로 서버 로그·셸 기록·SSM 기록에 평문이 남지 않는다(`ALTER ROLE ... PASSWORD '...'` 문장은 쓰지 않는다)

   **d. 권한 확인**

```bash
psql -At -c "SELECT has_table_privilege('epl_predict','matches','SELECT'), has_table_privilege('epl_predict','matches','INSERT'), has_table_privilege('epl_predict','game_profiles','SELECT'), has_table_privilege('epl_predict','predictions','SELECT')"
```

   - 기대: `t|f|f|f`

   **e. 첫 실행(6) 전: 통계(xG) 없는 끝난 경기** (배포 전 리뷰 M3). 모델은 이번 시즌 끝난 경기의 xG를 `match_stats`에서 읽고(`model/sources.py` `SQL_FINISHED`, 같은 jsonpath), xG가 없는 경기는 알리지 않고 빼고 계산한다(로그 한 줄뿐, 실행 결과에 표시 없음). 그 결과가 그날 가장 늦은 예측이라 화면에 나온다. 세션 전에 끝난 라운드(12-1~2 세션이면 주말 12라운드)의 통계가 session-start 5·6단계로 들어왔는지 여기서 본다('묶어서 할 때'의 세션 시작 옵션)

```bash
psql <<'SQL'
SELECT m.matchday, m.match_id, m.kickoff_at, CASE WHEN ms.match_id IS NULL THEN 'no stats' ELSE 'no xG' END AS why
FROM matches m LEFT JOIN match_stats ms USING (match_id)
WHERE m.season = 2026 AND m.status = 'FINISHED'
  AND (ms.match_id IS NULL
    OR (jsonb_path_query_first(ms.home_stats, 'lax $[*] ? (@.type == "expected_goals").value') #>> '{}') IS NULL
    OR (jsonb_path_query_first(ms.away_stats, 'lax $[*] ? (@.type == "expected_goals").value') #>> '{}') IS NULL)
ORDER BY m.kickoff_at, m.match_id;
SQL
unset PGPASSWORD
```

   - 기대: 0행(11-29 로컬 개발 DB로 SQL 확인: 통계 행이 없는 경기는 `no stats`, 행은 있는데 xG가 빠진 경기는 `no xG`로 나온다)
   - 행이 있으면 PC에서 경기 통계를 다시 받고 적재한 뒤, SSM에서 a의 `PGPASSWORD` 줄을 다시 하고 같은 SQL로 다시 본다(끝나면 `unset PGPASSWORD`). 받기는 짝수 시 :25(UTC, 예약 경기 통계)와 같은 분을 피한다(같은 분 두 번째 실행은 저장 자리 잡기에서 멈춘다)

```powershell
. .\infra\aws\common.ps1
$c = Invoke-Fn epl-collect-match-stats '{"limit": 20}'; $c.FunctionError; $c.Body | Select-Object status, calls, saved, stoppedBy, skipped; $c.Body.backfill.missing | Format-Table match, round, kickoff, reason
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "days": 8, "entryPoint": "manual"}').Body | Select-Object loaded, success, failed, pendingLeft
```

   - 적재가 `TooManyRequests`로 멈추면 적재 예약(5분, 동시성 1)이 도는 중이다. 1분 뒤 다시 하거나, 5분 기다렸다가 SQL만 다시 본다(그 예약이 같은 원본을 적재한다)
   - 다시 봐도 남으면 받기 결과로 판단한다
     - `missing`의 `probeWaiting`·`fetchWaiting`, `skipped`의 `incompleteWaiting`: 같은 경기는 1시간 뒤에야 다시 부른다. 첫 실행(6)은 그대로 하고, 통계가 들어온 뒤(다음 예약 경기 통계 → 적재) 6의 수동 실행을 한 번 더 한다. 더 늦게 계산한 쪽이 화면에 나온다
     - `fetchGaveUp`·`probeGaveUp`: 3번 받아도 안 됐다. 5절 '포기한 경기'(`'{"fixtureIds": [ID], "refetch": true}'`, ID는 `missing`의 `fixtures`)
     - 1~11라운드처럼 오래된 경기만 남고 받기에서 `alreadyStored`·`incompleteGaveUp`이면 API-Football에 xG가 없는 경기다. 그 수를 적고 진행한다(7의 마지막 SQL로 팀원 PC 결과와 경기별 차이를 본다)
   - 이 호출도 API-Football 하루 100회 안이다(limit 20까지. '묶어서 할 때'의 한도 표)
5. (PC) `.\infra\aws\deploy-app.ps1 -SkipBuild` — 1에서 만든 zip을 그대로 올린다(세션 중에 PyPI를 부르지 않는다). 먼저 manifest가 HEAD와 같은지 한 번 더 본다('묶어서 할 때' P5의 한 줄). 출력 `Deploying epl-app (..., predict batch artifacts/predict_batch-<sha12>.zip)`. 예약은 꺼진 채로 만들어진다(3~5분, zip 업로드 포함)
   - `predict_batch.zip not built`라는 경고가 나오면 9-b 없이 배포된 것이다(manifest가 옛 빌드). 1(빌드)부터 다시 한다(세션 중이면 PyPI에 닿아야 한다)
   - 실패하면 스택 전체가 배포 전으로 돌아간다(Lambda 8개는 옛 코드 그대로, 사이트 영향 없음). 이유는 `. .\infra\aws\common.ps1; Show-StackFailures epl-app`
6. 수동 실행과 적재

```powershell
. .\infra\aws\common.ps1
$r = Invoke-Fn epl-predict-batch '{"entryPoint": "manual"}'; $r.FunctionError; $r.Body | Select-Object status, at, predictions, afterRound, matchCount, durations
(Invoke-Fn epl-load-to-rds ('{"mode": "pending", "days": 2, "entryPoint": "manual", "sources": ' + $ModelSources + '}')).Body | Select-Object loaded, success, failed
```

   - 기대: `FunctionError` 비어 있음, `status` success, `predictions` = 14일 안 예정 경기 수, 적재 `loaded` 4·`success` 4
   - 적재가 `loaded` 0이거나 `TooManyRequests`로 멈춰도 실패가 아니다: 켜져 있는 적재 예약(5분, 동시성 1)이 먼저 가져갔거나 지금 돌고 있다(배포 전 리뷰). `model-batch`가 partial(`kickoffDiffers` 등)이면 `success` 3일 수도 있다. 어느 쪽이든 7의 첫 SQL(`model-batch` success 4줄, 키 시각 = at)로 판단한다
   - `FunctionError`가 나오면 위 `Select-Object`는 빈 칸뿐이다. 이유는 `$r.Body.errorType; $r.Body.errorMessage`로 본다(첫 줄이 어느 단계에서 무엇을 저장했는지, 끝 줄이 모델이 낸 예외)
   - Duration·Max Memory Used: 콘솔 CloudWatch → Logs Insights → `/aws/lambda/epl-predict-batch`, `fields @timestamp, record.metrics.durationMs, record.metrics.maxMemoryUsedMB | filter type = "platform.report" | sort @timestamp desc | limit 5`. Duration × 3이 300초를 넘거나 메모리 × 2가 1769를 넘으면 `app.yaml`을 고친다. 이 함수만 `SystemLogLevel: INFO`라 성공한 실행의 REPORT가 남는다(9-b 리뷰 M1: WARN이면 성공한 `report`는 INFO라 오지 않아 이 조회가 비었다. AWS 문서 log-level filtering의 `report | status=success | INFO`). JSON 형식 REPORT는 `type: platform.report`, `record.metrics`의 `durationMs`·`maxMemoryUsedMB`다(Telemetry API 스키마). 결과가 비면 `SystemLogLevel`부터 본다. Duration은 지표(`AWS/Lambda Duration`)와 6의 `durations.total`로도 볼 수 있다
   - 실패하면 `epl/errors`에 `Predict batch failed (...)` 줄(모델 단계면 팀원 코드의 stderr 끝 20줄). DB 사용자가 읽기 전용이라 `collection_runs`에는 행이 없다. predict 단계가 실패하거나 결과 검사가 틀리면 S3에 아무것도 남기지 않는다(예측 CSV는 export 전에, 결과 3종은 export 뒤에 검사). **export 단계만 실패하면** 검사를 통과한 예측 CSV만 저장하고 `ExportFailed: export failed, saved the predictions only (<키>) ...`로 실패한다(알람 둘은 울린다. 적재 예약이 그 CSV를 적재). 드물게 S3 저장 도중 실패하거나 Lambda 시간이 다 되면 앞의 파일만 남을 수 있다(예측 CSV가 먼저, 원본마다 따로 적재된다)
7. 확인 SQL (4의 SSM psql, 읽기만. `<at>`은 6의 `at`. 4-e에서 `unset`했으면 4-a의 `PGPASSWORD` 줄을 다시 하고, 끝나면 `unset PGPASSWORD`)

```sql
SELECT source, status, details->>'key' FROM collection_runs WHERE source = 'model-batch' ORDER BY run_id DESC LIMIT 4;   -- success 4줄, 키 시각 = at
SELECT count(*), count(fixture_id) FROM prediction_history WHERE model_version = 'xg-poisson-v1' AND predicted_at = '<at>';   -- (N, 0): Lambda 행은 fixture_id가 없다
SELECT count(*) FROM matches WHERE season = 2026 AND status IN ('SCHEDULED', 'TIMED')
  AND kickoff_at BETWEEN timestamptz '<at>' AND timestamptz '<at>' + interval '14 days';                                  -- 위 N과 같다
SELECT count(*) FROM prediction_history WHERE predicted_at = '<at>' AND (abs(p_home + p_draw + p_away - 1) > 0.001
  OR least(p_home, p_draw, p_away) < 0.02 OR greatest(p_home, p_draw, p_away) > 0.95);                                  -- 0
SELECT count(*) FROM predictions WHERE model_version = 'xg-poisson-v1' AND predicted_at = '<at>';                     -- N (표시 행이 Lambda 값)
SELECT kind, generated_at, payload->>'asOf' FROM model_results WHERE generated_at = '<at>' ORDER BY kind;             -- 3줄, asOf = at
SELECT jsonb_array_length(payload->'items'),
       (SELECT round(sum((i->>'title')::numeric), 3) FROM jsonb_array_elements(payload->'items') i),
       (SELECT round(sum((i->>'top4')::numeric), 3) FROM jsonb_array_elements(payload->'items') i),
       (SELECT round(sum((i->>'relegation')::numeric), 3) FROM jsonb_array_elements(payload->'items') i)
FROM model_results WHERE kind = 'simulation' AND generated_at = '<at>';                                                -- 20, 1.000, 4.000, 3.000 (±0.003)
SELECT payload->>'matchCount', (SELECT count(*) FROM matches WHERE season = 2026 AND status = 'FINISHED')
FROM model_results WHERE kind = 'performance' AND generated_at = '<at>';                                               -- 같은 수
SELECT season, count(*) FROM fduk_results WHERE season BETWEEN 2011 AND 2015 GROUP BY 1 ORDER BY 1;                   -- 380씩 (전제)
-- (참고) 같은 날 팀원 PC 결과가 있으면 경기별 차이. 0.02를 넘으면 팀원과 입력(xG·킥오프)을 확인한다
SELECT max(greatest(abs(l.p_home - p.p_home), abs(l.p_draw - p.p_draw), abs(l.p_away - p.p_away)))
FROM prediction_history l JOIN prediction_history p ON p.match_id = l.match_id AND p.model_version = l.model_version
 AND p.fixture_id IS NOT NULL AND p.predicted_at::date = l.predicted_at::date
WHERE l.predicted_at = '<at>';
```

8. API: 경기 카드의 예측 시각이 Lambda 시각인지

```powershell
$alb = 'http://<ALB 주소>'
(curl.exe -s "$alb/api/matches" | ConvertFrom-Json).items | Where-Object { $_.prediction.modelVersion -eq 'xg-poisson-v1' } | Group-Object { $_.prediction.predictedAt } | Select-Object Count, Name   # 6의 at이 N개
(curl.exe -s "$alb/api/ratings" | ConvertFrom-Json) | Select-Object generatedAt, asOf    # 둘 다 at
```

9. 예약 켜기: 6~8이 모두 기대대로일 때만(실패한 채 켜면 매일 06:00 UTC 실패와 알람 둘. 그때는 켜지 않고 다음 세션부터 `-SkipPredict`, 아래 '묶어서 할 때'의 '실패했을 때'). 이번 세션만 손으로(다음 세션부터 session-start 7이 켠다). `Invoke-Aws events enable-rule --name epl-predict-batch; Get-RuleState epl-predict-batch   # ENABLED`

**예약을 session-start·session-end가 켜고 끄는 이유**: 적재 예약과 같다. 폰으로 Start Lab만 누른 날은 RDS가 꺼져 있어 06:00 UTC 실행이 DB 접속에서 실패하고 `epl-lambda-errors`·`epl-failed-runs`가 운다. 그래서 기본 꺼짐, session-start 7(RDS `available` 뒤)이 켜고, session-end 1(RDS 멈추기 전)이 끈다. `deploy-app.ps1`은 지금 상태를 유지한다.

**결정 대기**: 9-b AWS 첫 성공 뒤 session-start 6b(팀원 PC 결과 업로드)를 Lambda 실패 때만 돌릴지 팀원과 결정. 지금은 둘 다 돌고, 같은 모델 버전이면 킥오프 전 가장 늦게 계산한 쪽이 화면에 보인다(보통 6c의 Lambda). 두 결과가 조금 다르면 경기 상세의 예측 이력에 번갈아 '변화'로 보일 수 있다(확률은 소수 4자리로 적재돼 입력이 같으면 대부분 같다). 코드는 바꾸지 않았다.

**해결된 위험 (팀원 9f664e4, 11-29)**: 팀원 `model/export_outputs.py`의 `state()`는 예전에 시즌 우승 확률 추이의 0라운드 점을 만들 때 남은 모든 짝을 오늘 날짜로 두었다. 그래서 오늘이 지난 시즌 마지막 경기보다 200일(`NEW_STINT_GAP_DAYS`) 넘게 뒤면(25/26 마지막 경기 2026-05-24 → **2026-12-11부터**) 모든 팀이 '새 구간'이 되어 `check_stints`가 멈췄다. 팀원 수정은 그 날짜를 반영한 마지막 경기 다음 날로 둔다(200일 안에서는 결과가 예전과 같다. 팀원: 12-10 결과 JSON이 바이트까지 같음). `tests/test_predict_batch_gap.py`가 201일(합성 데이터 여름 휴식 105일)에서 export까지 성공하고 4종이 저장·적재되는지 본다. 이 수정 전의 `model/`로 만든 zip은 12-11부터 매일 export에서 멈추고 예측 CSV만 저장한다(H1 보험, 5절 표. 오류 마지막 줄 `AssertionError: 2026: 새 구간 팀 [20팀] ≠ 직전 시즌에 없던 팀 [3팀]`). H1 보험은 다른 export 실패(시간 초과 등)를 위해 그대로 두고, 같은 테스트 파일이 실제 export를 시간 초과로 멈춰 확인한다(예측 CSV만 저장 → 적재 success, 결과 3종은 앞 실행 것 그대로).

**나눠서 할 때**: 1~2는 세션 밖, 4는 1-f(V11) 뒤·6보다 먼저(사용자가 없으면 6이 DB 접속에서 실패한다).

**되돌리기**

- 예약만 끄기: `Invoke-Aws events disable-rule --name epl-predict-batch`(팀원 PC 배치가 예비). 다음 세션은 `session-start.ps1 -SkipPredict`(6c도 예약 켜기도 하지 않는다)
- 화면을 PC 값으로: 적재 사용자는 DELETE 권한이 없어 마스터로 지운다. Lambda 행은 `fixture_id IS NULL`이다. 그다음 팀원 예측 키 하나를 다시 적재하면 표시 행을 다시 고른다

```sql
DELETE FROM prediction_history WHERE model_version = 'xg-poisson-v1' AND fixture_id IS NULL AND predicted_at >= '<처음 at>';
DELETE FROM predictions WHERE model_version = 'xg-poisson-v1' AND predicted_at >= '<처음 at>';
DELETE FROM model_results WHERE source_key = ANY('{<Lambda 키1>,<Lambda 키2>}');      -- 6의 결과·epl/errors의 'Predict batch' 줄에 키가 있다
```

   이어서 `(Invoke-Fn epl-load-to-rds '{"source": "model-predictions", "key": "<팀원 키>"}').Body`
- 함수·예약 지우기: 같은 템플릿으로 `CodeKeyPredictBatch`만 비워 배포한다(다른 파라미터는 스택 값 그대로). `Invoke-Aws cloudformation deploy --stack-name epl-app --template-file infra\aws\app.yaml --no-fail-on-empty-changeset --parameter-overrides CodeKeyPredictBatch= DbPredictPassword=`
- `epl_predict`는 남겨도 무해하다(지우려면 마스터로 `DROP ROLE epl_predict`)

**묶어서 할 때: C2(V11) + 9-b + 새 프론트(PR #3·#4)를 한 세션에서** (약 80~110분)

세션 전(PC, AWS 없음). P1부터 순서대로
- P1 테스트 전부 통과(이 절 머리의 조건), `git status`가 비어 있다(빌드는 작업 트리 파일을 쓴다)
- P2 jar를 두 플래그를 켜고 한 번에 만든다(5~8분). `--rerun-tasks`는 `npmBuild`의 입력에 `VITE_*` 환경변수가 없어 UP-TO-DATE로 옛 화면이 들어가는 것을 막는다

```powershell
$env:VITE_NEWS_V2 = 'on'; $env:VITE_GAME_SERVER = 'on'; .\backend\gradlew.bat -p backend bootJar --rerun-tasks; Remove-Item Env:VITE_NEWS_V2, Env:VITE_GAME_SERVER
```

   - 만든 뒤 플래그가 정말 들어갔는지 jar 안의 화면 코드로 본다(배포 전 리뷰 M1). 기준: **`True` 두 개, jar 시각이 방금**. 하나라도 `False`면 P2를 다시 한다(값은 정확히 소문자 `on`일 때만 켜진다: `frontend/src/api/local/index.js`, `frontend/src/lib/news.js`)

```powershell
Add-Type -AssemblyName System.IO.Compression.FileSystem; $z = [IO.Compression.ZipFile]::OpenRead((Resolve-Path backend\build\libs\app.jar)); $e = @($z.Entries | ? { $_.FullName -match '^BOOT-INF/classes/static/assets/index-.*\.js$' }); $t = (New-Object IO.StreamReader($e[0].Open(), [Text.Encoding]::UTF8)).ReadToEnd(); $z.Dispose(); $t.Contains('복구 코드로 프로필 불러오기'); $t.Contains('조회순'); (Get-Item backend\build\libs\app.jar).LastWriteTime
```

   - 첫 값이 `VITE_GAME_SERVER`(복구 코드로 불러오기 폼은 서버 모드에만 있다), 둘째가 `VITE_NEWS_V2`(조회순 탭)다. 11-29 시험: 플래그 조합별 Vite 빌드 4개에서 두 문장이 그 플래그를 켰을 때만 들어갔고, 11-27 jar(옛 화면)는 `False` `False`였다. Gradle을 거친 새 jar로는 아직 보지 않았다
   - 1-f는 'C1 화면 jar 먼저 → 프론트 준비 뒤 `VITE_GAME_SERVER`'의 두 번 배포였다. 한 번에 하므로 V11 교체 1~3분 동안 옛 서버로 간 게임 요청은 404가 화면에 보일 수 있다(세션 중이라 사용자 없음, 감수)
- P3 `.env.aws`에 `RDS_PREDICT_PASSWORD`(위 2): `. .\infra\aws\common.ps1; Add-EnvSecret .env.aws RDS_PREDICT_PASSWORD` → `Added ... (not shown)`
- P4 Lambda zip 빌드(위 1): `lambdas\.venv\Scripts\python.exe lambdas\build_zips.py` → `predict_batch.zip ... = 31% of 250 MB`이 있고 `WARNING: predict_batch.zip skipped`가 없다. 패키지를 PyPI에서 sha256 고정으로 받으므로 인터넷이 필요하다. 세션 중에는 다시 빌드하지 않는다(`deploy-app.ps1 -SkipBuild`)
- P5 manifest가 HEAD의 빌드인지(배포 전 리뷰 M2·M4). 기준: **`True` 두 개**. 첫째 = `gitCommit`이 HEAD와 같음(`-dirty`가 붙으면 다름), 둘째 = predict zip의 입력 sha가 고정값과 같음(빈 줄이면 predict zip이 없다). 세션 2에서 한 번 더 한다

```powershell
$m = Get-Content lambdas\build\lambda\manifest.json -Raw -Encoding UTF8 | ConvertFrom-Json; $m.gitCommit -eq (git rev-parse HEAD); $m.functions.predict_batch.inputsPinned
```

- P6 Windows 클립보드 기록(Win+V)을 끄고(위 4-c), `infra/sql/predict-role.sql`을 열어 둔다(4-b에 붙인다)

세션

| 순서 | 하는 일 | 시간 |
| --- | --- | --- |
| 1 | `set-credentials.ps1` → **`session-start.ps1 -Web asg -Backfill -MatchStatsLimit 25`** (아래 '세션 시작 옵션과 API-Football 한도'). **`-Web asg`를 꼭 붙인다**: 기본이 `ec2`라 빠뜨리면 ALB 없이 예비 EC2만 켜진다(그러면 `session-start.ps1 -Web asg -SkipCollect`로 다시. 켜진 epl-web은 12의 session-end가 멈춘다). 6c는 함수가 없어 건너뜀. **4w 줄의 autostop 시각 − 50분(= 4w 시각 + 170분)을 '웹 마감'으로 적는다**(아래 '실패했을 때') | 15~20분 |
| 2 | P5의 manifest 한 줄을 다시(`True` 두 개). 지금 웹 jar 키를 적는다(되돌리기용. 배포가 실패하면 스크립트가 `Roll back with` 줄을 출력하지 않는다): `aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].Parameters[?ParameterKey=='JarKey'].ParameterValue" --output text` | 1~2분 |
| 3 | `deploy-asg.ps1 -SkipBuild -AllowMigration` (V11 + 새 프론트, 1대). 4단계 출력의 `new:`가 `V11__game_tables.sql` 하나다. 끝의 `Roll back with` 줄이 2에서 적은 키다 | 7~8분 |
| 4 | **바로** SSM 한 세션: 1-f 4(CA 확인 → 적재 사용자 게임 표 권한 빼기, `f`·`t`. **끝의 `unset PGPASSWORD`는 빼고**) → 위 4-b~4-e(`epl_predict` → **`\password`는 그 한 줄만, 명령을 먼저 붙이고 비밀번호 복사는 맨 나중** → 권한 `t\|f\|f\|f` → 통계 없는 끝난 경기 0행). 0행이 아니면 4-e의 받기·적재 뒤 다시 | 6~10분 (+받기 5~10분) |
| 5 | ALB로 가입 → 복구 코드 → 예측 1건만 먼저 본다. 깨졌으면 1대인 지금 되돌린다(아래 '실패했을 때') | 2~3분 |
| 6 | `deploy-app.ps1 -SkipBuild` (위 5. 3과 다른 창에서 겹쳐도 된다). 출력에 `predict batch artifacts/predict_batch-<sha12>.zip` | 4~6분 |
| 7 | 위 6 수동 실행·적재, Duration·Max Memory Used 기록. 적재가 `loaded` 0이어도 실패가 아니다(8의 SQL로 판단). 실패면 `$r.Body.errorType; $r.Body.errorMessage` | 2~5분 |
| 8 | 위 7 확인 SQL, 8 API(`predictedAt` = 7의 at, `modelVersion` xg-poisson-v1). 7의 마지막 SQL(같은 날 팀원 PC 결과와 경기별 차이)이 0.02 이하(PC 결과가 없으면 NULL, 넘어간다) | 5~10분 |
| 9 | 7·8이 기대대로일 때만 위 9 예측 예약 켜기 | 1분 |
| 10 | 서버 2대로 늘려 `X-Served-By` 확인 (1-f 5) | 6~8분 |
| 11 | 화면 확인: 가입 → 복구 코드 → 예측, 뉴스 조회순·검색, 이번 라운드 번호, 경기 카드 AI 확률과 모델 화면(레이팅·시뮬레이션)의 시각이 7의 at | 10~15분 |
| 12 | `session-end.ps1` (적재·예측 예약 끔 → ASG 0 → ALB 삭제 → RDS 정지). 끝나면 `. .\infra\aws\common.ps1; Get-RuleState epl-load-to-rds; Get-RuleState epl-predict-batch` 둘 다 DISABLED | 5~10분 |

**세션 시작 옵션과 API-Football 한도** (배포 전 리뷰 M3 보강, 11-29 코드 확인)

- 12라운드 10경기(11-28~30)는 세션이 없던 주말이라 경기 통계가 S3에도 없다. 9-b 첫 실행(7)은 RDS `match_stats`의 xG를 읽으므로 그 전에 들어와야 한다. 순서는 맞다: session-start 5단계 `epl-collect-match-stats`(받아 S3에) → 6단계 pending 적재(`match_stats`, `pendingLeft` 0까지) → 7 첫 실행. 들어왔는지는 4에서 4-e로 본다
- session-start 5단계가 경기 통계에 보내는 event
  - 옵션 없음: `{}` = limit 15, 번호 추정 10. 날짜 조회(UTC 어제·오늘)와 7일 백필은 이때도 한다(`collect_match_stats/handler.py`의 `DEFAULT_LIMIT`, `backfill.py`의 `DEFAULT_ESTIMATE_LIMIT`)
  - `-Backfill`: `{"limit": <-MatchStatsLimit>, "estimateLimit": 30}`. **`-MatchStatsLimit`(기본 40)은 `-Backfill`과 함께일 때만 쓰인다**(혼자 주면 무시되고 15다)
  - limit은 상한이다. 받을 경기가 없으면 그만큼 부르지 않는다
  - `-HistoryRounds`는 FPL 선수 기록(API-Football 아님)이다. 기본이 '끝난 마지막 라운드 + 진행 중 라운드'라 12라운드는 받는다. 붙이지 않는다
- 12라운드 경기 ID는 저장된 원본에 거의 없다(주말에 수집이 없었다). 날짜 조회(UTC 어제)에 걸린 경기만 ID를 알고, 나머지는 번호 추정이 12라운드 블록(1557477~1557486, `backfill.py` 머리말의 관찰한 번호 규칙)을 하나씩 받아 확인한 뒤 저장한다(그 호출 하나가 곧 그 경기 통계다). 호출 순서가 날짜 조회 → 날짜 조회로 찾은 경기 → ID를 아는 백필 → 번호 추정이라 **limit이 모자라면 12라운드(번호 추정)가 먼저 잘린다**
- 예상 호출: 날짜 조회 2 + 12라운드 10 + (12-2 KST 세션이면) 12-1 UTC에 끝난 13라운드 경기(11-13 로컬 원본 기준 13라운드는 12-01~03 UTC. 바뀌었을 수 있다) ≈ 12~17. 기본 15로는 모자랄 수 있어 `-Backfill -MatchStatsLimit 25`로 한다

API-Football 하루 100회 (UTC 날짜로 센다. 09:00 KST에 새로 시작)

| 쓰는 곳 | 예상 | 상한 |
| --- | --- | --- |
| session-start 5단계 경기 통계 | 12~17 | 25 |
| 예약 경기 통계(2시간마다 :25, 4시간 세션에 2번) | 날짜 조회 2 + 남은 경기, 2~6씩 | 15씩, 30 |
| 예약 공식 선발(5분마다) | 날짜 조회 6시간에 1번(경기가 없어도), 1~2 | 세션 안 킥오프 1경기당 +7 |
| 4-e 다시 받기(필요할 때만) | 0 | 20 |
| 합 | 약 15~25 | 약 80 |
| 선수 정보 API-Football 팀 명단 (12-1, 수동, 1-i 6-d) | 평소 0, 그날 20 | 20 (응답의 남은 하루 호출이 30 이하면 멈춤) |

- 13라운드 킥오프는 UTC 저녁(KST 새벽)이라 KST 낮·저녁 세션에는 공식 선발 호출이 거의 없다. 세션 안에 킥오프가 있으면 2절대로 그 몫(경기당 7)을 남긴다
- 같은 UTC 날에 로컬 수집을 돌리지 않는다(2절). 남은 호출은 Logs Insights `epl/api-football-quota`의 `dayRemaining`

**실패했을 때** (배포 전 리뷰 M6·M7·M10)

- **웹 마감**: 1에서 적은 시각(4w 시각 + 170분)이 지나면 `deploy-asg.ps1`이 아무것도 바꾸기 전에 멈춘다(autostop까지 50분 = 스택 15 + 교체 30 + 5 안 남음, 10절 '바꾸기 전 검사'). 되돌리기(`-JarKey`)도 같은 검사를 받으므로 **되돌릴 수 있는 마지막 시각**이다. Lab 타이머를 늘렸으면 먼저 `set-credentials.ps1`(자격 증명이 새로 나온다, 2절) → `. .\infra\aws\common.ps1; Set-AsgAutoStop <분>`(출력 시각 − 50분이 새 웹 마감). 화면 확인(5)을 2대(10) 전에 하는 이유: 되돌리기가 1대면 7~8분, 2대면 13~15분
- **웹 배포(3)가 실패**: 옛 서버가 계속 받는다(새 인스턴스만 지워지고 ASG는 옛 시작 템플릿 버전으로 돌아간다, 10절 표). 그다음
  1. V11이 적용됐는지 본다. 새 인스턴스가 앱을 띄우다 실패했으면 이미 적용됐을 수 있다. SSM(옛 인스턴스)에서 1-f 4의 CA 확인과 접속 줄 뒤에 `psql -At -c "SELECT max(version::int) FROM flyway_schema_history WHERE success"`
  2. `11`이면 4의 1-f 4(적재 사용자 권한 빼기)를 그대로 바로 한다. V11이 적용된 순간 기본 권한이 `game_` 표를 `epl_loader`에 줬다. 옛 jar는 V11 DB에서도 뜬다(Flyway가 '더 새 버전' 경고만 남긴다, 11-29 로컬 확인). 9-b(4-b~4-e → 6~9)는 웹과 따로 계속해도 된다
  3. `10`이면 1-f 4는 할 것이 없다(블록이 아무것도 하지 않는다). 9-b는 계속해도 되지만 4-d의 확인이 `game_profiles` 칸에서 멈추므로 그 칸을 뺀 `psql -At -c "SELECT has_table_privilege('epl_predict','matches','SELECT'), has_table_privilege('epl_predict','matches','INSERT'), has_table_privilege('epl_predict','predictions','SELECT')"` → `t|f|f`
  4. 원인은 새 인스턴스 부팅 로그(5절 '대상이 정상이 되지 않음'). 웹 마감 전에 고친 jar가 있으면 P2부터 다시 해서 3
  5. 이 세션에서 웹을 포기하면: 그대로 끝내도 다음 `session-start.ps1 -Web asg`는 옛 버전으로 뜬다(ASG가 옛 버전에 있다). 다만 스택 기록(`JarKey`, 시작 템플릿 최신 버전)은 실패한 jar라 다음 `deploy-asg.ps1 -SkipBuild`가 같은 jar를 다시 시도한다. 스택도 맞추려면 웹 마감 전에 `.\infra\aws\deploy-asg.ps1 -JarKey <2에서 적은 키>`(새 시작 템플릿 버전이 생겨 교체가 한 라운드 돈다, 7~8분. 옛 jar에는 새 마이그레이션이 없어 `-AllowMigration`은 필요 없다)
- **교체는 됐는데 화면·게임이 깨짐**: `.\infra\aws\deploy-asg.ps1 -JarKey <2에서 적은 키>`(3의 `Roll back with` 줄과 같다). V11 표와 게임 데이터는 남고 옛 jar가 그대로 뜬다. 4(권한 빼기)는 했으면 그대로 두고, 안 했으면 한다
- **deploy-app(6)이 실패**: 스택 전체가 배포 전으로 돌아간다(Lambda 8개 옛 코드, 사이트 영향 없음). 이유는 `. .\infra\aws\common.ps1; Show-StackFailures epl-app`. 4에서 만든 `epl_predict`는 남아도 무해하다. 함수가 없으므로 다음 세션의 6c는 'No epl-predict-batch yet'으로 건너뛴다
- **9-b 첫 실행(7)이 실패하고 고치지 못한 채 끝냄**: 9(예약 켜기)를 하지 않는다. 다음 세션부터 고칠 때까지 **`session-start.ps1 -Web asg -SkipPredict`**(6c를 돌리지 않고 예약도 켜지 않는다). 붙이지 않으면 함수가 있어 6c가 돌아 실패하고(알람 둘), 7단계가 예약을 켜서 세션 동안 매일 06:00 UTC에도 실패한다(`session-start.ps1` 6c·7). 화면은 팀원 PC 결과(6b) 그대로다. 함수까지 지우려면 위 '되돌리기'

**당일 한 장** (위 '묶어서 할 때'를 한 장으로. 빈칸은 그 자리에서 적는다. 자세한 것은 각 단계)

세션 전 (PC, AWS 없음)
1. `git status` 비어 있음, 테스트 통과(P1)
2. P2 jar → 플래그 한 줄: `True` `True`, 시각이 방금
3. `. .\infra\aws\common.ps1; Add-EnvSecret .env.aws RDS_PREDICT_PASSWORD` → `Added ... (not shown)` (이미 있다고 멈추면 위 2)
4. `lambdas\.venv\Scripts\python.exe lambdas\build_zips.py` → `predict_batch.zip ... 31% of 250 MB`, `WARNING` 없음
5. P5 manifest 한 줄: `True` `True`
6. Win+V 클립보드 기록 끔, `predict-role.sql` 열어 둠

세션
1. `set-credentials.ps1` → `session-start.ps1 -Web asg -Backfill -MatchStatsLimit 25`
   - 4w autostop ____ KST → **웹 마감(− 50분) ____**
   - 5단계 `epl-collect-match-stats` status ____ (failed면 `failed`·`problem` 줄을 적는다), 6단계 `left 0`
2. P5 manifest 다시 `True` `True` / 지금 JarKey ____________
3. `deploy-asg.ps1 -SkipBuild -AllowMigration` → `new: V11__game_tables.sql`만 / 실패하면 '실패했을 때'
4. 바로 SSM (블록 하나씩)
   - CA: `readable` ☐ 나옴 ☐ 안 나옴 → `/tmp/rds-ca.pem` 우회 / `CA ok`
   - 1-f 4(끝의 `unset PGPASSWORD`는 빼고) → `f` `t`
   - 4-b heredoc → 4-c: SSM에 `\password` 한 줄 먼저(대기) → PC ↑ `Copy-EnvSecret`(이후 복사 금지) → 값 두 번 → PC `Set-Clipboard -Value ' '`
   - 4-d `t|f|f|f`
   - 4-e 통계 없는 끝난 경기 ____행 (0이 아니면 받기 → 적재 → 다시) → `unset PGPASSWORD`
5. ALB 가입 → 복구 코드 → 예측 1건 ☐ (깨졌으면 지금 `-JarKey`로 되돌림)
6. `deploy-app.ps1 -SkipBuild` → `predict batch artifacts/predict_batch-<sha12>.zip` (실패 → `Show-StackFailures epl-app`)
7. 수동 실행 → `FunctionError` 빈칸, at ____, Duration ____ ms, Max Memory ____ MB (실패 → `errorType`·`errorMessage`). 적재 `loaded` 0이어도 됨
8. 1-g 7 SQL·8 API ☐, PC와 경기별 차이 ____ (≤ 0.02)
9. 7·8 통과 → 예측 예약 켜기 `ENABLED` / 실패 → 켜지 않음, 다음 세션 `-SkipPredict`
10. 2대 → `X-Served-By` 값 2개 이상, `HTTP/1.1 200`만 (끊기면 `c2check` 지우기, 1-f 5)
11. 화면 확인 ☐ (뉴스 조회순·검색, 라운드 번호, AI 확률·모델 화면 시각 = 7의 at)
12. `session-end.ps1` → '남은 과금 리소스 없음', 적재·예측 규칙 둘 다 `DISABLED` → 크레딧 기록(8절) → End Lab

## 1-h. C2 규칙 변경 배포 (V12·V13, 11-30)

**이 절을 하는 조건**: 리포가 11-30 C2 규칙 변경 커밋(V12·V13)을 담고 있다(`.\gradlew.bat test --rerun-tasks`, `lambdas\.venv\Scripts\python.exe -m pytest` 통과). 바뀌는 것은 웹(jar)과 DB뿐이다: V12는 경기 참여 포인트 CHECK를 10~500P(10P 단위)로 넓히고, V13은 대기 중인 '그 외 팀'(team_id 0) 시즌 예측을 '규칙 변경으로 환불'한 뒤 `team_id > 0` CHECK로 막는다. Lambda는 그대로라 `deploy-app.ps1`·적재 예약 끄기가 필요 없고, 새 `game_` 표가 없어 1-f 4(적재 사용자 권한 빼기)도 다시 하지 않는다. 규칙은 `docs/api/conventions.md` 'C2 예측 게임'.

**서버 1대일 때 배포한다**(`session-start.ps1 -Web asg`의 기본 `-MinSize 1`). 2대면 교체가 2라운드라 옛 서버가 V13 뒤의 DB로 라운드 하나만큼 더 응답한다(아래 3). 확장돼 2대면 축소된 뒤에 하거나 1-f 5의 되돌리기 명령(`--min-size 1 --desired-capacity 1`)으로 1대로 줄이고 한다.

1. **빌드** (PC. 세션 전에 해도 된다). 1-g '묶어서 할 때' P2와 같다
   - **팀원 새 화면을 같은 배포에 넣을 때는 그 머지·pull을 먼저 하고 이 빌드를 한다**(빌드는 작업 트리 파일을 쓴다. 빌드 뒤에 받은 화면은 jar에 들어가지 않는다). backend·frontend의 `git status`가 비어 있어야 한다(`git status -- backend frontend`. `deploy-asg.ps1`도 이 둘만 본다)
   - `--rerun-tasks`를 꼭 붙인다(`npmBuild`의 입력에 `VITE_*`가 없어, 없으면 플래그 없이 만든 옛 화면이 UP-TO-DATE로 들어갈 수 있다)

```powershell
$env:VITE_NEWS_V2 = 'on'; $env:VITE_GAME_SERVER = 'on'; .\backend\gradlew.bat -p backend bootJar --rerun-tasks; Remove-Item Env:VITE_NEWS_V2, Env:VITE_GAME_SERVER
```

   - 플래그: P2 아래의 확인 한 줄(jar 안 화면 코드)을 그대로 → **`True` 두 개, jar 시각이 방금**. 하나라도 아니면 다시 빌드한다
   - 마이그레이션(바뀌는 것 없음) → 마지막 두 줄이 `V12__game_picks_stake_range.sql`, `V13__season_others_refund.sql`. 아니면 옛 jar다(빌드가 안 됐거나 다른 브랜치). 배포하지 않는다

```powershell
. .\infra\aws\common.ps1; Get-JarMigrations backend\build\libs\app.jar | Select-Object -Last 2
```

2. **배포 전** (SSM psql): 환불될 그 외 팀 예측을 보고 적어 둔다. `epl-asg` 인스턴스에 SSM으로 들어가(1-c) 1-g 4-a의 CA 확인 → 둘째 블록(접속 줄)을 한 뒤

```bash
psql -At -c "SELECT status, count(*), coalesce(sum(stake), 0) FROM game_season_picks WHERE team_id = 0 GROUP BY status"
unset PGPASSWORD
```

   - 기대: `pending|<수>|<합>` 한 줄, 또는 아무것도 없음(그 외 팀 예측이 없음)
   - `won`·`lost`가 있으면 배포하지 않는다: V13이 그 행에서 일부러 실패하게 만들었다(시즌 정산이 없어 생길 수 없는 행이라 조용히 넘어가지 않는다)
   - 이 SSM 세션은 옛 인스턴스에 붙어 있어 3의 교체로 끊긴다(4에서 새 인스턴스로 다시 들어간다)

3. **웹 배포**: 경기일·부하 시연과 겹치지 않게(10절). 먼저 지금 웹 jar 키를 적는다(되돌리기용. 배포가 실패하면 스크립트가 `Roll back with` 줄을 출력하지 않는다): `aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].Parameters[?ParameterKey=='JarKey'].ParameterValue" --output text`
   - **미리 보기**: `-AllowMigration` 없이 돌리면 4단계에서 새 마이그레이션을 출력하고 멈춘다(스택·인스턴스는 바뀌지 않는다. 2단계의 S3 업로드만 된다. 같은 바이트라 다음 실행은 `unchanged`)

```powershell
.\infra\aws\deploy-asg.ps1 -SkipBuild
```

   - 기대: `new: V12__game_picks_stake_range.sql, V13__season_others_refund.sql` 다음 `New migrations: ...` 오류로 멈춘다. **둘이 아니면 배포하지 않는다**: 하나뿐이거나 다른 이름이면 지금 스택 jar(위에서 적은 키)와 DB 버전(4의 접속 뒤 `SELECT max(version::int) FROM flyway_schema_history WHERE success`)을 보고 이미 무엇이 적용됐는지부터 맞춘다. 처음 배포라면 1을 통과한 jar가 `new:` 없이 지나가는 일은 없다. `new:`가 없으면 미리 보기도 멈추지 않고 그대로 배포가 돈다: 아래 '실패했을 때'의 다시 하기가 그렇다(스택이 이미 새 jar를 가리킨다)
   - 기대대로면 배포

```powershell
.\infra\aws\deploy-asg.ps1 -SkipBuild -AllowMigration
```

   - 롤링 그대로(`-Strategy recreate` 필요 없음: V12는 넓히기만, V13 뒤에도 옛 jar는 시작한다)
   - **옛 서버와 새 서버가 함께 응답하는 시간**: 새 서버는 부팅하며 V12·V13을 적용하고(그때부터 DB는 새 규칙), 옛 서버는 새 서버가 healthy가 된 뒤 등록 해제 30초를 거쳐 빠진다(10절 6). 1대면 그 사이 1~3분이다. 2대면 교체가 2라운드라 남은 옛 서버 한 대가 라운드 하나만큼(6~7분) 더 응답한다. 그동안 옛 서버로 간 요청
     - 시즌 예측: '그 외 팀'이 화면에 보이지만 저장하면 500(DB CHECK, 저장되지 않음). 옛 jar의 선택지는 상위 4팀이라 5~7위 팀으로 저장한 예측을 같은 내용으로 다시 보내도 400 `teamId: invalid`
     - 경기 예측: 50·100·300·500만 받는다. 10~490P 같은 값이 하나라도 든 저장은 요청 전체가 400
     - `rules`에 `minStake`·`stakeStep`·`seasonMaxMultiplier`가 없다. 12-1 main 화면은 `stakeStep`·`minStake`도 읽고, `stakeStep`이 없으면 입력칸 없이 `stakes` 빠른 선택만 보여 견딘다(`frontend/src/pages/game/GamePage.jsx`. 12-1 배포 전 리뷰에서 새 화면 + V11 jar로 확인). `seasonMaxMultiplier`는 읽지 않는다(화면 상수 ×50)
   - V12·V13은 잠금을 **3초** 넘게 기다리면 실패한다(`lock_timeout`). 그 새 서버는 뜨지 않고 systemd가 5초 뒤 다시 시작한다(`Restart=always`). 잠금을 쥔 것이 곧 끝나면 다음 시작에 적용되고 배포는 이어진다. 평소에는 V13이 프로필을 모두 잠그는 동안(수 ms)만 게임 쓰기가 멈춘다. 계속 재시작하면 아래 '잠금 때문에 계속 재시작할 때'

   **잠금 때문에 계속 재시작할 때** (스크립트의 `new:` 줄이 몇 분째 healthy가 되지 않는다)
   - 시도할 때마다 최대 3초씩 그 잠금 뒤에 게임 요청이 줄을 선다(V13: 이미 잡은 프로필의 쓰기는 503, V12: `game_picks`를 읽는 GET도 기다린다). 9분 안에 healthy가 안 되면 스크립트가 새 서버를 지우고 옛 서버를 남긴다(10절 표 '새 인스턴스가 healthy가 안 됨') → 아래 '실패했을 때'
   - 원인이 잠금인지: 새 인스턴스에 SSM으로 들어가 `sudo journalctl -u epl-app --no-pager | grep -E "55P03|lock timeout" | tail -3`
   - 잠금을 쥔 세션: SSM psql(1-g 4-a의 CA 확인 → 둘째 블록 뒤)로 3초 넘게 열린 트랜잭션을 본다

```bash
psql -x -c "SELECT pid, usename, application_name, client_addr, state, now() - xact_start AS xact_age, wait_event_type, left(query, 80) AS query FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '3 seconds' ORDER BY xact_start"
unset PGPASSWORD
```

   - `application_name`이 `psql`이면 손으로 연 세션이다(예: `BEGIN` 뒤에 둔 SSM 창). 그 창에서 `ROLLBACK`하거나 창을 닫으면 다음 재시작에 적용된다. 앱(`PostgreSQL JDBC Driver`)이 오래 쥐고 있거나 누구인지 모르면 끊지 않는다. 교체가 실패하길 기다렸다가(최대 9분) '실패했을 때'로 간다

4. **교체 뒤 SSM 다시 접속**: 2의 세션은 교체로 끊겼다(그 인스턴스가 지워진다). EC2 콘솔에서 **새** `epl-asg` 인스턴스(시작 시각이 방금)에 SSM으로 들어가(1-c) 1-g 4-a의 CA 확인 → 둘째 블록(접속 줄)

5. **배포 뒤** (4의 SSM psql): 버전 13, 그 외 팀 0행, 환불 줄, 잔액 = 거래 내역 합

```bash
psql -At <<'SQL'
SELECT max(version::int) FROM flyway_schema_history WHERE success;
SELECT count(*) FROM game_season_picks WHERE team_id = 0;
SELECT count(*), coalesce(sum(delta), 0) FROM game_ledger WHERE ref_key = 'rule:season-others';
SELECT count(*) FROM game_profiles p WHERE p.balance <> (SELECT coalesce(sum(delta), 0) FROM game_ledger l WHERE l.profile_id = p.profile_id);
SQL
unset PGPASSWORD
```

   - 기대: `13`, `0`, `<환불 줄 수>|<합>`, `0`
   - 환불 줄 수·합은 보통 2에서 적은 수·합과 같다. 달라도 이상이 아닌 경우: 2와 V13 사이에 옛 서버에서 그 외 팀을 새로 고른 사람이 있으면 더 많고, 다른 팀으로 바꾼 사람이 있으면 더 적다. 환불 줄은 프로필마다 한 줄이라, 한 프로필이 시즌 여러 개에 그 외 팀 예측을 가졌으면 줄 수가 예측 수보다 적다(합은 같다). 판단 기준은 둘째 줄 `0`(그 외 팀이 남지 않음)과 넷째 줄 `0`(잔액 = 거래 내역 합)

6. 화면: 새 백엔드에서 깨지지 않는지 본다(`rules.stakes` 빠른 선택, 시즌 선택지 최대 7개, 랭킹 최대 50행). 팀원 다음 화면은 같은 배포에 넣어도(1의 빌드 전에 머지·pull), 나중에 따로 배포해도 된다(나중이면 마이그레이션이 없어 `-AllowMigration` 필요 없음)

**실패했을 때** (교체가 실패해 옛 서버가 남았다. 스크립트 마지막 줄이 `Replacement stopped ...`)
- 옛 인스턴스에 SSM으로 들어가(2의 세션이 살아 있으면 그대로, 아니면 1-g 4-a의 CA 확인 → 둘째 블록) DB 버전을 본다: `psql -At -c "SELECT max(version::int) FROM flyway_schema_history WHERE success"; unset PGPASSWORD`
- `11`: 아무것도 적용되지 않았다. 원인(잠금이면 위 '잠금 때문에 계속 재시작할 때', 아니면 부팅 로그 `aws ec2 get-console-output --instance-id <id> --latest --output text`)을 고친 뒤 다시 배포한다
- `12`: V12만 적용됐다(V13은 통째로 되돌려졌다). 옛 서버에는 문제가 없다(CHECK가 넓어지기만 했다). 그 외 팀 예측은 아직 환불되지 않았고 옛 서버에서 새로 생길 수도 있다. 원인을 고친 뒤 다시 배포하고, 2의 수는 다시 본다
- `13`: DB는 끝났고 웹만 옛 jar다. 5의 확인 SQL을 지금 한다. 옛 서버는 '그 외 팀'을 계속 보여 주고 저장하면 500이다(3의 '함께 응답하는 시간'과 같은 제한). 웹 마감 전에 다시 배포한다. 이 세션에서 포기하면 다음 배포까지 이 상태라 팀원에게 알린다
- 다시 배포: `.\infra\aws\deploy-asg.ps1 -SkipBuild -AllowMigration`. 스택은 이미 새 jar를 가리켜 `new:`가 없고 교체만 돈다(미리 보기는 멈추지 않으니 하지 않는다)

**되돌리기**: 웹은 `deploy-asg.ps1 -JarKey <3에서 적은 키>`(10절). V12·V13은 남는다(옛 jar도 그 DB에서 뜬다). 옛 jar는 3의 '함께 응답하는 시간'과 같은 제한(그 외 팀 저장 500, 10P 단위 저장 400, 5~7위 팀 예측 재전송 400)이 다음 배포까지 계속된다. 환불은 되돌리지 않는다(거래 내역에 남은 한 번뿐인 정리)

## 1-i. 선수 정보 배포 (V14·V15·V16, `epl-collect-player-info`, 12-1)

**이 절을 하는 조건**: 리포가 선수 정보 커밋을 담고 있다(`.\gradlew.bat test --rerun-tasks`, `lambdas\.venv\Scripts\python.exe -m pytest` 통과). 게임 규칙 배포(1-h)가 끝난 뒤의 두 번째 배포다(intent `stage-player-info.md`). 바뀌는 것:
- DB: V14(`players` 열: 출처별 생년월일·합류일·known_name·국적·등번호·한글 이름·짝 ID), V15(`transfers`), V16(`player_careers`, `players.wikidata_label_ko`). 모두 추가만이다
- 웹(jar): 선수가 나오는 9곳의 선수 정보 필드, 선수 페이지 `transfers`·`career`, 팀 상세 `transfers` (`docs/api/conventions.md` '선수 정보')
- Lambda: 새 수집 함수 `epl-collect-player-info`(VPC 밖, 600초, 512MB, 예약 동시성 1), 적재 원본 4종, FPL 적재가 V14 열을 쓴다
- 예약 `epl-collect-player-info`(2시간마다 :35, `{"mode": "wiki-transfers"}`), 알람 `epl-lambda-errors-2`

**왜 이 순서인가**: 새 적재는 V14 열(`fpl_birth_date` 등)을 쓴다. V14보다 먼저 돌면 FPL 적재가 `column fpl_birth_date does not exist`로 실패한다(1-d 뉴스 V10과 같은 경우). 그래서 웹(`deploy-asg.ps1 -AllowMigration`, 첫 새 인스턴스가 V14~V16 적용) **다음에** `deploy-app.ps1`. 그 사이 옛 적재는 새 열·표를 모르므로 그대로 돈다. 옛 jar도 V16 DB에서 뜬다(엔티티가 매핑한 열만 검사). 새 표는 Flyway 소유자가 만들어 `epl_loader`에 기본 권한(SELECT·INSERT·UPDATE, DELETE 없음)이 자동으로 붙는다(`infra/sql/loader-role.sql`). 적재 예약은 2단계 마이그레이션 동안만 끈다(아래 2의 잠금 대기).

1. **빌드** (PC): 1-h 1과 같다(팀원 새 화면도 같은 배포에 넣으면 머지·pull 먼저). 마이그레이션 확인 → 마지막 세 줄이 `V14__players_info.sql`, `V15__transfers.sql`, `V16__player_careers.sql`

```powershell
. .\infra\aws\common.ps1; Get-JarMigrations backend\build\libs\app.jar | Select-Object -Last 3
```

2. **웹 배포**: 1-h 3처럼 지금 jar 키를 적고, 미리 보기(`-AllowMigration` 없이) → `new: V14__players_info.sql, V15__transfers.sql, V16__player_careers.sql` 세 개면 아래 a~c

   **잠금 대기**: V14·V16은 `players`에 가장 강한 잠금(ACCESS EXCLUSIVE)을 잡는다. 열 추가라 작업 자체는 몇 ms지만, 잠금을 **기다리는 시간은 작업 길이가 아니라** 그때 `players`를 쓰는 다른 트랜잭션(적재 한 원본, 손으로 연 `BEGIN` 등)이 끝날 때까지다. 기다리는 동안 옛 서버의 `players` 읽기(선수·팀·경기 화면 대부분)도 그 뒤에 줄을 선다. V12·V13과 달리 `lock_timeout`이 없으므로(V14·V16은 로컬 DB에 이미 적용돼 고치지 않는다) 마이그레이션 전에 적재 예약을 끄고 열린 트랜잭션이 없는지 본다.

   - a. **적재 예약 끄기** (PC). 도는 중인 적재 한 번은 끝까지 간다(최대 5분)

```powershell
.\infra\aws\deploy-asg.ps1 -SkipBuild                 # 미리 보기: 새 마이그레이션 셋을 출력하고 멈춘다
. .\infra\aws\common.ps1; Invoke-Aws events disable-rule --name epl-load-to-rds; Get-RuleState epl-load-to-rds   # DISABLED
```

   - b. **열린 트랜잭션 확인** (SSM psql, 1-g 4-a의 CA 확인 → 둘째 블록 뒤): 1-h '잠금 때문에 계속 재시작할 때'의 쿼리를 그대로 쓴다. **0행**이면 c. 행이 있으면: `application_name`이 `psql`이면 손으로 연 세션이니 그 창에서 `ROLLBACK`하거나 닫는다. 적재(`usename` `epl_loader`, `application_name` 빈칸)·앱(`PostgreSQL JDBC Driver`)이면 1~2분 뒤 다시 본다(적재는 a 뒤로 새로 시작하지 않는다). 앱 세션이 계속 남으면 끊지 말고 이번 배포를 미룬다

```bash
psql -x -c "SELECT pid, usename, application_name, client_addr, state, now() - xact_start AS xact_age, wait_event_type, left(query, 80) AS query FROM pg_stat_activity WHERE datname = current_database() AND xact_start < now() - interval '3 seconds' ORDER BY xact_start"
unset PGPASSWORD
```

   - c. **배포한 뒤 적재 예약 다시 켜기** (PC). 옛 적재는 새 열·표를 모르므로 3(앱 배포) 전에 켜도 된다

```powershell
.\infra\aws\deploy-asg.ps1 -SkipBuild -AllowMigration
. .\infra\aws\common.ps1; Invoke-Aws events enable-rule --name epl-load-to-rds; Get-RuleState epl-load-to-rds   # ENABLED
```

   - 배포가 실패해도(새 서버가 healthy가 안 됨) 적재 예약은 다시 켠다. 옛 서버와 함께 응답하는 1~3분 동안 옛 서버는 새 필드를 내보내지 않는다(필드 추가만이라 화면은 깨지지 않는다)

3. **앱 배포** (zip 9개, 예측 배치 zip이 있으면 10개)

```powershell
.\infra\aws\deploy-app.ps1
aws lambda get-function-configuration --function-name epl-collect-player-info --query "[Timeout, MemorySize]" --output text   # 600 512
aws lambda get-function-concurrency --function-name epl-collect-player-info --output text                                       # 1
aws events describe-rule --name epl-collect-player-info --query "[ScheduleExpression, State]" --output text                     # cron(35 0/2 * * ? *) ENABLED
aws cloudwatch describe-alarms --alarm-names epl-lambda-errors-2 --query "MetricAlarms[].StateValue" --output text               # OK (처음엔 INSUFFICIENT_DATA)
```

4. **권한 확인** (SSM psql, 1-g 4-a의 CA 확인 → 둘째 블록 뒤)

```bash
psql -At -c "SELECT max(version::int) FROM flyway_schema_history WHERE success" \
  -c "SELECT t, has_table_privilege('epl_loader', t, 'INSERT'), has_table_privilege('epl_loader', t, 'DELETE') FROM unnest(ARRAY['transfers', 'player_careers']) t"
unset PGPASSWORD
```

   - 기대: `16`, `transfers|t|f`, `player_careers|t|f`

5. **첫 적재 준비: FPL 다시 적재**. 마지막 FPL 원본은 옛 적재가 넣어 V14 열(생년월일·합류일·known_name)이 비어 있다. 이름 매칭의 '성만(생년월일 같음)'·'생년월일 단독'과 위키 이적의 '성만(합류일 = 이적 날짜)'이 이 열을 쓰므로, 명단보다 **먼저** 가장 최근 FPL 원본을 key 지정 없이 다시 적재한다(pending은 이미 적재한 스냅숏을 다시 넣지 않는다)

```powershell
. .\infra\aws\common.ps1
(Invoke-Fn epl-load-to-rds '{"source": "fpl-bootstrap"}').Body | Select-Object key, status, upserted
```

6. **수집 (수동, 이 순서)**. 결과의 `status`·`skipped`·`failed`를 적는다
   - a. football-data 팀 명단 (1회): `(Invoke-Fn epl-collect-player-info '{"mode": "fd-squads"}').Body | Select-Object status, teams, players, key` → `success`, `teams` 20, `players` 550 안팎
   - b. **위키 접속 시험** (Lambda에서 위키백과·위키데이터에 붙는지 아직 확인하지 않았다): `{"mode": "wiki-transfers", "windows": ["2026-06"]}`(1회)와 `{"mode": "wikidata", "teams": [57]}`(아스널 1팀). 둘 다 `success`면 c. 403·429·연결 오류면 아래 '위키 접속이 막힐 때'
   - c. 나머지: `{"mode": "wiki-transfers", "windows": ["2025-06", "2026-01"]}`(2회), `{"mode": "wikidata"}`(20팀, 최대 10분. 아스널을 한 번 더 받아도 된다). 시간이 모자라면 `skipped.overTime`의 팀을 `{"mode": "wikidata", "teams": [...]}`로 이어 받는다
   - d. **API-Football 팀 명단**: PL 경기가 없는 평일 세션에(4시간 세션 예약 수집 15~25회 + 20회). 먼저 남은 호출을 본다(Logs Insights `epl/api-football-quota`의 `dayRemaining`). **첫 실행은 아스널 1팀(1회)으로 시험한다**: `{"mode": "af-squads", "teams": [57]}` → `status` success, `calls` 1, `quota.dayRemaining`이 예상과 맞는지 본다. 그다음 나머지 19팀(아래 둘째 줄, 아스널을 다시 부르지 않는다). 응답의 남은 하루 호출이 **30 이하**가 되면 멈추고 `partial`이고, `skipped.keepRemaining`의 팀은 다음 날 `{"mode": "af-squads", "teams": [...]}`로 이어 받는다(코드에 고정한 상한: 한 실행 20회, 30회 보존). 같은 UTC 날에 로컬 수집을 돌리지 않는다(2절)

```powershell
. .\infra\aws\common.ps1
(Invoke-Fn epl-collect-player-info '{"mode": "wiki-transfers", "windows": ["2026-06"]}').Body | Select-Object status, saved, failed, key
(Invoke-Fn epl-collect-player-info '{"mode": "wikidata", "teams": [57]}').Body | Select-Object status, saved, failed, characters, key
(Invoke-Fn epl-collect-player-info '{"mode": "af-squads", "teams": [57]}').Body | Select-Object status, saved, failed, calls, quota
(Invoke-Fn epl-collect-player-info '{"mode": "af-squads", "teams": [1044, 58, 402, 397, 61, 1076, 354, 62, 63, 322, 349, 341, 64, 65, 66, 67, 351, 71, 73]}').Body | Select-Object status, saved, skipped, calls, quota
```

   - 예약 동시성 1이라 다른 실행(예: :35 예약)이 도는 중이면 `TooManyRequestsException`이다. 1~2분 뒤 다시 부른다

7. **적재** (원본 4종, 적재 순서는 football-data-teams → api-football-squads → wikidata-careers → wiki-transfers)

```powershell
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "sources": ["football-data-teams", "api-football-squads", "wikidata-careers", "wiki-transfers"], "days": 2, "entryPoint": "manual"}').Body
```

8. **확인 SQL** (SSM psql). 완성 기준(intent 6절)의 숫자다

```sql
-- 사진·국적·나이·한글 이름 (status u 제외)
SELECT count(*) AS players,
       count(apifootball_id) AS photo, count(nationality) AS nationality,
       count(coalesce(fpl_birth_date, fd_birth_date, wikidata_birth_date)) AS birth, count(name_ko) AS name_ko,
       count(shirt_number) AS shirt, count(wikidata_id) AS wikidata
FROM players WHERE status <> 'u';
SELECT apifootball_match, count(*) FROM players WHERE apifootball_id IS NOT NULL GROUP BY 1;
-- 위키 이적: 창별 행·짝·이적료 종류
SELECT window_code, kind, count(*), count(player_id) AS matched FROM transfers WHERE removed_at IS NULL GROUP BY 1, 2 ORDER BY 1, 2;
SELECT window_code, fee_type, count(*) FROM transfers WHERE removed_at IS NULL AND kind = 'transfer' GROUP BY 1, 2 ORDER BY 1, 2;
-- 경력: 짝지어진 선수, 사람당 구단 수, 시작 연도가 있는 비율
SELECT count(DISTINCT player_id) AS players, round(count(*)::numeric / nullif(count(DISTINCT player_id), 0), 1) AS per_player,
       round(100.0 * count(starts_on) / nullif(count(*), 0), 1) AS with_start_pct
FROM player_careers WHERE removed_at IS NULL;
-- 실패 목록(매칭 못 찾음·weak 거절·생년월일 충돌)과 단계별 수
SELECT details->'matchStages', jsonb_array_length(coalesce(details->'unmatched', '[]')), left(details->>'key', 60)
FROM collection_runs WHERE source = 'collect-player-info' ORDER BY run_id DESC LIMIT 6;
SELECT jsonb_array_elements(details->'unmatched') FROM collection_runs WHERE source = 'collect-player-info'
  AND details->>'key' LIKE 'raw/football-data-teams/%' ORDER BY run_id DESC LIMIT 30;
```

   그리고 ALB로 `/api/teams/57`(`squad.*.nameKo`·`photoUrl`, `transfers.window`), `/api/players/<사카 id>`(`birthDate`·`age`·`transfers`·`career`)

9. **한글 이름 검수** (영훈, PC): `python scripts\names_review_list.py`(팀마다 출전 상위 5명 = 100명). 고친 값은 `lambdas/common/names_ko.json`의 `ko`와 `"reviewed": true`로(한 커밋). 위키데이터 한국어 라벨과 다른 선수는 로컬은 `lambdas\.venv\Scripts\python.exe scripts\names_ko_vs_wikidata.py`, RDS는 `SELECT p.fpl_code, t.tla, p.web_name, p.name_ko, p.wikidata_label_ko FROM players p JOIN teams t USING (team_id) WHERE p.wikidata_id IS NOT NULL AND p.name_ko IS DISTINCT FROM p.wikidata_label_ko ORDER BY t.tla`. 사전을 고친 뒤에는 `deploy-app.ps1`(적재 zip에 사전이 들어간다) → 다음 football-data 적재(세션마다)가 `name_ko`를 바꾼다. 사전만 고친 날 같은 세션에서 바로 반영하려면 **1-l**(가장 최근 명단 원본을 다시 적재)

**이후 세션**: session-start 5단계가 `fd-squads`(1회)와 `wiki-transfers`(이적 시장 기간에만 받음, 2절)를 부른다. API-Football 명단·위키데이터는 수동만이다. 이적 시장이 닫힌 뒤(예: 2027-02-01 + 7일) 위키데이터 `{"mode": "wikidata"}`를 한 번 더 돌리면 경력이 새 이적을 따라간다.

**이적 시장 기간 날짜** (`lambdas/common/transfer_windows.py`): 2026-06은 위키 원본 첫 문단으로 확인했다. 2025-06·2026-01·2027-01은 확인하지 않은 값이다(지난 두 창은 수동 적재라 기간 판정에 안 쓰인다). 2027-01 페이지(`List of English football transfers winter 2026–27`)가 생기면 첫 문단의 기간을 보고 다르면 고친다(코드 + 테스트 `test_transfer_windows.py`, 배포).

**위키 접속이 막힐 때** (6-b가 `failed`이고 HTTP 403·429나 연결 오류)
1. **영훈 PC에서 같은 수집 코드를 돌려 S3에 바로 쓴다**. 키 규칙(`raw/<source>/<날짜>/<HHmm>.json`)·예약 잠금·같은 키 덮어쓰기 금지가 Lambda와 똑같다(`common/storage.py`의 s3 모드). Learner Lab 자격 증명(`set-credentials.ps1`)과 버킷 이름이 필요하다

```powershell
. .\infra\aws\common.ps1
$env:STORAGE = 's3'; $env:S3_BUCKET = (Get-StackOutputs epl-base)['BucketName']; $env:AWS_DEFAULT_REGION = 'us-east-1'
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_player_info --set mode=wikidata --set "teams=[57]"
'{"mode": "wiki-transfers", "windows": ["2025-06", "2026-01", "2026-06"]}' | Set-Content -Encoding ascii data\wiki-event.json
lambdas\.venv\Scripts\python.exe lambdas\run_local.py collect_player_info --event-file data\wiki-event.json
Remove-Item Env:STORAGE, Env:S3_BUCKET
```

   - 따옴표가 든 event는 파일로 넘긴다(PowerShell 5.1이 실행 파일 인자의 `"`를 지운다, 0절). `teams=[57]`처럼 따옴표가 없는 값은 `--set`으로 된다. PC의 boto3는 `lambdas\requirements-dev.txt`에 있다. `data\`는 커밋하지 않는다
2. **PC에서 S3에 쓸 수 없으면**: `STORAGE`를 빼고(기본 `local`) 받아 `data\raw\<source>\...`에 저장한 뒤, 같은 상대 경로를 키로 올린다. 같은 키가 있으면 올리지 않는다(덮어쓰기 금지)

```powershell
. .\infra\aws\common.ps1; $bucket = (Get-StackOutputs epl-base)['BucketName']
$key = 'raw/wikidata-careers/2026-12-05/0310.json'   # data\ 아래 경로 그대로
aws s3api put-object --bucket $bucket --key $key --body "data\$($key -replace '/', '\')" --if-none-match '*'
# CLI가 --if-none-match를 모르면 먼저: aws s3api head-object --bucket $bucket --key $key  (404여야 올린다)
```

3. 올린 뒤 7의 적재(`pending`) 또는 `{"source": "wikidata-careers", "key": "<키>"}`
4. **429는 하루 쉬고** 다시 시도한다. 같은 날 되풀이해 부르지 않는다
5. 자동 갱신(:35 예약)이 Lambda에서 계속 막히면 `aws events disable-rule --name epl-collect-player-info`로 끄고, 이적 시장 기간에는 1처럼 PC에서 `wiki-transfers`를 하루 한 번 돌린다

**알람**: `epl-lambda-errors-2`는 이 함수(`epl-collect-player-info`)의 예외·시간 초과다(`epl-lambda-errors`가 지표 10개 한도에 차서 나눴다). 수집 실패(`status` failed)는 다른 수집 함수처럼 `epl-failed-runs`(ERROR 한 줄). `partial`(API-Football 30회 보존으로 멈춤)은 알람이 아니다.

**되돌리기**
- 예약만: `aws events disable-rule --name epl-collect-player-info`. 넣은 데이터는 그대로다
- 잘못 저장된 weak 사진 짝(SSM psql, 마스터 사용자): `UPDATE players SET apifootball_id = NULL, apifootball_match = NULL WHERE apifootball_match = 'squad-weak';` (strong·라인업 짝은 그대로, 다음 명단 적재가 다시 찾는다)
- 웹: `deploy-asg.ps1 -JarKey <2에서 적은 키>`. V14~V16은 남는다(옛 jar도 그 DB에서 뜬다)
- Lambda: 옛 커밋에서 `deploy-app.ps1`. 옛 적재는 새 열·표를 모르고 그대로 돈다. 새 함수·알람·예약은 스택에서 빠진다

## 1-j. 베스트 11·선수 평점 배포 (V17, 12-5)

**이 절을 하는 조건**: 리포가 베스트 11·평점 커밋을 담고 있다(`.\gradlew.bat test --rerun-tasks`, `lambdas\.venv\Scripts\python.exe -m pytest` 통과). intent `stage-best-xi-ratings.md`. 바뀌는 것:
- DB: V17 (`best_xi_rounds`·`best_xi_players`·`match_player_ratings`, 뷰 `current_match_player_ratings`). 새 표만 만든다
- 웹(jar): 베스트 11 API 3개(`/api/best-xi`, `/rounds/{round}`, `/selections`), 라인업·선수 페이지·서랍의 `rating`, 선수 페이지 `seasonStats.averageRating`·`ratedMatches` (`docs/api/conventions.md` '베스트 11과 선수 평점')
- 화면(jar 안, 프론트 리뷰 수정 `feature/frontend-fixes`): MY '프로필 정보'의 프로필 삭제(서버 모드만, C2부터 있는 `DELETE /api/profile`. 성공하면 홈에 '프로필을 삭제했습니다' 한 줄), `/legal` 이용약관·개인정보처리방침 본문과 시행일 2026-12-08, 피치(경기 라인업·팀 시즌 주요 선발)의 짧은 이름(한글 이름의 성, 같은 팀에서 겹치면 전체 이름), 팀 상세·경기 상세 결장 목록의 선수 사진. 새 API는 없다. 1의 빌드가 화면을 jar에 넣으므로(2의 웹 배포에 같이 나간다) 빌드 전에 이 브랜치도 main에 들어와 있어야 한다
- Lambda(새 함수·예약·알람 없음): `epl-collect-fpl-history`가 확정된 FPL 라운드의 베스트 11을 받는다(원본 `fpl-best-xi`), `epl-load-to-rds`가 그 원본을 넣고, API-Football 경기 원본을 넣을 때 선수 평점도 쓴다. 새 수동 모드 `{"mode": "ratings"}`(평점 백필)
- 호출: API-Football 추가 0. FPL은 새로 확정된 라운드마다 1번(평소 주 1회), 첫 실행만 지금까지의 라운드 수만큼(한 실행 최대 20)

**왜 이 순서인가**: 새 적재 코드는 V17 표를 쓴다. 웹(`deploy-asg.ps1 -AllowMigration`, 첫 새 인스턴스가 V17 적용) **다음에** `deploy-app.ps1`. 순서가 틀려도 평점 쓰기는 SAVEPOINT 안이라 경기 통계·라인업 적재는 그대로 되고 그 실행이 `partial`(`ratingsFailed`)이 될 뿐이다. 베스트 11 원본 적재는 표가 없어 실패하고 pending이 3번 시도한 뒤 포기한다(`gaveUp`). 수집은 저장된 원본에 있는 라운드를 다시 부르지 않아 다음 라운드가 확정될 때(최대 1주)까지 새 원본이 생기지 않는다(그때의 누적 원본이 빠진 라운드까지 넣는다). 기다리지 않으려면 V17 뒤에 `{"source": "fpl-best-xi"}`로 한 번 손으로 적재한다. 옛 jar도 V17 DB에서 뜬다(새 표를 모른다). 새 표에는 기본 권한(SELECT·INSERT·UPDATE)이 자동으로 붙으므로, 베스트 11 두 표의 UPDATE는 배포 뒤 `loader-role.sql`로 뺀다(아래 3, 베스트 11은 한 번 넣고 고치지 않는다).

1. **빌드** (PC): 1-h 1과 같다. 마이그레이션 확인 → 마지막 두 줄이 `V16__player_careers.sql`, `V17__best_xi_and_player_ratings.sql`

```powershell
. .\infra\aws\common.ps1; Get-JarMigrations backend\build\libs\app.jar | Select-Object -Last 2
```

2. **웹 배포**: **시작하기 전에** 지금 웹 jar 키를 적는다(1-h 3, 되돌리기용. 배포가 끝나면 스택의 키는 새 jar라 그때는 늦다. 배포가 실패하면 스크립트가 `Roll back with` 줄을 출력하지 않는다): `aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].Parameters[?ParameterKey=='JarKey'].ParameterValue" --output text`. 그다음 1-i 2와 같다(a 적재 예약 끄기 → b 열린 트랜잭션 0행 확인 → c `-AllowMigration` 배포 → 예약 다시 켜기). 미리 보기 줄은 `new: V17__best_xi_and_player_ratings.sql` 하나다
   - **왜 예약을 끄나**: V17은 새 표만 만들지만 외래 키를 걸 때 `players`·`matches`·`teams`에 짧은 잠금(SHARE ROW EXCLUSIVE)을 잡는다. 그 표를 쓰는 적재 트랜잭션이 열려 있으면 끝날 때까지 기다리고, 그동안 옛 서버의 쓰기가 뒤에 줄을 선다(읽기는 막히지 않는다). `lock_timeout`이 없다

3. **(2 직후) 베스트 11 표의 UPDATE 빼기** (`loader-role.sql`의 마지막 블록, SSM psql). 1-f 4처럼 CA 확인 → 마스터 사용자 `PGPASSWORD`를 env 파일에서 읽고(손으로 치지 않는다, 적재 비밀번호는 필요 없다) 아래를 붙인다

```bash
psql <<'SQL'
DO $$
BEGIN
    IF to_regclass('public.best_xi_rounds') IS NOT NULL THEN
        REVOKE UPDATE ON best_xi_rounds FROM epl_loader;
    END IF;
    IF to_regclass('public.best_xi_players') IS NOT NULL THEN
        REVOKE UPDATE ON best_xi_players FROM epl_loader;
    END IF;
END
$$;
SELECT max(version::int) FROM flyway_schema_history WHERE success;
SELECT t, has_table_privilege('epl_loader', t, 'INSERT') AS ins, has_table_privilege('epl_loader', t, 'UPDATE') AS upd,
       has_table_privilege('epl_loader', t, 'DELETE') AS del
FROM unnest(ARRAY['best_xi_rounds', 'best_xi_players', 'match_player_ratings']) t;
SQL
unset PGPASSWORD
```

   - 기대: `17`, `best_xi_rounds | t | f | f`, `best_xi_players | t | f | f`, `match_player_ratings | t | t | f`
   - 붙인 `DO` 블록은 `infra/sql/loader-role.sql`의 마지막 블록과 같다(파일 전체를 다시 실행해도 된다, 1-f 4). 3을 하기 전에 적재가 베스트 11을 넣어도 고치는 문장이 없으므로(`ON CONFLICT DO NOTHING`) 값은 같다. 3은 DB에서도 못 고치게 하는 두 번째 겹이다

4. **앱 배포** (zip 수는 1-i와 같다)

```powershell
.\infra\aws\deploy-app.ps1
```

5. **베스트 11 백필** (PC). 평소 예약(`epl-collect-fpl-history`, 4시간마다 :10)과 같은 일을 지금 한 번 한다. event `{}`라 평소 라운드 기록 수집(끝난 마지막 라운드·진행 중 라운드의 live와 필요한 element-summary, 최대 150명)도 같이 돌아 전체는 몇 분 걸린다. 그 가운데 베스트 11 부분은 이번 시즌 확정 라운드(1~13쯤) 전부를 13회쯤, 1.5초 간격으로 부르는 약 25초다(먼저 한다)

```powershell
. .\infra\aws\common.ps1
(Invoke-Fn epl-collect-fpl-history '{}').Body.bestXi | Format-List
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "sources": ["fpl-bootstrap", "fpl-fixtures", "fpl-best-xi"], "days": 2, "entryPoint": "manual"}').Body
```

   - 수집 기대: `status` success, `newRounds` 1~13, `failed` 빈 목록, `skipped.roundsOverTime`·`roundsOverLimit` 빈 목록. `teamFromBootstrap`은 그 라운드 FPL 경기 기록에 없던 선수 수(팀을 지금 FPL 소속으로 대신 넣음, 보통 0~몇 명)
   - **403**(AWS에서 FPL이 가끔 막는다): 그 라운드만 `failed`에 남고 다른 라운드는 계속된다. 함수 `status`가 failed라 `epl-failed-runs` ERROR가 한 줄 난다. 4시간 뒤 예약이 빠진 라운드만 다시 부른다(기다리지 않으려면 몇 분 뒤 같은 명령을 다시. 다만 손으로 다시 돌린 실행도 아래 시도 3번에 센다: 403이 이어지는 동안 몇 분 간격으로 두 번 더 돌리면 그 라운드는 바로 포기(`gaveUp`)된다. 한 번 더 돌려도 403이면 예약에 맡긴다)
   - **3번 실패한 라운드는 더 부르지 않는다**(`gaveUp`): 호출 실패와 모양이 다른 응답(빈 `team` 포함)을 예약 실행·손으로 돌린 실행 구분 없이 라운드마다 세어 마지막 `fpl-best-xi` 원본의 `failedRounds`(`{"7": {"attempts": 3, "error": "..."}}`)에 남긴다. 세 번째 실패 실행의 ERROR에 `will not be called again`이 붙고, 그 뒤 실행은 그 라운드를 부르지 않고 `status` success, `bestXi.gaveUp`에 라운드, WARNING 한 줄이다(알람이 4시간마다 울리지 않는다. `session-start.ps1` 5단계도 `bestXi gave up rounds` 줄을 출력한다). 시간 부족(`roundsOverTime`)·한 실행 20번 초과(`roundsOverLimit`)는 세지 않는다. 원인이 풀렸으면 손으로 한 번 더 부른다(명령의 `7` 자리에 그 라운드 번호):
     ```powershell
     (Invoke-Fn epl-collect-fpl-history '{"bestXiRetry": [7]}').Body.bestXi | Format-List
     ```
     `retried`·`newRounds`에 7이 있으면 받은 것이다(이어서 위 적재 명령, 실패 기록은 지워진다). 또 실패하면 `attempts`가 4가 되고 계속 포기 상태다. 이 event도 라운드 기록 수집을 같이 하고, 포기하지 않은 라운드·이미 저장한 라운드·확정 전 라운드는 이 목록과 관계없이 평소대로다
   - `bestXi.error`가 있으면 베스트 11 단계가 예외로 멈춘 것이다(앞 원본을 못 읽음, 저장 실패 등). ERROR 한 줄이고 함수 `status`는 failed지만 라운드 기록 수집은 그대로 했다. 다음 예약이 다시 한다
   - 적재 기대: `fpl-best-xi` 행 `status` success, `upserted` = 새로 넣은 라운드 수, `details.bestXiRounds` `{new: [1, 2, …, 13], alreadyStored: 0, skipped: {}}`(`skipped`는 넣지 못한 라운드와 이유). 다시 돌리면 `alreadyStored`만 는다(값은 바뀌지 않는다)

6. **선수 평점 백필** (PC). 저장된 `api-football-fixtures` 원본 전부를 오래된 것부터 읽어 평점 표만 쓴다(경기·통계·라인업·짝은 건드리지 않는다)

```powershell
(Invoke-Fn epl-load-to-rds '{"mode": "ratings"}').Body | Select-Object status, keys, loaded, left, next, ratingCheck, matchNotFound, badKeys, ratingsFailed
```

   - 기대: `status` success, `left` 0, `next` null, `badKeys` 빈 목록. 남은 시간이 120초 밑이면 멈추고 `partial`, `next`가 다음 event다(예: `{"mode": "ratings", "after": "raw/api-football-fixtures/..."}`). 그 event로 다시 부른다. 다시 돌려도 결과가 같다(같거나 새 원본만 덮는다)
   - `badKeys`가 있으면 `partial`이다: 읽거나 파싱할 수 없는 원본(키와 이유)은 건너뛰고 나머지는 썼다. `ratingsFailed`(키와 오류)가 비어 있지 않으면 그 원본들의 평점 쓰기가 DB 오류로 되돌려졌다(역시 `partial`). 원인을 고친 뒤 다시 부른다
   - 대상 원본 수를 먼저 보려면(PC): 백필은 S3의 `api-football-fixtures` 원본 전부를 읽으므로 S3 키 수가 대상 수다. `$bucket = (Get-StackOutputs epl-base)['BucketName']; (aws s3 ls "s3://$bucket/raw/api-football-fixtures/" --recursive | Measure-Object).Count` (20~40개 예상, 큰 묶음 하나가 수 초)
   - `load-ratings`는 `/api/meta/freshness`의 `items`에 나오지만 `oldestSuccessAt` 계산에서는 빠진다(한 번만 도는 실행)

7. **확인 SQL** (SSM psql)

```sql
-- 베스트 11: 시즌별 라운드, 라운드별 포지션 줄(예: 13라운드 GDDDDMMMMMF = 4-5-1)
SELECT season, count(*), min(round), max(round) FROM best_xi_rounds GROUP BY season;
SELECT round, string_agg(left(position, 1), '' ORDER BY slot) AS lines, sum(points) AS total
FROM best_xi_players GROUP BY round ORDER BY round;
-- 평점: 행·평점 있는 행·짝 있는 행, 평점이 있는 경기 수(끝난 경기 수와 비교)
SELECT count(*) AS rows, count(rating) AS rated, count(p.player_id) AS paired
FROM current_match_player_ratings r LEFT JOIN players p ON p.apifootball_id = r.apifootball_player_id;
SELECT count(DISTINCT match_id) AS rated_matches,
       (SELECT count(*) FROM matches WHERE season = 2026 AND status = 'FINISHED') AS finished
FROM current_match_player_ratings;
SELECT run_id, source, status, details->'ratingCheck', details->'bestXiRounds'
FROM collection_runs WHERE source IN ('load-ratings', 'collect-match-stats', 'collect-fpl-history')
ORDER BY run_id DESC LIMIT 6;
```

   - `ratingCheck`: `rows`(쓰려 한 행, `stale` 포함. 백필 `load-ratings` 행의 `item_count`도 이 값) · `rated`(평점 있음) · `nullRating`(뛰었지만 평점 없음, 아래 둘 포함) · `zeroRating`(API-Football `"0"`, 없음으로 저장) · `badRating`(숫자가 아니거나 범위 밖, 없음으로 저장. 0이어야 한다. 아니면 WARNING 로그) · `notPlayed`(안 뛰어 행 없음) · `paired`·`unpaired`(그때 `players.apifootball_id` 짝) · `stale`(더 새 원본이 이미 있어 안 덮음) · `issues`(이상한 선수 항목, DB 열에 넣을 수 없는 항목 `outOfRange`, 뛴 선수 11명 미만 `incompleteTeam`·평점 있는 선수 11명 미만 `fewRatings`인 팀(쓰지 않고 저장된 값을 둔다) 등, 상태를 바꾸지 않는다)

8. **ALB로 확인**: `/api/best-xi`(`rounds`·`latest.formation`), `/api/best-xi/rounds/13`, `/api/best-xi/selections?position=def`, 끝난 경기 `/api/matches/<id>/lineups`(`players[].rating`), 그 경기 선수 `/api/players/<id>`(`matchLog[].rating`, `seasonStats.averageRating`·`ratedMatches`)
   - 화면(브라우저로 ALB 주소): `/legal`의 이용약관·개인정보처리방침 시행일이 `2026.12.08`이고 문의 링크가 GitHub 이슈다. 프로필 삭제 흐름: `/signup`에서 시험 닉네임으로 프로필을 만든다 → `/me` '프로필 정보'의 프로필 삭제 → 삭제하기 → 홈 위쪽에 '프로필을 삭제했습니다'(6초 뒤 사라짐) → `/me`가 로그인 안내('시작하기')다. 시험 프로필은 이것으로 지워져 남지 않는다(SSM psql로 보려면 `SELECT count(*) FROM game_profiles WHERE nickname = '<시험 닉네임>'` → `0`)

**이후**: 따로 할 일이 없다. 4시간마다 수집이 새로 확정된 라운드만 부르고(없으면 FPL 호출 0, 원본도 저장하지 않는다), 적재(5분 예약)가 넣는다. 평점은 경기 통계 적재(`collect-match-stats` 원본)마다 같이 들어간다. 백필(6)은 평소에는 다시 할 필요가 없다. 다만
- 적재 결과나 `collection_runs`에 `ratingsFailed`(`partial`, `details.ratingsError`)가 보이면 그 원본의 평점만 빠진 것이다(통계·라인업은 들어갔다). 원인(예: V17 전 DB)을 고친 뒤 `{"mode": "ratings"}`를 다시 실행한다(6과 같다. 같거나 새 원본만 덮으므로 여러 번 돌려도 된다)
- 수집 결과에 `bestXi.gaveUp`(또는 WARNING `are not called again`)이 보이면 5의 `bestXiRetry`로 그 라운드를 한 번 더 부른다

**되돌리기**
- 웹: `deploy-asg.ps1 -JarKey <2에서 적은 키>`. V17 표·뷰는 남는다(옛 jar는 쓰지 않는다)
- Lambda: 옛 커밋에서 `deploy-app.ps1`. 옛 수집·적재는 새 표를 모르고 그대로 돈다. 저장된 `fpl-best-xi` 원본은 옛 적재가 모르는 원본이라 넣지 않는다
- 잘못 들어간 베스트 11 라운드는 적재 계정으로 고칠 수 없다(UPDATE·DELETE 없음). 마스터 사용자로 그 라운드의 `best_xi_players` → `best_xi_rounds` 순으로 지운 뒤 다음 수집·적재가 다시 넣는다(수집은 마지막 `fpl-best-xi` 원본에 있는 라운드를 다시 부르지 않으므로, 원본 값이 맞으면 적재만 `{"source": "fpl-best-xi"}`로 다시)

## 1-k. 예상 선발 자리 물려받기 배포 (마이그레이션 없음, 12-06)

**이 절을 하는 조건**: 리포가 `feature/predicted-grid` 커밋을 담고 있다(`lambdas\.venv\Scripts\python.exe -m pytest`, `.\gradlew.bat test --rerun-tasks` 통과). 바뀌는 것:
- Lambda(`epl-load-to-rds`): 예상 선발(rule-v1)이 기준 경기 실제 라인업에서 `grid`와 `formation`을 물려받는다. 누구를 뽑는지는 그대로다. 다시 계산 조건에 `api-football-squads` 적재가 더해졌다. 새 함수·예약·알람·모드는 없다
- 웹(jar): backend가 예상 선발의 `grid`·`formation`을 `null`로 덮던 것을 없앴다(DB 값 그대로). 화면은 예상 선발 피치도 `grid` 행별로 그린다(`grid`가 없으면 지금처럼 줄 기준). 예상 선발의 포메이션 이름은 계속 보이지 않는다
- DB: **마이그레이션 없음**(`lineups.formation`·jsonb `grid`가 이미 있다). `-AllowMigration`, 적재 예약 끄기, `loader-role.sql` 모두 필요 없다
- 호출: 외부 API 추가 0
- 응답·규칙: `docs/api/conventions.md` '예상 선발 rule-v1'의 `grid`·`formation` 행, 예시 `docs/api/predicted-grid-examples.md`

**옛/새 조합**: 새 Lambda와 옛 웹이면 옛 backend가 `grid`·`formation`을 숨기고, 옛 화면은 예상 선발을 전처럼 줄 기준(줄 안 `order` 순)으로 그린다. 다만 자리를 물려받은 행은 `order`가 선수 id 순에서 줄 안 `grid` (행, 열) 순으로 바뀌어 줄 안 순서가 달라진다(미드필더 5명 이상을 두 줄로 나눌 때도 이 순서로 나눈다). 깨지지는 않는다. 옛 Lambda와 새 웹이면 예정 행의 `grid`가 없어 줄 기준으로 그린다(지금과 같다). 어느 쪽을 먼저 배포해도 깨지지 않는다.

**배포 전 확인 SQL** (SSM psql). 지금 적재 코드는 예상 행에 `formation` NULL, `grid` null만 쓰고 옛 backend가 그 값을 어차피 숨겼다. 새 웹은 숨기지 않으므로, 다른 경로로 들어간 값이 없는지 먼저 본다

```sql
SELECT (m.kickoff_at > now()) AS upcoming, count(*) AS predicted_rows,
       count(*) FILTER (WHERE l.formation IS NOT NULL) AS with_formation,
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM jsonb_array_elements(l.players) e WHERE e->>'grid' IS NOT NULL)) AS with_grid
FROM lineups l JOIN matches m USING (match_id) WHERE l.kind = 'predicted' GROUP BY 1 ORDER BY 1;
```

   - 기대: 두 줄(`upcoming` f·t) 모두 `with_formation` 0, `with_grid` 0. 12-06 실데이터 임시 DB(지금 main 코드로 계산)에서도 예상 행 14개 모두 0이었다
   - **0이 아니면** 웹 배포 전에 그 행들을 적어 두고(손으로 넣은 값일 수 있다), 아래 UPDATE로 그 예상 행의 `formation`·`grid`만 지운다. 선수·`order`·적중 수는 그대로다. 열린 예정 행은 새 Lambda의 첫 계산이 다시 채운다

```sql
UPDATE lineups l
SET formation = NULL,
    players = COALESCE((SELECT jsonb_agg(e || '{"grid": null}' ORDER BY i)
                        FROM jsonb_array_elements(l.players) WITH ORDINALITY AS x (e, i)), '[]'::jsonb)
WHERE l.kind = 'predicted'
  AND (l.formation IS NOT NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(l.players) e WHERE e->>'grid' IS NOT NULL));
```

**1-j와 같은 세션이면** (12-08 화, 이 순서). 1-j 순서를 그대로 따르고 4(`deploy-app.ps1`) 뒤에 예상 선발 다시 계산을 끼운다. **웹 배포는 1-j 2의 한 번뿐이다.** 그래서 1-j 1의 jar에 이 변경도 들어가야 하고, **빌드 전에 `feature/predicted-grid`가 main에 들어와 있어야 한다**.
1. 1-j 1 빌드. 빌드 전에 이 브랜치가 들어왔는지 본다: 아래가 `True`, 빈 출력(덮는 코드 없음) 순이면 된다

```powershell
Test-Path lambdas\load_to_rds\lineup_grid.py
Select-String -Path backend\src\main\java\com\eplprematch\backend\lineup\LineupController.java -Pattern fromApiFootball
```

2. 1-j 2 웹 배포: 2b(열린 트랜잭션 확인)의 SSM psql 창에서 위 **배포 전 확인 SQL**도 본다 → 0이면 2c(`-AllowMigration`). 이 웹 배포가 1-j와 1-k 둘 다다
3. 1-j 3 `loader-role`
4. 1-j 4 `deploy-app.ps1`(이 Lambda도 함께 나간다)
5. **예상 선발 다시 계산** (PC). 열린 예정 행이 자리를 물려받아 다시 쓰인다

```powershell
. .\infra\aws\common.ps1
$r = Invoke-Fn 'epl-load-to-rds' '{"mode": "lineups"}'; $r.Body | Select-Object status, targets, lineups, basis, grid, gridMissing
```

   - 기대: `status` success, `lineups.written` + `lineups.unchanged` = 7일 안 예정 경기의 열린 행 수, `lineups.notWritten` 0. `written`만 보지 않는다: 4 뒤 5분 예약 실행이 새 코드로 먼저 계산했으면 이 실행은 `written` 0이고 모두 `unchanged`다(정상). 자리는 `grid.placed`로 본다: 대부분의 팀이어야 한다
   - `grid.notPlaced`는 이유별 수다: `noActual`은 기준 경기 실제 라인업이 아직 없음(경기 통계 적재가 들어오면 다음 계산이 채운다), `unmatched`는 실제 라인업 자리를 못 찾은 선발이 있음, `seasonTop`은 기준 경기 없음(시즌 첫 경기), `short`는 11명 못 채움, `noGrid`는 그 자리 `grid`가 없음. `ruleMismatch`는 0이어야 한다(선정 규칙과 자리 코드가 어긋난 것, WARNING `rule-v1 fillers do not match the removed positions`, 12-12 1-n부터 `rule-v2 fillers ...`). 그런 팀은 `formation`·`grid`가 모두 `null`이고 화면은 줄 기준이다. 예정 경기가 없으면 `targets` 0
   - `grid.viaApiId`는 기준 경기 실제 라인업 자리 중 `player_id`가 비어 `players.apifootball_id`로 찾은 자리 수, `grid.unresolved`는 누구인지 못 찾은 자리 수다(대상마다 센 합). `grid.teams`는 둘 중 하나라도 있는 (경기, 팀) 목록이라 `unmatched`의 원인을 볼 때 쓴다
6. **확인 SQL** (SSM psql). 예정 경기 예상 행마다 둘 중 하나다: 자리를 물려받은 행은 `with_grid` = `n` = 11이고 `formation`이 있다(기준 경기 `formation`이 null이었으면 null). 못 물려받은 행은 `with_grid` 0이고 `formation` null이다(`n`은 보통 11, 같은 포지션 후보가 없으면 그보다 적다). 일부만 `grid`가 있는 행은 없어야 한다

```sql
SELECT l.match_id, l.team_id, l.formation,
       (SELECT count(e->>'grid') FROM jsonb_array_elements(l.players) e) AS with_grid,
       jsonb_array_length(l.players) AS n, l.fetched_at
FROM lineups l JOIN matches m USING (match_id)
WHERE l.kind = 'predicted' AND m.kickoff_at > now() ORDER BY m.kickoff_at, l.match_id, l.team_id;
SELECT run_id, status, details->'grid', details->'gridMissing' FROM collection_runs
WHERE source = 'predicted-lineups' ORDER BY run_id DESC LIMIT 3;
```

   - 공식 선발이 이미 들어온 팀·킥오프가 지난 경기의 예상 행은 고정돼 바뀌지 않는다(`grid` null 그대로, 정상)
7. **화면**: ALB로 예정 경기 `/api/matches/<id>/lineups` → `predicted`의 `formation`(예 `"4-2-3-1"`)과 11명 모두 `grid`(`"행:열"`). 브라우저 경기 상세 라인업에서 예상 선발 피치가 포메이션 모양이다(4-2-3-1이면 골키퍼·4·2·3·1 다섯 줄, 공격형 미드필더가 수비형 앞 줄). 포메이션 이름은 예상 선발에 보이지 않는다(공식·실제만)
8. 1-j 5·6 백필 → 1-j 7 확인 SQL → 1-j 8 ALB·화면

**따로 배포하면** (1-j가 끝난 뒤, 이 순서)
1. `set-credentials.ps1` → `session-start.ps1 -Web asg`
2. 배포 전 확인 SQL(위). 지금 웹 jar 키를 적는다(되돌리기용, 1-j 2와 같은 명령)
3. `.\infra\aws\deploy-app.ps1` → 위 5(다시 계산) → 위 6(확인 SQL)
4. 웹: `.\infra\aws\deploy-asg.ps1`(`-AllowMigration` 없이. 미리 보기에 `new:` 마이그레이션이 없어야 한다)
5. 위 7(화면)
- **짝짓기 무게만 나갈 때** (12-07 `feature/grid-weights`, Lambda만·웹·DB 없음): `.\infra\aws\deploy-app.ps1` → 위 5(`{"mode": "lineups"}`) → 위 6(확인 SQL). 같은 포지션에서 2명 이상 빠진 팀만 대체 선수 자리가 바뀐다(예: 리버풀 560690이 아직 열려 있고 같은 두 선수가 빠져 있으면 Ngumoha `"4:1"`·Nyoni `"3:2"`). 되돌려도 옛 Lambda로 같은 다시 계산만 하면 되고 SQL 정리는 없다

**이후**: 따로 할 일이 없다. 적재 뒤 계산(5분 예약)이 실제 라인업(`api-football-fixtures`)·선수 정보(`api-football-squads`) 적재 뒤에도 다시 돌아 열린 예정 행의 자리를 채운다. 경기 당일 공식 선발이 들어오면 그 팀 예상 행은 물려받은 자리 그대로 고정된다. 적중 수(`hitCount`)는 지금처럼 선수만 센다.

**되돌리기**
- **Lambda만** (새 웹은 그대로 둔다. 1-j와 같은 세션이면 웹만 따로 되돌릴 수 없다: 웹을 되돌리면 V17 화면·API도 같이 돌아간다). 되돌릴 커밋은 **`b6666f5`**(이 브랜치 바로 전 main)다. 1-j의 Lambda 코드(베스트 11 수집 `collect_fpl_history`·적재 `best_xi.py`, 평점 쓰기와 `{"mode": "ratings"}`)가 이미 들어 있는 커밋이고, 이 브랜치가 그 뒤로 바꾼 Lambda 파일은 `load_to_rds/lineup_grid.py`(새 파일)·`lineup_rule.py`(주석)·`predicted_lineups.py`뿐이다(`git diff --stat b6666f5 <이 브랜치> -- lambdas infra/aws`로 확인, 12-06). 그래서 `b6666f5`로 돌려도 평점·베스트 11은 되돌아가지 않는다. 이 순서로:
  1. (PC, 리포 폴더) 먼저 `b6666f5` 뒤 main에 이 브랜치 말고 다른 Lambda 변경이 들어오지 않았는지 본다. 아래 첫 줄의 출력이 예상 선발 자리 커밋뿐이어야 한다(다른 커밋이 있으면 `b6666f5`로 돌리면 그것도 되돌아가므로 멈추고 정한다). 추적 중인 파일에 고친 것이 없어야 `git switch`가 된다(`deploy-app.ps1`은 이 폴더의 `.env.aws`·`data\model`을 쓰므로 다른 폴더에 꺼내지 않는다)

```powershell
git log --oneline b6666f5..main -- lambdas infra/aws
git switch --detach b6666f5
.\infra\aws\deploy-app.ps1
git switch main
```

  2. **옛 코드로 다시 계산** (PC): `. .\infra\aws\common.ps1; $r = Invoke-Fn 'epl-load-to-rds' '{"mode": "lineups"}'; $r.Body | Select-Object status, targets, lineups` → `status` success, 결과에 `grid` 키가 없다(옛 코드). 열린 예정 행이 `grid` null·`order` 선수 id 순으로 다시 쓰인다. 옛 쓰기는 `formation` 열을 덮지 않아 그 값이 남고, `notReady`로 건너뛴 행은 `grid`도 남는다
  3. **남은 값 지우기** (SSM psql). 열린 예정 행(킥오프 전이고 그 팀 공식·실제가 없음)에서만 `formation`과 `grid`를 함께 지운다. 고정된 행(공식·실제가 들어온 팀, 킥오프가 지난 경기)은 건드리지 않는다

```sql
UPDATE lineups l
SET formation = NULL,
    players = COALESCE((SELECT jsonb_agg(e || '{"grid": null}' ORDER BY i)
                        FROM jsonb_array_elements(l.players) WITH ORDINALITY AS x (e, i)), '[]'::jsonb)
FROM matches m
WHERE m.match_id = l.match_id AND l.kind = 'predicted' AND m.kickoff_at > now()
  AND NOT EXISTS (SELECT 1 FROM lineups f WHERE f.match_id = l.match_id AND f.team_id = l.team_id
                  AND f.kind IN ('official', 'actual'))
  AND (l.formation IS NOT NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(l.players) e WHERE e->>'grid' IS NOT NULL));
```

  4. 위 6의 첫 SQL: 열린 예정 행은 모두 `with_grid` 0, `formation` null. 공식·실제가 있는 팀의 행은 물려받은 값 그대로일 수 있다(정상, 아래 셋째)
- **웹**(따로 배포했을 때): `deploy-asg.ps1 -JarKey <2에서 적은 키>`. 옛 backend가 예상 선발 `grid`·`formation`을 다시 숨긴다. DB 값은 그대로 둬도 된다
- 고정된 예상 행에 남은 `grid`·`formation`은 그 팀 기준 경기 실제 라인업의 자리라 그대로 둔다(고정 행은 바꾸지 않는다. 되돌린 옛 웹은 숨긴다)

## 1-l. 한글 이름 사전만 배포 (Lambda만, 웹·DB 없음, 12-08)

**이 절을 하는 조건**: `lambdas/common/names_ko.json`만(또는 그 형식 검사 `common/names_ko.py`까지) 바뀐 커밋이 리포에 들어와 있다. 처음 쓴 것은 `feature/names-ko-fix`(12-08 검수 2단계: 선수 43명·국적 1개, 형식 검사)다. 배포 전에 `lambdas\.venv\Scripts\python.exe -m pytest tests/test_names_ko.py`(폴더 `lambdas`, DB 없음)가 통과해야 한다. 바뀌는 것:
- Lambda(`epl-load-to-rds`): zip 안의 사전(`common/names_ko.json`)과 사전을 읽는 `load()`. 12-08부터 `load()`는 한글 낱말을 한 칸으로 이은 값만 받는다(가운데점·하이픈·두 칸·영문·괄호·숫자 등은 `ValueError`). 형식이 틀린 사전이 나가면 football-data 명단 적재(`football-data-teams`)가 예외로 끝나고(`collection_runs` `failed`) 그 적재의 짝·국적·`name_ko`는 모두 그대로다
- 웹·DB: **없음**. 마이그레이션, `-AllowMigration`, `loader-role.sql`, `deploy-asg.ps1` 모두 필요 없다. backend는 `players.name_ko`·`nationality_ko`를 그대로 읽으므로 적재가 끝나면 화면에 바로 보인다
- 호출: 외부 API 추가 0 (S3에 있는 명단 원본을 다시 적재한다)

**왜 따로 불러야 하나**: 사전은 `football-data-teams` 적재가 끝날 때만 `players`로 옮겨진다(`load_to_rds/player_info.py` `apply_names_ko`). `pending`(session-start·5분 예약)은 스냅숏 원본을 "가장 최근 완료보다 새 원본"만 고르므로, 그 세션의 명단 원본이 이미 적재됐으면 새 사전으로 다시 넣지 않는다. `{"source": "football-data-teams"}`는 가장 최근 원본을 완료 여부와 상관없이 다시 적재한다(새 수집 없음). 이 호출을 하지 않아도 다음 세션의 `fd-squads` 적재가 반영한다.

**순서** (PC, 리포 루트)
1. `set-credentials.ps1` → `session-start.ps1 -Web asg`(2절. RDS가 켜져 있어야 적재가 된다)
2. `.\infra\aws\deploy-app.ps1`
3. 가장 최근 명단 원본 다시 적재

```powershell
. .\infra\aws\common.ps1
$r = Invoke-Fn 'epl-load-to-rds' '{"source": "football-data-teams"}'; $r.Body | ConvertTo-Json -Depth 6
```

   - 기대: `status` `success`(짝 못 찾은 선수 경고가 있어도 status는 그대로다), `key`가 오늘 받은 `raw/football-data-teams/<날짜>/...`, `namesKo.changed.nameKo`가 **바뀐 선수 수**, `namesKo.changed.nationalityKo`가 바뀐 국적의 선수 수
   - 12-08 검수 2단계: 로컬 원본(FPL 11-10, 명단 12-01)으로 `da6f022` 사전 → 새 사전을 넣었을 때 `nameKo` **43**, `nationalityKo` **0**(국적 원문이 `Congo`인 선수가 없다)이었다. 운영은 그 뒤 선수 변동만큼 다를 수 있다(43명 가운데 `players`에 있는 선수 수)
   - 같은 호출을 한 번 더 하면 둘 다 0이다. 5분 예약 적재가 돌고 있으면 그 적재가 끝날 때까지 기다렸다가 돈다(적재 잠금)
   - `$r.FunctionError`가 `Unhandled`이고 `$r.Body.errorType`이 `ValueError`(`errorMessage`에 `players[...]`·`nationalities[...]`)면 사전 형식 오류다. 그 적재는 롤백돼 아무것도 바뀌지 않았다(`collection_runs`에는 `failed`). 사전을 고쳐 2부터 다시 한다
4. **확인 SQL** (SSM psql). 아래는 12-08 검수 2단계의 값이다. 다른 사전 변경이면 바꾼 선수의 `fpl_code`로 바꿔 본다

```sql
SELECT fpl_code, web_name, name_ko FROM players
WHERE fpl_code IN (111234, 141746, 176297, 219168, 448104, 493362) ORDER BY fpl_code;
-- 기대: 111234 조던 픽포드 · 141746 브루노 페르난데스 · 176297 마커스 래시포드 · 219168 알렉산더 이삭 · 448104 피에로 인카피에 · 493362 사비 시몬스
SELECT nationality, nationality_ko, count(*) FROM players WHERE nationality LIKE '%Congo%' GROUP BY 1, 2 ORDER BY 1;
-- 기대: Congo DR·DR Congo는 콩고민주공화국 그대로. Congo 행이 있으면 콩고공화국(12-01 명단에는 없어 그 행이 없는 것이 정상)
SELECT count(*) AS players, count(name_ko) AS name_ko FROM players WHERE status <> 'u';
-- 기대: 배포 전과 같다(값만 바뀌고 수는 그대로)
```

5. 화면: ALB로 `/api/teams/66`의 `squad.*.nameKo`에 `브루노 페르난데스`·`마커스 래시포드`가 보인다

**되돌리기** (Lambda만. 12-08 검수 2단계를 되돌릴 커밋은 **`da6f022`**(이 브랜치 바로 전 main)다. 다른 사전 변경이면 그 변경 바로 전 main 커밋)
1. (PC, 리포 폴더) `da6f022` 뒤 main에 이 브랜치 말고 다른 Lambda 변경이 들어오지 않았는지 본다. 첫 줄의 출력이 사전 커밋(형식 검사·사전 값)뿐이어야 한다(다른 커밋이 있으면 그것도 되돌아가므로 멈추고 정한다). 추적 중인 파일에 고친 것이 없어야 `git switch`가 된다

```powershell
git log --oneline da6f022..main -- lambdas infra/aws
git switch --detach da6f022
.\infra\aws\deploy-app.ps1
git switch main
```

2. 위 3과 같은 호출(`{"source": "football-data-teams"}`) → `namesKo.changed.nameKo`가 배포 때와 같은 수(12-08: 43)
3. 위 4의 SQL: `name_ko`가 옛 값(111234 `조던 픽퍼드`, 141746 `브루누 페르난데스` 등)이다. SQL로 직접 고칠 것은 없다

## 1-m. 팀 시즌 기록 API 배포 (마이그레이션 없음, 12-10)

**이 절을 하는 조건**: 리포에 `feature/team-season-stats` 커밋이 들어와 있고, `.\gradlew.bat test --rerun-tasks`가 통과한다. 바뀌는 것:
- 웹(jar): 새 API `GET /api/teams/{id}/season-stats`. 규칙은 `docs/api/conventions.md` '팀 시즌 기록', 예시는 `docs/api/team-season-stats-examples.md`. 기존 응답은 그대로다
- DB: **마이그레이션 없음**. 기존 표(`matches`, `match_stats`, `match_player_ratings`·뷰, `players`, `player_match_stats`)를 읽기만 한다. `-AllowMigration`, 적재 예약 끄기, `loader-role.sql` 모두 필요 없다
- Lambda·예약·알람: 없음. 외부 API 호출 추가 0
- 캐시 없음: 요청마다 리그 전체를 쿼리 4번으로 계산한다. 테스트(Testcontainers, 한 시즌 크기 가짜 데이터 380경기·평점 1만 640행)의 서비스 계산 시간은 중앙값 36~49ms였다(두 번 잰 값, 전체 테스트와 함께 돌 때 49ms)

**옛/새 조합**: 새 API만 더해지므로 어느 쪽이 먼저여도 깨지지 않는다. 옛 웹이면 이 경로가 404다(화면이 아직 부르지 않는다).

**순서** (PC, 리포 루트)
1. `set-credentials.ps1` → `session-start.ps1 -Web asg`(2절)
2. `.\infra\aws\deploy-asg.ps1` (10절. 마이그레이션 검사에서 새 `V*.sql`이 없어야 한다)
3. **확인** (SSM psql. 1-g 4-a의 CA 확인 → 둘째 블록(접속 줄) 뒤에 `psql`). [`infra/sql/team-season-stats-check.sql`](sql/team-season-stats-check.sql) 내용을 그대로 붙여 넣는다
   - `BEGIN READ ONLY`로 시작해 `ROLLBACK`으로 끝나므로 아무것도 바꾸지 않는다
   - 기본은 2026 시즌 아스널(57)이다. 다른 팀을 보려면 `params` 줄의 팀 id만 바꾼다
   - 같은 팀을 ALB로 연다: `/api/teams/57/season-stats`
   - 기대(행마다):
     - `goalsFor` … `cleanSheets`: `value`·`per_match`·`rank`·`league_avg`·`matches`가 `metrics.<항목>`의 `value`·`perMatch`·`rank`·`leagueAvg`·`matches`와 같다
     - `rating`: `rating.value`·`rank`·`leagueAvg`·`ratedMatches`와 같다
     - `record.*`: `value`가 응답 `record`와 같고, `standings`(순위표 표의 값)와도 같다. 순위표는 football-data 표 그대로라 승점 삭감이 있거나 순위표 적재가 경기 적재보다 늦으면 다를 수 있다. 그때는 두 적재 시각(`/api/meta/freshness`)을 보고 다음 적재 뒤 다시 본다
     - `rating.unlinkedPlayers`: 짝(`players.apifootball_id`)이 없어 top 3에 못 들어가는 선수 수와 그 평점 행 수. 숫자만 적어 둔다. 많으면 짝 보강을 따로 정한다
   - 이 SQL은 테스트(`TeamSeasonStatsApiTests`)가 시드에 돌려 API와 같은지 이미 본 것이다. 운영에서 다르면 그 항목·팀을 적어 둔다(통계 원본에 처음 보는 형식이 있을 수 있다). 고치지 말고 보고한다
   - 원본에 숫자로 바꿀 수 없는 문자열이 있으면 이 SQL은 형 변환 오류로 멈춘다. API는 그 값을 빼고 계산한다. 오류 메시지의 값을 적어 둔다
4. 응답 시간: ALB로 같은 주소를 몇 번 열어 본다. 느리면(1초 이상) 캐시를 따로 정한다

**되돌리기**: `.\infra\aws\deploy-asg.ps1 -JarKey artifacts/web/app-<배포 전 sha12>.jar`(10절). DB에 쓴 것이 없어 할 일은 그것뿐이다

## 1-n. 예상 선발 빈자리 다시 고르기 배포 (Lambda만, `rule-v2`, 12-12)

**이 절을 하는 조건**: 리포에 `feature/predicted-refill` 커밋이 들어와 있고 `lambdas\.venv\Scripts\python.exe -m pytest`(폴더 `lambdas`)가 통과한다. 바뀌는 것:
- Lambda(`epl-load-to-rds`): 예상 선발의 빈자리 대체 선수를, 기준 경기 자리를 모두 알 때 출전 시간 순 대체 선수와 다음 후보 1명 중 평소 자리가 빈 자리에 확실히 가까운 선수로 다시 고른다(`lambdas/README.md` '예상 선발 rule-v2'의 '다시 고르기'). 예상 행의 `method`가 `rule-v2`가 된다. 새 함수·예약·알람·모드는 없다
- 웹·DB: **없음**. backend·화면은 `method`를 그대로 내려 보내기만 한다(`lineups.method` varchar(20)). 마이그레이션, `-AllowMigration`, `loader-role.sql`, `deploy-asg.ps1` 모두 필요 없다
- 호출: 외부 API 추가 0
- 응답·규칙: `docs/api/conventions.md` '예상 선발 rule-v1·rule-v2'의 '누구' 행. 응답 모양은 그대로다

**배포 뒤 첫 계산**: `method`가 바뀌어 열린 예상 행(킥오프 전, 공식 선발 없음)이 모두 한 번 다시 쓰인다(선수는 대부분 그대로, `fetched_at`만 새로). 고정된 행(킥오프 지남·공식 선발 도착)은 `rule-v1` 그대로 남는다.

**순서** (PC, 리포 루트)
1. `set-credentials.ps1` → `session-start.ps1 -Web asg`(2절. RDS가 켜져 있어야 계산이 된다)
2. `.\infra\aws\deploy-app.ps1`
3. **예상 선발 다시 계산**

```powershell
. .\infra\aws\common.ps1
$r = Invoke-Fn 'epl-load-to-rds' '{"mode": "lineups"}'; $r.Body | Select-Object status, method, targets, lineups, grid, refills
```

   - 기대: `status` success, `method` `rule-v2`, `lineups.written` + `lineups.unchanged` = 7일 안 예정 경기의 열린 행 수, `lineups.notWritten` 0. 2 뒤 5분 예약 실행이 먼저 계산했으면 `written` 0이고 모두 `unchanged`다(정상)
   - `grid.refilled`는 다시 고른 (경기, 팀) 수, `refills`는 그 목록 `{matchId, teamId, out, in}`(선수 id)이다. 빈자리가 없거나 자리를 못 정한 팀(`grid.notPlaced`)은 고르지 않으므로 0이어도 정상이다. 로컬 백테스트(1~14R, 실제 코드로 빈자리 채우기만 재현)에서는 빈자리가 있는 (경기, 팀) 260개 가운데 11~38개가 바뀌었다(가용 가정에 따라)
4. **확인 SQL** (SSM psql)

```sql
SELECT l.match_id, l.team_id, l.method, l.fetched_at FROM lineups l JOIN matches m USING (match_id)
WHERE l.kind = 'predicted' AND m.kickoff_at > now() ORDER BY m.kickoff_at, l.match_id, l.team_id;
SELECT run_id, status, details->'grid'->'refilled', details->'refills' FROM collection_runs
WHERE source = 'predicted-lineups' ORDER BY run_id DESC LIMIT 3;
```

   - 기대: 열린 예정 행은 모두 `rule-v2`. 공식 선발이 이미 들어온 팀의 행은 `rule-v1`일 수 있다(고정, 정상)
5. **효과 보기** (경기가 끝난 뒤 몇 라운드 모아서). `refills`에 나온 (경기, 팀)에서 들어온 선수가 실제 선발에 들었는지가 가장 직접적이다. 전체는 method별 적중 수로 본다(라운드·상대가 달라 rule-v1과 바로 비교하지는 않는다)

```sql
SELECT p.method, count(*) AS teams, round(avg(a.hit_count), 2) AS avg_hit
FROM lineups p JOIN lineups a ON a.match_id = p.match_id AND a.team_id = p.team_id AND a.kind = 'actual'
WHERE p.kind = 'predicted' AND a.hit_count IS NOT NULL GROUP BY p.method ORDER BY p.method;
```

**되돌리기** (Lambda만). 되돌릴 커밋은 이 브랜치를 합치기 바로 전 main 커밋이다(12-12 기준 `f2667b3`). 1-l 되돌리기와 같은 방법으로 그 커밋에서 `deploy-app.ps1`을 하고 3과 같은 호출을 하면 열린 예정 행이 `rule-v1`로 다시 쓰인다. 이미 고정된 `rule-v2` 행은 그대로 둔다(SQL로 고칠 것 없음)

```powershell
git log --oneline f2667b3..main -- lambdas infra/aws
git switch --detach f2667b3
.\infra\aws\deploy-app.ps1
git switch main
```

## 2. 세션 시작

```powershell
.\infra\aws\session-start.ps1              # 하루 안에 다시 켰을 때
.\infra\aws\session-start.ps1 -Backfill    # 며칠 만에 켰을 때 (collect_match_stats limit 40, 7일 백필 추정 30)
.\infra\aws\session-start.ps1 -Backfill -MatchStatsLimit 20 -HistoryRounds 11,12   # 경기일, 놓친 라운드가 있을 때
.\infra\aws\session-start.ps1 -Web asg              # 8-b: ALB + Auto Scaling (예비 epl-web은 켜지 않는다)
.\infra\aws\session-start.ps1 -Web asg -MinSize 2   # 녹화·발표 날 (AZ마다 1대)
```

순서: 자격 증명 확인 → 크레딧 기록 안내 → EC2 시작, 22·8080을 이 PC IP/32에만 열기 → RDS 시작·대기 → 밀린 수집(동기 호출, 하나씩) → `pending days=8`을 `pendingLeft` 0까지 → (6b) 팀원 모델 결과 업로드·적재 → (6c) 예측 배치 한 번·모델 원본 적재 → 적재·예측 예약 실행 켜기 → freshness·알람 확인.

**`-Web asg`** (8-b) — 3단계와 8단계가 바뀐다

| 단계 | 하는 일 | 시간 |
| --- | --- | --- |
| 3 | 지난 세션 잔여 경고(`epl-alb`가 남음, ASG가 0이 아님, epl-web이 켜져 있음) · 스택이 쓰는 jar·부트스트랩·서비스·CA 키가 S3에 있는지(`artifacts/`는 30일 뒤 지워진다. 없으면 `deploy-asg.ps1`로 다시 올리라고 멈춘다) · `epl-alb` 만들기 시작(기다리지 않음. 남아 있으면 그대로 쓴다) | 10초 |
| 4 | RDS 시작·대기 (같음) | 5~10분, ALB 생성과 겹침 |
| 4w | `epl-alb` 완료 대기 → ASG 최소·원하는 = `-MinSize`, 최대 3 → 한 번짜리 예약 작업 `epl-asg-autostop`(220분 뒤 0대) | 0~2분 |
| 5~7 | 같음 (그동안 인스턴스가 부팅) | 3~6분 |
| 8 | 대상 정상 대기(최대 12분) → ALB로 `/actuator/health`·freshness → 사이트·대시보드 주소 출력 | 0~3분 |

- **ASG는 RDS가 `available`이 된 뒤에만 올린다.** 앱은 DB 없이 뜨지 않아서, DB보다 먼저 부팅한 인스턴스는 헬스 체크를 못 넘고 유예 600초 뒤 교체되기를 되풀이한다
- **ALB 주소는 세션마다 바뀐다**(스택을 지우고 다시 만들므로). 8단계가 출력하는 주소를 그 세션 동안 쓰고 팀원에게 알린다
- **Lab 타이머를 늘렸으면**(세션 중에 Start Lab을 다시 눌러 연장): **자격 증명이 새로 발급된다**(11-30). ① `set-credentials.ps1`을 다시 한다. 이 스크립트도 실행하는 순간의 클립보드를 읽으므로 명령을 PowerShell에 먼저 불러 두고(↑) 새 AWS CLI 블록을 복사한 뒤 Enter(0절) ② 예약 작업도 미룬다: `. .\infra\aws\common.ps1; Set-AsgAutoStop 200` (지금부터 200분 뒤 0대. 출력 시각 − 50분이 새 '웹 마감', 10절). 세션이 저절로 끝나면 Learner Lab이 EC2를 멈추고 ASG는 멈춘 인스턴스를 새것으로 바꾸려 해서 이 작업이 있다. ALB는 이것으로 지워지지 않으므로 세션 끝에는 늘 `session-end.ps1`을 돌린다
- 같은 세션에서 `session-start.ps1 -Web asg`를 다시 돌려도 `epl-alb`를 새로 만들지 않는다(ALB는 시간 단위 올림 과금이라 두 번 만들면 그 시간을 두 번 낸다)

- **6b 팀원 모델 결과** (9-a, 1-b를 마친 뒤부터. 나눠서 했으면 세션 A 뒤부터): `upload-model-outputs.ps1`을 부른다. 브랜치 `model-outputs`를 fetch하고, 새 파일만 S3에 올리고(같은 파일은 같은 키라 `unchanged`), 모델 원본 넷만 브랜치의 가장 오래된 파일까지 덮는 창으로 적재한다. 일반 적재(6) 뒤라 새 경기가 먼저 들어가 있다. 실패해도 경고만 내고 세션 시작은 계속한다. `conflict`(같은 키에 다른 바이트: 팀원 배치가 같은 분에 두 번 돈 것)와 `invalid`(형식 오류, 올리지 않음)는 경고로 나온다. 팀원에게 그 파일을 알린다. 건너뛰려면 `-SkipModelOutputs`
- **6c 예측 배치** (9-b, 1-g를 마친 뒤부터. `epl-predict-batch`가 없으면 한 줄 안내 후 건너뜀): 6b 뒤에 한 번 실행하고(그날 결과 중 가장 늦어 화면에 보인다), 모델 원본 넷을 적재한다. 실패해도 경고만 내고 세션 시작은 계속한다(팀원 PC 배치가 예비, 실패 알람은 울린다). 경고에는 오류의 첫 줄(어느 단계, 무엇을 저장했는지)과 마지막 줄(모델이 낸 예외, 예: `AssertionError ...`)이 나온다. `ExportFailed`면 예측은 저장됐고 7의 적재 예약이 적재한다(5절 표). 7에서 적재 예약과 함께 예측 예약(06:00 UTC)도 켠다. 건너뛰려면 `-SkipPredict`(6c도 예측 예약 켜기도 하지 않는다)
- **9-a 배포 전에는 `-SkipModelOutputs`를 붙인다**(예: 11-22 경기일 `.\infra\aws\session-start.ps1 -Backfill -MatchStatsLimit 20 -SkipModelOutputs`). 브랜치가 있으면 옛 load_to_rds가 6b 적재 호출의 `sources` 필드를 거절해(DB는 그대로) 경고로 끝나고 `epl-lambda-errors` 알람이 울린다. 브랜치가 없으면 붙이지 않아도 경고 한 줄로 끝나지만, 붙이면 fetch도 하지 않는다
- 팀원은 매일 10:30(KST)까지 push한다. 그보다 일찍 세션을 켰으면 push 뒤에 `.\infra\aws\upload-model-outputs.ps1`만 다시 돌린다(5분 예약 적재와 겹치면 1분 뒤 다시 시도). 올리기 전에 확인만 하려면 `-DryRun`

- **같은 UTC 날에 로컬 수집을 돌리지 않는다**(API-Football 하루 100회). 11-21 경기일 실측은 로컬로 하고 그날은 AWS 수집을 켜지 않는다
- 경기일에는 `-MatchStatsLimit`을 낮춰(`-Backfill`과 함께일 때만 쓰인다. 없으면 collect_match_stats 기본 15, 1-g '묶어서 할 때'의 세션 시작 옵션) collect_lineups 몫(경기당 최대 7회: 킥오프 35분 전부터 5분마다)을 남긴다. API-Football 하루 100회 ≈ 세션 시작 백필(`-MatchStatsLimit`) + 공식 선발(세션 안 경기 수 × 7 + 날짜 조회 2~4) + 예약 경기 통계(2시간마다 날짜 2 + 끝난 경기 1회씩). 4시간 세션에 드는 경기는 많아야 7경기 정도라 100 − 20 − 53 = 27이 남고 예약 경기 통계는 16회 안팎이다. 그래서 20을 쓴다. 실측대로(킥오프 20~25분 전 등장)면 공식 선발은 경기당 3~4회다
- 보안 그룹에 0.0.0.0/0 규칙이 남아 있으면 경고가 나온다. `-RemoveOpenRules`로 지운다
- 수동 적재는 예약 실행을 켜기 전에 끝낸다(예약 동시성 1이라 겹치면 `TooManyRequestsException`, 스크립트는 1분 뒤 다시 시도)
- **5단계 선수 정보** (12-1, 1-i 뒤부터): `epl-collect-player-info`가 있으면 `fd-squads`(football-data 1회)와 `wiki-transfers`(이적 시장 기간이 아니거나 오늘 받은 원본이 있으면 부르지 않고 `skipped: notInWindow`·`alreadyToday`)를 부른다. API-Football 명단·위키데이터는 수동만(1-i 6). 예약 동시성 1이라 수동 실행 중이면 `skipped: already running`으로 넘어간다
- 5단계는 함수마다 `status`와, 실패한 호출이 있으면 `failed <source> : <오류 앞 120자>`를 보여 준다. 수집 함수는 호출 실패에 예외를 내지 않고 결과에 남긴다(lambdas/README '실패 처리')
- **app 스택이 없을 때**(1절 6번 전, 8-a2 날처럼): 적재 규칙이 없으면 5~7단계를 건너뛰고 EC2·RDS만 켠다. 규칙 조회가 다른 이유(자격 증명 만료 등)로 실패하면 멈춘다
- **'없을 수 있는 것' 확인** (11-26 고침): `epl-collect-news`가 아직 없을 때 5단계에서 스크립트가 멈췄다(PowerShell 5.1이 `2>$null`로 돌린 aws 오류를 종료 오류로 바꿨다). 이제 함수·스택·규칙·비밀·S3 키가 있는지는 모두 `common.ps1`의 `Invoke-AwsLookup` 한 곳이 묻는다. '없음' 오류(ResourceNotFoundException, 404 등)만 '없음'으로 읽고, 자격 증명 만료·권한 없음 같은 다른 오류는 그 자리에서 멈춘다. 오류 문장은 첫 줄 200자이고 키처럼 보이는 값은 `***`로 가린다

## 3. 세션 종료

```powershell
.\infra\aws\session-end.ps1
```

적재·예측 예약 실행 끄기(둘 다 RDS가 필요하다, 1-g) → `epl-asg` 0대·인스턴스가 다 끝날 때까지 대기·`epl-asg-autostop` 지우기 → `epl-alb` 삭제·대기 → RDS 중지 → 예비 epl-web: 세션용 22·8080 규칙 지우기, 중지, 멈출 때까지 대기 → **남은 과금 리소스 확인**. 그다음 크레딧을 8절 표에 적고 End Lab을 누른다. 수집 예약 실행은 켜 둔다(세션이 꺼지면 EventBridge도 멈춘다, 11-01 실측). 8-b 스택이 없으면 ASG·ALB 단계는 건너뛴다.

RDS는 웹 서버가 다 끝난 **뒤에** 멈춘다(DB 없이 부팅하는 인스턴스가 생기지 않게).

**남은 과금 리소스 확인** (session-end 마지막 단계, 따로 돌릴 때는 `.\infra\aws\check-leftovers.ps1`). 하나라도 남으면 WARN과 지우는 명령을 출력하고 종료 코드 1이다. 손으로 볼 때는 아래 명령(읽기만)을 쓴다.

```powershell
aws elbv2 describe-load-balancers --query "LoadBalancers[].LoadBalancerName" --output text                # 비어야 함
aws cloudformation describe-stacks --stack-name epl-alb                                                    # 'does not exist'가 정상
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names epl-asg --query "AutoScalingGroups[].[DesiredCapacity,length(Instances)]" --output text   # 0 0
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,stopping,shutting-down --query "Reservations[].Instances[].[InstanceId,State.Name]" --output text   # 비어야 함
aws ec2 describe-network-interfaces --query "NetworkInterfaces[?Association.PublicIp!=null].[NetworkInterfaceId,InterfaceType,Attachment.InstanceId]" --output text   # 공인 IPv4 0
aws ec2 describe-addresses --query "Addresses[].PublicIp" --output text                                    # 탄력적 IP 0
aws ec2 describe-nat-gateways --filter Name=state,Values=pending,available --query "NatGateways[].NatGatewayId" --output text   # 0
aws ec2 describe-volumes --filters Name=status,Values=available --query "Volumes[].VolumeId" --output text   # 떠도는 EBS 0
aws rds describe-db-instances --db-instance-identifier epl-prematch-db --query "DBInstances[0].DBInstanceStatus" --output text   # stopping 또는 stopped
```

RDS 스토리지·S3·비밀처럼 꺼져 있어도 나가는 하루 고정비는 이 확인 대상이 아니다(8절).

app 스택을 배포하기 전(8-a2 날처럼)에는 적재 규칙이 없다. 그러면 첫 단계에서 'No loader rule ... skipped'를 출력하고 RDS·EC2 중지를 그대로 한다. 규칙 조회가 자격 증명 만료 같은 다른 오류로 실패하면 RDS를 멈추기 **전에** 멈춘다. 적재 규칙이 켜진 채 RDS만 꺼지지 않게 하려는 것이다. 그때는 `set-credentials.ps1` 뒤 다시 실행한다.

## 4. RDS 7일 자동 재시작 대비

RDS는 중지해도 7일 뒤 스스로 켜진다(켜진 동안 과금, 세션이 꺼져 있으면 아무도 끄지 않는다).

- 6일 안에 세션을 한 번 열어 2·3절을 하면 7일이 다시 시작된다. 중지한 날짜를 8절 메모에 적는다
- 5일 넘게 쉬면(시험 기간 등) 스냅숏을 남기고 지운다. 같은 이름으로 복원하면 엔드포인트가 같아 Lambda·EC2 설정을 바꾸지 않아도 된다

```powershell
aws rds modify-db-instance --db-instance-identifier epl-prematch-db --no-deletion-protection --apply-immediately
aws rds delete-db-instance --db-instance-identifier epl-prematch-db --final-db-snapshot-identifier epl-prematch-db-YYYYMMDD
# 다시 쓸 때 (콘솔 RDS → 스냅숏 → 복원도 같다). 서브넷 그룹·보안 그룹·파라미터 그룹은 epl-base 스택 리소스 이름으로
aws rds restore-db-instance-from-db-snapshot --db-instance-identifier epl-prematch-db --db-snapshot-identifier epl-prematch-db-YYYYMMDD --db-instance-class db.t3.micro --db-subnet-group-name <DbSubnetGroup> --vpc-security-group-ids <RdsSecurityGroupId> --db-parameter-group-name <DbParameterGroup> --no-publicly-accessible --deletion-protection
```

스택 밖에서 지우고 복원했으므로 그 뒤 `deploy-base.ps1`을 다시 돌리기 전에 스택과 실제 상태가 다르다는 점을 기억한다(드리프트). 8-a 안에서는 지우지 않는 것이 기본이다.

## 5. 알람이 울렸을 때

| 알람 | 뜻 | 먼저 볼 것 |
| --- | --- | --- |
| `epl-failed-runs` | 수집 실행이 실패했거나(`status` failed, 수집 함수가 ERROR 로그) 적재가 예외로 끝남(`load_batch` ERROR), 또는 Elo 기준선 계산이 실패함(`elo_baseline failed`, 같은 원인은 1시간에 한 번). collect-news는 성공한 피드 0개·공통 피드(BBC PL·Sky 11661) 둘 다 실패·시간 부족일 때와 키·모델 설정 오류일 때만 ERROR다(피드 일부 실패·429·503은 partial이라 울리지 않는다) | Logs Insights 저장 쿼리 `epl/errors`. Elo는 `collection_runs`의 `source = 'elo-baseline'` 행의 `error` |
| `epl-lambda-errors` | 우리 함수 8개(예측 배치가 있으면 9개) 중 하나가 예외·시간 초과로 끝남(그 `Errors`의 합, 11-18까지는 계정 전체였다). 수식 지표 10개 한도에 차서 그 뒤에 더한 함수는 `epl-lambda-errors-2` | 같은 쿼리, 함수별 `Errors` 지표. 예측 배치는 `Predict batch failed (...)` 줄(1-g 6). 예약이 RDS가 꺼진 시간에 돌았으면 session-end를 건너뛴 것이다 |
| 둘 다, 예측 배치에서 `ExportFailed` | `Predict batch failed (...): ExportFailed: export failed, saved the predictions only (...)` = export 단계만 실패(종료 코드·시간 초과·남은 시간 없음). 둘째 줄부터가 export의 원래 오류다. 마지막 줄이 `AssertionError: 2026: 새 구간 팀 [...] ≠ 직전 시즌에 없던 팀 [...]`(`in check_stints`, `in state`)이고 2026-12-11 이후면 팀원 수정(9f664e4) 전 `model/`로 만든 zip이다(1-g '해결된 위험'). session-start 6c 경고 끝에도 그 마지막 줄이 나온다 | 경기 예측은 저장·적재된다(`collection_runs`의 `model-batch` success). 레이팅·시뮬레이션·성적이 멈춘 날짜를 적는다. 그 `AssertionError`면 리포가 9f664e4를 담는지 보고 zip을 다시 만들어 올린다(1-g 1·5). 그 밖의 오류는 마지막 줄과 함께 팀원에게 알린다 |

**먼저 볼 것 순서**

1. `epl/errors` 쿼리로 어느 함수의 어떤 문장인지 본다. 적재는 `epl/load-batches`의 `failed`·`gaveUp`·`pendingLeft`
2. API-Football 남은 호출: `epl/api-football-quota` (`quota`의 `dayRemaining`)
3. DB 쪽(EC2 psql, `infra/ec2-deploy.md` ④의 접속):

```sql
-- 최근 실행
SELECT run_id, source, status, started_at, item_count, left(error, 200), details->>'key' AS key
FROM collection_runs ORDER BY run_id DESC LIMIT 20;
-- 15분 넘게 running으로 남은 행 (시간 초과·강제 종료)
SELECT run_id, source, started_at, details->>'key' AS key
FROM collection_runs WHERE status = 'running' AND started_at < now() - interval '15 minutes';
```

**자주 있는 경우**

- **적재가 포기한 원본**(`gaveUpKeys`): 원인(오류 문장)을 고친 뒤 하나씩 적재한다: `Invoke-Fn epl-load-to-rds '{"source": "<source>", "key": "<key>"}'`
- **오래된 running 행**: 그 key를 위처럼 다시 적재하면 새 행이 생긴다. 남은 running 행은 지우지 않고 둔다(freshness는 끝난 행만 본다)
- **API-Football 수집이 포기한 경기**(`fetchGaveUp` 등): lambdas/README '포기한 경기'의 복구 명령을 `Invoke-Fn epl-collect-match-stats '{"fixtureIds": [ID], "refetch": true}'`로
- **키 설정 오류**(`Missing required setting`·비밀 읽기 실패): 7절
- **수집 호출 실패**(`epl-failed-runs`, 예: FPL bootstrap-static 403. 11-18에 간헐적으로 났다): 그 함수의 ERROR 줄에 실패한 source와 오류 문장이 있다. 다음 예약 실행이 다시 받는다
  - 스냅숏 원본(fpl-bootstrap·fixtures, football-data, uk)은 실패하면 원본이 없어 collection_runs 행도 없다
  - collect-fpl은 fixtures만 성공해도 '최근 업데이트'가 새로 보이므로, bootstrap이 오래됐는지는 따로 본다

    ```powershell
    aws s3 ls s3://<BucketName>/raw/fpl-bootstrap/$((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd'))/
    ```

    ```sql
    SELECT max(finished_at) FROM collection_runs WHERE details->>'key' LIKE 'raw/fpl-bootstrap/%' AND status IN ('success', 'partial');
    ```

- **뉴스 (collect-news, 7-1)**: 피드는 서로 독립이라 일부만 실패하면 `partial`(알람 없음, WARNING)이고 나머지 피드 기사는 평소대로 들어간다. `failed`(알람)는 성공한 피드 0개, 공통 피드 둘 다 실패, 시간 부족일 때다. 어느 경우든 이유는 collection_runs `error`에 있다

    ```sql
    SELECT finished_at, status, left(error, 300) FROM collection_runs WHERE source = 'collect-news' ORDER BY run_id DESC LIMIT 5;
    ```

  - `failed feeds: sky-57 (6 runs)`: 그 피드가 6번 잇따라 실패했다. 하루 넘게 이어지면 주소가 바뀐 것이다 → 영훈 PC에서 `check_news_feeds.py feeds --only sky-57`로 보고 `feeds.json`을 고친다
  - `summaries stopped: rateLimited`·`overloaded`: Gemini 무료 한도·과부하. 할 일 없음(다음 실행이 이어서 요약하고 시도로 세지 않는다). 자주 나면 AI Studio 사용량을 보고 `NEWS_AI_*`를 낮춘다
  - `summaries deferred after server errors: N (HTTP 500 …)`: Gemini 5xx·시간 초과(한 번 다시 보낸 뒤 미룸, 시도로 세지 않는다). 할 일 없음. 묶음 3개가 잇따르면 `summaries stopped: callFailed`
  - `blocked batches, one by one next run: N`: 안전 필터 차단이나 같은 번호 두 번(인젝션일 수 있다). 다음 실행이 한 건씩 보내고, 한 건으로도 막히는 기사만 3번 뒤 포기한다(영어 제목만)
  - `summaries stopped: missingKey`·`auth`·`model`·`badRequest`(ERROR): 키·모델·요청 설정 문제. `missingKey`는 키가 없거나 공백·줄바꿈이 든 값(1-d 2), `badRequest`는 키 문제가 아닌 400(모델이 응답 스키마를 모르는 등). 1-d '대안'
  - WARNING `collect-news state: skipped …`: 최근 73시간 원본 중 모양이 틀린 것을 건너뛰었다(결과 `stateSkipped`). 읽지 못한 원본의 요청은 12번으로 센다. 원본을 손으로 고친 적이 없으면 원인을 본다
  - 공통 피드 둘 다 실패·성공 피드 0개: BBC·Sky가 함께 안 되면 대개 일시 장애다. 다음 :20 실행을 본다

- **적재 예약 실행이 RDS 중지 중에 돎**: 세션 종료 때 `session-end.ps1`을 빠뜨렸다. 적재 규칙을 끈다: `aws events disable-rule --name epl-load-to-rds`

**웹 서버 (8-b)**

- **대상이 정상이 되지 않음 / 교체가 반복됨**(ASG 활동 기록에 같은 이유로 종료·시작이 되풀이): 먼저 멈춘다 `aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --min-size 0 --desired-capacity 0`. 그다음 마지막 인스턴스의 부팅 로그를 본다: `aws ec2 get-console-output --instance-id <id> --latest --output text`
  - `epl-bootstrap ... FAILED: <단계>`: 실패한 단계가 적혀 있다(`download <키>`는 S3에서 지워짐 → `deploy-asg.ps1`, `sha256 mismatch`는 키와 바이트가 다름, `env file from epl/web-db`는 비밀 형식 → `deploy-asg.ps1 -UpdateDbSecret`, `dnf install`은 저장소 문제 → 잠시 뒤 다시)
  - `not ready after 300 s` + `epl-app:` 줄: 앱이 뜨지 않는다. DB 접속(RDS가 `available`인지, 비밀번호), Flyway 오류를 본다
  - 아무 줄도 없음: user data가 부트스트랩을 받지 못했다(버킷·키·sha256 파라미터)
- **RDS가 잠깐 안 됨**: 헬스 경로(`/actuator/health/readiness`)는 DB를 보지 않아 이미 뜬 인스턴스는 교체되지 않는다(API는 그동안 500). RDS가 돌아오면 저절로 낫는다
- **배포가 되돌려짐**(`deploy-asg.ps1`이 `rolled back`): 인스턴스는 옛 버전 그대로다. 새 인스턴스 부팅 로그(위)로 원인을 보고 고친 jar로 다시 배포한다
- **세션을 끄지 않고 Lab이 끝남**: 다음 세션 `session-start.ps1 -Web asg`가 `epl-alb`가 남았다고 경고하고 그대로 쓴다. 그동안 ALB 시간 과금이 나갔으니(하루 ≈ $0.78) 8절 메모에 적는다

## 6. 실패 연습 (API-Football 호출 0회)

8-a 완성 기준 '일부러 실패시킨 실행 1회가 알람과 collection_runs에 드러남'. 연습마다 알람이 `ALARM`이 됐다가 5분 뒤 `OK`로 돌아오는지 본다.

1. **예외 → `epl-lambda-errors`**: `Invoke-Fn epl-collect-football-data '{"season": "abc"}'` (호출 전에 event 오류로 끝난다)
2. **수집 실패 → collection_runs와 `epl-failed-runs`**: collect_fpl_history의 제한 시간을 잠시 80초로 줄이고 전 라운드를 받게 한다. 첫 호출 몇 번 뒤 시간이 모자라 멈추고(`overTime`) 받은 것만 저장한 원본이 `run.status` failed가 된다

```powershell
aws lambda update-function-configuration --function-name epl-collect-fpl-history --timeout 80
(Invoke-Fn epl-collect-fpl-history '{"rounds": "all"}').Body.status      # failed
(Invoke-Fn epl-load-to-rds '{"mode": "pending", "days": 1}').Body        # collectorFailed 1 또는 partial
aws lambda update-function-configuration --function-name epl-collect-fpl-history --timeout 600
```

collection_runs의 `collect-fpl-history` 행이 `partial`(받은 라운드는 넣음) 또는 `failed`이고 `error`에 `over time`이 있어야 한다. 마지막 줄로 제한 시간을 꼭 되돌린다(다음 `deploy-app.ps1`도 600으로 되돌린다).

## 7. API 키를 환경변수로 돌아가기

LabRole 시뮬레이션은 `secretsmanager:GetSecretValue`를 allowed로 보였지만 실제 실행에서 막힐 수 있다. 수집 함수 로그에 `Could not read SECRET_ID` 같은 ConfigError가 나오면:

```powershell
.\infra\aws\deploy-app.ps1 -ApiKeySource env
```

리포 루트 `.env`의 `FOOTBALL_DATA_TOKEN`·`APIFOOTBALL_KEY`·`GEMINI_API_KEY`(7-1)를 NoEcho 파라미터로 넘겨 환경변수로 넣는다. `aws lambda update-function-configuration --environment`는 쓰지 않는다(키가 셸 기록에 남고 다른 변수를 통째로 덮어쓴다). 이때는 Lambda 콘솔 구성 화면에 키가 보이므로 그 화면을 캡처하지 않는다. 돌아오려면 `-ApiKeySource secrets`로 다시 배포한다.

## 8. 크레딧 기록

출발점: 11-16 Learner Lab 화면 기준 **$0.4**. 화면 반영이 8~12시간 늦으므로 **다음 세션을 시작할 때** 앞 세션까지의 값으로 판정한다.

- 8-a 사용액 = 화면 누적 − 0.4
- 예상 = 0.15 × 세션 수 + 하루 고정비 × 경과 일수
  - 세션 4시간 ≈ $0.15: RDS t3.micro 0.072 + EC2 t3.micro 0.042 + 공인 IPv4 0.02 + 나머지
  - 하루 고정비 ≈ $0.13: RDS gp3 20GB 0.077 + EBS 0.021 + 비밀 0.013 + 알람·지표 0.017
  - `epl-lambda-errors`를 7개 지표 수식으로 바꾼 app 스택을 재배포한 날부터는 **$0.15**다. 수식 알람은 지표마다 $0.10/월이라 +$0.02/일
  - 경과 일수는 `epl-base`를 배포한 날(11-17)부터 센다
- 차이 = 사용액 − 예상

| 판정 | 조건 | 할 일 |
| --- | --- | --- |
| 정상 | 사용액 ≤ 예상 × 1.5 | 기록 |
| 기록만 | 사용액 > 예상 × 1.5 이지만 차이 < $0.3 | 기록하고 메모에 '초과(소액)' |
| 멈춤 | 사용액 > 예상 × 1.5 이고 차이 ≥ $0.3 | `session-end.ps1`로 멈추고 원인 확인(콘솔 Billing의 서비스별 금액, 5절) |

8-a 전체 목표는 $5 이하(제안값).

**8-b** (11-25 기준 화면 누적 $2.1, 상한은 8-b가 더하는 몫 $7: ALB·ASG 인스턴스·k6. 하루 고정비는 위 계산 그대로)

| 묶음 | 8-b 몫 |
| --- | --- |
| asg 세션 4시간, 최소 1 | $0.23 (ALB 0.09 + ALB 공인 IPv4 2개 0.04 + 인스턴스·공인 IP·EBS·상세 모니터링 0.077 + 대시보드 0.016). 최소 2면 $0.30 |
| k6 시연 1회 | ≈ $0.14 (추가 2대·교체 1대, t3 초과 크레딧, 전송, LCU) |
| 비밀 `epl/web-db` | $0.013/일 |
| 8-b 전체 예상 (11-28~12-14) | ≈ $5.6 (asg 세션 18 + k6 8회 + 비밀 18일) |

- 8-b 예상 = 0.23 × asg 세션 수(최소 2면 0.30) + 0.14 × k6 횟수 + 0.013 × 일수 (11-25부터)
- 8-b 실제 = (화면 누적 − 2.1) − 기존 몫. 기존 몫 = 하루 고정비 0.15 × 일수 + 0.15 × ec2 세션 수 + 0.09 × asg 세션 수(asg 세션은 epl-web 대신 ASG라 RDS·나머지만)
- **멈춤**: 8-b 실제가 예상보다 **$3 넘게** 많으면 `session-end.ps1`로 멈추고 보고한다(intent). 원인은 콘솔 Billing의 서비스별 금액(ELB·EC2-Other·CloudWatch)
- 8-b 실제 누적이 $6을 넘으면 k6 횟수를 줄인다
- ALB는 시간 단위 올림이다. 세션 안에서 `epl-alb`를 지우고 다시 만들면 그 시간은 두 번 낸다

| 날짜 | 세션(모드) | k6 | 화면 누적 | 8-b 예상 누적 | 8-b 실제 | 차이 | 판정 | 메모 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 11-25 | – | – | $2.1 | $0.00 | – | – | 출발점 | 3절 확인 명령(CloudShell) |
| 11-26 | asg | 1 | $2.5 | – | – | – | – | Learner Lab 화면 값만 적었다(예상·실제·판정은 다음 세션 시작 때). 화면 반영이 8~12시간 늦어 11-26 밤 세션이 덜 들어갔을 수 있다 |

| 날짜 | 세션 시작–끝 | 화면 누적 | 8-a 사용액 | 세션 수 | 경과 일수 | 예상 | 차이 | 비율 | 판정 | 메모 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 11-16 | – | $0.4 | $0.0 | 0 | 0 | $0.00 | – | – | 출발점 | 0번 확인(CloudShell) |
| 11-17 | 오후(8-a2) 시작 때 | $0.5 | $0.1 | 0 | 0 | $0.00 | +$0.10 | – | 기록만(소액) | 초과(소액). epl-base 배포일 |
| 11-18 | 오후(8-a3 2차) 시작 때 | $0.7 | $0.3 | 3 | 1 | $0.58 | −$0.28 | 0.52 | 정상 | 세션 3번: 11-17 오후, 11-18 00시(8-a3 1차), 11-18 오전(RDS 7일 기한용으로 짧게). 반영이 8~12시간 늦어 00시·오전 세션이 덜 들어갔을 수 있어 차이가 음수 쪽으로 기운다 |
| 11-20 | – | $1.0 | $0.6 | – | – | – | – | – | – | Learner Lab 화면 값만(세션 수·예상·판정은 영훈이 채운다) |
| 11-23 | – | $1.5 | $1.1 | – | – | – | – | – | – | 화면 값만 |
| 11-25 | – | $2.1 | $1.7 | – | – | – | – | – | – | 화면 값만. 여기부터 8-b 표가 출발점으로 쓴다 |

## 9. 다시 만들기·전부 지우기

- 다시 만들기: 1절 3~9를 그대로 한다. 버킷은 `Retain`이라 스택을 지워도 남고, 같은 이름으로 다시 만들려면 먼저 버킷을 비우고 지워야 한다. 8-b는 1-c 3부터
- 8-b만 접을 때: `session-end.ps1`(epl-alb 삭제, ASG 0대) → `aws cloudformation delete-stack --stack-name epl-asg`(보안 그룹·대상 그룹·Launch Template·ASG, RDS 보안 그룹의 규칙 하나도 함께 지워진다) → 비밀 `epl/web-db`는 필요 없으면 콘솔에서 지운다(삭제 대기 기간이 있다). 예비 epl-web은 그대로다
- 전부 지우기(8-a를 접을 때): 위 8-b부터 → `aws cloudformation delete-stack --stack-name epl-app` → RDS 삭제 방지 끄기(4절 첫 줄) → `aws cloudformation delete-stack --stack-name epl-base`(RDS는 `Snapshot` 정책이라 최종 스냅숏이 남는다) → 남은 스냅숏·버킷·`epl/api-keys` 비밀은 필요 없으면 콘솔에서 지운다(지우기 전에 무엇을 지우는지 한 번 더 본다)

## 10. 웹 배포와 마이그레이션 (8-b, `deploy-asg.ps1`)

```powershell
.\infra\aws\deploy-asg.ps1                      # 새 jar (bootJar 포함) → 교체
.\infra\aws\deploy-asg.ps1 -SkipBuild           # 이미 만든 backend\build\libs\app.jar
.\infra\aws\deploy-asg.ps1 -JarKey artifacts/web/app-<sha12>.jar   # 되돌리기 (S3에 남은 jar, 30일)
.\infra\aws\deploy-asg.ps1 -InstanceType t3.small                  # 설정만 바꿔도 새 Launch Template 버전 → 교체
.\infra\aws\deploy-asg.ps1 -SkipBuild -ReplaceInstances            # 같은 버전이어도 모두 교체 (무중단 시험, -UpdateDbSecret 뒤)
```

1. 지금 스택 값을 읽는다. 스택이 `UPDATE_ROLLBACK_FAILED`면 복구 명령을 출력하고 멈춘다(아래)
   - 앞 배포가 **끊긴 흔적**(`data/deploy-asg-state.json`, 또는 축소 보호가 걸린 인스턴스)이 있으면 먼저 되돌린다(`Restore-AsgDeploy`, 아래 표 '중간에 끊김')
   - **바꾸기 전 검사** (`Assert-AsgDeployReady`). 인스턴스가 있을 때 하나라도 어긋나면 비밀·업로드·스택을 건드리기 전에 멈춘다(종료 코드 1)
     - `epl-alb`가 있다(교체가 대상 그룹 헬스를 본다)
     - `epl-asg-autostop`이 배포 상한(스택 15분 + `-TimeoutMinutes` 30분 + 5분) 안에 걸리지 않는다
     - rolling이면 축소 보호(`autoscaling:SetInstanceProtection`)가 허용된다. 그룹에 없는 인스턴스 id로 물어서 바뀌는 것은 없다
     - rolling이면 지금 대수 + 1이 최대(3)를 넘지 않는다
2. 비밀 `epl/web-db`(없으면 만든다). jar·부트스트랩·서비스 파일·CA 묶음을 `artifacts/web/<이름>-<sha12>`로 올린다(같은 바이트면 건너뜀). jar 옆 `app-<sha12>.json`에 커밋·마이그레이션 목록
3. **마이그레이션 검사**: 새 jar에 지금 jar에 없는 `V*.sql`이 있으면 멈춘다(아래)
4. **스택 갱신**: 시작 템플릿 새 버전을 만들고 ASG가 그 버전을 쓰게 한다. CloudFormation은 인스턴스를 교체하지 않는다(11-26: Learner Lab이 `StartInstanceRefresh`를 막아 instance refresh를 뺐다). 15분이 넘으면 취소(되돌림). 실패하면 대수와 ASG의 시작 템플릿 버전을 배포 전으로 되돌린다(롤백은 MinSize를 템플릿의 0으로 되돌릴 수 있고, `UPDATE_ROLLBACK_FAILED`는 ASG를 새 버전에 남길 수 있다)
5. **버전 맞추기**: ASG가 가리키는 버전이 스택 출력 `LaunchTemplateVersion`과 다르면 맞춘다(11-26처럼 롤백을 건너뛴 뒤 어긋난 것도 여기서 고친다). 대수를 배포 전으로 되돌리는 것은 `-Strategy recreate` 뒤에만 한다(rolling 중에 일어난 확장은 그대로 둔다)
6. **교체** (`common.ps1`의 `Invoke-AsgReplacement`). 옛 인스턴스마다 한 라운드:
   - 서비스 중인 인스턴스(옛 것, 앞 라운드의 새 것)에 **축소 보호**를 건다 → 최소·원하는 대수를 하나 올린다. 보호된 인스턴스는 축소 알람이나 원하는 대수 감소로 지워지지 않는다(헬스 교체만 예외). 그래서 종료 정책(OldestLaunchTemplate)을 어떻게 읽든 ASG가 고를 수 있는 것은 보호가 없는 인스턴스뿐이다
   - 새 인스턴스가 **대상 그룹에서 15초 간격 2번 연속 healthy**가 될 때까지 기다린다. 최대 9분이다. ASG 헬스 유예(600초)보다 짧아서 기다리는 동안 헬스 교체가 끼지 않는다. scaling activity가 Failed면 바로 실패
   - 새 것을 보호하고 옛 것 하나만 보호를 푼다(대상 그룹에서 healthy가 아닌 옛 것 → 인스턴스가 많은 AZ → id 순). 최소를 원래대로, 원하는 대수를 지금 값 −1로 한 번에 바꾼다. ASG가 지울 수 있는 것은 그 옛 것 하나뿐이다. 대상 그룹에서 빼고 등록 해제 30초 동안 하던 요청을 끝낸 뒤 종료한다. 대상 그룹·ASG에서 사라질 때까지 기다린다(최대 5분, 전체 상한 안)
   - 최소도 올리는 이유: 부하가 낮으면 축소 알람이 이미 ALARM이라 1분마다 대수를 되돌리려 한다. 최소가 올라가 있으면 새 것이 부팅하는 동안 대수가 그대로다
   - `terminate-instance-in-auto-scaling-group`은 쓰지 않는다. 쓰는 것은 `update-auto-scaling-group`, `set-instance-protection`, 읽기 호출뿐이다
   - 걸리는 시간: 1대 7~8분, 2대 13~15분. 전체 상한은 `-TimeoutMinutes`(30)
   - 끝나면(성공·실패 모두) 보호를 풀고 최소를 되돌린다. 예외는 아래 표 '중간에 끊김 — 새 것이 healthy가 되기 전'
7. 끝나면 정상 대상 수(그때의 원하는 대수)·버전·ALB readiness를 확인한다

| 경우 | 동작 |
| --- | --- |
| 새 인스턴스가 healthy가 안 됨(시간 초과·시작 실패) | 보호된(서비스 중인) 인스턴스는 그대로 둔다. 원하는 대수를 보호된 대수로 되돌리면 ASG가 보호가 없는 것만 지운다: 이번 라운드의 새 것, 헬스 교체로 생긴 것. 이번 배포에서 새 버전이 한 번도 healthy가 안 됐으면 ASG를 옛 버전으로 되돌린다. 종료 코드 1. 원인은 `aws ec2 get-console-output --instance-id <id> --latest --output text` |
| 지금 대수가 최대(3) | 부하 중이라는 뜻이다. 1단계에서 멈춘다(스택도 바꾸기 전, 종료 코드 1). 교체 도중 최대가 되면 다음 라운드를 시작하지 않고 멈춘다(새 버전이 한 번도 healthy가 안 됐으면 옛 버전으로 되돌린다). 축소된 뒤 다시 |
| 교체 중 확장·축소 | 라운드마다 상태를 다시 읽는다. 확장은 그대로 두고, 옛 것을 지울 때 원하는 대수를 그때 값에서 하나 줄인다. 보호 때문에 미뤄진 축소는 보호가 풀린 뒤에 일어난다 |
| 0대(세션 밖) | 스택 갱신·버전 맞추기만 하고 끝난다. 다음 `session-start.ps1 -Web asg`가 새 버전으로 띄운다. `epl-alb`·보호 권한이 없어도 된다 |
| 축소 보호 권한 없음 | 1단계에서 멈춘다(아무것도 바꾸지 않는다, 종료 코드 1). 그 세션에서는 0대일 때(세션 밖) 배포하거나 `-Strategy recreate`(0대로 내렸다 올림, 3~5분 끊김) |
| 중간에 끊김 — 새 것이 healthy가 되기 전 (Ctrl+C, 네트워크, 자격 증명 만료, 창 닫음) | 최소는 올린 채, 서비스 중인 인스턴스는 보호된 채 둔다. 그래서 축소 알람이 옛 것을 지울 수 없다. `data/deploy-asg-state.json`(커밋 안 함)에 배포 전 최소와 되돌릴 버전이 남는다. 되돌리기: `. .\infra\aws\common.ps1; Restore-AsgDeploy`, 또는 `deploy-asg.ps1`을 다시 실행한다(그것부터 한다). 보호가 없는 새 것을 지우고 → 보호를 풀고 → 최소·버전을 되돌린다. 파일의 '올린 최소'가 지금 최소와 다르거나 12시간이 지났으면 최소·버전은 그대로 두고 경고한다 |
| 중간에 끊김 — 새 것이 healthy가 된 뒤 | 보호를 풀고 최소를 되돌린다. 같은 명령을 다시 실행하면 남은 옛 것만 교체한다 |
| 보호가 남은 채 세션 끝·시작 | 보호된 인스턴스는 원하는 대수를 0으로 해도 남는다. 그래서 `session-end.ps1`·`session-start.ps1`이 먼저 보호를 푼다(보호된 것이 없으면 아무것도 부르지 않는다). 못 풀면 `!!!` 경고와 손으로 칠 `aws autoscaling set-instance-protection ... --no-protected-from-scale-in`을 출력하고 계속한다 |
| `epl-asg-autostop`이 배포 시간 안 | 1단계에서 멈춘다. 라운드마다 다시 보고, 라운드가 끝나기 전에 걸리면 그 라운드를 시작하지 않는다. 먼저 `. .\infra\aws\common.ps1; Set-AsgAutoStop <분>` |

부하 시연 중에는 배포하지 않는다.

**한계**: 교체하는 1~3분 동안은 옛 서버와 새 서버가 함께 응답한다. 새 화면(index.html)이 옛 서버에 없는 JS 파일을 부르면 흰 화면이 날 수 있다. 새로고침하면 된다. 대상 그룹 stickiness는 쓰지 않는다(11-26 영훈 결정). k6는 API만 불러 이 경우를 세지 않는다.

**무중단 시험** (1-c 4, 다음 세션). 화면에서 바뀐 것이 없어도 된다.

```powershell
.\backend\gradlew.bat -p backend bootJar
k6 run -e BASE_URL=http://<ALB> -e PROFILE=demo -e PEAK=1 -e HOLD=12 infra/loadtest/demo.js   # 다른 창. PEAK 1 = 대상당 약 420회/분(확장 기준 600 밑)
.\infra\aws\deploy-asg.ps1 -SkipBuild -ReplaceInstances    # k6 '유지' 구간에 시작
```

k6 끝의 `http_req_failed`가 0%면 '끊기지 않음'(완성 기준)이다. 아니면 실패한 시각과 그때의 교체 단계(스크립트 출력)를 적는다.

**권한 확인** (배포 세션의 첫 단계에서 한 번. 바뀌는 것 없음. 결과는 1-c 표에 적는다)

```powershell
$role = (aws sts get-caller-identity --query Arn --output text) -replace '^arn:aws:sts::(\d{12}):assumed-role/([^/]+)/.*$', 'arn:aws:iam::$1:role/$2'
aws iam simulate-principal-policy --policy-source-arn $role --action-names autoscaling:StartInstanceRefresh autoscaling:UpdateAutoScalingGroup autoscaling:SetInstanceProtection autoscaling:DetachInstances autoscaling:TerminateInstanceInAutoScalingGroup autoscaling:DescribeScalingActivities autoscaling:DescribeScheduledActions elasticloadbalancing:DescribeTargetHealth ec2:CreateLaunchTemplateVersion ec2:DescribeLaunchTemplateVersions cloudformation:UpdateStack cloudformation:ContinueUpdateRollback cloudformation:DetectStackDrift --query "EvaluationResults[].[EvalActionName,EvalDecision]" --output text
```

- `StartInstanceRefresh`가 deny로 나와야 이 시뮬레이션을 믿는다(11-26에 실제로 막혔다)
- allowed로 나오거나 `simulate-principal-policy`가 막히면 아래처럼 직접 부른다. 그룹에 없는 인스턴스 id(`i-0000000000000000f`)와 없는 그룹 이름이라 바뀌는 것이 없다. `epl-asg`가 있어야 한다(0대여도 된다)

```powershell
aws autoscaling set-instance-protection --auto-scaling-group-name epl-asg --instance-ids i-0000000000000000f --protected-from-scale-in
aws autoscaling detach-instances --auto-scaling-group-name epl-asg --instance-ids i-0000000000000000f --should-decrement-desired-capacity
aws autoscaling terminate-instance-in-auto-scaling-group --instance-id i-0000000000000000f --should-decrement-desired-capacity
aws autoscaling start-instance-refresh --auto-scaling-group-name epl-probe-none     # 기대: AccessDenied (교정용)
# 권한 있음: ValidationError(그 인스턴스가 그룹에 없음 / 그룹이 없음)   권한 없음: AccessDenied
```

- 교체에 꼭 필요한 새 권한은 `SetInstanceProtection` 하나다. `deploy-asg.ps1` 1단계도 같은 방법으로 묻고, 없으면 멈춘다
- `DetachInstances`·`TerminateInstanceInAutoScalingGroup`은 지금 코드가 쓰지 않는다. 기록만 한다

**선택 실험: 종료 정책 해석** (안 해도 된다. 교체는 축소 보호를 쓰므로 이 결과에 기대지 않는다)

11-27 리뷰: `OldestLaunchTemplate`가 '현재 버전이 아닌 것 먼저'인지, AWS 문서 문구('noncurrent launch template first, followed by the oldest version of the current launch template')대로 '같은 템플릿이면 가장 오래된 버전 먼저'인지 실측하지 않았다. 부하가 없는 세션에서, 인스턴스 1대가 지워져도 되는 때만 한다.

1. ASG가 옛 버전 v<N>으로 1대일 때, 그룹을 새 버전으로 바꾸고 1대를 더 띄운다: `aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --launch-template "LaunchTemplateName=epl-asg,Version=<N+1>" --min-size 2 --desired-capacity 2`. 두 대가 healthy가 될 때까지 기다린다
2. 그룹을 옛 버전으로 되돌리고 한 대를 줄인다: `aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --launch-template "LaunchTemplateName=epl-asg,Version=<N>" --min-size 1 --desired-capacity 1`
3. 남은 인스턴스의 버전을 본다(`describe-auto-scaling-groups`의 `Instances[].LaunchTemplate.Version`). v<N>이 남으면 '현재 버전이 아닌 것 먼저', v<N+1>이 남으면 '가장 오래된 버전 먼저'다. 1-c 표에 적고, 그룹을 스택 출력 버전으로 되돌린다(다음 `deploy-asg.ps1`의 5가 해도 된다)

**스택 기록과 실제 ASG 확인** (11-26 `--resources-to-skip AutoScalingGroup` 뒤 첫 배포 전. 읽기·감지만)

```powershell
aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].[StackStatus,LastUpdatedTime]" --output text
aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].Outputs[?OutputKey=='LaunchTemplateVersion'].OutputValue" --output text
aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].Parameters[?ParameterKey=='JarKey'].ParameterValue" --output text
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names epl-asg --query "AutoScalingGroups[0].[LaunchTemplate.LaunchTemplateName,LaunchTemplate.Version,MinSize,MaxSize,DesiredCapacity,length(Instances)]" --output text
aws ec2 describe-launch-template-versions --launch-template-name epl-asg --query "LaunchTemplateVersions[].[VersionNumber,DefaultVersion,CreateTime]" --output text
foreach ($v in (aws ec2 describe-launch-template-versions --launch-template-name epl-asg --query "LaunchTemplateVersions[].VersionNumber" --output text) -split '\s+') { $ud = aws ec2 describe-launch-template-versions --launch-template-name epl-asg --versions $v --query "LaunchTemplateVersions[0].LaunchTemplateData.UserData" --output text; "$v " + (([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($ud)) -split "`n" | Where-Object { $_ -match 'jar-key' }) -join ' ').Trim() }
aws cloudformation describe-stack-events --stack-name epl-asg --max-items 40 --query "StackEvents[].[Timestamp,LogicalResourceId,ResourceStatus]" --output text
$d = aws cloudformation detect-stack-drift --stack-name epl-asg --query StackDriftDetectionId --output text
aws cloudformation describe-stack-drift-detection-status --stack-drift-detection-id $d --query "[DetectionStatus,StackDriftStatus]" --output text
aws cloudformation describe-stack-resource-drifts --stack-name epl-asg --stack-resource-drift-status-filters MODIFIED DELETED --query "StackResourceDrifts[].[LogicalResourceId,StackResourceDriftStatus]" --output text
```

- user data에는 비밀이 없다(버킷·키·sha·비밀 이름만)
- 드리프트 감지 상태가 `DETECTION_COMPLETE`가 될 때까지 30초쯤 뒤 다시 본다. 감지가 AccessDenied면 건너뛴다(위 명령으로 충분하다)
- 스택 이벤트에 11-26 `LaunchTemplate UPDATE_COMPLETE`가 있으면 시작 템플릿 새 버전 권한은 있다

| 결과 | 뜻 | 할 일 |
| --- | --- | --- |
| ASG 버전 = 스택 출력 버전, 그 버전의 jar = 스택 `JarKey` | 맞음 | 없음 |
| ASG 버전 ≠ 스택 출력 버전 | 11-26 업데이트가 ASG를 새 버전으로 바꾼 뒤 롤백이 건너뛰어졌다 | 다음 `deploy-asg.ps1`의 버전 맞추기(5)가 고친다. 그 전에 `session-start.ps1 -Web asg`를 하면 먼저 `aws autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --launch-template "LaunchTemplateName=epl-asg,Version=<스택 출력 버전>"` |
| 스택 출력 버전의 jar ≠ 스택 `JarKey` | 스택 기록 자체가 어긋났다 | 배포하지 말고 결과를 Claude에게 보낸다 |

**스택이 `UPDATE_ROLLBACK_FAILED`일 때** (11-26에 한 번)

1. 이유를 본다: `aws cloudformation describe-stack-events --stack-name epl-asg --max-items 20 --query "StackEvents[].[Timestamp,LogicalResourceId,ResourceStatus,ResourceStatusReason]" --output text`
2. 롤백을 끝낸다. ASG만 건너뛰고, 인스턴스는 그대로라 사이트는 계속 열려 있다: `aws cloudformation continue-update-rollback --stack-name epl-asg --resources-to-skip AutoScalingGroup`
3. 몇 분 뒤 `aws cloudformation describe-stacks --stack-name epl-asg --query "Stacks[0].StackStatus" --output text`가 `UPDATE_ROLLBACK_COMPLETE`
4. 위 '스택 기록과 실제 ASG 확인'을 하고 다시 `deploy-asg.ps1`

instance refresh를 뺀 뒤 롤백이 실패할 수 있는 곳은 하나다. 11-26 뒤 **첫** 배포의 롤백은 스택에 기록된 옛 템플릿(refresh 정책 있음)을 쓴다(AWS 문서 기준, 실측 아님). 그 업데이트가 실패하면 위 절차로 빠져나온다. 한 번 성공한 뒤로는 롤백도 버전만 되돌린다.

**여러 대와 Flyway**

- 새 인스턴스 여러 대가 동시에 떠도 안전하다: Flyway(12.4)가 PostgreSQL advisory 잠금으로 한 대만 적용한다(`FlywayConcurrentMigrateTests`). 긴 마이그레이션을 기다리던 인스턴스는 약 50초 뒤 실패·종료하고 systemd가 다시 띄운다
- 위험은 **섞인 버전**이다. 교체·되돌림 동안 옛 jar가 새 스키마에서 돈다. 옛 코드가 읽는 열을 지우거나 이름을 바꾸면 그동안 오류가 나고(되돌림 때는 `ddl-auto=validate`로 시작도 못 한다), 기본값 없는 NOT NULL 열은 옛 코드의 INSERT를 깬다. 그래서 **expand/contract**로만 한다

| 마이그레이션 | 하는 법 |
| --- | --- |
| 추가만 (열·표·인덱스 추가, 기본값 있는 열) | `deploy-asg.ps1 -AllowMigration`. 첫 새 인스턴스가 적용한다 |
| 이름 바꾸기·지우기 | 두 번에 나눈다: ① 새 열 추가 + 둘 다 쓰는 코드 → ② 다음 배포에서 옛 열 정리. 한 번에 해야 하면 `-AllowMigration -Strategy recreate`(0대로 내렸다 올림, 3~5분 끊김, 시작·끝 시각을 출력) |

순서: 경기일·부하 시연과 겹치지 않게 → Lambda 계약이 바뀌면 적재 예약을 먼저 끈다(1-b 2) → `deploy-asg.ps1 -AllowMigration` → 버전 확인(SSM으로 인스턴스에서 `journalctl -u epl-app | grep -i migrat` 또는 `infra/ec2-deploy.md` ④의 psql. SSM이 안 되면 예비 epl-web을 켜서 psql. 그 전에 epl-web의 jar도 ec2-deploy.md ③으로 맞춘다: 옛 jar는 새 스키마에서 시작하지 못할 수 있다) → `deploy-app.ps1`(1-a '백엔드 먼저') → 적재 예약 켜기.

## 11. 시연 (8-b: scale-out → self-healing → scale-in)

**준비** (녹화 전, 20~25분): k6 설치 `winget install --id GrafanaLabs.k6 -e` (한 번) → `set-credentials.ps1` → `session-start.ps1 -Web asg` (녹화·발표 날은 `-MinSize 2`) → 대시보드 `epl-demo`(session-start가 주소 출력)와 사이트를 연다. 대시보드 시간 범위는 1시간, 자동 새로 고침 10초.

**순서와 예상 시간** (대상 추적 알람은 기준 초과 3분, 미만 15분 기준. 첫 예행에서 `aws cloudwatch describe-alarms --alarm-name-prefix TargetTracking-epl-asg --query "MetricAlarms[].[AlarmName,EvaluationPeriods,Period,Threshold]" --output text`로 실제 값을 읽고 고친다)

| 시각 | 단계 | 예상 |
| --- | --- | --- |
| 0:00 | 구성 설명: ALB → 대상 1대 정상 → ASG 1/1/3. ALB 주소로 사이트 | 2분 |
| 0:02 | `k6 run -e BASE_URL=http://<ALB> -e PROFILE=demo --summary-export data/loadtest/<날짜>.json infra/loadtest/demo.js` (평소 2분 → 폭주 1분) | 3분 |
| ~0:08 | **scale-out**: 대상당 요청이 3분 연속 600 초과 → 알람 → 원하는 3 (콘솔 ASG 활동 기록) | 3분 |
| ~0:12 | 새 2대 정상 → 정상 대상 3, 인스턴스별 CPU가 나뉘고 p95가 내려간다 | 3~4분 |
| ~0:13 | **강제 종료**: `aws ec2 terminate-instances --instance-ids <epl-asg 인스턴스 하나>` → ALB가 빼고 나머지 2대가 받는다 | 1분 |
| ~0:17 | **self-healing**: ASG가 새 인스턴스를 띄워 다시 3대 | 3~4분 |
| ~0:20 | k6 끝, 요약 | 1분 |
| ~0:36 | **scale-in**: 15분 동안 기준의 90% 아래 → 알람 → 1대씩 줄어 최소 대수 | 15~17분 |
| 끝 | `session-end.ps1` + 남은 과금 리소스 확인 | 5~8분 |

강제 종료할 인스턴스: `aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names epl-asg --query "AutoScalingGroups[0].Instances[].[InstanceId,AvailabilityZone,HealthStatus]" --output text`. **epl-asg 인스턴스만** 끈다(예비 epl-web이 아닌지 이름 태그 `epl-asg`로 확인).

- k6 `PEAK`·`HOLD`와 확장 기준(600/분, `alb.yaml`의 `RequestsPerTarget`)은 첫 예행에서 맞춘다. RDS CPU가 80%를 넘으면 웹을 늘려도 빨라지지 않으므로 `PEAK`를 낮춘다
- 녹화 원본은 약 40분, 편집본 5분 안팎. scale-in 15분은 앞뒤만 남긴다
- 쓰기(C2 예측 제출): `-e C2_RATE=0.2`를 더한다(1-f 배포 뒤). 라인업을 본 사용자 5명 중 1명꼴로 이번 라운드 주요 매치 하나에 50P를 예측한다(`infra/loadtest/c2.js`). setup이 부하 테스트 프로필 `k6-<실행 3자>-<번호>` 20개(`-e C2_PROFILES`)를 만들어 VU들이 나눠 쓰고(같은 토큰 동시 저장 = 동시성 장면), teardown이 프로필마다 '잔액 ≥ 0, 잔액 + 진행 중 = 1000'을 확인한 뒤(`c2: wallets consistent n/n` 출력) 지운다. 프로필 만들기는 IP당 분당 30번이라 풀은 20 안팎으로 둔다
  - 이 프로필은 `load_test`로 표시돼 랭킹·참여자 수에 안 들어간다. 실제 사용자는 `k6-` 닉네임을 만들 수 없다
  - 열린 경기(킥오프 10분 넘게 남은 주요 매치)가 없으면 예측은 보내지 않고 `c2_no_open_match`만 센다
  - k6가 중간에 끊겨 teardown이 못 돌았으면 남은 부하 프로필을 지운다(1-f 4처럼 SSM 인스턴스에서 psql): `SELECT count(*) FROM game_profiles WHERE load_test;` → `DELETE FROM game_profiles WHERE load_test;`(세션·거래 내역·예측은 연쇄 삭제)

**기록** (완성 기준: 시각과 대수)

| 날짜 | 단계 | 시각 (KST) | 대수 (원하는/정상) | p95 | 메모 |
| --- | --- | --- | --- | --- | --- |
| 11-26 | k6 시작 | – | 1/1 | | 첫 예행(`PROFILE=demo`) |
| 11-26 | scale-out 알람 | 약 21:50 | 3/1 | | 목표 추적 확장 1→3 |
| 11-26 | 3대 정상 | 21:51 | 3/3 | | 기록은 '3대 21:51' |
| 11-26 | 강제 종료 | 21:57 | 3/2 | | `aws ec2 terminate-instances`로 1대 |
| 11-26 | 교체 정상 | 21:58 | 3/3 | | self-healing |
| 11-26 | k6 끝 | – | 3/3 | 437 ms | 요청 25,671, 실패 0.73%(임계 1% 안. 실패가 언제 났는지는 보지 않았다) |
| 11-26 | scale-in 끝 | 22:14~22:19 사이 | 1/1 | | 축소 3→1 |

다음 시연(녹화·발표)은 같은 단계로 줄을 더한다. 대수 칸은 단계의 예상값이고 11-26에 대수를 따로 적지 않은 칸도 그 값을 썼다.
