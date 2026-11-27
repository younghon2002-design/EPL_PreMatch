# EC2 배포 (Amazon Linux 2023 + Java 17)

> 8-b부터 ALB 뒤 웹 서버(Auto Scaling 그룹 `epl-asg`)는 `infra/aws/deploy-asg.ps1`로 배포한다(runbook 1-c·10절). 이 문서는 **예비 EC2 epl-web**용이다. 그 인스턴스는 종료하지 않고 중지해 둔다.

빈 앱을 EC2 한 대에 올리는 절차다. `<EC2_PUBLIC_IP>`는 실제 공인 IP로 바꾼다. 공인 IP는 Learner Lab 세션마다 바뀌므로 접속 전에 콘솔에서 다시 확인한다.

**준비**

- Amazon Linux 2023 EC2 인스턴스가 실행 중이고, 보안 그룹에서 22번(SSH)과 8080번 포트가 열려 있다
- `labsuser.pem`을 Learner Lab 화면(AWS Details)에서 내려받아 리포 루트에 둔다. 키는 커밋하지 않는다
- Windows에서 키 권한 오류(`bad permissions`)가 나면 PowerShell에서 아래를 한 번 실행한다

```powershell
icacls labsuser.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"
```

## ① jar와 서비스 파일 업로드

로컬 PowerShell에서 리포 루트 기준으로 실행한다. 첫 줄은 프론트까지 포함한 `app.jar`를 만든다.

```powershell
.\backend\gradlew.bat -p backend bootJar
ssh -i labsuser.pem ec2-user@<EC2_PUBLIC_IP> "mkdir -p /home/ec2-user/app"
scp -i labsuser.pem backend/build/libs/app.jar ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/app/app.jar
scp -i labsuser.pem infra/epl-app.service ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/app/epl-app.service
```

## ② Java 설치

EC2에 접속해 Amazon Corretto 17을 설치한다. 이후 명령은 모두 EC2에서 실행한다.

```bash
ssh -i labsuser.pem ec2-user@<EC2_PUBLIC_IP>
```

```bash
sudo dnf install -y java-17-amazon-corretto-headless
java -version
```

## ③ 서비스 등록·시작

`enable`로 부팅 시 자동 시작을 켠다. Learner Lab은 세션마다 EC2가 재시작되므로 이 설정이 필요하다.

```bash
sudo cp /home/ec2-user/app/epl-app.service /etc/systemd/system/epl-app.service
sudo systemctl daemon-reload
sudo systemctl enable --now epl-app
```

## ④ 상태 확인

```bash
systemctl status epl-app --no-pager
curl -s http://localhost:8080/actuator/health
sudo journalctl -u epl-app -n 50 --no-pager
```

`status`가 `active (running)`이고 헬스 응답에 `"status":"UP"`이 있으면 정상이다. 앱이 뜨는 데 몇 초 걸리므로 바로 실패하면 잠시 뒤 다시 확인한다. 로컬 브라우저에서 `http://<EC2_PUBLIC_IP>:8080`을 열면 "백엔드 연결됨"이 보여야 한다.

## 다시 배포할 때

① 중 jar 빌드와 업로드를 다시 한 뒤 EC2에서 재시작한다.

```bash
sudo systemctl restart epl-app
```

## RDS로 옮기기 (8-a)

`epl-base` 스택(`infra/aws/deploy-base.ps1`)으로 RDS가 `available`이 된 뒤 한 번 한다. 앱은 RDS에 **verify-full TLS**로 붙고, 시작할 때 Flyway가 V1~V9를 적용한다. 그래서 이 절이 load_to_rds 배포보다 먼저다(lambdas/README 'V9 적용 먼저', V9는 예약 적재를 끄고 한다). `<RDS_ENDPOINT>`는 `deploy-base.ps1`이 출력한 `DbEndpoint`다. 비밀번호는 화면·셸 기록·로그에 남기지 않는다.

아래 ②④⑤는 11-17 실제로 성공한 방법이다. 터미널에 비밀번호를 붙여 넣으면 글자가 달라져 들어가는 일이 있어서(24자가 46자로), 비밀번호는 키보드로 치지 않고 PC의 `.env.aws`에서 임시 파일로 옮긴다.

**① EC2 준비** (EC2에서)

```bash
sudo dnf install -y postgresql16
mkdir -p /home/ec2-user/app/certs
curl -fsS -o /home/ec2-user/app/certs/global-bundle.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
sha256sum /home/ec2-user/app/certs/global-bundle.pem
stat -c %a /home/ec2-user
```

해시를 PC의 같은 파일과 비교한다. `manifest.json`은 8-a3에서 zip을 만들 때 생기므로 이 단계에는 없다.

```powershell
(Get-FileHash infra\certs\global-bundle.pem -Algorithm SHA256).Hash.ToLower()
```

다르면 둘 중 하나를 다시 받는다. 마지막 줄(홈 폴더 권한)은 `700`이어야 한다. ②⑤의 임시 파일이 다른 사용자에게 보이지 않게 하려는 것이다.

**② 접속 정보 파일**

PC(리포 루트 PowerShell)에서 LF 줄바꿈·BOM 없는 임시 파일을 만들어 올린다. BOM이 붙으면 systemd가 첫 줄 이름을 `DB_URL`로 읽지 못한다. 비밀번호는 출력하지 않는다.

```powershell
. .\infra\aws\common.ps1; $c = Read-EnvAws
$tmp = Join-Path $env:TEMP 'epl-app.env'
try {
    $text = "DB_URL=jdbc:postgresql://<RDS_ENDPOINT>:5432/epl?sslmode=verify-full&sslrootcert=/home/ec2-user/app/certs/global-bundle.pem`nDB_USER=eplmaster`nDB_PASSWORD=$($c['RDS_MASTER_PASSWORD'])`n"
    [IO.File]::WriteAllText($tmp, $text, [Text.Encoding]::ASCII)
    scp -i labsuser.pem $tmp ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/epl-app.env
} finally {
    Remove-Item $tmp -ErrorAction SilentlyContinue
}
```

EC2에서 root 600으로 옮기고 임시 파일을 지운다.

```bash
sudo install -d -m 700 /etc/epl-app
sudo install -m 600 -o root -g root /home/ec2-user/epl-app.env /etc/epl-app/epl-app.env
rm /home/ec2-user/epl-app.env
```

systemd가 이 파일을 환경변수로 넣는다(`infra/epl-app.service`의 `EnvironmentFile`). 환경변수가 `.env` import보다 우선한다.

**③ 새 jar와 서비스 파일 배포** (로컬 → EC2). 위 '① jar와 서비스 파일 업로드'와 같다. 실행 중인 `app.jar`를 덮어쓰면 종료할 때 `ShutdownHook ... NoClassDefFoundError`가 난다(무해). 그래서 먼저 멈춘다.

```bash
sudo systemctl stop epl-app
```

그다음 PC에서 jar와 서비스 파일을 올리고, EC2에서 다시 등록해 시작한다.

```bash
sudo cp /home/ec2-user/app/epl-app.service /etc/systemd/system/epl-app.service
sudo systemctl daemon-reload
sudo systemctl start epl-app
sudo journalctl -u epl-app -n 80 --no-pager | grep -i -E "flyway|migrat|error"
```

**④ 확인** (EC2에서). 하나라도 다르면 load_to_rds를 배포하지 않는다. psql 비밀번호는 ②의 파일에서 읽어 `PGPASSWORD`로 주고, 끝나면 지운다(`~/.pgpass`에 저장하지 않는다).

```bash
curl -s http://localhost:8080/actuator/health
export PGSSLMODE=verify-full PGSSLROOTCERT=/home/ec2-user/app/certs/global-bundle.pem
export PGPASSWORD="$(sudo sed -n 's/^DB_PASSWORD=//p' /etc/epl-app/epl-app.env)"
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -c "SELECT max(version::int) FROM flyway_schema_history WHERE success"
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -c "SELECT a.usename, a.application_name, s.ssl, s.version FROM pg_stat_ssl s JOIN pg_stat_activity a USING (pid) WHERE a.datname = 'epl'"
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster sslmode=disable" -c "SELECT 1"
```

| 확인 | 기대 |
| --- | --- |
| health | `"status":"UP"` |
| Flyway | `8` (6단계 전에는 `7`) |
| `pg_stat_ssl` | 앱 연결(`PostgreSQL JDBC Driver`)의 `ssl`이 `t`, `version`이 TLSv1.3(11-17 실측). pgjdbc가 PEM 묶음을 `sslrootcert`로 읽었다는 뜻이다 |
| `sslmode=disable` | `no pg_hba.conf entry ... no encryption`으로 **거절** (`rds.force_ssl=1`) |

⑤를 이어서 하지 않으면 `unset PGPASSWORD`를 한다.

**⑤ 적재용 DB 사용자** (`epl_loader`, DML만)

PC에서 SQL 파일과 비밀번호 임시 파일을 올린다. 비밀번호 파일은 ②처럼 만든다.

```powershell
scp -i labsuser.pem infra/sql/loader-role.sql ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/app/
. .\infra\aws\common.ps1; $c = Read-EnvAws
$tmp = Join-Path $env:TEMP 'loaderpw'
try {
    [IO.File]::WriteAllText($tmp, $c['RDS_LOADER_PASSWORD'], [Text.Encoding]::ASCII)
    scp -i labsuser.pem $tmp ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/loaderpw
} finally {
    Remove-Item $tmp -ErrorAction SilentlyContinue
}
```

EC2에서 ④의 `PGPASSWORD`(마스터)가 아직 있는 상태로 한다. 비밀번호는 psql 변수로 넘기므로 heredoc(stdin)으로 실행한다. `-c` 안에서는 `:'pw'`가 바뀌지 않는다.

```bash
export LOADERPW="$(cat /home/ec2-user/loaderpw)"; rm /home/ec2-user/loaderpw
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -f /home/ec2-user/app/loader-role.sql
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" <<'SQL'
\getenv pw LOADERPW
ALTER ROLE epl_loader PASSWORD :'pw';
SQL
PGPASSWORD="$LOADERPW" psql "host=<RDS_ENDPOINT> dbname=epl user=epl_loader" -c "DELETE FROM matches WHERE false"
unset LOADERPW PGPASSWORD
```

마지막 psql은 `permission denied for table matches`로 거절돼야 한다(접속은 되고 지우기만 막힘). 그다음 `infra/aws/deploy-app.ps1`로 Lambda를 배포한다(runbook).

- `\getenv`는 psql 15 이상에서 된다(postgresql16).
- `ALTER ROLE ... PASSWORD`는 비밀번호가 평문으로 서버에 간다. 연결은 TLS라 네트워크로는 보이지 않는다. 다만 문장이 실패하면 RDS 로그(`log_min_error_statement`)에 남을 수 있다.
- 터미널 붙여 넣기가 제대로 되는 환경이면 `\password epl_loader`가 더 안전하다(클라이언트에서 해시를 만든다).
- 권한만 다시 줄 때(예: C2 V11 뒤 `game_` 테이블 권한 빼기, runbook 1-f 4)는 `loader-role.sql`만 다시 실행한다. 이 파일은 `epl_loader`의 비밀번호를 바꾸지 않으므로 비밀번호 파일·`\getenv`·`ALTER ROLE` 단계가 필요 없다
