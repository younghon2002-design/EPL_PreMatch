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
