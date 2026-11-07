# EPL 프리매치 · 예측 모델 기획서

Nov 2, 2026 · @Won

> **보관본 (11-08)**: 이 문서는 더 이상 갱신하지 않는 보관본이다. 모델 계획·과정은 팀원이 작성하는 문서(리포 docs/ 폴더)가 기준이고, 서비스와의 연동 약속(예측 테이블 형식, 킥오프 전 확정, 기준선, 성적 지표)은 서비스 기획서 5절이 기준이다.

예측 모델 담당(팀원)을 위한 기획서다. 프로젝트 1순위는 모델 성능이고, 목표는 Elo 기준선보다 낮은 Log Loss, 최종적으로 배당 확률에 최대한 가까워지는 것이다. 화면·수집·DB·AWS 운영은 서비스 구현 기획서 EPL 프리매치 서비스 기획서에서 다룬다.

**초안 · 팀원 검토 후 확정**: 이 문서는 영훈이 "이렇게 하면 어떨까" 하고 제안한 초안이다. 팀원이 검토하고 자유롭게 고친 뒤 최종본을 돌려주면, 서비스 기획서를 그에 맞춘다. 최종본 이후에도 팀원의 추가 조사·실험 결과에 따라 언제든지 고칠 수 있다. 6절 연동 명세(DB 테이블·S3 경로)에 영향이 있는 변경만 영훈에게 알려 주면 된다.

## 0. 팀원에게: 지금까지 정해진 것

기획서를 **예측 모델** 문서(팀원)와 **서비스 구현** 문서(영훈)로 나눴다. 담당자가 다르니 각자 자기 문서만 보고 일하고, 두 문서가 만나는 지점은 6절 연동 명세로만 약속한다.

| 구분 | 정해진 내용 |
| --- | --- |
| 서비스 목적 | 흩어진 EPL 정보(경기·순위·팀·선수·뉴스)를 한곳에 + 승무패 확률 예측 모델 |
| 우선순위 | **예측 모델 성능이 프로젝트 1순위**. 서비스 범위는 모델에 시간을 몰아주도록 줄였다 |
| 역할 | 팀원: 모델 학습 + **예측 Lambda(predict-batch)까지** / 영훈: 데이터 수집·DB·백엔드·화면·AWS 운영 |
| DB | **PostgreSQL**(RDS). 팀원 시안과 같다. Lambda에서는 psycopg2 대신 **pg8000**(순수 파이썬, 별도 레이어 불필요) |
| 안전장치 | 서비스는 Elo 기준선 확률을 먼저 연결해 둔다. 모델이 완성되면 교체한다 |
| 돈 | 사용 불가. 모든 데이터·API는 무료 플랜만 |
| 데이터 원칙 | **비공식 소스(FotMob·SofaScore·ESPN 내부 API, 스크래핑) 사용 금지**. 약관 위반과 차단 위험 때문 |
| 교수님 피드백 | 경기 중 양상과 선수 퍼포먼스에 따라 확률이 바뀌는 인플레이 확률 → **확장으로 포함**(4절), 무료로 구현 가능한지 테스트 완료 |
| 마감 | 12월 19일쯤(교수님 예상, 12월 10일 전후부터 시험 기간), 학습은 AWS Academy Learner Lab(크레딧 $50, 세션 4시간) |

팀원 시안의 내용(다항 로지스틱 회귀, Elo·폼·득실·휴식일·부상 피처, Log Loss 평가)은 그대로 출발점이고, 그 위에 성능을 올리는 단계를 쌓았다(3절).

위 표는 둘이 이미 합의한 내용이고, 1\~8절의 모델 내용(목표·데이터·단계·일정)은 제안이다. 6절 연동 명세를 바꾸면 서비스 쪽 DB·API도 바뀌므로 그 부분만 알려주면 된다.

## 1. 목표와 평가

모델의 성패는 정확도가 아니라 **확률이 얼마나 잘 맞는가**로 판단한다. 승·무·패 3가지를 맞히는 문제는 전문가 모델도 적중률이 높지 않고 특히 무승부를 잘 못 맞힌다.

| 항목 | 기준 |
| --- | --- |
| 주 지표 | Log Loss (낮을수록 좋음) |
| 보조 지표 | Brier Score, 확률 보정 곡선(reliability), 정확도는 참고만 |
| 1차 목표 | Elo 기준선 확률보다 낮은 Log Loss |
| 서비스 화면 지표 | 시즌 적중률(가장 높은 확률의 결과 = 실제 결과인 비율)과 기준선 대비 Log Loss. 대상은 두 모델 예측이 모두 있는 이번 시즌 종료 경기이고, 킥오프 직전 확정값으로 판정한다(6절). 사용자가 읽기 쉽게 적중률을 앞에 두지만, 모델 평가는 주 지표(Log Loss)로 한다 |
| 최종 비교 대상 | 배당에서 계산한 확률 (football-data.co.uk CSV에 포함). 업계에서 가장 이기기 어려운 기준이라 얼마나 가까운지를 본다. **평가 기준으로만 쓰고 피처로 넣지 않는다** |
| 검증 방법 | 시간순 분할만 사용. 예: 과거 시즌으로 학습하고 직전 시즌으로 평가, 또는 시즌 단위 롤링 검증. 무작위 분할(일반 K-fold)은 미래 정보가 섞여 쓰지 않는다 |
| 누수 점검 | 피처는 모두 킥오프 이전 정보만. 예: 최근 5경기 폼에 그 경기 결과가 들어가면 안 된다 |

결과는 단계별(3절) 점수표 하나로 관리해서, 어떤 변경이 성능을 올렸는지 발표에서 바로 보여줄 수 있게 한다.

## 2. 학습 데이터

모두 무료로 쓸 수 있고 공개된 경로로만 받는다. 가장 시간이 드는 일은 학습이 아니라 **소스마다 다른 팀 이름과 날짜를 맞추는 정리**다.

| 소스 | 내용 | 용도 | 조건·주의 |
| --- | --- | --- | --- |
| [football-data.co.uk](https://www.football-data.co.uk/englandm.php) | EPL 과거 시즌 경기 결과·슈팅 등 기본 통계·배당 (CSV). 2026/27 시즌 파일부터 HxG·AxG(xG) 컬럼이 생김(11-04 확인), 2025/26 이전 파일에는 xG 없음 | 학습 본문, 배당 확률은 평가 기준 | 배당은 피처로 쓰지 않음 |
| [ClubElo](http://clubelo.com/) | 팀별 Elo 레이팅 이력, 경기별 확률 (11-03·04 확인: 경기별 확률 중단, Elo API 502) | 쓰지 않는 것을 제안 → 0단계 기준선은 직접 계산 Elo(3절 'ClubElo 중단 대응') | 팀 이름 표기가 다름 → 매핑 필요 |
| [Understat](https://understat.com/league/EPL) | 경기별 xG | 2단계 xG 피처 | 스크래핑 성격이라 비공식 소스 금지 원칙에 따라 쓰지 않는 것을 제안 → 아래 API-Football로 대체 |
| FPL API | 이번 시즌 선수 상태·출전·경기별 기록 | 5단계 라인업·부상 반영 | 서비스가 DB에 적재해주는 것을 읽음(6절) |
| [StatsBomb Open Data](https://github.com/statsbomb/open-data) | 초 단위 이벤트 (EPL 2015/16 포함, 빅리그 5개 2015/16 합계 1,826경기) | 4절 인플레이 모델 학습 | 출처 표기 등 이용 조건 확인 필요 |
| [API-Football](https://www.api-football.com/pricing) 무료 | 이번 시즌 경기 통계(xG·슈팅·점유율)·라이브 | 4절 인플레이 입력, 2단계 과거 xG (2023·2024 시즌 경기 통계, 약 760경기) | 하루 100회, `season=` 조회는 2022\~2024만 (테스트 결과 4절) |
| FiveThirtyEight spi\_matches | EPL 2016/17\~2022/23 경기별 xG·슈팅 외 기대 득점(nsxg)·상황 보정 득점·538 승무패 확률 (2,660경기, xG 2,659경기) | 2단계 과거 xG 피처, 538 확률은 비교 기준 | CC BY 4.0(출처 표기), 2023-06 갱신 중단. 원본 사이트가 닫혀 인터넷 아카이브 사본 사용. EPL = league\_id 2411, 팀 이름 매핑 필요. EPL만 정리한 엑셀은 영훈이 전달(11-04) |

**학습용 xG 구성 (11-04 결정)**: 538 데이터(2016/17\~2022/23)와 API-Football로 모으는 2023/24·2024/25를 합쳐 모델을 학습한다.

| 시즌 | xG 소스 | 상태 |
| --- | --- | --- |
| 2015/16 | StatsBomb | 인플레이 학습용 |
| 2016/17 \~ 2022/23 | FiveThirtyEight spi\_matches | 확보 (2019/20 왓포드 vs 사우샘프턴 1경기만 xG 없음) |
| 2023/24 | API-Football | 영훈 수집 중 (11-04 기준 241/380) |
| 2024/25 | API-Football | 팀원 수집 |
| 2025/26 | 없음 | 무료로 구할 수 있는 xG 소스를 찾지 못함 → 슈팅·유효 슈팅으로 대신하거나 학습에서 제외 |
| 2026/27 (이번 시즌) | football-data.co.uk HxG·AxG, API-Football 경기별 통계 | 예측 입력 |

**주의: xG 소스 일관성.** xG는 계산하는 회사마다 방식이 달라 같은 경기라도 값이 다르다. 538(과거)·API-Football(최근)·football-data(이번 시즌)를 섞으면 학습 때와 예측 때 숫자 기준이 달라질 수 있다. 시즌별 평균·분포를 비교하고, 차이가 크면 소스별로 보정하거나 예측 입력을 학습 소스와 같은 쪽(API-Football)으로 맞춘다.

**23/24·24/25 API-Football xG는 먼저 업체 차이 검증용으로 쓴다 (11-07 제안, 최종 결정은 팀원).** 538은 2023년 이후 갱신되지 않아서, 서비스가 이번 시즌을 예측할 때 넣는 xG는 어차피 538이 아니다(football-data.co.uk 또는 API-Football). 그래서 23/24·24/25를 학습에서 빼도 학습-서빙 불일치는 그대로 남는다. 대신 아래 순서로 확인한다.

- 538(16/17\~22/23)로 학습한 모델에 API-Football xG로 만든 23/24·24/25 피처를 넣어 채점한다. 실제 서비스에서 업체가 바뀌는 상황을 미리 재현하는 시험이다
- 538 기간 점수와 비슷하면 23/24·24/25를 학습에 포함한다. 크게 나빠지면 업체 차이를 보정한 뒤 다시 확인한다
- 보정 방법 제안: xG 피처를 같은 업체·같은 시즌의 리그 평균 대비 상대값(예: 리그 평균의 1.2배)으로 바꾼다. 업체마다 xG를 전체적으로 높게 또는 낮게 매기는 차이가 상당 부분 상쇄된다
- 26/27 예측 입력의 업체 차이는 이번 시즌 경기로 football-data.co.uk HxG·AxG와 API-Football xG를 비교해 확인한다(서비스 3단계 수집 이후)

**쓰지 않는 소스**: FotMob·SofaScore·ESPN 등 내부 API와 스크래핑(약관 위반·차단 위험), FBref(2026년 1월 고급 통계 삭제), Stats Perform/Opta(기업 견적제, 개인 접근 불가).

**팀 이름 매핑**: 서비스 DB의 `teams` 테이블에 소스별 ID·이름을 모아두므로, 학습용 정리에도 같은 매핑을 쓴다.

### 2-1. 과거 xG 미리 모으기 (모델 전에 바로 시작)

모델을 만들기 전에 원본 데이터부터 모은다. 어떤 모델을 만들든 같은 데이터가 필요하고, 하루 100회 제한 때문에 수집에 날짜가 걸리기 때문이다.

| 항목 | 내용 |
| --- | --- |
| 대상 | EPL 2023·2024 시즌 종료 경기(약 760경기)의 경기 통계 (xG·슈팅·점유율 등). 2022 시즌은 xG가 없어 제외(11-02 시험). 2024부터는 goals\_prevented(골키퍼가 막아낸 기대 실점)도 제공 |
| 호출 수 | 시즌당 경기 목록 1회 + 경기당 통계 1회 = 약 762회 |
| 계정 분담 | **팀원 계정: 2024 시즌**(하루 95회씩 약 4일) / **영훈 계정: 2023 시즌**(서비스 배포 전까지 하루 95회씩 약 4일, 11-07 380경기 수집 완료. 배포 후에는 서비스 몫을 남겨 70회). 시즌으로 나눠 서로 겹치지 않게 한다 |
| 원칙 | 각자 본인 명의 무료 계정 하나씩. 키는 주고받지 않고 `.env`·환경변수에만 둔다. 모은 파일만 공유한다 |
| 저장 | `data/apifootball/fixtures_{시즌}.json`, `data/apifootball/stats/{시즌}/{경기ID}.json` → 다 모이면 S3 `training/apifootball/`에 올리고, Colab에서 CSV 한 개로 펼친다 |

**수집 방법 (처음 하는 사람 기준)**

준비는 처음 한 번만 하고, 그 뒤로는 하루 한 번 명령어 두 줄만 실행하면 된다. 아래는 Windows PowerShell 기준이고, 맥은 각 단계의 '맥' 메모를 따른다.

**① 처음 한 번만: 준비**

1. **API 키 받기**: dashboard.api-football.com에서 본인 이메일로 무료(Free) 가입하고, 로그인 후 대시보드의 계정 메뉴(My Access)에서 API Key를 복사한다. 키는 비밀번호와 같으니 채팅·캡처·커밋에 남기지 않는다
2. **파이썬 확인**: PowerShell에서 `python --version`을 쳐서 `Python 3.x.x`가 나오면 된다. 없으면 python.org에서 설치한다(설치 첫 화면에서 'Add python.exe to PATH' 체크). 스크립트는 파이썬 기본 기능만 써서 pip 설치는 필요 없다
3. **리포 받기**: `git clone <리포 주소>`로 받은 뒤 `cd EPL_PreMatch`로 들어간다. 이후 모든 명령은 이 폴더(리포 루트)에서 실행한다. 다른 폴더에서 실행하면 `data` 폴더가 엉뚱한 곳에 생긴다
4. **스크립트 확인**: 리포에 `model\collect_xg.py`가 있는지 본다. 없으면 아래 '수집 스크립트'를 그대로 복사해 그 경로에 저장한다
5. **.gitignore 확인**: 리포 루트의 `.gitignore`에 `data/`와 `.env` 두 줄이 있어야 한다. 받은 원본 데이터와 키가 실수로 커밋되지 않게 막는 장치다

**② 매일: 키 넣고 실행**

PowerShell 창을 닫으면 넣어 둔 키가 사라지므로, 새 창을 열 때마다 1번부터 한다.

1. **리포 폴더로 이동**: `cd C:\Users\<이름>\Desktop\EPL_PreMatch`처럼 본인 경로로 들어간다
2. **키 넣기**: `$env:APIFOOTBALL_KEY = Read-Host "API 키"`를 실행하고, 'API 키:'가 뜨면 키를 붙여 넣고 Enter. 이렇게 넣으면 키가 명령 기록에 남지 않는다. 맨 앞 `$`를 빠뜨리면 오류가 난다
   - 맥: `read -s APIFOOTBALL_KEY && export APIFOOTBALL_KEY` (입력한 키가 화면에 보이지 않음)
3. **첫날만 2회 시험**: `python model\collect_xg.py --seasons 2024 --limit 2` (경기 목록 1회 + 경기 통계 1회). `data\apifootball\stats\2024\` 안에 json 파일이 생기고, 열어 보면 `expected_goals`가 들어 있어야 한다. 11-02 시험 결과 2022는 xG가 없고 2023·2024는 있다
4. **본 수집**: 팀원은 `python model\collect_xg.py --seasons 2024 --limit 95`, 영훈은 `--seasons 2023 --limit 95`(서비스 배포 전까지. 배포 후 서비스가 API-Football을 쓰기 시작하면 70으로 낮춤)
   - 호출 사이에 7초씩 쉬어서 95회면 약 11분 걸린다. 끝날 때까지 창을 닫지 않는다
   - 중간에 멈추려면 Ctrl+C. 이미 저장된 경기는 그대로 남고, 다음 실행 때 건너뛴다
   - 맥은 경로를 `/`로 쓴다: `python3 model/collect_xg.py --seasons 2024 --limit 95`

**③ 진행 확인**

- 받은 경기 수: `(Get-ChildItem data\apifootball\stats\2024).Count` (영훈은 2023). 시즌당 약 380개가 되면 끝이다
- 다 받으면 화면에 '남은 경기 없음: N회 사용'이 뜬다
- 오늘 남은 호출 수는 대시보드에서 본다. 하루 100회는 매일 0시(UTC), 즉 한국 시간 오전 9시쯤 다시 채워진다

**④ 이런 메시지가 뜨면**

| 메시지 | 뜻 | 할 일 |
| --- | --- | --- |
| `오늘 한도 도달: N회 사용, 내일 다시 실행` | 오류가 아니다. `--limit`으로 정한 횟수를 다 써서 스크립트가 스스로 멈춘 것 | 내일 같은 명령을 다시 실행. 받은 경기는 건너뛰고 이어서 받는다 |
| `남은 경기 없음` | 그 시즌 수집 완료 | ⑤로 |
| `KeyError: 'APIFOOTBALL_KEY'` | 키를 안 넣었거나, 새 창이라 키가 사라짐 | ② 2번(키 넣기)부터 다시 |
| `RuntimeError` + 하루 요청 한도(request limit) 문구 | API-Football 하루 100회를 다 씀 | 오전 9시 이후 다시 실행 |
| `RuntimeError` + 키(key·token) 문구 | 키가 틀렸거나 재발급 전의 옛 키 | 대시보드에서 키를 다시 복사해 ② 2번부터 |
| python을 찾을 수 없다는 메시지 | 파이썬 미설치 또는 PATH 미등록 | ① 2번 |
| `can't open file ... collect_xg.py` | 리포 루트가 아닌 곳에서 실행 | `cd`로 리포 폴더로 이동 |

**⑤ 다 모으면**

1. `data\apifootball\` 폴더를 압축한다. 원본은 학습에만 쓰고 리포·웹에 올리지 않는다
2. 두 시즌을 한곳에 모은다: 팀원은 본인 구글 드라이브에 올려 Colab에서 쓰고, 영훈 몫(2023)은 비공개 링크로 받는다. 영훈은 두 시즌을 S3 `training/apifootball/`에 백업한다(AWS는 영훈 계정 하나라서)
3. Colab에서 경기 목록(날짜·팀)과 통계를 경기 ID로 합쳐 CSV 한 개로 만든다

**수집 스크립트** (`collect_xg.py`, 파이썬 표준 라이브러리만 사용)

```python
import argparse, json, os, pathlib, time, urllib.request

BASE = "https://v3.football.api-sports.io"
KEY = os.environ["APIFOOTBALL_KEY"]      # 키는 환경변수에서만 읽는다
OUT = pathlib.Path("data/apifootball")

def get(path):
    req = urllib.request.Request(BASE + path, headers={"x-apisports-key": KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(f"{path}: {body['errors']}")
    return body["response"]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seasons", nargs="+", type=int, required=True)
    p.add_argument("--limit", type=int, default=95)   # 오늘 쓸 최대 호출 수
    a = p.parse_args()
    used = 0
    for season in a.seasons:
        fx_file = OUT / f"fixtures_{season}.json"
        if not fx_file.exists():
            if used >= a.limit:
                break
            fx_file.parent.mkdir(parents=True, exist_ok=True)
            fx_file.write_text(json.dumps(get(f"/fixtures?league=39&season={season}")), encoding="utf-8")
            used += 1
            time.sleep(7)                     # 분당 호출 제한 대비
        fixtures = json.loads(fx_file.read_text(encoding="utf-8"))
        stat_dir = OUT / "stats" / str(season)
        stat_dir.mkdir(parents=True, exist_ok=True)
        for f in fixtures:
            if f["fixture"]["status"]["short"] != "FT":
                continue
            out = stat_dir / f"{f['fixture']['id']}.json"
            if out.exists():                  # 이미 받은 경기는 건너뜀
                continue
            if used >= a.limit:
                print(f"오늘 한도 도달: {used}회 사용, 내일 다시 실행")
                return
            out.write_text(json.dumps(get(f"/fixtures/statistics?fixture={f['fixture']['id']}")), encoding="utf-8")
            used += 1
            time.sleep(7)
    print(f"남은 경기 없음: {used}회 사용")

if __name__ == "__main__":
    main()
```

주의: 받은 원본 데이터는 학습에만 쓰고 공개 리포나 웹에 그대로 올리지 않는다. `data/`는 `.gitignore`에 넣는다.

## 3. 피처와 모델 고도화 단계

팀원 시안의 로지스틱 회귀를 1단계로 두고, 단계마다 Log Loss가 오르는지 확인한 뒤 다음으로 간다. 점수가 오르지 않는 단계는 버리고 이유를 기록한다.

**기본 피처 (팀원 시안)**: 두 팀의 차이로 만든다. Elo 차이, 최근 5경기 승점 차이, 평균 득점·실점 차이, 휴식일 차이, 홈/원정, 부상 결장 주전 수. '주전'은 예를 들어 시즌 출전 시간 상위 11명으로 정의한다(확정 필요).

| 단계 | 모델·피처 | 목적 |
| --- | --- | --- |
| 0 | 기준선 확률 (11-03 확인: ClubElo 경기별 확률 제공 중단 → 직접 계산한 Elo로 대체 제안, 아래 'ClubElo 중단 대응') | 비교 기준, 서비스 기본값 |
| 1 | 다항 로지스틱 회귀 + 기본 피처 | 기본 모델 (팀원 시안) |
| 2 | + xG 피처 (최근 N경기 xG·xGA) | 운이 섞인 득점 대신 경기력 반영 |
| 3 | Poisson / Dixon-Coles 득점 모델 | 두 팀 득점을 각각 예측해 승무패 확률 계산. 축구 예측 표준, 무승부(0:0·1:1) 보정. **4절 인플레이의 바탕** |
| 4 | LightGBM 등 부스팅 + 확률 보정 | 피처 간 복잡한 관계, 보정으로 확률 신뢰도 확보 |
| 5 | 라인업·부상 반영 | 서비스가 계산하는 예상 선발로 팀 전력을 매 경기 다시 계산. **우리 서비스만의 차별점** |
| 6 | 2\~5단계 앙상블 | 최종 모델 |

**ClubElo 중단 대응 (11-03, 제안)**: 서비스 1단계 확인 결과 ClubElo의 경기별 확률(Fixtures)은 'Fixtures API deactivated'로 제공이 중단됐고, 팀별 Elo 점수 조회도 여러 번 502 오류였다. 그래서 0단계 기준선과 Elo 피처를 **우리가 직접 계산한 Elo**로 바꾸는 것을 제안한다. 경기별 확률 중단은 확정이고, Elo 점수 API의 502는 일시적 장애일 수도 있어 11-04 재확인에서도 502여서(이틀 연속) 사실상 쓸 수 없는 소스로 보고, 영훈은 A안을 지지한다. 최종 결정은 팀원이 한다. 11-05: 영훈이 만든 기준선(2011년부터 갱신, K=30·HFA=60, 무승부는 Elo 차이를 다항 로지스틱 회귀로 변환, 롤링 2,096경기 Log Loss 0.9621)을 팀원에게 평가 요청했다. 채택되면 코드는 영훈이 서비스에 옮기고, 팀원도 학습 비교에 같은 기준선을 쓴다.

- 입력: football-data.co.uk 과거 시즌 결과 + 이번 시즌 결과(서비스 DB `matches`)
- 방식: 경기마다 결과에 따라 두 팀 점수를 갱신하는 표준 Elo(홈 어드밴티지 보정) → 경기 전 두 팀 점수 차이로 홈승·무·원정승 확률 계산(무승부 비율은 과거 데이터로 맞춤)
- 장점: 외부 서비스 중단과 무관하고, 같은 Elo를 1단계 이후 모델의 피처로도 쓴다
- 저장: 팀·날짜별 점수는 `team_elo`, 기준선 확률은 `elo-baseline-v1`로 `predictions`. 계산 위치(예측 Lambda 또는 적재 단계)는 팀원이 정한다
- 1절 목표의 '기준선'은 여기서 정한 기준선을 뜻한다
- **팀원이 조사해서 더 좋은 대안을 찾으면 그 방법으로 정한다.** 정해지면 영훈에게 알려 주면 서비스 쪽 수집(서비스 기획서 9절 collect-clubelo)과 기준선 연결을 맞춘다

**용어**

- xG(기대 득점): 슈팅 위치와 상황으로 계산한 '넣었어야 할 골 수'
- Dixon-Coles: 두 팀 득점을 포아송 분포로 예측하고 낮은 점수 결과를 보정하는 축구 전용 모델
- 확률 보정(calibration): '60%라고 한 경기가 실제로 60% 정도 이기도록' 맞추는 작업

**5단계 주의**: 예상 선발은 서비스의 규칙(rule-v1)으로 만든다. 직전 경기 선발에서 부상(i)·징계(s)·출전 불가(u)를 빼고, 출전 불투명(d)은 FPL 출전 가능성 50% 이상이면 포함한다. 과거 시즌 학습에는 같은 규칙을 과거 기록에 적용해야 학습과 실제 입력이 어긋나지 않는다.

**모델 쪽 확장 (서비스 기획서에서 옮겨옴, 11-02)**

- 부상 반영 재예측: FPL 부상·출전 가능성이 바뀌면 해당 경기 확률을 다시 계산해 `predictions`에 쓴다. 서비스는 최신 값을 표시만 한다
- 확률 근거: 계산에 쓴 피처와 영향도를 `features`(jsonb)에 함께 저장하면 서비스가 확률 옆에 근거를 보여준다(서비스 확장 4)
- 인플레이 확률 계산은 4절. 서비스는 라이브 통계 수집·화면·스케일링 시연만 맡는다

## 4. 인플레이 확률 (확장)

경기 중 **스코어·시간·카드뿐 아니라 팀 경기 양상과 선수 개인 퍼포먼스**를 반영해 확률을 계속 바꾼다. 11-02 테스트로 필요한 데이터를 모두 무료로 얻을 수 있음을 확인했다. 경기 전 모델(3절 0\~3단계)을 먼저 완성한 뒤 착수한다.

**교수님 피드백**: "맨시티 vs 하부리그 팀처럼 경기 전엔 한쪽이 이길 것 같아도, 실제 경기에서 비등하거나 오히려 밀리는 양상, 에이스가 부진하고 다른 선수가 활약하는 것을 반영하라." 같은 맥락에서 경기 중 접속이 몰릴 때의 스케일링·로드밸런싱도 보여주라는 주문이다(스케일링은 서비스 담당).

**연구 근거**: [A Bayesian Approach to In-Game Win Probability in Soccer](https://arxiv.org/pdf/1906.05029)는 경기 전 Elo를 출발점으로, 경기 중 카드·득점 기회·공격 패스·xT·경합 승률로 각 팀의 득점 속도(포아송)를 갱신한다. 확률 보정이 잘 됐고 로지스틱 회귀·랜덤 포레스트보다 점수가 좋았다. 우리 3단계 Dixon-Coles를 확장하는 방향이다.

| 반영할 것 | 데이터 | 무료 실시간 |
| --- | --- | --- |
| 스코어·시간·카드 | API-Football 라이브, FPL live | 가능 |
| 팀 경기 양상 | API-Football 경기 통계: xG, 슈팅(박스 안·밖, 유효), 점유율, 코너, 패스, 선방 | 가능 (테스트 확인) |
| 선수 개인 퍼포먼스 | FPL live의 BPS(패스·태클·슈팅 등을 합친 선수별 기여 점수), 골·도움·선방·수비 기여 | 가능 (갱신 지연은 실측 필요) |
| 중계 영상 분석 | - | 불가: 중계권 저작권, Learner Lab에 GPU 없음(EC2 large까지) |

**API-Football 무료 플랜 테스트 (11-02, 영훈)**: 무료 키로 PowerShell에서 직접 조회했다.

| 조회 | 결과 | 의미 |
| --- | --- | --- |
| `/status` | Free 플랜, 하루 100회 | 정상 |
| `/fixtures?league=39&season=2026` | 오류: "Free plans do not have access to this season, try from 2022 to 2024." | **시즌 조건 조회는 2022\~2024만** |
| `/fixtures?live=all` | MLS 등 진행 중 경기 목록, 두 번 조회 사이 68분 1:1 → 69분 2:1 | **라이브 조회 가능, 실시간 갱신** |
| `/fixtures/statistics?fixture=라이브 경기` | Portland 35분 xG 1.11 vs 0.07, 점유율 55:45, 슈팅 5:1 | **경기 중 팀 통계 가능** |
| `/fixtures?date=2026-11-01` → EPL만 필터 | Liverpool 0:1 Arsenal (fixture 1557453) | **날짜 조회는 이번 시즌 가능 (단, 무료는 어제·오늘·내일만, 11-03 확인)** |
| 위 경기 통계 | xG·슈팅·점유율·코너·카드·패스 전부 | **이번 시즌 EPL 통계 무료** |

주의: `live=39`처럼 리그 하나만 넣으면 형식 오류가 난다. `live=all`로 받고 `league.id == 39`로 걸러야 한다. 날짜는 UTC 기준이다. EPL 경기 중 라이브 조회는 아직 직접 확인하지 못했다.

**실제 사례: Liverpool 0:1 Arsenal (2026-11-02 01:30 KST)**

| 지표 | 리버풀 | 아스날 |
| --- | --- | --- |
| 점유율 | 56% | 44% |
| 슈팅 | 17 | 10 |
| 유효 슈팅 | 0 | 3 |
| xG | 1.12 | 1.02 |

점유율과 슈팅만 보면 리버풀 우세지만 유효 슈팅과 xG를 보면 팽팽한 경기였다. 어떤 지표를 쓰느냐가 '경기 양상' 판단을 바꾼다는 예로, 피처 선택의 근거가 된다.

**구성**

1. 학습: StatsBomb 이벤트를 분 단위로 묶어 **API-Football에서 받을 수 있는 항목과 같은 형태**(슈팅·유효 슈팅·점유율·코너·카드·xG)로 만든다. 학습과 실제 입력의 항목을 맞추는 것이 핵심이다
2. 비교 실험: '스코어+시간만' vs '+경기 양상' vs '+선수 퍼포먼스'를 분 단위 Log Loss로 비교해 효과를 숫자로 보여준다
3. 시연: 2015/16 경기를 실제 시간 흐름대로 재생하는 리플레이 라이브. 실제 경기가 없는 발표 당일에도 가능하다
4. 실제 경기: 대표 1경기를 몇 분마다 조회해 확률을 갱신한다

**알고 가는 제약**

- API-Football 통계는 '지금까지의 누적값'만 준다. 분 단위 기록은 서비스가 주기적으로 조회해 스냅샷으로 쌓는다
- xG는 회사마다 계산이 다르다. StatsBomb xG로 학습한 모델에 API-Football xG를 넣기 전에 분포를 비교해 보정한다
- 하루 100회라 3분 간격이면 경기당 약 40\~70회다. 라이브는 대표 1경기만 돌린다
- StatsBomb는 2015/16 데이터라 최근 전술과 차이가 있다. 평가는 이번 시즌에 쌓인 스냅샷으로도 따로 한다

## 5. 학습·배포 흐름

실험은 무료인 Colab에서 마음껏 반복하고, 확정된 모델만 S3에 올려 예측 Lambda가 읽는다. 예측은 경기 전 배치로 계산해 저장하고, 서비스는 저장된 값만 읽는다.

1. **실험 (Colab)**: 피처·단계 비교를 여러 번 반복한다. 크레딧을 쓰지 않는다
2. **보관 (S3)**: 학습 데이터 CSV는 `training/`, 확정 모델은 `models/{model_version}/`에 올린다
3. **최종 학습 (확장, SageMaker 노트북)**: 같은 코드로 S3 데이터를 읽어 한 번 학습하고 결과를 S3에 저장한다. 켜져 있는 동안 과금되므로 **쓰고 바로 중지**하고, 추론 엔드포인트는 만들지 않는다. Learner Lab 안내 문서상 SageMaker는 medium·large·xlarge만 지원하므로 계정에서 먼저 확인한다
4. **예측 (Lambda `predict-batch`, 팀원 담당)**: DB에서 예정 경기와 피처 재료를 읽고, S3 모델로 계산해 `predictions`에 쓴다

**모델 형식별 Lambda 패키징**

| 모델 | 저장 형식 | Lambda에서 돌리는 법 |
| --- | --- | --- |
| 로지스틱 회귀 (1\~2단계) | 계수 JSON | 순수 Python 소프트맥스. 라이브러리 불필요 |
| Poisson / Dixon-Coles (3단계) | 팀별 공격·수비 파라미터 JSON | 순수 Python으로 점수별 확률 합산 |
| LightGBM 등 (4단계\~) | 모델 파일 | Lambda 레이어(압축 해제 250MB 제한)나 컨테이너 이미지 필요. 학습 후 순수 Python 코드로 변환하는 방법도 검토 |

**Lambda 규칙**: DB 연결은 pg8000, 접속 정보는 환경변수로만 받고 코드·커밋에 넣지 않는다. 실행 역할은 LabRole. Learner Lab은 세션이 꺼지면 EventBridge 스케줄도 멈추므로, 예측도 수집처럼 **여러 번 돌려도 결과가 같게(멱등)** 만들고 세션 시작 시 밀린 경기를 다시 계산한다.

## 6. 서비스와의 연동 명세

두 문서가 만나는 곳은 **DB 테이블과 S3 경로뿐**이다. 모델은 서비스가 채운 테이블을 읽고 `predictions`에만 쓴다. 화면은 그 테이블만 읽는다. 이 절을 바꾸면 서비스 문서의 같은 내용도 함께 바꾼다.

**담당 경계**

| 작업 | 담당 |
| --- | --- |
| 외부 데이터 수집 → DB 적재 (경기·팀·Elo·선수·예상 선발) | 영훈 |
| Elo 기준선 확률 `elo-baseline-v1` 적재 (모델이 늦어도 서비스가 돌아가는 안전장치) | 영훈 |
| 학습 데이터 정리, 학습·평가, S3 업로드 | 팀원 |
| 예측 Lambda `predict-batch` (DB 읽기 → 계산 → `predictions` 쓰기) | 팀원 |
| 화면에 어떤 `model_version`을 보여줄지 설정, 없으면 기준선 표시 | 영훈 |
| (확장) 라이브 통계 수집 `live_match_stats` | 영훈 |
| (확장) 인플레이 예측 Lambda → `live_predictions` | 팀원 |

**모델이 읽는 테이블 (서비스가 채움)**

| 테이블 | 내용 |
| --- | --- |
| `matches` | 경기 ID(football-data.org 기준), 킥오프(UTC), 홈·원정 팀, 상태, 스코어 |
| `teams` | 팀 ID와 소스별 ID·이름 매핑 (football-data.org, FPL, ClubElo, API-Football) |
| `team_elo` | 팀·날짜별 Elo |
| `players` | FPL 선수 정보, 상태(i·s·u·d), 다음 경기 출전 가능성 |
| `player_match_stats` | 경기별 선수 기록 (선발 여부·출전 시간·골·도움 등) |
| `lineups` | 경기별 예상 선발(predicted)·공식 선발(official, API-Football)·실제 선발(actual) |
| `match_stats` | 경기 후 팀 통계 (점유율·슈팅·유효 슈팅·xG 등, API-Football). 이번 시즌 xG 피처에 쓸 수 있음 |

**모델이 쓰는 테이블: `predictions`** (PostgreSQL)

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| match\_id | integer | 경기 ID (football-data.org 기준) |
| model\_version | varchar | 예: `elo-baseline-v1`, `logreg-v1`, `dixoncoles-v1` |
| p\_home / p\_draw / p\_away | numeric(5,4) | 홈승·무·원정승 확률, 합 = 1 |
| predicted\_at | timestamptz | 계산 시각 (UTC) |
| features | jsonb | 계산에 쓴 피처 값 (확장: 확률 근거 표시용) |

서비스는 백엔드 설정값으로 정한 `model_version`의 행을 표시한다. **`predict-batch`는 킥오프 전 경기만 계산하고 덮어쓴다.** 그러면 킥오프 직전 마지막 값이 확정값으로 남고, 서비스의 AI 적중 배지와 모델 성적(시즌 적중률, 기준선 대비 Log Loss)은 이 값으로 판정한다. 비교를 위해 기준선 `elo-baseline-v1`은 서비스가 계속 함께 계산한다(방식은 3절 'ClubElo 중단 대응', 팀원이 결정).

**(확장) 인플레이 테이블 제안**: `live_match_stats`(match\_id, 경과 분, 수집 시각, 양 팀 통계 jsonb)와 `live_predictions`(match\_id, 경과 분, model\_version, p\_home·p\_draw·p\_away, predicted\_at). 형식은 착수 전에 확정한다.

**S3 경로**: `training/`(학습 데이터), `models/{model_version}/`(모델 파일과 평가 점수 파일).

**전달·배포 방식 (11-02)**: AWS 리소스는 영훈의 Learner Lab 계정 하나에 모두 둔다. Learner Lab은 다른 사람을 계정에 초대할 수 없고, 계정 2개를 연결하면 네트워크·권한 설정이 복잡해지기 때문이다.

1. 팀원은 모델 파일과 예측 코드를 GitHub 리포(`model/`, `lambdas/predict-batch/`)에 올린다
2. 영훈이 영훈 계정에서 모델 파일을 S3에 올리고 예측 코드를 Lambda에 배포한다. 모델이 바뀌면 같은 방식으로 다시 올린다
3. 팀원은 로컬 PostgreSQL(Docker)과 샘플 데이터로 예측 코드를 테스트한다. Lambda 코드도 결국 파이썬 함수라 로컬에서 똑같이 동작한다
4. 팀원 계정 크레딧은 SageMaker 학습 같은 실험에 쓴다

## 7. 일정

경기 전 모델을 4주 안에 3단계까지 끌어올리고, 남은 기간에 4\~6단계와 인플레이를 진행한다. 날짜는 제안이고 팀원이 조정한다.

| 기간 | 할 일 | 결과물 |
| --- | --- | --- |
| 1주 (11/3\~11/9) | 과거 경기 CSV 수집, 과거 xG 수집(2-1절), 팀 이름 통일, 0단계 점수 계산 | 경기별 한 줄 표, 기준선 Log Loss |
| 2주 (11/10\~11/16) | 기본 피처 + 누수 점검, 1단계 로지스틱 회귀 | 1단계 점수, 계수 JSON |
| 3주 (11/17\~11/23) | 2단계 xG, 3단계 Dixon-Coles | 단계별 점수표 |
| 4주 (11/24\~11/30) | `predict-batch` Lambda, S3 업로드, 서비스 DB와 연결 테스트 | 서비스에 팀원 모델 확률 표시 |
| 5주\~ (12/1\~마감) | 4\~6단계, 인플레이 모델(StatsBomb 학습 → 리플레이 시연) | 최종 모델, 인플레이 시연 |

모델이 늦어져도 서비스는 Elo 기준선으로 돌아가므로, 일정보다 **단계별 점수를 제대로 쌓는 것**을 우선한다.

## 8. 미정 사항과 참고 자료

**팀원이 정할 것**

- [ ] '주전' 정의 (예: 시즌 출전 시간 상위 11명)
- [ ] 학습에 쓸 시즌 범위와 검증 시즌
- [ ] `predictions` 형식 합의 (6절), 예측 실행 시점 (예: 하루 1회 + 세션 시작 시)
- [ ] StatsBomb 이용 조건 확인, 과거 xG 수집 시작 (2-1절, 팀원 2024 진행 중 / 영훈 2023 완료 11-07)
- [ ] SageMaker 최종 학습을 할지, 계정에서 지원 인스턴스 확인
- [ ] 4단계 이상 모델의 Lambda 패키징 방식

**같이 정할 것**

- [ ] 인플레이 방향을 교수님께 최종 확인 (11-03 해석: 영상은 중계권·GPU 문제로 제외, 경기 중 통계로 확률 갱신 + 부하 테스트로 스케일링 시연) (실시간 팀 통계는 API-Football 무료, 학습·시연은 StatsBomb 리플레이)
- [ ] EPL 경기 중 라이브 조회 한 번 더 확인
- [ ] `live_match_stats`·`live_predictions` 형식
- [ ] API-Football 키는 `.env`에만 보관하고 채팅·커밋·캡처에 남기지 않기

**참고 자료**

- [A Bayesian Approach to In-Game Win Probability in Soccer (arXiv 1906.05029)](https://arxiv.org/pdf/1906.05029)
- [StatsBomb: 2015/16 Big 5 Leagues Free Data Release – Premier League](https://blogarchive.statsbomb.com/news/the-2015-16-big-5-leagues-free-data-release-premier-league/)
- [API-Football 가격표](https://www.api-football.com/pricing)
- [FPL API Endpoints Reference 2026/27](https://dev.to/odeeb/fpl-api-endpoints-complete-reference-for-202627-5g3d)
- [AWS Academy Learner Lab – Foundational Services](https://cyberlab.pacific.edu/courses/comp175/resources/aws-academy/AWS_Academy_Learner_Lab-Foundational_Services.pdf)
- [FotMob 이용약관](https://www.fotmob.com/tos.txt) (비공식 소스를 쓰지 않는 근거)
