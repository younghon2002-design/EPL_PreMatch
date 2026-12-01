# infra

배포 스크립트·AWS 설정 메모. 절차는 [runbook.md](runbook.md), 예비 EC2 절차는 [ec2-deploy.md](ec2-deploy.md).

## AWS 구성 (us-east-1, Learner Lab, 8-b)

```mermaid
flowchart LR
    user["브라우저 · k6 (PC)"] -->|"HTTP 80"| alb

    subgraph vpc["기본 VPC · us-east-1a / us-east-1b"]
        alb["ALB epl-alb<br/>세션마다 만들고 지움"]
        subgraph asg["Auto Scaling 그룹 epl-asg (세션 중 1~3대, 끄면 0)"]
            web["EC2 t3.micro<br/>Spring Boot + React (8080)"]
        end
        spare["예비 EC2 epl-web<br/>(중지)"]
        rds[("RDS PostgreSQL 16<br/>epl-prematch-db")]
        loader["Lambda load-to-rds<br/>(VPC 안)"]
        gw["S3 게이트웨이 엔드포인트"]
    end

    alb -->|"8080 · /actuator/health/readiness"| web
    web -->|"5432 verify-full"| rds
    loader -->|"5432 verify-full"| rds
    web -->|"부팅: jar · CA · 서비스 파일"| gw
    loader --> gw
    gw --> s3[("S3 버킷<br/>raw/ · artifacts/")]
    web -->|"부팅: DB 접속 정보"| sm["Secrets Manager<br/>epl/web-db · epl/api-keys"]

    eb["EventBridge 예약"] --> collect["수집 Lambda 8개 (VPC 밖)"]
    eb --> loader
    collect -->|"원본 저장"| s3
    collect -->|"API 키"| sm
    collect --> ext["football-data.org · FPL · API-Football · football-data.co.uk · BBC·Sky·Athletic RSS · Gemini"]

    cw["CloudWatch<br/>알람 2개 · 대시보드 epl-demo · 대상 추적 정책"] -.-> alb
    cw -.-> asg
```

| 스택 | 무엇 | 언제 |
| --- | --- | --- |
| `epl-base` (`aws/base.yaml`) | S3 버킷, S3 게이트웨이 엔드포인트, 보안 그룹, RDS | 상시 (RDS는 세션 사이 중지) |
| `epl-app` (`aws/app.yaml`) | 수집·적재 Lambda 9개(12-1부터 collect-player-info), 예약, 알람 | 상시 (실행할 때만 과금) |
| `epl-asg` (`aws/asg.yaml`) | 웹 보안 그룹, 대상 그룹, Launch Template, ASG | 상시 (0대일 때 무료) |
| `epl-alb` (`aws/alb.yaml`) | ALB, 리스너, 확장 정책(대상당 요청 600/분), 대시보드 | 세션 동안만 (시간 과금) |

- 공개 범위: ALB 80만 0.0.0.0/0, 웹 서버 8080은 ALB 보안 그룹에서만, RDS는 VPC 안 보안 그룹에서만(퍼블릭 접근 없음), S3 퍼블릭 차단
- NAT 게이트웨이·CloudFront 없음. 웹 서버는 공인 IP로 나가고(443만) 들어오는 것은 ALB의 8080뿐이다
- 비밀: 웹 서버는 부팅 때 Secrets Manager `epl/web-db`를 읽어 root 600 env 파일에만 쓴다(`aws/web-bootstrap.sh`). user data·템플릿·로그에는 비밀 이름만
