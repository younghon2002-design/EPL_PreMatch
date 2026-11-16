# EC2 배포 (Amazon Linux 2023 + Java 17)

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

`epl-base` 스택(`infra/aws/deploy-base.ps1`)으로 RDS가 `available`이 된 뒤 한 번 한다. 앱은 RDS에 **verify-full TLS**로 붙고, 시작할 때 Flyway가 V1~V7을 적용한다. 그래서 이 절이 load_to_rds 배포보다 먼저다(lambdas/README 'V7 적용 먼저'). `<RDS_ENDPOINT>`는 `deploy-base.ps1`이 출력한 `DbEndpoint`다. 비밀번호는 화면·셸 기록·로그에 남기지 않는다.

**① EC2 준비** (EC2에서)

```bash
sudo dnf install -y postgresql16
mkdir -p /home/ec2-user/app/certs
curl -fsS -o /home/ec2-user/app/certs/global-bundle.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
sha256sum /home/ec2-user/app/certs/global-bundle.pem
```

마지막 줄의 해시가 `lambdas/build/lambda/manifest.json`의 `ca.sha256`(로컬 `build_zips.py`가 zip에 넣은 파일)과 같아야 한다. 다르면 둘 중 하나를 다시 받는다.

**② 접속 정보 파일** (EC2에서). `read -rs`는 입력을 화면에 보이지 않고, 셸 기록에는 `$DBPW`라는 글자만 남는다.

```bash
sudo install -d -m 700 /etc/epl-app
read -rs -p 'RDS master password: ' DBPW; echo
sudo tee /etc/epl-app/epl-app.env > /dev/null <<EOF
DB_URL=jdbc:postgresql://<RDS_ENDPOINT>:5432/epl?sslmode=verify-full&sslrootcert=/home/ec2-user/app/certs/global-bundle.pem
DB_USER=eplmaster
DB_PASSWORD=$DBPW
EOF
unset DBPW
sudo chmod 600 /etc/epl-app/epl-app.env
```

systemd가 이 파일을 환경변수로 넣는다(`infra/epl-app.service`의 `EnvironmentFile`). 환경변수가 `.env` import보다 우선한다.

**③ 새 jar와 서비스 파일 배포** (로컬 → EC2). 위 '① jar와 서비스 파일 업로드'와 같고, 서비스 파일을 다시 등록한다.

```bash
sudo cp /home/ec2-user/app/epl-app.service /etc/systemd/system/epl-app.service
sudo systemctl daemon-reload
sudo systemctl restart epl-app
sudo journalctl -u epl-app -n 80 --no-pager | grep -i -E "flyway|migrat|error"
```

**④ 확인** (EC2에서). 하나라도 다르면 load_to_rds를 배포하지 않는다.

```bash
curl -s http://localhost:8080/actuator/health
export PGSSLMODE=verify-full PGSSLROOTCERT=/home/ec2-user/app/certs/global-bundle.pem
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -c "SELECT max(version::int) FROM flyway_schema_history WHERE success"
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -c "SELECT a.usename, a.application_name, s.ssl, s.version FROM pg_stat_ssl s JOIN pg_stat_activity a USING (pid) WHERE a.datname = 'epl'"
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster sslmode=disable" -c "SELECT 1"
```

| 확인 | 기대 |
| --- | --- |
| health | `"status":"UP"` |
| Flyway | `7` |
| `pg_stat_ssl` | 앱 연결(`PostgreSQL JDBC Driver`)의 `ssl`이 `t`. pgjdbc가 PEM 묶음을 `sslrootcert`로 읽었다는 뜻이다 |
| `sslmode=disable` | `no pg_hba.conf entry ... no encryption`으로 **거절** (`rds.force_ssl=1`) |

psql 비밀번호는 매번 묻는다(입력이 보이지 않음). `~/.pgpass`에 저장하지 않는다.

**⑤ 적재용 DB 사용자** (`epl_loader`, DML만). 로컬에서 `scp -i labsuser.pem infra/sql/loader-role.sql ec2-user@<EC2_PUBLIC_IP>:/home/ec2-user/app/`로 올린 뒤 EC2에서:

```bash
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -f /home/ec2-user/app/loader-role.sql
psql "host=<RDS_ENDPOINT> dbname=epl user=eplmaster" -c "\password epl_loader"
psql "host=<RDS_ENDPOINT> dbname=epl user=epl_loader" -c "DELETE FROM matches WHERE false"
```

`\password`에는 `.env.aws`의 `RDS_LOADER_PASSWORD`를 넣는다. 마지막 줄은 `permission denied for table matches`로 거절돼야 한다. 그다음 `infra/aws/deploy-app.ps1`로 Lambda를 배포한다(runbook).
