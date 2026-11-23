# 8-a 운영 런북 (Learner Lab)

수집 6개 + 적재 1개 Lambda, S3, RDS, 백엔드 EC2를 Learner Lab에서 돌리는 절차다. Claude Code는 AWS를 부르지 않는다. 아래 명령은 영훈이 로컬 PowerShell(리포 루트)이나 EC2에서 실행한다. 비밀번호·API 키는 화면·로그·커밋에 남기지 않는다.

| 스크립트 | 하는 일 |
| --- | --- |
| `infra/aws/deploy-base.ps1` | `epl-base` 스택: S3 버킷, S3 게이트웨이 엔드포인트, 보안 그룹, RDS PostgreSQL 16.15 |
| `infra/aws/deploy-app.ps1` | zip 빌드 → `artifacts/` 업로드 → `epl-app` 스택: Lambda 7개, 예약 실행, 알람 |
| `infra/aws/session-start.ps1` | 세션 시작 (2절) |
| `infra/aws/session-end.ps1` | 세션 종료 (3절) |
| `infra/aws/upload-model-outputs.ps1` | 팀원 모델 결과(브랜치 `model-outputs`) fetch → S3 업로드 → 모델 원본 적재 (1-b, 2절 6b) |
| `infra/aws/set-credentials.ps1` | Learner Lab 자격 증명을 `~/.aws/credentials`에 (0절) |

## 0. 준비물

- AWS CLI v2 (`aws --version`). 자격 증명은 세션마다 바뀐다: Learner Lab → AWS Details → AWS CLI → Show의 블록을 통째로 복사하고 `.\infra\aws\set-credentials.ps1`을 실행한다
  - 공백·줄바꿈을 정리하고, `[default]` 머리를 맞추고, `aws_` 세 줄을 검사한다. 그다음 다른 프로필은 그대로 두고 ASCII로 쓴다
  - 쓰기 전에 새 내용으로 `sts get-caller-identity`를 해 본다. 실패하면 기존 파일은 그대로다. 출력은 계정 끝 4자리뿐이고 키는 나오지 않는다
  - 끝나면 클립보드를 비운다. Windows 클립보드 기록(Win+V)이나 클라우드 동기화를 켜 두었다면 거기에 남으니 지운다
  - 메모장에 붙였다가 옮기지 않는다(11-17: 순서·공백 문제로 실패했다)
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
2. **API 키 비밀**: 콘솔 Secrets Manager → 새 보안 암호 저장 → 다른 유형 → 키/값 `FOOTBALL_DATA_TOKEN`, `APIFOOTBALL_KEY` → 이름 `epl/api-keys`. 값은 콘솔에만 넣는다. 확인은 값 없이: `aws secretsmanager describe-secret --secret-id epl/api-keys`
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

## 2. 세션 시작

```powershell
.\infra\aws\session-start.ps1              # 하루 안에 다시 켰을 때
.\infra\aws\session-start.ps1 -Backfill    # 며칠 만에 켰을 때 (collect_match_stats limit 40, 7일 백필 추정 30)
.\infra\aws\session-start.ps1 -Backfill -MatchStatsLimit 20 -HistoryRounds 11,12   # 경기일, 놓친 라운드가 있을 때
```

순서: 자격 증명 확인 → 크레딧 기록 안내 → EC2 시작, 22·8080을 이 PC IP/32에만 열기 → RDS 시작·대기 → 밀린 수집(동기 호출, 하나씩) → `pending days=8`을 `pendingLeft` 0까지 → (6b) 팀원 모델 결과 업로드·적재 → 적재 예약 실행 켜기 → freshness·알람 확인.

- **6b 팀원 모델 결과** (9-a, 1-b를 마친 뒤부터. 나눠서 했으면 세션 A 뒤부터): `upload-model-outputs.ps1`을 부른다. 브랜치 `model-outputs`를 fetch하고, 새 파일만 S3에 올리고(같은 파일은 같은 키라 `unchanged`), 모델 원본 넷만 브랜치의 가장 오래된 파일까지 덮는 창으로 적재한다. 일반 적재(6) 뒤라 새 경기가 먼저 들어가 있다. 실패해도 경고만 내고 세션 시작은 계속한다. `conflict`(같은 키에 다른 바이트: 팀원 배치가 같은 분에 두 번 돈 것)와 `invalid`(형식 오류, 올리지 않음)는 경고로 나온다. 팀원에게 그 파일을 알린다. 건너뛰려면 `-SkipModelOutputs`
- **9-a 배포 전에는 `-SkipModelOutputs`를 붙인다**(예: 11-22 경기일 `.\infra\aws\session-start.ps1 -Backfill -MatchStatsLimit 20 -SkipModelOutputs`). 브랜치가 있으면 옛 load_to_rds가 6b 적재 호출의 `sources` 필드를 거절해(DB는 그대로) 경고로 끝나고 `epl-lambda-errors` 알람이 울린다. 브랜치가 없으면 붙이지 않아도 경고 한 줄로 끝나지만, 붙이면 fetch도 하지 않는다
- 팀원은 매일 10:30(KST)까지 push한다. 그보다 일찍 세션을 켰으면 push 뒤에 `.\infra\aws\upload-model-outputs.ps1`만 다시 돌린다(5분 예약 적재와 겹치면 1분 뒤 다시 시도). 올리기 전에 확인만 하려면 `-DryRun`

- **같은 UTC 날에 로컬 수집을 돌리지 않는다**(API-Football 하루 100회). 11-21 경기일 실측은 로컬로 하고 그날은 AWS 수집을 켜지 않는다
- 경기일에는 `-MatchStatsLimit`을 낮춰 collect_lineups 몫(경기당 최대 7회: 킥오프 35분 전부터 5분마다)을 남긴다. API-Football 하루 100회 ≈ 세션 시작 백필(`-MatchStatsLimit`) + 공식 선발(세션 안 경기 수 × 7 + 날짜 조회 2~4) + 예약 경기 통계(2시간마다 날짜 2 + 끝난 경기 1회씩). 4시간 세션에 드는 경기는 많아야 7경기 정도라 100 − 20 − 53 = 27이 남고 예약 경기 통계는 16회 안팎이다. 그래서 20을 쓴다. 실측대로(킥오프 20~25분 전 등장)면 공식 선발은 경기당 3~4회다
- 보안 그룹에 0.0.0.0/0 규칙이 남아 있으면 경고가 나온다. `-RemoveOpenRules`로 지운다
- 수동 적재는 예약 실행을 켜기 전에 끝낸다(예약 동시성 1이라 겹치면 `TooManyRequestsException`, 스크립트는 1분 뒤 다시 시도)
- 5단계는 함수마다 `status`와, 실패한 호출이 있으면 `failed <source> : <오류 앞 120자>`를 보여 준다. 수집 함수는 호출 실패에 예외를 내지 않고 결과에 남긴다(lambdas/README '실패 처리')
- **app 스택이 없을 때**(1절 6번 전, 8-a2 날처럼): 적재 규칙이 없으면 5~7단계를 건너뛰고 EC2·RDS만 켠다. 규칙 조회가 다른 이유(자격 증명 만료 등)로 실패하면 멈춘다

## 3. 세션 종료

```powershell
.\infra\aws\session-end.ps1
```

적재 예약 실행 끄기 → RDS 중지 → 세션용 22·8080 규칙 지우기 → EC2 중지. 그다음 크레딧을 8절 표에 적고 End Lab을 누른다. 수집 예약 실행은 켜 둔다(세션이 꺼지면 EventBridge도 멈춘다, 11-01 실측).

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
| `epl-failed-runs` | 수집 실행이 실패했거나(`status` failed, 수집 함수가 ERROR 로그) 적재가 예외로 끝남(`load_batch` ERROR), 또는 Elo 기준선 계산이 실패함(`elo_baseline failed`, 같은 원인은 1시간에 한 번) | Logs Insights 저장 쿼리 `epl/errors`. Elo는 `collection_runs`의 `source = 'elo-baseline'` 행의 `error` |
| `epl-lambda-errors` | 우리 함수 7개 중 하나가 예외·시간 초과로 끝남(7개 `Errors`의 합, 11-18까지는 계정 전체였다) | 같은 쿼리, 함수별 `Errors` 지표 |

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

- **적재 예약 실행이 RDS 중지 중에 돎**: 세션 종료 때 `session-end.ps1`을 빠뜨렸다. 적재 규칙을 끈다: `aws events disable-rule --name epl-load-to-rds`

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

리포 루트 `.env`의 `FOOTBALL_DATA_TOKEN`·`APIFOOTBALL_KEY`를 NoEcho 파라미터로 넘겨 환경변수로 넣는다. `aws lambda update-function-configuration --environment`는 쓰지 않는다(키가 셸 기록에 남고 다른 변수를 통째로 덮어쓴다). 이때는 Lambda 콘솔 구성 화면에 키가 보이므로 그 화면을 캡처하지 않는다. 돌아오려면 `-ApiKeySource secrets`로 다시 배포한다.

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

| 날짜 | 세션 시작–끝 | 화면 누적 | 8-a 사용액 | 세션 수 | 경과 일수 | 예상 | 차이 | 비율 | 판정 | 메모 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 11-16 | – | $0.4 | $0.0 | 0 | 0 | $0.00 | – | – | 출발점 | 0번 확인(CloudShell) |
| 11-17 | 오후(8-a2) 시작 때 | $0.5 | $0.1 | 0 | 0 | $0.00 | +$0.10 | – | 기록만(소액) | 초과(소액). epl-base 배포일 |
| 11-18 | 오후(8-a3 2차) 시작 때 | $0.7 | $0.3 | 3 | 1 | $0.58 | −$0.28 | 0.52 | 정상 | 세션 3번: 11-17 오후, 11-18 00시(8-a3 1차), 11-18 오전(RDS 7일 기한용으로 짧게). 반영이 8~12시간 늦어 00시·오전 세션이 덜 들어갔을 수 있어 차이가 음수 쪽으로 기운다 |

## 9. 다시 만들기·전부 지우기

- 다시 만들기: 1절 3~9를 그대로 한다. 버킷은 `Retain`이라 스택을 지워도 남고, 같은 이름으로 다시 만들려면 먼저 버킷을 비우고 지워야 한다
- 전부 지우기(8-a를 접을 때): `aws cloudformation delete-stack --stack-name epl-app` → RDS 삭제 방지 끄기(4절 첫 줄) → `aws cloudformation delete-stack --stack-name epl-base`(RDS는 `Snapshot` 정책이라 최종 스냅숏이 남는다) → 남은 스냅숏·버킷·`epl/api-keys` 비밀은 필요 없으면 콘솔에서 지운다(지우기 전에 무엇을 지우는지 한 번 더 본다)
