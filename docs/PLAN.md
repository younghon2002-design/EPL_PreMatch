# EPL 프리매치 · 서비스 구현 기획서

Nov 1, 2026 · @Won

## 1. 개요

흩어진 EPL 정보를 한곳에 모으고, **직접 만든 AI 모델의 승무패 확률**을 경기 전·중·후로 보여주는 웹서비스다. 프로젝트 1순위는 모델 성능과 편리한 UI/UX이다.

| 항목 | 내용 |
| --- | --- |
| 과목 | 클라우드 컴퓨팅 팀 프로젝트, 2인 |
| 마감 | 2026년 12월 19일쯤 (교수님 예상) |
| 실행 환경 | AWS Academy Learner Lab (us-east-1, 크레딧 $50) |
| 대상 리그 | 프리미어리그(EPL) 한정, 다른 리그는 여유 시 |
| 타깃 | EPL 경기 정보와 팀 소식·뉴스를 한 곳에서 보고 싶은 국내 EPL 팬 |

**기획 배경**

해외축구 정보를 보는 기존 선택지는 둘 다 한국 팬에게 불편하다. 해외 사이트는 믿을 만하지만 화면이 복잡하고 영어라 손이 잘 가지 않고, 국내 포털은 한국어지만 낚시성 기사가 많아 거부감이 든다.

| 구분 | 해외 사이트 (The Athletic 등) | 국내 포털 (네이버 스포츠 등) | 우리 서비스 |
| --- | --- | --- | --- |
| 신뢰도 | 공신력 높음 | 낚시성 기사가 많음 | BBC·The Athletic·Sky Sports만 사용 |
| 화면 | 정보가 많고 복잡함 | 기사 중심 | 직접 설계한 깔끔한 UI/UX |
| 언어 | 영어 | 한국어 | 한국어 (뉴스는 한국어 제목·AI 요약 + 원문 링크) |

그래서 공신력 있는 해외 출처의 정보와 한국 팬에게 편안한 화면을 합쳐, **한국 팬을 위한 최고의 해외축구 사이트**를 만든다.

여기에 **예측 요소**를 더한다. 해외에서는 스포츠 결과를 예측하는 예측시장이 빠르게 커지고 있다. Kalshi·Polymarket의 월 거래량은 2025년 9월 50억 달러 미만에서 2026년 4월 약 240억 달러로 늘었고, Kalshi 거래의 약 80%가 스포츠다(2024년 7월 이후, Pew Research·The Block). '누가 이길까'를 숫자로 보는 것 자체가 팬에게 재미있는 콘텐츠라는 뜻이다. 우리는 돈을 거는 방식이 아니라, **직접 만든 AI 모델의 승무패 확률**과 팬 투표(AI vs 팬)로 경기 보는 재미를 더하는 엔터테인먼트 요소로 넣는다.

**목적**

1. **흩어진 정보를 한곳에**: 경기 일정·결과, 순위, 스쿼드·부상자, 팀별 EPL 뉴스가 여러 사이트에 흩어져 있다. 이렇게 파편화된 정보들을 한 곳에서 깔끔한 UI를 통해 뛰어난 UX를 제공하여 찾아볼 수 있게 하는 것.&#32;
2. **승무패 확률 예측 모델 개발**: 수집한 데이터로 경기 결과(홈승·무·원정승) 확률을 예측하는 모델을 직접 만들고, 그 결과를 서비스에 붙인다

**핵심 가치**

- 경기 정보·순위·팀 소식·뉴스를 한 화면에서 본다 (시간은 한국 시간으로 표시)
- 직접 개발한 모델이 경기 전에 홈승·무·원정승 확률을 보여준다. 기한이 된다면 주요 경기 1\~2경기는 실시간으로 선수들의 세부스탯을 기반으로 승,무,패 확률이 조정되도록 구현.
- 로그인 없이 누구나 결과를 찍어보고, AI 예측과 팬 예측을 나란히 비교한다

정보 허브가 모은 데이터가 그대로 예측 모델의 학습 재료가 되고, 모델 결과가 다시 화면에 표시되는 하나의 데이터 흐름이 이 서비스의 뼈대다.

## 2. 범위

마감(12월 19일쯤)까지는 MVP 9개만 완성하고, 확장 기능은 MVP가 끝난 뒤에 번호 순서대로 착수한다. 발표와 평가에서도 MVP와 확장을 분리해서 말한다.

**MVP 안의 우선순위 (11-03)**: A부터 만들고, **A·B는 마감(12월 19일쯤)까지 반드시 끝내는 목표**다. C는 A·B가 끝난 뒤 여유가 있을 때 한다.

| 등급 | 포함 | 비고 |
| --- | --- | --- |
| A · 필수 | AWS 구성(EC2·ALB·Auto Scaling·RDS·Lambda·EventBridge·S3), 홈 시즌 일정, 경기 상세 기본(경기 정보·AI 확률·팬 투표), 팀 순위, 팀 상세(스쿼드·부상), 뉴스 한국어 요약 | 클라우드 과목 평가의 중심, 서비스의 뼈대 |
| B · 필수 | 라인업 3단계(예상·공식·실제) + 피치, 선수 페이지 + 경기별 기록 그래프, 경기 통계, 모델 성적, 시즌 AI vs 팬 | 서비스 차별점 |
| C · 여유 시 | 선수 순위 탭, 최근 맞대결, 라인업 선수 서랍 | 없어도 화면 흐름이 끊기지 않음 |

**일정 판단 (11-03)**: 마감은 12월 19일쯤(교수님 예상)이고, 12월 10일 전후부터 시험 기간이다. 프론트엔드는 팀원이 모델 1차 완성 후 합류해 함께 한다. 일정은 미리 잡지 않고, 작업하면서 실제 속도를 보고 판단한다.

| 구분 | 기능 | 완료 기준 |
| --- | --- | --- |
| MVP | 경기 일정·결과 | 시즌 전체 경기가 KST로 표시되고, 종료 경기는 스코어가 보인다 |
| MVP | 리그 순위표 (팀 순위 + 선수 순위) | 팀 순위(순위·승무패·득실·승점·최근 5경기 폼)와 선수 순위(득점·도움·공격포인트 등 항목별 상위, 누르면 선수 페이지) 탭이 보인다 |
| MVP | 팀 페이지 | 시즌 주요 선발이 피치에 배치되고, 1군 스쿼드와 부상·결장 선수(상태 메모, 출전 가능성)가 보이고, 남은 경기와 팀 관련 뉴스로 이어진다 |
| MVP | 경기 라인업 | 경기 전엔 자체 계산 예상 선발, 공식 발표 후(PL 공식 발표는 킥오프 75분 전이지만 API-Football에는 20~25분 전에 들어온다, 11-21·22 실측)엔 API-Football 공식 선발, 경기 후엔 실제 선발로 바뀌고 예상 적중 수가 표시된다. 선수를 누르면 서랍이 열려 경기 전엔 상태와 최근 5경기 기록, 경기 후엔 그 경기 스탯이 보인다 |
| MVP | 선수 페이지 | 팀 페이지 스쿼드에서 선수를 누르면 시즌 스탯·상태(부상·출전 가능성)·남은 일정·경기별 기록이 보인다. 별도 메뉴는 두지 않는다 |
| MVP | 선수 경기별 기록 | 선수 페이지에서 라운드별 출전 시간·골·도움·xG를 막대 그래프와 목록으로 본다 |
| MVP | AI 확률 표시 | 모델이 저장한 확률(홈승·무·원정승, 합 1)을 경기 카드와 경기 상세에 표시하고, 없으면 Elo 기준선을 표시한다. 확률 옆에 모델 성적(시즌 적중률·기준선 대비 점수)을, 경기 후에는 AI 적중 배지와 팬 투표 결과 비교를 함께 보여준다(별도 성적표 화면 없음). 확률 계산은 모델 기획서 담당 |
| MVP | 팬 투표 | 로그인 없이 1클릭 투표, 킥오프 후 마감, 투표하면 집계 비율 공개, 시즌 AI vs 팬 적중률 표시 |
| MVP | 뉴스 (한국어 제목·AI 요약 + 원문 링크) | BBC·Sky Sports·The Athletic RSS를 팀별로 모아 한국어 제목과 1\~2문장 AI 요약을 보여주고, 원문 제목·출처·링크를 함께 표시 |
| 확장 1 | 키워드 검색 | 상단 검색창에 팀·선수 이름(한글·영문·별칭, 예: 맨유·Man Utd)이나 단어를 넣으면 팀·선수·뉴스 결과가 묶여 나온다. LLM 호출 없음 |
| 확장 2 | 인플레이 화면 + 라이브 통계 수집 + 스케일링 시연 | 대표 1\~2경기의 라이브 통계를 수집해 경기 중 확률 변화를 표시(또는 과거 경기 리플레이), 부하 테스트(k6로 가짜 접속자를 대량으로 만들어 경기 중 접속 폭주를 재현)로 ALB 분산·Auto Scaling 확장 시연. 교수님 피드백의 '실시간 영상'은 중계권·GPU 문제로 제외하고 경기 중 통계로 해석(11-03, 교수님 최종 확인 필요). 인플레이 확률 계산은 모델 기획서 4절 |
| 확장 3 | 게시판 (자유 / 소식) | 로그인 없이 닉네임 + 비밀번호로 글·댓글을 쓰고 수정·삭제한다. 목록(페이지 나누기)·상세·댓글, 관리자 삭제, IP당 작성 횟수 제한. 소식 글에는 '사용자 작성' 표시로 뉴스(공신력 출처)와 구분. 추천·이미지·검색·신고는 나중에 |
| 확장 4 | 확률 근거 표시 | 모델이 근거(features)를 넘겨주면 확률 옆에 가장 크게 작용한 요인을 표시 |
| 확장 5 | LLM 자연어 검색 | "아스널 부상 소식" 같은 문장을 LLM이 검색 조건(JSON)으로 바꾸고, 결과는 키워드 검색과 같은 DB 조회로 보여준다. API 키는 EC2에만, IP당 횟수 제한과 같은 질문 캐시 |
| 확장 6 | 관심 팀 설정 | 로그인 없이 좋아하는 팀을 고르면 브라우저에 저장하고, 홈에서 그 팀 경기·뉴스를 먼저 보여준다 |
| 확장 7 | LLM 답변형 검색 (RAG) | DB에서 찾은 기사·경기만 근거로 3줄 답변 + 출처 링크 |
| C2 (11-20 합의, 11-27 서버) | 예측 게임: 닉네임 프로필(비밀번호·이메일 없음) · 가상 포인트 · 이번 라운드 주요 매치 5경기 예측 · 정산 · 예측 순이익 랭킹(모델 기준선과 비교) · 시즌 우승팀 예측(저장만) · 꾸미기 상점 | 다른 기기에서 복구 코드로 이어진다. 서버가 여러 대여도 같은 쿠키로 이어지고(무상태), 동시 요청에도 포인트가 어긋나지 않으며, 정산은 한 번만 된다. **가상 포인트만**(충전·환전·선물·현금화 없음). intent `docs/intent/stage-c2-game-server.md`, 규칙 `docs/api/conventions.md` 'C2 예측 게임' |
| 제외 | 비밀번호·이메일 로그인 (11-20부터 '개인 랭킹'은 C2 예측 게임으로 대신함) | 범위 과다, HTTPS가 없어 비밀번호를 평문으로 받게 된다 |
| 제외 | 라이브 스코어 | 전 경기 문자중계·라이브 스코어 화면은 만들지 않음 (API-Football 무료 하루 100회 제한). 인플레이용 대표 1경기만 예외 (확장 2) |

**공통 완료 기준**: 모든 화면은 모바일 폭(390px)에서도 깨지지 않고 데스크톱과 같은 정보를 볼 수 있다. 모든 시각은 KST로 표시하고, 데이터가 없거나 수집이 실패했을 때도 빈 화면 대신 안내 문구를 보여준다.

## 3. 화면 구조와 기능 명세

로그인 없는 서비스로, 메뉴는 홈·순위·팀·뉴스 4개(확장 시 게시판 추가)다. 모든 화면은 KST 시간과 '최근 업데이트 ○시간 전'을 표시한다.

| 화면 | 주요 구성 | 주 데이터 | 단계 |
| --- | --- | --- | --- |
| 홈 | 네이버 스포츠처럼 가운데에 이번 시즌 경기 일정(날짜·라운드 이동, 킥오프 KST, AI 확률 막대, 종료 경기 스코어), 양쪽에 주요 뉴스와 순위 요약. 모바일은 일정 → 뉴스 → 순위 순으로 세로 배치 | matches, predictions, news\_articles, standings | MVP |
| 경기 상세 | 스코어·득점, AI 확률, 팬 투표, **라인업**(경기 전 예상 → 공식 발표 후 공식 → 경기 후 실제 선발 + 적중 수, 왼쪽 경기 정보 영역), AI 영역에 모델 성적(시즌 적중률·기준선 대비), 결과 확정 후 AI 적중 배지와 AI vs 팬 결과, 라인업에서 선수를 누르면 서랍(경기 전: 상태+최근 5경기 / 경기 후: 그 경기 스탯). 구성은 아래 '경기 상세 2단 구조' 참고 | matches, predictions, vote\_counts, lineups | MVP |
| 순위 | 팀 순위(리그 테이블, 최근 5경기 폼) / 선수 순위(득점·도움·공격포인트 탭, 같은 기록은 공동 순위 1·1·3) | standings, players | MVP |
| 팀 상세 | 팀 개요, **시즌 주요 선발 피치 배치** (6-1절 규칙), 포지션별 1군 스쿼드(이적·임대 u·미등록 n 제외)(선수를 누르면 선수 페이지), 부상·결장 선수, 남은 경기, 팀 관련 뉴스 | teams, players, matches | MVP |
| 선수 페이지 | 팀 상세 스쿼드에서 진입: 시즌 스탯, 상태(부상 메모·출전 가능성), 남은 일정, 경기별 기록 그래프 / 확장: 관련 뉴스 | players, player\_match\_stats | MVP |
| 뉴스 | 팀별 필터, 한국어 제목·AI 요약 + 원문 제목·출처·링크 | news\_articles | MVP |
| 게시판 | 자유·소식 탭, 글 목록·상세·댓글, 소식 글에 '사용자 작성' 표시 | posts, post\_comments | 확장 3 |
| 검색 | 모든 화면 상단 검색창, 결과를 팀·선수·뉴스로 묶어 표시 / 확장: 같은 검색창에서 자연어 질문 | teams, players, news\_articles (별칭은 teams·players의 aliases 컬럼) | 확장 1 |

**경기 상세 2단 구조**: 경기 자체의 정보와 AI 예측을 같은 무게로 보여준다. 데스크톱은 왼쪽 경기 정보(넓게) / 오른쪽 AI 패널(좁게, 스크롤해도 따라옴), 모바일은 AI 요약 카드를 위에 두고 경기 정보를 아래로 잇는다. 예시 화면은 목업 캔버스의 '경기 상세 · 2단 구조 예시'.

| 경기 상태 | 경기 정보 (왼쪽) | AI 패널 (오른쪽) |
| --- | --- | --- |
| 경기 전 | 경기장·라운드·킥오프, 두 팀 비교(순위·승점·득실·최근 5경기), 최근 맞대결, 부상·결장, 예상 선발(선수 클릭 → 서랍: 상태+최근 5경기), 두 팀 관련 뉴스 | 승무패 확률, 모델 시즌 성적, 팬 투표 |
| 경기 중 | '경기 중' 표시 | 투표 마감, (확장 2) 실시간 확률 |
| 경기 후 | 스코어·득점자, 경기 통계(점유율·슈팅·유효 슈팅·xG), 실제 선발 + 예상 적중 수(다르게 나온 선수 표시), 서랍: 그 경기 스탯, 관련 뉴스 | 확률 + AI 적중 배지, 팬 투표 결과와 AI vs 팬 |

새 데이터: 경기 통계는 API-Football 무료(경기당 1회, 라운드당 약 10회, 11-02 테스트로 확인). 최근 맞대결은 football-data.org 무료로 조회되지만 승·무·패 집계가 0으로 와서(11-03 확인), 경기 결과로 직접 계산한다. 부상·결장은 FPL의 현재 상태라 경기 전 칸에만 둔다(끝난 경기에서 보이면 그 경기에 뛴 선수도 결장처럼 보임, 11-09 확인).

**공통 규칙**

- 시간은 DB에 UTC로 저장하고 화면에서 KST로 변환한다
- 기사 이미지는 쓰지 않는다. 선수 사진은 API-Football 얼굴 사진만 이름 옆 프로필 크기로 쓰고(11-20 합의, 5단계 `photoUrl`, 짝이 없으면 이니셜 원형 배지), 다른 사이트 사진은 쓰지 않는다. 피치의 선수는 이니셜 원형 배지 + 상태 배지
- 하단 고지문: 데이터 출처, '비상업 학습 목적의 수업 프로젝트', 'AI 확률은 참고용 통계이며 베팅 정보가 아님'
- 디자인은 Claude Design으로 시안을 여러 개 뽑아 비교한 뒤 구현한다. 참고 사이트: FotMob, SofaScore(정보 밀도), Opta Analyst(확률 표시 방식), 네이버 스포츠 해외축구(KST 표기), 이외에도 더 좋은 디자인을 레퍼런스할 수 있는 곳을 찾아서 시안을 뽑는다.

## 4. 데이터 소스

모든 소스는 무료이고 비공식 소스(스크래핑·내부 API)는 쓰지 않는다. 외부 API는 Lambda만 호출한다(사용자 요청마다 외부 API를 부르지 않는다). 위키백과 이적 표(12-1)는 MediaWiki 공식 API(`action=parse`)로 받은 위키텍스트(CC BY-SA 4.0)를 읽는 것이라 화면 스크래핑이 아니다. 형식이 바뀌면 조용히 넣지 않고 실패한다.

| 소스 | 용도 | 인증 | 한도·주의 | 단계 |
| --- | --- | --- | --- | --- |
| [football-data.org](https://www.football-data.org) | 일정·결과·순위·엠블럼(crest) | 무료 토큰(`X-Auth-Token`) | 무료 플랜 분당 10회, 무료 12개 대회, 스코어·일정 지연 제공, 라이브·라인업은 유료. 시각은 UTC, `season`은 시작 연도 | MVP |
| FPL API (`fantasy.premierleague.com/api/`) | 선수 통계·부상 상태 메모·출전 가능성, 선수 순위(득점·도움), 팀 strength, 경기별 출전·선발 기록(예상 선발 계산·선수 서랍·선수 페이지: element-summary, event live), 라운드 베스트 11(`dream-team/{event}`, 12-5: FPL 공식 라운드 베스트 11, 선정 기준 'FPL 라운드 점수'를 응답 `basis`로 밝힘) | 없음 | 비공식·무문서, CORS 헤더 없음(백엔드에서만 호출), EPL 전용. Lambda에서 호출 200 응답 실측 확인(2026-11-01). 베스트 11은 라운드가 finished·data_checked일 때 한 번만 받고 고정(평소 주 1회) | MVP |
| ClubElo (`api.clubelo.com`) — 사용 안 함 | 쓰지 않는다. 경기별 확률 제공 중단, Elo API 장애(11-03·11-04 502). Elo는 직접 계산(5절) | 없음, CSV | - | MVP |
| BBC Sport · Sky Sports · The Athletic RSS | 뉴스(제목 + 요약문) | 없음 | 공통 2개 + 구단별 60개, 모두 62개를 `lambdas/collect_news/feeds.json`에 정리(11-25 확인: BBC·Athletic·Sky 20팀) | MVP |
| Gemini API (`gemini-3.5-flash-lite`) | 뉴스 한국어 제목·요약 | AI Studio 키(`GEMINI_API_KEY`, 결제 연결 안 한 프로젝트) | 11-25 확인: 무료 한도 RPM 15·TPM 250K·RPD 500(프로젝트 단위, 태평양 시간 자정 초기화), 2.5 계열은 새 사용자에게 404, 3.8-flash는 503·RPD 20. 무료 티어 입력은 Google 제품 개선에 쓰일 수 있음(RSS 공개 문장만 보낸다). Amazon Bedrock은 Learner Lab에서 막혀 있다(11-25) | MVP |
| football-data.co.uk (+ 과거 xG는 538·API-Football) | 모델 학습용 과거 경기·배당, 이번 시즌(2026/27) 경기별 xG(HxG·AxG)·배당 | 없음 | Understat는 스크래핑 성격이라 비공식 소스 금지 원칙에 따라 쓰지 않는다. 과거 xG는 538 spi\_matches(2016/17\~2022/23, CC BY 4.0) + API-Football 무료 경기 통계(2023/24 영훈, 2024/25 팀원 키로 수집). 2025/26은 API-Football 경기 ID 조회로 받을 수 있어(11-08 확인) 팀원이 모델에 쓰기로 했고 영훈이 수집 중(모델 기획서 2절). 2026/27 CSV는 개막전부터 HxG·AxG가 있어 이번 시즌 xG는 이 파일로 채운다(API-Football 경기 통계 xG도 경기 ID 조회로 지난 경기까지 받을 수 있어 1\~9라운드 원본을 11-08에 소급 저장, 비교용) | 모델 |
| API-Football (무료, 하루 100회) | 경기 통계 (경기 후), 실제·공식 선발 라인업·포메이션·선수 위치(grid) (경기 ID 1회 조회로 통계와 함께 옴 11-08, 킥오프 전 반영 시점은 실측 필요), 라이브 통계 (확장 2), 선수 평점(12-5, 같은 경기 ID 조회 응답의 `players[].games.rating`, 추가 호출 0) | 경기 상세 경기 통계·라인업 평점, 선수 페이지 경기별·시즌 평균 평점, 인플레이 | season 조회는 2022\~2024만. 날짜 조회는 UTC 어제·오늘·내일만, 경기 ID 조회는 지난 경기·2025·2026 시즌 모두 가능, 여러 ID 한 번에(ids=)는 막힘(11-08). 키는 .env에만 | MVP |
| 영어 위키백과 (MediaWiki API) | 이적·임대 (2025 여름·2025–26 겨울·2026 여름, 선수 페이지·팀 상세) | 없음 (User-Agent: 프로젝트 이름 + 저장소 주소) | CC BY-SA 4.0: 화면에 "출처: 위키백과 (CC BY-SA 4.0)" + 원문 링크. 이적 시장 기간에만 하루 1회 | 12-1 |
| 위키데이터 (SPARQL) | 선수 경력(소속 팀 P54, 연도 수준), 한국어 라벨(검수 참고) | 없음 (같은 User-Agent) | CC0(출처 표시 의무 없음, 데이터 출처 목록에는 적음). 서버 제한 60초. 수동만 | 12-1 |

API-Football은 12-1부터 팀 명단(`/players/squads`, 사진 짝·등번호, 수동 20회)도, football-data.org는 대회 팀 명단(국적·생년월일, 세션마다 1회)도 받는다.

**라인업 소스 조사 결과 (2026-11-02)**: 경기 전 확정 라인업을 무료로, 약관 문제 없이 받는 소스는 찾지 못했다. 그래서 예상 선발은 FPL 데이터로 직접 계산하고, 공식·실제 선발은 API-Football을 쓴다(6-1절).

| 소스 | 결과 |
| --- | --- |
| API-Football 무료 | season 조회는 2022\~2024만이지만 경기 ID 조회는 이번 시즌도 가능(11-02 테스트). 공식 선발·포메이션 무료 조회 확인(11-02, 리버풀-아스날) → 킥오프 전 공식 선발에 사용 |
| TheSportsDB 무료 키 | 직접 테스트 결과 라인업이 5명까지만 반환, 데이터 오류 포함 |
| balldontlie EPL | 라인업은 유료 티어($9.99/월)부터 |
| ESPN·네이버 스포츠·FotMob·SofaScore | 비공식 내부 API 또는 크롤링 → 약관·라이선스 문제로 제외 |
| premierleague.com·구단 공식 사이트·X 크롤링 | 11-09 검토: 크롤링 자체는 불법이 아니지만(대법원 2021도1533), PL 약관은 개인 이용만 허용하고 재배포·DB 생성을 금지, X는 2023년부터 스크래핑 금지 → 우리 서비스는 재배포라 쓰지 않음. API-Football이 늦으면 화면에 '공식 발표 확인 중' 표시 |

**팀·선수 ID 매핑**: football-data.org, FPL, API-Football, football-data.co.uk는 팀 ID와 이름 표기가 서로 다르다. 팀은 20개뿐이므로 `teams` 테이블에 소스별 ID·이름을 손으로 매핑해 고정한다. 선수는 FPL ID를 기준 키로 쓴다.

**사용하지 않기로 한 소스**: 네이버 뉴스(출처 신뢰도), X·파브리지오 로마노(API 유료, 크롤링은 약관 위반), Guardian 본문의 AI 입력(무료 키 약관상 상업 키 범주), FBref(2026년 1월 고급 통계 삭제), Understat(스크래핑 성격), Stats Perform/Opta(기업 견적제, 개인 접근 불가), TheSportsDB(엠블럼은 football-data.org로 대체).

## 5. AI 승무패 확률 (예측 모델 연동)

예측 모델은 팀원이 별도 문서 EPL 프리매치 · 예측 모델 기획서에서 담당한다(11-02 분리). 모델 성능이 프로젝트 1순위이고, 목표·학습 데이터·모델 단계는 그 문서에 있다. 서비스는 아래 연동 명세만 지키면 모델과 병렬로 개발할 수 있다. 명세를 바꾸면 두 문서를 함께 고친다. 모델에 관한 내용(기준선 계산 방식, 성적 지표, 예측 규칙)의 원본은 모델 기획서이고, 팀원의 추가 조사에 따라 언제든지 바뀔 수 있다. 바뀌면 이 절과 관련 절을 모델 기획서에 맞춘다.

- **담당 경계**: 서비스(영훈)는 외부 데이터를 DB에 적재하고 Elo 기준선 `elo-baseline-v1`을 먼저 연결한다. 팀원은 학습과 예측 Lambda `predict-batch`까지 맡아 `predictions`에 쓴다
- **모델이 읽는 테이블**: `matches`, `teams`, `team_elo`, `players`, `player_match_stats`, `lineups`(예상·공식·실제), `match_stats`(경기 후 팀 통계·xG) (컬럼 상세는 10절). 팀원 모델(11-07 확인)은 경기별 팀 xG가 1순위 피처라, 이번 시즌 xG를 숫자 컬럼으로 저장한다(10절 V4). 피처 계산 코드는 학습과 predict-batch가 model/의 같은 모듈을 쓴다
- **화면 표시**: 백엔드 설정값(환경변수)으로 정한 `model_version`의 행을 표시하고, 없으면 기준선 `elo-baseline-v1`을 표시한다
- **표시 규칙 (11-05)**: 위 규칙은 경기 목록·팀 상세·선수 페이지·경기 상세·AI 적중 배지가 모두 백엔드의 한 메서드로 따르고, 응답에 어느 모델인지(modelVersion)를 함께 내린다. 킥오프가 지난 경기는 킥오프 전에 계산된 행(predicted\_at < kickoff\_at)만 인정하며, 둘 다 없으면 확률을 비운다. 적중 배지는 사용자가 실제로 본 확률로 판정하고, 모델 성적은 설정 모델만 집계한다
- **예측 확정 시점**: `predict-batch`와 기준선 계산은 **킥오프 전 경기만** 계산하고 덮어쓴다. 킥오프 직전 마지막 값이 그대로 남고, AI 적중 배지와 모델 성적은 이 값으로 판정한다. 결과를 본 뒤 확률이 바뀌면 적중 판정이 의미 없어지기 때문이다
- **기준선 `elo-baseline-v1`**: ClubElo를 쓸 수 없어 직접 계산한 Elo를 쓴다. 영훈이 만든 기준선(2011년부터 갱신, K=30·HFA=60, 무승부는 Elo 차이를 다항 로지스틱 회귀로 변환, 롤링 2,096경기 Log Loss 0.9621)을 제안했고 팀원이 평가 중이다(11-05). 계산 방식은 팀원과 합의하고 코드는 영훈이 맡는다. 3단계 수집 직후 바로 연결한다. 늦으면 그 전 경기들은 킥오프 전 기준선 예측이 없어 성적 비교에서 빠진다. 팀원 모델로 바꾼 뒤에도 성적 비교를 위해 계속 함께 계산하고, 서비스는 모델이 늦어도 화면이 돌아가도록 먼저 연결만 한다
- **모델 성적 (AI 패널)**: 대상은 이번 시즌 종료 경기 중 화면 모델과 기준선 예측이 모두 있는 경기다. 적중 = 가장 높은 확률의 결과가 실제 결과와 같음. 시즌 적중률 = 적중 수 ÷ 대상 경기 수(예: 54/100 · 54%). 기준선 대비 = 두 모델의 Log Loss(실제 결과에 준 확률의 −ln 평균, 낮을수록 좋음) 비교로, 화면에는 '기준선보다 나음/못함'을 보여주고 수치는 툴팁에 둔다. Spring Boot가 조회 때 계산한다. 지표 정의는 모델 기획서 1절을 따른다. 팬과의 비교는 6절. 화면 모델과 기준선 모두 킥오프 전에 계산된 행만 대상이다
- **모델 파일**: S3 `models/{model_version}/`, 학습 데이터는 `training/`

**전달·배포 방식**: AWS 리소스는 영훈 계정 하나에 모두 둔다. 팀원은 모델 파일과 예측 코드를 리포(`model/`, `lambdas/predict-batch/`)에 올리고, 영훈이 S3 업로드와 Lambda 배포를 한다. 팀원은 로컬 PostgreSQL(Docker)로 테스트하고, 팀원 계정 크레딧은 SageMaker 같은 실험에 쓴다.

**`predictions` 테이블 (PostgreSQL)**

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| match\_id | integer | 경기 ID (football-data.org 기준) |
| model\_version | varchar | 예: `elo-baseline-v1`, `logreg-v1`, `dixoncoles-v1` |
| p\_home / p\_draw / p\_away | numeric(5,4) | 홈승·무·원정승 확률, 합 = 1 |
| predicted\_at | timestamptz | 계산 시각 (UTC) |
| features | jsonb | 계산에 쓴 피처 값 (확장: 확률 근거 표시용) |

**(확장) 인플레이 확률과 스케일링 시연**: 교수님 피드백에 따라 경기 중 양상과 선수 퍼포먼스로 확률이 바뀌는 화면을 만든다. 서비스는 API-Football 라이브 통계를 몇 분마다 `live_match_stats`에 쌓고(무료 플랜 확인 완료, 하루 100회라 대표 1경기), 팀원 Lambda가 `live_predictions`를 쓴다. 경기 중 접속이 몰리는 상황을 부하 테스트(k6 등, 8-b는 조회 API만, C2가 생기면 예측 제출도. 11-25)로 만들어 ALB 분산과 Auto Scaling 확장을 보여준다. 데이터·모델 세부는 모델 기획서 4·6절.

## 6. 팬 투표 설계

로그인 없이 경기별 홈승·무·원정승 **카운트 3개만 저장**하는 익명 집계 방식이다. 누가 투표했는지는 저장하지 않으므로 사용자 테이블도, 개인 적중률도 없다.

**규칙**

1. 예정 경기에서만 투표할 수 있고, 서버가 킥오프 시각(UTC)을 넘긴 요청은 거부한다(409)
2. 중복 방지는 브라우저 localStorage에 `voted:{match_id}`를 저장해 버튼을 비활성화하는 수준으로 한다
3. 투표 전에는 참여 수만 보여주고, 투표하면(이 브라우저의 localStorage 기록 기준) 집계 비율(%)을 공개한다. 킥오프 후에는 누구나 비율을 본다. 다른 팬의 비율을 먼저 보면 다수 쪽을 따라 찍게 되어 팬 예측이 흐려지기 때문이다. 익명 방식이라 서버는 누가 투표했는지 모르므로, API는 항상 집계를 내려주고 화면에서만 가린다
4. 경기 종료 후 결과와 함께 'AI 최다 확률 결과'와 '팬 최다 득표 결과'의 적중 여부를 나란히 표시한다. AI는 킥오프 직전 확정값(5절)으로 판정한다. 팬 최다 득표가 동률이면 '팬 의견 갈림'으로, 0표면 팬 적중은 표시하지 않는다
5. **시즌 누적 AI vs 팬**: AI 패널에 '이번 시즌 적중률 · AI n% vs 팬 m%'를 한 줄로 표시한다. 공정하게 비교하려고 대상은 종료 경기 중 AI 확정 예측과 팬 투표(1표 이상, 동률 제외)가 모두 있는 경기로 같게 맞춘다. Spring Boot가 조회 때 `matches`·`predictions`·`vote_counts`로 계산한다
6. 연기된 경기(상태 POSTPONED)는 투표를 막고, 새 일정이 잡히면 기존 집계를 이어서 쓴다

**구현 메모**

- 테이블 `vote_counts(match_id PK, home, draw, away, updated_at)`
- 증가는 `UPDATE vote_counts SET home = home + 1 WHERE match_id = ?`처럼 DB에서 원자적으로 처리해 동시 요청에도 숫자가 꼬이지 않게 한다
- API: `POST /api/matches/{id}/vote` (body `{"choice":"HOME"|"DRAW"|"AWAY"}`), 집계는 경기 상세 응답에 포함
- 오류 응답: 잘못된 선택값 400, 없는 경기 404, 킥오프 후·연기 경기 409
- 부하 테스트(확장 2)는 조회 API로만 한다. 투표 API에 부하를 주면 집계가 오염된다

**알고 가는 한계**: localStorage는 브라우저 데이터를 지우면 다시 투표할 수 있어 어뷰징을 완벽히 막지 못한다. 수업 시연 범위에서는 허용하고, 발표 때 '익명 집계라 정밀한 중복 방지는 하지 않음'이라고 밝힌다.

## 6-1. 라인업과 선수 상세

경기 전에는 **FPL 데이터로 직접 계산한 예상 선발**을, 경기 후에는 **API-Football 실제 선발(포메이션·선수 위치 포함, FPL 선발 기록과 대조)**을 보여준다. 그 사이 공식 발표가 나오면 API-Football 공식 선발로 바꿔 보여준다(아래 '공식 선발'). 예상 선발은 외부 라인업을 가져오지 않고 직접 계산하므로 비용 0원·약관 문제 없이 자동으로 돈다. 확률 예측처럼 경기 전 배치로 계산해 저장한다.

**공식 선발 (11-02 추가)**: API-Football 무료로 공식 선발과 포메이션이 조회된다(11-02 확인). 공식·실제 선발은 포지션 개수 근사 대신 이 포메이션을 쓴다. 이름 표기가 FPL과 다르므로(예: R. Araújo) 매핑한다(FPL은 등번호를 제공하지 않음, 11-03 확인). 실제 선발은 그 경기 FPL 선발 11명 안에서 이름·포지션으로 짝짓고, 찾은 짝은 players.apifootball\_id(V6)에 저장한다(3-3a: 1\~10라운드 2,200명 매핑률 100%, FPL 선발과 다른 경기 0). 공식 선발은 저장된 짝을 먼저 쓰고, 없으면 그 팀 현재 스쿼드에서 찾는다. 발표 시점(PL 공식 발표는 킥오프 75분 전이지만 API-Football 반영은 20~25분 전. 11-21·22 실측: 로컬 2경기는 30분 전엔 없고 25분 전 처음 보임, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장. API-Football 문서는 20~40분 전)부터 예상 선발 대신 공식 선발을 보여주고 예상 적중 수를 바로 계산한다. 라인업은 예상(자체 계산) → 공식(API-Football) → 실제(API-Football, FPL 선발과 대조) 3단계가 된다. 조회가 안 되거나 경기 시간에 Learner Lab 세션이 꺼져 있으면(스케줄이 멈춤, 12절) 예상 → 실제 2단계로 운영한다. EPL 경기는 한국 시간 밤·새벽이라, 3단계를 보여줄 경기(시연용 등)는 그 시간에 세션을 켜 둔다.

**예상 선발 규칙 (rule-v1)**

1. 직전 경기 선발 11명을 `player_match_stats`에서 가져온다 (시즌 첫 경기처럼 기록이 없으면 포지션별 출전 시간 상위로 구성)
2. FPL 상태값으로 부상(i)·징계(s)·출전 불가(u)는 제외하고, 출전 불투명(d)은 FPL 다음 경기 출전 가능성(chance\_of\_playing\_next\_round)이 50% 이상이면 남기고 경고 배지를 붙이며, 50% 미만이면 제외한다
3. 빈자리는 같은 포지션에서 시즌 출전 시간이 가장 많은 가용 선수로 채운다
4. 예상 선발의 포메이션 이름을 FPL 포지션 줄 수로 만들지 않는다. FPL 포지션은 윙어·풀백을 MID로 분류하는 경우가 많아 줄 수가 실제 포메이션과 크게 다르다(11-05 실험: 맨유 4-6-0). 12-06부터는 기준 경기(직전 유효 경기) 실제 라인업에서 11명 자리(grid)를 모두 물려받으면 그 경기 포메이션을 API로 주고, 못 물려받으면 null이다(화면에 표시할지는 프론트가 정한다)
5. `lineups`에 kind = predicted로 저장한다

**rule-v1 구현 (5단계, 11-26)**: load-to-rds가 적재를 마친 뒤 같은 실행에서 계산한다(별도 Lambda 없음, Elo 기준선과 같은 자리, 수동 `{"mode": "lineups"}`). 대상은 이번 시즌 SCHEDULED·TIMED이고 킥오프가 7일 안인 경기의 두 팀이다. **킥오프가 지나거나 그 팀 공식 선발이 들어오면 고정**한다: collect-fpl이 2시간마다 돌아, 공식 발표 뒤 고쳐진 FPL 상태가 섞이면 적중 수가 부풀기 때문이다. 공식이 먼저 들어온 팀(세션을 늦게 켬)은 예상이 없다. 같은 입력이면 같은 행이고, 다시 돌려도 바뀌지 않는다. 세부 규칙은 lambdas/README '예상 선발 rule-v1'에 있다.

| 경우 | 규칙 |
| --- | --- |
| 직전 경기 | 대상 킥오프 전에 끝난 그 팀 경기 중 가장 최근 '유효' 경기(FPL 선발 11명·GKP 1명, 시즌 주요 선발과 같은 기준). 기록이 불완전하면 그 전 유효 경기를 쓴다. 가장 최근 경기의 fpl-history가 아직 없으면 그 경기 킥오프 뒤 48시간까지 이미 있는 예상을 그대로 둔다 |
| 빼는 선수 | 이적(지금 그 팀 소속이 아님), i·s·u·n, 출전 가능성 50 미만 |
| 불투명 d | 50 이상이거나 모르면 남기고 경고 배지(`doubtful`) |
| 빈자리 | 같은 포지션에서, 그 팀 이번 시즌 출전 시간 → FPL 누적 출전 시간 → 선발 수 순. 후보가 없으면 비운다(11명 미만, 다른 포지션으로 채우지 않음) |
| 기록 없음 | 시즌 첫 경기 등은 GKP 1 + 4-3-3을 출전 시간 순으로. 모두 0분이면 만들지 않는다 |
| 같은 주 두 경기 | 둘 다 지금 상태로 계산하고, 첫 경기 기록이 들어오면 둘째 경기를 다시 계산한다 |
| 적중 수 | 공식·실제 행의 `hit_count` = 예상에도 있던 선수 수(분모 11). 공식·실제가 다시 적재돼 선수가 바뀌면 다시 센다 |

**경기 후**: API-Football 실제 라인업을 kind = actual로 저장하고(3-3a, FPL 선발 기록과 대조), 예상과 겹치는 인원을 적중 수(예: 10/11)로 표시한다. API 원본이 없는 경기는 실제 라인업이 비므로, 필요하면 FPL 선발 기록으로 대신 채우는 방법을 검토한다.

**선수 매핑 저장 규칙 (11-10)**: API 선수는 저장된 짝 → 그 경기·팀 FPL 선발(공식 선발은 그 팀 현재 스쿠드) 안에서 이름·포지션으로 찾는다. 확실한 짝(전체 이름 일치, 또는 성 + 이름 첫 글자 + 호환 포지션)만 players.apifootball\_id에 저장하고, 약한 짝은 그 라인업에만 쓴다. 못 찾은 자리는 선수 id가 null이고 API 이름이 남는다(화면에 어떻게 보여줄지는 4단계). 피치 배치는 FPL position이 아니라 line·grid 기준(윙백은 FPL DEF여도 line MID)

**화면 규칙**

- 공식·실제 선발은 API-Football의 선수 위치(grid, 예: 4:2 = 4번째 줄 2번째 자리)로 배치해 4-2-3-1처럼 5줄 포메이션도 그대로 그린다(3-3b). 예상 선발도 기준 경기 실제 라인업에서 11명 자리를 모두 물려받으면(12-06) 같은 grid로 배치한다. 못 물려받으면 위치 정보가 없어 GK → DEF → MID → FWD 줄로 배치하고 같은 줄은 균등 분할, 미드필더가 5명 이상이면 두 줄(예: 2 + 3)
- 선수는 이니셜 원형 배지 + 이름, 상태 배지(부상·징계·출전 불투명·대체 투입)
- 라벨 필수: 경기 전 '자체 계산 예상 선발 · 공식 발표 아님', 포메이션 이름은 API-Football 공식·실제 선발에만 표시
- 라인업에서 선수를 누르면 서랍(경기 전: 상태+최근 5경기 / 경기 후: 그 경기 스탯), 팀 스쿼드에서 누르면 선수 페이지: 시즌 스탯(출전·선발·득점·도움·xG·xA·클린시트·카드, GK는 선방), 상태, 남은 일정, 경기별 기록

**한계**: 감독 로테이션은 맞히지 못한다. FPL은 윙어·풀백을 MID로 분류하는 경우가 많아 FPL 줄 구성은 실제 포메이션과 다르다(11-05 실험: 맨유 4-6-0, 아스널 3-6-1). 1단계 확인(11-03): 선발 여부(starts)는 있고 등번호는 없다. 경기 중 갱신 여부는 경기일에 확인한다.

**팀 상세: 시즌 주요 선발 (11-05 확정)**

1. 경기마다 FPL 선발 11명의 포지션을 세어 줄 구성(DEF-MID-FWD, 예: 4-5-1)을 만든다. 11명이고 GK가 1명인 경기만 씁다
2. 가장 많이 나온 줄 구성을 고른다(동률이면 가장 최근 경기)
3. 줄마다 그 인원만큼 시즌 선발 수 상위 선수로 채운다(동률이면 출전 시간). u·n 선수는 제외하고, 후보가 모자라면 있는 만큼만 넣는다
4. 포메이션 이름은 내리지 않는다. API-Football 실제 라인업이 쌓이면 그걸로 포메이션과 자리별 배치를 보강한다

근거: 1\~9라운드 실데이터로 비교했을 때, 줄 구성을 무시하고 선발 수 상위 10명을 뽑으면 한 자리를 여러 선수가 나눠 맡은 팀(에버턴 오른쪽 수비)이 3백으로 보였다. 20팀 중 15팀은 두 방식의 11명이 같았다.

**스쿼드와 부상·결장 (11-05 확정)**: 스쿼드는 u(이적·임대)·n(미등록)을 빼고, 부상·결장 칸에는 i(부상)·s(징계)·d(불투명)를 넣는다. API는 상태 코드만 내리고 '불투명' 같은 표시는 프론트가 붙인다.

## 7. 뉴스 기능 설계 (MVP)

공신력 있는 3개 매체의 RSS만 쓰고, AI에는 **제목 + RSS 요약문만** 넣어 한국어 1\~2문장으로 요약한다. 리스크 최소화가 원칙이다.

**범위**: MVP에 한국어 제목과 AI 요약까지 포함한다(11-02). 한국 팬을 위한 서비스에서 뉴스가 영어로만 나오는 것은 맞지 않기 때문이다. 아래 규칙은 MVP부터 적용한다.

| 매체 | 피드 | 비고 |
| --- | --- | --- |
| BBC Sport | 프리미어리그 RSS(`feeds.bbci.co.uk/sport/football/premier-league/rss.xml`, 공통) + 구단별 `/sport/football/teams/{slug}/rss.xml`(20팀) | 요약문이 다 있다(11-03 45/45). 축구 전체 피드는 EPL 밖 기사가 많아 쓰지 않는다 |
| Sky Sports | `/rss/11661`(프리미어리그, 공통), 구단별 번호 20팀(11-25 probe-sky: 맨유 11667, 첼시 11668, 리버풀 11669, 아스널 11670 등 15팀은 채널 이름으로, 나머지 5팀은 이름이 'SkySports'뿐인 채널을 항목 제목의 팀 횟수로) | 요약문이 절반 이하라 없으면 제목만 번역(11-03). 같은 기사가 피드마다 구역 번호만 달라 구역 번호를 뺀 주소로 합친다(11-25). 본머스 11743·브렌트퍼드 11748·브라이턴 11741·리즈 11715·노팅엄 11727(옛 본머스 채널 11772·스컨소프 11725는 안 씀). 라이브 블로그·영상 제외 |
| The Athletic | 구단별 `/athletic/rss/football/{slug}/`(20팀, 코번트리 `coventry`·입스위치 `ipswich`) | 본문은 유료라 제목·요약만 사용. news 피드는 전 종목이라 구단별 피드를 쓴다(11-03). 구단 피드 20곳에 다 나오는 순위 기사는 리그 전체 기사로 본다 |

**처리 흐름**: EventBridge(1시간마다 :20, 세션 중) → 뉴스 수집 Lambda → 발행 72시간 안 기사, URL 해시로 새 기사만 선별 → Gemini로 한국어 제목·요약 1회(요청 1번에 10건, 실행당 12번, 최근 24시간 400번) → S3 → RDS `news_articles`(지우지 않고 보관, 11-26. RSS 사진 주소 하나를 썸네일로, V10). 사용자 조회 시 AI를 호출하지 않으므로, 사용자가 늘어도 AI 호출 수는 기사 수만큼만 생긴다. 규칙 전부는 `lambdas/README.md` '뉴스 수집'

**AI 요약 규칙 (프롬프트에 명시)**

- 입력: 기사 제목 + RSS 요약문(description)만. 본문 크롤링·저장·입력은 하지 않는다
- 출력: 한국어 제목 1줄 + 한국어 요약 1\~2문장 (원문 요약문보다 길지 않게)
- '입력에 없는 내용을 추가하지 말 것'을 명시해 지어내기를 막는다
- 팀 이름 한국어 표기 사전(teams `name_ko`, 예: Man City → 맨체스터 시티)을 함께 넣어 오역을 줄인다. 선수 이름은 데이터가 없어 음차에 맡긴다(11-25)
- 실패하면 영어 제목만 표시한다

**화면 표시**: `[AI 번역 요약]` 한국어 제목 · 한국어 요약 / 원문 제목(영어) / 매체명 · 발행 시각 · 원문 링크. 기사 사진은 쓰지 않는다.

**고지문**: 뉴스 저작권은 각 언론사에 있으며 본 서비스는 비상업 학습 목적의 수업 프로젝트다. AI 요약은 오역이 있을 수 있으니 원문을 확인할 것.

**팀 태깅 (11-25)**: 구단 피드에 나온 기사는 그 팀(여러 구단 피드면 모두), 공통 피드(BBC PL·Sky 11661)는 제목·요약문에 나온 팀 이름·별칭. 5팀 이상이거나 없으면 리그 전체 기사(`team_ids = []`). 별칭 사전은 `feeds.json` 하나라 `teams.aliases`·마이그레이션을 쓰지 않는다.

**실패와 다시 시도 (11-25)**: 429·503·우리 상한은 미룸(시도로 세지 않고 72시간 안이면 다음 실행에서 이어서), 그 밖의 실패는 3번까지, 키·모델 설정 오류는 요약을 멈추고 ERROR. 기사는 AI가 실패해도 저장한다(`title_ko`·`summary_ko` null). 피드 일부 실패는 partial(알람 없음), 성공한 피드 0개·공통 피드 둘 다 실패·시간 부족만 failed(알람).

같은 소식이 여러 매체에 동시에 실리는 중복 묶기는 이 기능 안에서도 후순위다.

## 8. 시스템 아키텍처 (AWS)

항상 응답해야 하는 웹 요청은 EC2가, 정해진 시간에만 도는 수집·예측은 Lambda가 맡고, 두 경로는 RDS에서 만난다.

&#91;embedded content: AWS 구성 · 요청 경로와 백그라운드 경로\]

수집 Lambda는 VPC 밖에 두어 NAT 게이트웨이 없이 외부 API를 호출하고, 적재·예측 Lambda는 VPC 안에서 S3(게이트웨이 엔드포인트)와 RDS에 접근한다.

**설계 근거**

- 웹 API는 EC2 + Spring Boot: 익숙한 스택이고, ALB·Auto Scaling·VPC를 직접 구성해 클라우드 개념을 보여줄 수 있다
- 수집·예측은 Lambda + EventBridge: 정해진 시간에만 실행되고 실행한 만큼만 과금된다
- 외부 API 호출 제한 때문에 사용자 요청마다 외부를 부르지 않고, 모아 둔 데이터를 RDS에서 읽는다
- 확률은 경기 전 배치로 계산해 저장한다. 실시간 추론 서버를 켜두지 않아 비용과 응답 속도를 함께 잡는다
- NAT 게이트웨이는 세션 사이에도 과금되므로 쓰지 않는다
- 웹 서버(8-b, 11-25): 인터넷 → ALB(HTTP 80, 스택 `epl-alb`) → 대상 그룹(8080) → Auto Scaling 그룹 `epl-asg`(t3.micro, 세션 중 1~3대). ALB는 세션 동안만 두고(세션마다 만들고 지운다), 나머지는 상시 스택이라 0대일 때 과금이 없다. 서버는 부팅 때 S3의 jar와 Secrets Manager의 DB 접속 정보로 스스로 준비한다. 예비 EC2 epl-web은 중지해 둔다. 구성 그림과 스택 표는 리포 `infra/README.md`

## 9. 데이터 수집 파이프라인

수집은 필요한 범위(football-data.org는 시즌 전체)를 매번 다시 가져와 자연 키로 덮어쓰는 **멱등 백필** 방식이다. Learner Lab 세션이 꺼진 동안 스케줄이 멈춰도, 세션을 켜고 한 번 돌리면 빈 기간이 채워진다.

| 함수 | 트리거 | 하는 일 | 위치 |
| --- | --- | --- | --- |
| collect-football-data | 하루 1회 + 경기일 수시 + 세션 시작 시 수동 | 시즌 전체 경기 1회 + 순위 1회 → S3 (3-1 구축). 득점 순위는 받지 않음(선수 순위는 FPL). 지난 시즌(2025/26)도 무료로 조회돼 최근 맞대결용으로 경기만 적재 | VPC 밖 |
| collect-fpl | 2시간마다(`app.yaml` `cron(5 0/2)`, 5단계 확인) + 세션 시작 | `bootstrap-static/`(선수·부상·팀), `fixtures/` → S3 (3-2 구축). fixtures는 팀 쌍으로 matches.fpl\_fixture\_id에 연결 | VPC 밖 |
| collect-fpl-history | 4시간마다(`cron(10 0/4)`, 5단계 확인) + 세션 시작 (서랍에 경기 직후 스탯 표시) | 경기별 선수 기록(출전 시간·선발 여부·득점·도움·xG) → S3. 라운드당 1회 호출인 `event/{라운드}/live/`로 받는다(11-05 확인: 경기별 선발 여부가 있어 개막전부터 백필 가능). 자책골(own\_goals)도 저장하고, 소속 팀은 경기 당시 기준. live는 라운드 합계라, 한 라운드에 두 경기를 뛴 선수와 이적 선수만 `element-summary/{id}/`로 경기별 기록과 당시 소속을 보충한다. 끝난 경기만 저장하고 출전 0분 기록은 저장하지 않는다(3-2 구축) | VPC 밖 |
| collect-football-data-uk | 하루 1회 + 세션 시작 시 수동 | football-data.co.uk 이번 시즌 CSV(E0.csv) → S3. 결과·배당·경기별 xG(HxG·AxG). 이번 시즌 xG를 개막전부터 채우는 유일한 무료 소스(11-07). 팀 이름은 teams.fduk\_name(V5)으로 매핑, 스코어는 덮어쓰지 않고 xG만 넣는다(3-2 구축). 사이트 반영이 하루 이틀 늦다. 주소는 www 없는 football-data.co.uk(www 주소는 302로 넘겨서, 리디렉션을 따라가지 않는 수집 코드에 맞춰 11-10 변경). ClubElo 수집은 만들지 않는다 | VPC 밖 |
| collect-match-stats | 경기 종료 후 1회 + 세션 시작 시 밀린 경기(놓친 경기는 7일 백필로 자동으로 채운다, 리뷰 반영 ③). 지난 경기도 경기 ID 조회로 받을 수 있어 세션이 꺼져 있던 날의 경기는 다음 세션에서 받는다(11-08 확인). 날짜 조회는 UTC 기준 어제·오늘·내일만 됨 | API-Football 날짜 조회(UTC)로 EPL 경기 ID 확인 → 경기 ID 조회(\`/fixtures?id=\`) 1회로 경기 정보·통계·라인업을 함께 받아 S3(11-08 확인, 경기당 1회). \`season=\` 조회와 여러 ID 한 번에(\`ids=\`) 조회는 무료 플랜에서 막히므로 쓰지 않음. 하루 100회 안에서 응답 헤더의 남은 호출 수(quota)를 기록하고 남은 만큼만 호출. 이미 받은 경기는 건너뛰고, 끊긴 경기는 경기 ID를 직접 지정해 받는다(3-3a 구축, 수동 저장 원본은 가져오기 도구로 변환). 두 팀 통계와 두 팀 선발 11명이 다 와야 '받음'으로 치고, 모자라면 1시간 뒤 다시 받는다(3번까지, 리뷰 반영 ①). 7일 백필(리뷰 반영 ③, 11-12\~13): 최근 football-data 원본에서 7일 안에 끝난 경기를 찾아, 저장된 날짜 조회로 ID를 알면 받고 모르면 라운드 블록 번호 추정(1557367 + 10×(라운드−1)) 뒤 리그·시즌·라운드·팀 쌍·킥오프 24시간·종료 6조건을 통과해야만 저장한다. 추정 호출은 실행당 10회(estimateLimit). 같은 ID는 한 실행에 한 번, 읽는 범위 안에서 최대 3번(1시간 간격). 포기·창 끝·football-data 없음·시즌 바뀜은 failed로 드러내고 복구 명령(--set fixtureIds=\[ID\] --set refetch=true)을 결과에 남긴다. 최근 8일 날짜 폴더만 읽는다. 킥오프 24시간 뒤 다시 받기(팀원 요청 11-25, xG 사후 수정 대응): 다 온 통계를 킥오프 6시간 안에 받은 경기는 킥오프 24시간~7일 사이에 한 번 더 받는다. 처음 받는 경기 뒤에 부르고, 모자란 응답은 저장하지 않으며, 늦은 시도는 2번까지 1시간 간격. 늦은 재수집 호출만 실패하면 실행은 partial(알람 없음, 11-25). 경기당 최대 1회(실패 시 2회) 늘어 가장 바쁜 날 추정 64~72회로 하루 100회 안 | VPC 밖 |
| collect-lineups | 킥오프 35분 전부터 5분마다, 공식 선발이 오면 중단 (경기당 최대 7회. 11-21·22 실측: 로컬 2경기는 30분 전엔 없고 25분 전 처음 보임, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장, 11-23 확정). 세션이 꺼져 있으면 실행되지 않으므로 그 경기는 예상 → 실제 2단계(6-1절) | API-Football 경기 ID로 공식 선발 → lineups(kind = official). 저장된 짝(players.apifootball\_id) → 그 팀 현재 스쿼드에서 이름·포지션으로 매핑(FPL은 등번호 없음). 경기 목록은 저장해 둔 날짜 조회를 6시간 재사용하고 창에 걸린 날짜만 조회한다. 연기·시간 변경은 fixtureUpdates로 알리고, 한 번에 최대 12경기(3-3b) | VPC 밖 |
| collect-news | 1시간마다(`cron(20 * * * ? *)`, 세션 중, 예약 동시성 1) + 세션 시작 catch-up(돌고 있으면 건너뜀) | RSS 62개 → 발행 72시간 안 새 기사만 → Gemini 한국어 제목·요약(요청 1번에 10건, 실행당 12번, 최근 24시간 400번, 보낸 요청은 성공·실패 모두 셈) → S3 `raw/news/`. 상태는 자기 원본 최근 73시간으로 접는다(DB 없음). 적재는 같은 기사의 한국어 요약을 덮지 않고 기사를 지우지 않는다(7-1 구현 11-25, 11-26 30일 삭제 뺌). 11-26부터 RSS 사진 주소 하나(썸네일, https·매체별 허용 호스트·500자)를 원본에 남기고 적재가 다시 검사해 `thumbnail_url`(V10)에 넣는다. 끄는 스위치는 적재 Lambda `NEWS_THUMBNAILS` | VPC 밖 |
| load-to-rds | 5분마다(cron 3/5, 라인업 수집 3분 뒤) + 세션 시작·수동. 예약 동시성 1·advisory 잠금으로 한 번에 하나. S3 업로드 이벤트는 쓰지 않는다 | S3 원본 파싱 → RDS upsert(선수·경기별 기록·xG·경기 통계·실제/공식 선발과 API-Football↔FPL 선수 매핑, 확실한 짝만 저장), 실행 기록 `collection_runs`, Elo 기준선 `elo-baseline-v1` 예측 upsert(킥오프 전 경기만, 계산 방식은 모델 기획서 0단계), 그다음 예상 선발 rule-v1 → `lineups`(predicted)와 공식·실제 `hit_count`(6-1절, 5단계) | VPC 안 |
| predict-batch (팀원 담당) | 하루 1회 + 적재 직후 + 공식 선발 발표 후 1회(킥오프 전) | 예정 경기 피처 계산 → 확률 → `predictions` upsert | VPC 안 |

**규칙**

- S3 키: `raw/{source}/{YYYY-MM-DD}/{HHmm}.json` (UTC, 같은 키는 덮어쓰지 않고 오류, 로컬 실행은 data/raw/. 팀원 모델 결과 `model-*`만 `{HHmmss}`로 초까지: 같은 분에 배치가 두 번 돌 수 있어서, 11-23) — 원본을 날짜별로 남겨, 외부 API 구조가 바뀌어도 과거 데이터와 재처리 수단이 남는다
- upsert 기준 키: 경기 = football-data.org match\_id, 선수 = FPL id, 순위 = (season, team\_id), Elo = (team\_id, date)
- 파싱에 실패하면 RDS를 건드리지 않아 마지막 성공 데이터가 그대로 화면에 남는다(파일 전체를 파싱한 뒤 한 트랜잭션으로 upsert). 수집 함수는 VPC 밖이라 DB에 접근하지 않으므로, 실행 결과는 load-to-rds가 수집 함수 이름(예: collect-football-data)으로 `collection_runs`에 기록한다
- football-data.org는 분당 10회 제한이 있으므로 한 번에 대회 단위 목록 조회(시즌 전체 경기 1회 호출)를 우선하고, 단건 반복 호출을 피한다
- 모든 Lambda는 LabRole을 쓰고 제한 시간은 60초보다 길게 둔다(수집 함수는 남은 시간이 '호출 간격 + HTTP 대기 30초 + 저장 여유 30초'보다 적으면 멈추고 받은 것을 저장한다. 필요한 시간 ≈ 호출 수 × (간격 + 응답 시간) + 60초. 저장 여유는 11-13 15초에서 30초로 늘림). Learner Lab의 Lambda 동시 실행은 최대 10개다
- API 키는 지금 환경변수로 읽는다. Secrets Manager로 바꿀지는 8단계에서 Learner Lab 사용 가능 여부를 확인하고 정한다(바꾸면 common/config.py 수정). VPC 안 Lambda는 NAT 없이는 Secrets Manager에 닿지 않으므로 RDS 접속 정보를 환경변수로 받는다(코드·깃에는 넣지 않는다)

**리뷰 반영으로 더한 규칙 (11-09\~11-10)**

- 수집 함수는 실패해도 예외 대신 `status: failed`를 돌려준다. 경기별 실패는 그 경기만 기록하고 계속하며, 하루 한도·키 오류·HTTP 401·403·429면 남은 호출을 멈춘다. 받은 원본은 저장한다(Lambda 재시도로 호출이 반복되지 않게). 로컬 실행(run\_local)은 failed면 종료 코드 1
- 원본 묶음 맨 위 `run` 필드에 실행 결과(status, calls, quota, failed, failedDates, stoppedBy, skipped)를 남겨 load-to-rds가 읽는다
- 호출 전에 `reservations/{source}/{날짜}/{HHmm}.lock` 자리 파일을 먼저 잡은 뒤 원본이 이미 있는지 확인해 같은 분 중복 실행을 막고, 끝나면 지운다
- 외부 요청은 리디렉션을 따라가지 않는다(API 키가 다른 주소로 가지 않게). 주소가 바뀌면 오류로 멈추고 URL 상수를 고친다
- 같은 경기의 원본이 여러 개면 받은 시각(fetchedAt)이 같거나 새로울 때만 덮고, 빈 통계·11명이 아닌 선발은 쓰지 않는다(기존 값 유지)
- 값이 이상한 행은 그 행만 이유와 함께 건너뛰고, 형식이 깨졌거나 전부 건너뛰면 파일 전체를 실패로 둔다
- `collection_runs.status`는 success / partial / failed. partial = 데이터는 넣었지만 수집 실패가 섞였거나 예상 밖 건너뛰기·데이터가 빠진 경고가 있음. 매핑 품질 경고(못 찾은 선수 등)는 details에만 남긴다. 적재는 시작할 때 V7 이상이 적용됐는지 확인한다
- DB 접속 TLS(리뷰 반영 ③): DB\_SSLMODE는 disable(로컬 기본)과 verify-full만 받고, CA는 DB\_SSLROOTCERT로 준다. 검증 없는 TLS 모드는 두지 않는다. verify-full이면 DB\_URL에도 sslmode=verify-full(또는 pgjdbc가 같은 뜻으로 읽는 ssl=true)이 있어야 하고, 어긋나면 접속 전에 ConfigError(변수 이름만)
- DB 시간 제한: TCP 접속 DB\_CONNECT\_TIMEOUT\_SECONDS(10초), SQL 한 문장 DB\_STATEMENT\_TIMEOUT\_SECONDS(60초, 서버 statement\_timeout), 소켓 대기는 문장 제한 + 10초. 트랜잭션 중 멈춘 세션은 30초 뒤 서버가 정리한다(idle\_in\_transaction\_session\_timeout). 적재가 실패하면 원래 오류를 먼저 로그로 남긴다
- S3: 연결 2초·응답 4초·최대 2번 시도(호출 하나 최악 13초). 저장 여유는 30초라 수집 Lambda는 첫 호출에 60초가 필요하다. 덮어쓰기 금지(IfNoneMatch)와 409를 오류로 다루고, Lambda 런타임 boto3가 IfNoneMatch를 모르면 시작할 때 멈춘다
- 받았지만 저장하지 않은 응답(끝나지 않음·빈 응답·확인 실패)도 원본의 unsaved에 남겨 시도로 센다
- collection\_runs.error에는 failed를 만든 이유(수집 실패 호출·백필 문제·포기 이유·시간 부족)만 500자까지 남기고, 나머지 건수는 details에 둔다

## 10. DB 설계 초안

RDS 한 대에 MVP 12개 테이블(아래 요약 11개 + match\_stats)을 둔다. 엔진은 PostgreSQL로 확정했다(11-02). 시각은 전부 timestamptz(UTC)로 저장하고, 수집 Lambda의 upsert는 ON CONFLICT (키) DO UPDATE로 쓴다. Lambda(Python) 드라이버는 순수 파이썬인 pg8000을 써서 별도 레이어 빌드를 피한다. 마이그레이션은 V1(12개 테이블)·V2(팀 20개)·V3(news\_articles.source, collection\_runs.status NOT NULL)에 이어 V4(matches.home\_xg·away\_xg·xg\_source, player\_match\_stats.own\_goals, 3-1)·V5(teams.fduk\_name, 3-2)·V6(players.apifootball\_id, 3-3a)·V7(collection\_runs 상태 partial과 details, lineups.fetched\_at, 리뷰 반영 ②)까지 적용했다. 라인업의 선수 위치(grid)는 jsonb라 마이그레이션 없이 3-3b에서 더한다. 적용한 마이그레이션 파일은 고치지 않고 항상 새 번호로 추가한다.

| 테이블 | 기본 키 | 주요 컬럼 | 단계 |
| --- | --- | --- | --- |
| teams | team\_id | name, short\_name, tla, name\_ko, crest\_url, fpl\_code, fpl\_id, clubelo\_name, apifootball\_id, fduk\_name, aliases | MVP |
| players | player\_id (FPL id) | team\_id, name, position, status, news(부상 메모), chance\_of\_playing\_next, minutes, starts, goals, assists, xg, xa, clean\_sheets, cards, saves, apifootball\_id, updated\_at | MVP |
| player\_match\_stats | (player\_id, match\_id) | team\_id, started, minutes, goals, assists, own\_goals, bps, xg, xa | MVP |
| matches | match\_id (football-data.org id) | season, matchday, kickoff\_at, home\_team\_id, away\_team\_id, status, home\_score, away\_score, fpl\_fixture\_id, apifootball\_fixture\_id, home\_xg, away\_xg, xg\_source, updated\_at | MVP |
| lineups | (match\_id, team\_id, kind) | kind(predicted / official / actual), formation, players(json: 선수 id·줄·순서·상태 배지·위치 grid), method(rule-v1 / api-football), hit\_count, created\_at | MVP |
| standings | (season, team\_id) | position, played, won, draw, lost, goals\_for, goals\_against, goal\_diff, points, form, updated\_at | MVP |
| team\_elo | (team\_id, date) | elo | MVP |
| predictions | (match\_id, model\_version) | p\_home, p\_draw, p\_away, predicted\_at, features(json) | MVP |
| vote\_counts | match\_id | home, draw, away, updated\_at | MVP |
| collection\_runs | run\_id | source, started\_at, finished\_at, status, item\_count, error | MVP |
| news\_articles | article\_id (URL 해시) | source, team\_ids, title, title\_ko, summary\_src, summary\_ko, url, published\_at, collected\_at | MVP |
| game\_profiles (C2, V11) | profile\_id | nickname(대소문자 무시 유일), team\_id, 동의 여부, alerts(json), recovery\_hash(SHA-256), balance(잔액 캐시, 0 이상), profit(정산된 순이익), first\_pick\_at, load\_test, created\_at | C2 |
| game\_sessions (C2) | token\_hash(SHA-256) | profile\_id, created\_at, last\_seen\_at, expires\_at | C2 |
| game\_ledger (C2) | entry\_id | profile\_id, type(join·checkin·pick·refund·win·miss·shop·refill), text, delta, balance\_after, ref\_key(한 번만 받는 것, 프로필마다 유일) | C2 |
| game\_picks (C2) | pick\_id | (profile\_id, match\_id) 유일, choice, stake(10~500, 10 단위. V12, 전에는 50·100·300·500), multiplier(저장 시점 고정), status(pending·won·lost), payout, picked\_at, settled\_at | C2 |
| game\_season\_picks (C2) | (profile\_id, season) | team\_id(0보다 큼. V13이 '그 외 팀' 0을 환불·삭제하고 막음), name, stake, multiplier(저장 시점 고정, 최대 ×50), status, picked\_at | C2 |
| game\_owned\_items (C2) | (profile\_id, item\_id) | category, equipped(분류마다 하나), acquired\_at | C2 |

비밀번호 로그인용 사용자 테이블은 없다. C2(11-27, V11)의 닉네임 프로필은 위 `game_` 테이블 6개이고, 개인정보는 닉네임·동의 여부·응원 팀·알림 설정뿐이다(IP·토큰·복구 코드 원문은 저장하지 않는다). 적재 Lambda(`epl_loader`)에는 게임 테이블 권한을 주지 않는다(`infra/sql/loader-role.sql`). 화면의 '최근 업데이트'는 `collection_runs`의 마지막 성공 시각에서 가져온다.

### 10-1. 컬럼 상세 (PostgreSQL)

위 표는 요약이고, 스키마는 아래 상세를 기준으로 만든다. `predictions`는 팀원의 모델 기획서 최종본이 오면 맞춰 고친다.

**공통 규칙**

- 이름은 snake\_case, 시각은 전부 `timestamptz`(UTC)로 저장하고 화면에서만 KST로 바꾼다
- 외부 소스의 ID가 안정적이면 그대로 기본 키로 쓴다: 팀·경기는 football-data.org ID, 선수는 FPL ID
- 수집은 upsert(`INSERT ... ON CONFLICT (키) DO UPDATE`)로 해서 여러 번 돌려도 결과가 같게 한다. 그래서 모든 테이블에 upsert 기준이 되는 기본 키나 유니크 키가 있다
- 수집으로 바뀌는 테이블은 `updated_at timestamptz not null default now()`을 둔다 (아래 표에서는 생략)
- 외래 키는 둔다. 단, 수집 순서는 teams → players·matches → 나머지로 지킨다
- 스키마 변경은 Flyway 마이그레이션 파일로만 하고, 운영 DB를 손으로 고치지 않는다

**teams** — 20개 구단과 소스별 ID 매핑

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| team\_id | integer | PK | football-data.org 팀 ID |
| name | varchar(100) | not null | 영문 정식 이름 |
| short\_name | varchar(50) |  | 영문 약칭 |
| tla | char(3) |  | 세 글자 코드 (예: ARS) |
| name\_ko | varchar(50) | not null | 한글 이름 |
| crest\_url | text |  | 엠블럼 이미지 주소 |
| fpl\_code | integer | unique | FPL 팀 고유 코드 (시즌이 바뀌어도 같음) |
| fpl\_id | smallint | unique | FPL 이번 시즌 팀 번호 (1\~20, 시즌마다 바뀜) |
| clubelo\_name | varchar(50) | unique | ClubElo 표기 이름 |
| apifootball\_id | integer | unique | API-Football 팀 ID (경기 통계·인플레이) |
| fduk\_name | varchar | unique | football-data.co.uk CSV 팀 이름 (V5, 예: Man United) |
| aliases | text\[\] | default '{}' | 검색용 별칭 (확장: 키워드 검색) |
| active | boolean | not null default true | 이번 시즌 EPL 소속 여부 |

**players** — FPL 선수와 시즌 누적 기록

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| player\_id | integer | PK | FPL element ID (이번 시즌 기준) |
| fpl\_code | integer | unique | FPL 선수 고유 코드 (시즌 간 매칭용) |
| apifootball\_id | integer | unique | API-Football 선수 ID (V6, 라인업 매핑으로 찾은 짝) |
| team\_id | integer | FK teams, not null | 소속 팀 |
| web\_name | varchar(50) | not null | 화면 표시 이름 |
| first\_name / second\_name | varchar(50) |  | 이름 / 성 |
| position | varchar(3) | check in (GKP, DEF, MID, FWD) | FPL 포지션 |
| status | char(1) | check in (a, d, i, s, u, n) | 가능 / 불투명 / 부상 / 징계 / 출전 불가 / 미등록 |
| news | text |  | 부상·상태 메모 (FPL 원문) |
| news\_added\_at | timestamptz |  | 메모 갱신 시각 |
| chance\_of\_playing\_next | smallint | check in (0, 25, 50, 75, 100) | 다음 경기 출전 가능성 %, 없으면 null |
| minutes, starts | integer, smallint | not null default 0 | 시즌 출전 시간, 선발 수 |
| goals, assists, clean\_sheets, yellow\_cards, red\_cards, saves | smallint | not null default 0 | 시즌 누적 |
| xg, xa | numeric(5,2) |  | 시즌 누적 xG, xA |
| aliases | text\[\] | default '{}' | 검색용 별칭 (확장) |

인덱스: `(team_id)`.

**matches** — 경기 일정과 결과

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| match\_id | integer | PK | football-data.org 경기 ID |
| season | smallint | not null | 시즌 시작 연도 (2026 = 2026/27) |
| matchday | smallint | not null | 라운드 |
| kickoff\_at | timestamptz | not null | 킥오프 시각 (UTC) |
| home\_team\_id / away\_team\_id | integer | FK teams, not null | 홈 / 원정 팀 |
| status | varchar(20) | not null | football-data.org 상태값 (SCHEDULED, TIMED, IN\_PLAY, PAUSED, FINISHED, POSTPONED 등) |
| home\_score / away\_score | smallint |  | 종료 또는 진행 중 스코어 |
| fpl\_fixture\_id | integer | unique | FPL 경기 ID (선수 기록 연결용) |
| apifootball\_fixture\_id | integer | unique | API-Football 경기 ID (경기 통계·인플레이) |
| home\_xg / away\_xg | numeric(4,2) |  | 경기별 팀 xG (V4, football-data.co.uk) |
| xg\_source | varchar(30) |  | xG 출처 (V4) |

인덱스: `(season, matchday)`, `(kickoff_at)`, `(home_team_id)`, `(away_team_id)`.

**standings** — 순위표 (최신 상태만 유지)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| season | smallint | PK | 시즌 |
| team\_id | integer | PK, FK teams | 팀 |
| position | smallint | not null | 순위 |
| played, won, draw, lost | smallint | not null | 경기·승·무·패 |
| goals\_for, goals\_against, goal\_diff, points | smallint | not null | 득점·실점·득실·승점 |
| form | varchar(20) |  | 최근 5경기 (예: W,W,D,L,W) |

**team\_elo** — 날짜별 Elo (모델이 과거 값을 쓰므로 이력 유지)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| team\_id | integer | PK, FK teams | 팀 |
| rating\_date | date | PK | 기준 날짜 |
| elo | numeric(7,2) | not null | Elo 점수 (계산 방식은 모델 기획서 0단계) |

**player\_match\_stats** — 경기별 선수 기록 (FPL)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| player\_id | integer | PK, FK players | 선수 |
| match\_id | integer | PK, FK matches | 경기 |
| team\_id | integer | FK teams, not null | 그 경기 당시 소속 (이적 대비) |
| started | boolean | not null | 선발 여부 |
| minutes | smallint | not null default 0 | 출전 시간 |
| goals, assists, yellow\_cards, red\_cards, saves | smallint | not null default 0 | 경기 기록 |
| own\_goals | smallint | not null default 0 | 자책골 (V4) |
| bps | smallint |  | FPL 보너스 포인트 시스템 점수 (선수 퍼포먼스 지표) |
| xg, xa | numeric(4,2) |  | 경기 xG, xA |

인덱스: `(match_id)`, `(team_id, match_id)`.

**lineups** — 예상·공식·실제 선발

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| match\_id | integer | PK, FK matches | 경기 |
| team\_id | integer | PK, FK teams | 팀 |
| kind | varchar(10) | PK, check in (predicted, official, actual) | 예상(경기 전) / 공식(발표 후) / 실제(경기 후) |
| formation | varchar(10) |  | 예상은 기준 경기 실제 라인업에서 11명 자리를 모두 물려받았을 때만 그 경기 API-Football 포메이션, 아니면 null(12-06, 6-1절), 공식·실제는 API-Football 포메이션 (예: 4-3-3) |
| players | jsonb | not null | `[{player_id, line, order, badge`, grid}\] line = GKP·DEF·MID·FWD 줄(공식·실제는 API-Football pos 기준), order = 줄 안 왼쪽→오른쪽, badge = 경고 배지 (예: doubtful), grid = API-Football 위치(예: 4:2, 예상은 null, 3-3b). apifootball\_id·apifootball\_name·mapped\_by(saved·strong·weak·leftover) = API 선수와 매핑 흔적(리뷰 반영 ②, API 응답에는 아직 내보내지 않음). 백엔드는 모르는 키를 무시 예상(rule-v1, 5단계)은 `{player_id, line, order, badge, grid: null, pick}`: line = 지금 FPL 포지션, order = 줄 안 선수 id 순(왼쪽→오른쪽 뜻 없음), pick = kept·filled·seasonTop(API에는 내리지 않음) |
| method | varchar(20) | not null | `rule-v1` (예상) / `api-football` (공식·실제) |
| hit\_count | smallint |  | official·actual 행에만: 예상 선발 중 공식·실제 선발에 든 수 (0\~11). 원본 적재는 지우지 않고, 적재 뒤 rule-v1 단계가 쓴다. 공식·실제가 다시 적재돼 선수가 바뀌면 다시 센다(5단계). 그 경기에 예상이 없으면 null |
| created\_at | timestamptz | not null default now() | 최초 생성 |
| fetched\_at | timestamptz |  | 원본을 받은 시각(V7). 같거나 더 새 원본만 덮어쓴다. V7 전 행은 null(다음 적재가 덮음). 예상(predicted) 행은 그 값을 낸 계산 시각(5단계) |

**predictions** — 경기 전 확률 (모델 기획서 6절과 같은 형식, 팀원 최종본에 맞춰 수정)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| match\_id | integer | PK, FK matches | 경기 |
| model\_version | varchar(40) | PK | `elo-baseline-v1`, `logreg-v1` 등 |
| p\_home / p\_draw / p\_away | numeric(5,4) | not null, 각 0\~1, 합이 0.999\~1.001 (check) | 홈승·무·원정승 확률 |
| predicted\_at | timestamptz | not null | 계산 시각 |
| features | jsonb |  | 계산에 쓴 피처 값 (확장: 근거 표시) |

같은 경기·같은 모델은 한 행만 두고 다시 계산하면 덮어쓴다(upsert). 킥오프 이후에는 덮어쓰지 않는다(5절 예측 확정 시점). 예측 이력이 필요하면 팀원과 합의해 키에 `predicted_at`을 넣는다. 화면에 보여줄 `model_version`은 테이블이 아니라 백엔드 설정값(환경변수)으로 정한다.

**vote\_counts** — 경기별 팬 투표 집계

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| match\_id | integer | PK, FK matches | 경기 |
| home / draw / away | integer | not null default 0, check ≥ 0 | 각 선택지 표 수 |

투표는 `UPDATE vote_counts SET home = home + 1 WHERE match_id = ?`처럼 한 문장으로 더해서 동시에 몰려도 숫자가 틀리지 않게 한다. 행이 없으면 `INSERT ... ON CONFLICT DO UPDATE`로 만든다.

**collection\_runs** — 수집 실행 기록 ('최근 업데이트 ○시간 전' 표시와 장애 확인용)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| run\_id | bigint | PK, generated always as identity | 실행 번호 |
| source | varchar(30) | not null | Lambda 이름 (예: collect-fpl) |
| started\_at | timestamptz | not null | 시작 |
| finished\_at | timestamptz |  | 종료 (실패·진행 중이면 null 가능) |
| status | varchar(10) | check in (running, success, partial, failed) (V7) | 결과 |
| item\_count | integer |  | 처리 건수 |
| error | text |  | 실패 메시지 (API 키 등 비밀값은 남기지 않음). 수집 실패는 'collector run failed: …' 형식으로 failed를 만든 이유만 담는다(리뷰 반영 ③) |
| details | jsonb |  | 원본 키(key), 건너뛴 이유(skippedBy), 경고(warnings), 수집 실행 요약(collectorRun) (V7). 화면의 lastStatus는 원본 종류별 마지막 실행 중 가장 나쁜 상태 |

인덱스: `(source, finished_at desc)`.

**news\_articles** — RSS 기사 (MVP: 한국어 제목·AI 요약 + 원문 링크)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| article\_id | char(64) | PK | 원문 URL의 SHA-256 해시 (중복 수집 방지) |
| source | varchar(20) | check in (bbc, sky, athletic) | 언론사 |
| team\_ids | integer\[\] | not null default '{}' | 관련 팀 (빈 배열 = 리그 전체 기사) |
| title | text | not null | 원문 제목 |
| title\_ko | text |  | 한국어 제목 (AI 번역, 실패하면 null → 화면은 원문 제목 표시) |
| summary\_src | text |  | RSS 요약문 (원문 그대로, 본문은 저장하지 않음) |
| summary\_ko | text |  | 한국어 AI 요약 1\~2문장 (실패하면 null) |
| url | text | not null, unique | 원문 링크 |
| published\_at | timestamptz | not null | 기사 발행 시각 |
| collected\_at | timestamptz | not null default now() | 수집 시각 |

인덱스: `(published_at desc)`, `team_ids`에 GIN 인덱스(팀별 필터용). 한 기사가 두 팀을 다루는 경우(매치 프리뷰)가 많아 팀을 배열로 둔다.

**match\_stats** — 경기 후 팀 통계 (API-Football)

| 컬럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| match\_id | integer | PK, FK matches | 경기 |
| home\_stats / away\_stats | jsonb | not null | 점유율·슈팅·유효 슈팅·xG·코너·카드 등 원본 항목 |
| fetched\_at | timestamptz | not null | 수집 시각 |

**(확장) 인플레이 테이블 — 팀원과 형식 확정 전 제안**

| 테이블 | 키 | 주요 컬럼 | 쓰는 쪽 |
| --- | --- | --- | --- |
| live\_match\_stats | (match\_id, captured\_at) | minute, home\_score, away\_score, stats jsonb (API-Football 통계 양 팀 원본) | 서비스 수집 Lambda |
| live\_predictions | (match\_id, minute, model\_version) | p\_home, p\_draw, p\_away, predicted\_at | 팀원 인플레이 Lambda |

**(확장 3) 게시판 테이블**

| 테이블 | 키 | 주요 컬럼 |
| --- | --- | --- |
| posts | post\_id (bigint identity) | category(free / news), title, body, nickname, password\_hash(bcrypt), ip\_hash, comment\_count, is\_deleted, created\_at, updated\_at |
| post\_comments | comment\_id (bigint identity) | post\_id(FK), body, nickname, password\_hash, ip\_hash, is\_deleted, created\_at |

IP는 원문 대신 해시로만 저장하고, 삭제는 is\_deleted로 숨긴다(관리자 복구·확인용).

## 11. 백엔드 API 명세 초안

Spring Boot API는 투표 1개를 빼면 전부 조회 전용이다(→ 11-27 뉴스 클릭, C2 예측 게임 쓰기가 더해졌다). 응답의 시각은 ISO 8601 UTC로 내려주고 프론트에서 KST로 바꾼다. 응답 형식(필드 이름, 목록 감싸기, 팀 요약, 오류, 페이지, KST 날짜 필터, 표시용 예측)은 리포의 docs/api/conventions.md가 기준이고, 실제 응답은 docs/api/의 예시 문서에 있다. 2단계에서 아래 MVP API를 모두 구현했다(검색·게시판은 확장).

| 메서드 | 경로 | 설명 | 단계 |
| --- | --- | --- | --- |
| GET | `/api/matches?from=&to=&team=&matchday=` | 홈 시즌 일정(날짜·라운드), 팀 상세 남은 경기 (예측 요약 포함) | MVP |
| GET | `/api/matches/{id}` | 경기 상세: 스코어·득점자, 두 팀 비교, 최근 맞대결, 양 팀 부상자, 경기 통계(경기 후), 예측(킥오프 직전 확정값)·모델 성적(5절), 투표 집계 | MVP |
| GET | `/api/matches/{id}/lineups` | 양 팀 라인업: 경기 전 predicted → 발표 후 official → 경기 후 actual + 적중 수 | MVP |
| GET | `/api/matches/{id}/players/{playerId}` | 라인업 선수 서랍: 경기 전 상태 + 최근 5경기 / 경기 후 그 경기 스탯 | MVP |
| POST | `/api/matches/{id}/vote` | 투표, body `{"choice":"HOME"}` · 킥오프 후·연기 경기 409, 잘못된 값 400, 없는 경기 404 | MVP |
| GET | `/api/standings` | 리그 순위표 | MVP |
| GET | `/api/teams` | 팀 목록 | MVP |
| GET | `/api/teams/{id}` | 팀 상세: 시즌 주요 선발 배치, 스쿼드, 부상자, 남은 경기, 핵심 선수 `keyPlayers`(5단계: 공격+수비 기여 비중 상위 6명·사진, GK 포함. 비중은 11-26 팀원 정의 반감기 10경기 가중) | MVP |
| GET | `/api/players/{id}` | 선수 페이지: 시즌 스탯(5단계: 출전 경기 수), 상태, 남은 일정, 경기별 기록, 사진·기여 비중·팀 내 순위(5단계, 순위는 `keyPlayers`와 같은 순서) | MVP |
| GET | `/api/meta/freshness` | 소스별 마지막 정상 확인 시각(lastSuccessAt), 마지막 실행 상태(lastStatus: 원본 종류별 마지막 실행 중 가장 나쁜 상태), 마지막 실행 시각(lastRunAt) (리뷰 반영 ②) | MVP |
| GET | `/actuator/health` | ALB 헬스 체크 | MVP |
| GET | `/api/players?sort=goals` | 선수 순위 (순위 페이지 탭, sort=goals · assists · points(득점+도움), 같은 기록은 공동 순위 1·1·3) | MVP |
| GET | `/api/news?team=&sort=&q=` | 뉴스 목록 (11-27: `sort=views` 최근 7일 조회순, `q` 검색) | MVP |
| POST | `/api/news/{id}/click` | 뉴스 조회 수 +1 (11-27, IP·기사당 분당 10번·IP당 분당 300번, 브라우저 하루 1회는 프론트) | MVP |
| GET | `/api/search?q=` | 키워드 검색: 팀·선수·뉴스 묶음 결과 | 확장 1 |
| GET | `/api/search/ask?q=` | LLM 자연어 검색: 질문 → 검색 조건 → 같은 결과 형식, IP당 횟수 제한 초과 시 429 | 확장 5 |
| GET | `/api/predictions/accuracy` | 경기 상세 AI 패널용 성적: 시즌 적중률·기준선 대비 Log Loss·AI vs 팬 (5·6절, 별도 화면 없음) | MVP |
| GET / POST / DELETE | `/api/profile` (+ `/nicknames/check`, `/logout`, `/restore`, `/recovery-code`) | 닉네임 프로필: 만들기(1,000P, 복구 코드 한 번)·내 프로필·복구·삭제. 세션은 httpOnly 쿠키 | C2 |
| GET / POST / PUT | `/api/me/wallet`, `/api/me/check-in`, `/api/me/alerts`, `/api/me/equipped` | 보유 포인트·거래 내역, 출석 +50P, 알림 설정(저장만), 장착 | C2 |
| GET / PUT | `/api/game`, `/api/game/picks`, `/api/game/season-pick`, `/api/game/leaderboard`, `/api/game/me` | 이번 라운드 주요 매치 + 보상 배수, 예측 저장(서버가 배수 고정), 시즌 예측, 예측 순이익 랭킹, 내 기록 | C2 |
| GET / POST | `/api/shop`, `/api/shop/{itemId}/purchase` | 꾸미기 상점(가상 포인트) | C2 |
| GET / POST | `/api/posts?category=&page=` | 게시글 목록 / 작성 (닉네임·비밀번호, IP당 횟수 초과 시 429) | 확장 3 |
| GET / PUT / DELETE | `/api/posts/{id}` | 글 상세 / 수정·삭제 (비밀번호 또는 관리자 키) | 확장 3 |
| POST / DELETE | `/api/posts/{id}/comments` | 댓글 작성 / 삭제 | 확장 3 |

React 빌드 결과물은 같은 Spring Boot 앱이 정적 파일로 서빙한다(CloudFront를 쓸 수 없어서). 그래서 `/api/**` 외의 경로는 `index.html`로 넘겨 프론트 라우팅이 동작하게 한다.

## 12. AWS Academy Learner Lab 제약과 대응

핵심 구성(EC2, Auto Scaling, ELB, RDS, Lambda, EventBridge, S3, VPC, Secrets Manager)은 모두 쓸 수 있다. 다만 **세션이 꺼지면 스케줄 실행도 멈춘다는 것을 실측으로 확인**했다(2026-11-01).

**실측 결과 (2026-11-01, us-east-1)**

- VPC 밖 Lambda(Python, LabRole)에서 FPL API 호출: 모든 실행 200 응답
- EventBridge `rate(5 minutes)`: 세션 중에는 정확히 5분 간격으로 실행, 마지막 실행 17:44 KST 이후 End Lab 동안에는 실행 기록 없음
- 새 Lambda 콘솔에서 LabRole 지정 위치: 함수 생성 → 추가 설정 → '사용자 지정 실행 역할' 켜기 → LabRole

| 제약 | 내용 | 대응 |
| --- | --- | --- |
| 세션 4시간 | 세션이 끝나면 EC2 중지, 스케줄 실행 멈춤 | 세션 시작 시 수집 Lambda 수동 실행 + 7일 백필, 화면에 '최근 업데이트' 표시 |
| EC2 재시작 | 다음 세션에 자동 재시작되며 공인 IP가 바뀜 | 접속은 ALB 주소로(8-b, ALB도 세션마다 새로 만들어 주소가 세션마다 바뀐다), 불필요한 인스턴스는 시작 직후 중지. 세션이 저절로 끝날 때 ASG가 멈춘 인스턴스를 바꾸지 않게 세션 시작 때 한 번짜리 예약 작업(220분 뒤 0대) |
| RDS | 세션이 끝나도 멈추지 않을 수 있음, 7일 이상 중지하면 자동 재시작 | 작업 종료 시 직접 중지, 오래 안 쓰면 스냅샷 후 삭제 |
| IAM | 사용자·그룹·역할 생성 불가 | Lambda는 LabRole, EC2는 LabInstanceProfile |
| 리전 | us-east-1, us-west-2만 | us-east-1로 통일 (키페어 vockey 사용 가능) |
| EC2 | nano\~large, 동시 최대 9대, 총 32 vCPU. 20대 이상 동시 실행 시도 시 계정 비활성화·리소스 삭제 | Auto Scaling 최대 용량을 작게(예: 1\~3대) 고정 → 8-b 최대 3(템플릿 MaxValue). 11-25 확인: t3.micro·t3.small dry-run 허용(LabInstanceProfile·상세 모니터링·IMDSv2·unlimited), 둘 다 1a·1b 제공. 한도 값은 Service Quotas 조회가 거부돼 문서 값 사용 |
| ALB·Auto Scaling | 11-25 확인: 서비스 연결 역할(ELB·Auto Scaling) 이미 있음, Launch Template dry-run 허용, ASG 한도 500 | 새 스택 `epl-asg`(상시)·`epl-alb`(세션마다). 11-26: instance refresh는 `StartInstanceRefresh` 권한이 없어 안 됨 → 교체는 `deploy-asg.ps1`이 `update-auto-scaling-group`·`set-instance-protection`(축소 보호, 11-27)으로 직접 한다 |
| Systems Manager | 11-25 권한 시뮬레이션: LabRole에 Session Manager 권한 allowed | 웹 서버에 SSH를 열지 않고 Session Manager·콘솔 출력으로 본다. 실제 연결은 첫 ASG 인스턴스에서 확인 |
| RDS 사양 | nano\~medium(버스터블), gp2 100GB 이하, 향상된 모니터링 미지원 | db.t3.micro 수준, 생성 시 향상된 모니터링 체크 해제 |
| Lambda | 동시 실행 최대 10개 | 수집 함수를 순차 실행 |
| CloudFront·Cognito | 허용 목록에 없음 | React는 EC2에서 서빙, 비밀번호 로그인은 범위에서 제외. C2 예측 게임은 닉네임 + httpOnly 쿠키 토큰이고 HTTPS가 없어 쿠키가 평문으로 오간다(가상 포인트라 감수, 11-27) |
| Route 53 | 도메인 등록 불가 | ALB 기본 주소 + HTTP로 시연, 실서비스라면 Route 53 + ACM 인증서 |
| 자격 증명 | 세션마다 CLI 자격 증명 갱신 | GitHub Actions 같은 자동 배포 대신 수동 배포 스크립트 |
| ECS·Fargate | 사용 가능(LabRole을 태스크 역할로) | 사용 가능하지만 웹 서버는 EC2로 확정(11-02) |
| 크레딧 | 계정당 $50 (2026-11-01 기준 $0.1 사용) | 13절 비용 규칙 |

## 13. 비용 관리와 운영 규칙

크레딧은 $50뿐이므로 평소 개발은 **EC2 1대 + RDS 1대**로 하고, ALB와 Auto Scaling은 발표 직전 1\~2일에만 구성한다(→ 11-25 8-b: ASG·대상 그룹은 0대로 상시 두고 ALB만 세션마다 만들고 지운다. ASG가 확인되면 평소 세션도 ALB + ASG 1대). 다만 시연 당일 처음 만들면 위험하므로, 개발 중에 한 번 만들어 동작을 확인하고 바로 삭제해 절차를 익혀 둔다(ALB는 켜 둔 시간만큼 과금). 켜져 있는 동안 계속 과금되는 RDS·ALB·EC2가 위험하고, 실행할 때만 과금되는 Lambda·EventBridge·S3는 부담이 작다.

**작업 종료 체크리스트**

- [ ] RDS 인스턴스 중지
- [ ] 쓰지 않는 EC2 중지 (Auto Scaling 그룹이 있으면 원하는 용량 0)
- [ ] ALB가 있으면 삭제 (세션 사이에도 과금)
- [ ] 테스트용 EventBridge 규칙 삭제 또는 비활성화
- [ ] End Lab

**세션 시작 체크리스트**

- [ ] 자동 재시작된 EC2 중 필요 없는 것 중지
- [ ] RDS 시작 (필요할 때만)
- [ ] 랩 화면 상단에서 크레딧 사용액 확인

**시연 당일 절차**

1. Start Lab → `session-start.ps1 -Web asg -MinSize 2`: ALB 스택 생성 → RDS 시작 → Auto Scaling 그룹 용량 복구(RDS 뒤) → 수집 Lambda 수동 실행 → 적재 → 예측 결과 업로드 → ALB 헬스 체크 정상 확인
2. 화면의 '최근 업데이트' 시각으로 데이터 최신화 확인 후 시연(부하 시연 순서·시간은 리포 `infra/runbook.md` 11절)
3. 시연 종료 후 `session-end.ps1`: 작업 종료 체크리스트(ASG 0대, ALB 삭제, RDS·EC2 중지)와 남은 과금 리소스 확인을 한 번에

8-b 비용 상한은 8-b가 더하는 몫(ALB·ASG 인스턴스·k6) $7, 실험 중 예상보다 $3 넘게 쓰면 멈추고 보고한다(11-25, 계산은 runbook 8절).

개발 1주차에 '하루 작업 시 실제 사용액'을 랩 화면으로 한 번 측정해 남은 기간 예산을 다시 계산한다(사용액 표시는 8\~12시간 늦게 반영될 수 있다). 팀원 계정에도 별도 크레딧이 있다면 개발용과 시연용 계정을 나눠 쓰는 방안도 가능하다.

## 14. 리스크와 대응

가장 큰 리스크는 2인·6주 대비 범위다. MVP를 고정하고, 모델과 서비스가 서로를 기다리지 않게 만드는 것이 대응의 핵심이다.

| 리스크 | 영향 | 대응 |
| --- | --- | --- |
| 범위 과다 | 수집·백엔드·프론트·인프라가 한 사람에게 몰림 | MVP 9개 고정(A·B 필수, C는 여유 시, 2절), 확장은 MVP 완료 후에만 착수 |
| 개발 시간 부족 | A·B 작업량이 마감(12월 19일쯤, 12월 10일 전후부터 시험) 전 가용 시간보다 클 수 있음 | 작업하며 속도를 보고 작업 시간 조정 또는 재분배, 프론트엔드는 팀원이 모델 1차 완성 후 합류, API 응답 JSON 예시를 먼저 확정해 병렬 작업 |
| 예측 모델 지연 | 핵심 차별점인 AI 확률이 빠짐 | Elo 기준선을 3단계 수집 직후 먼저 연결, 팀원 모델은 교체 가능한 부품으로 |
| 팀원 모델 0라운드 상태 (2026-12-11부터) — **해결 (팀원 9f664e4, 11-29)** | 팀원 `export_outputs`가 시즌 우승 확률 추이의 0라운드 점에서 멈췄다(남은 짝을 오늘 날짜에 두어, 오늘이 지난 시즌 마지막 경기 2026-05-24에서 200일을 넘으면 `check_stints`가 모든 팀을 새 구간으로 봄). 레이팅·시뮬레이션·성적이 갱신되지 않고 팀원 PC 배치도 멈출 뻔했다 | 팀원 수정: 남은 짝 날짜를 반영한 마지막 경기 다음 날로(200일 안에서는 결과가 예전과 같음). 예측 배치 Lambda의 H1 보험(export만 실패하면 검사를 통과한 예측 CSV는 저장·적재, 알람 둘)은 다른 export 실패(시간 초과 등)에 대비해 남긴다(`infra/runbook.md` 1-g '해결된 위험'·5절) |
| FPL API 구조 변경 (공개 문서 없음) | 선수·부상·라인업 화면 깨짐 | S3 원본 보관, 파싱 실패 시 마지막 성공 데이터 유지, `collection_runs`로 감지 |
| 예상 선발 부정확 | 로테이션을 반영하지 못함 | '자체 계산 · 공식 발표 아님' 라벨, 공식 발표 후 공식 선발로, 경기 후 실제 선발로 교체하고 적중 수 공개 |
| FPL 필드 미확인 | 선발 여부·경기 중 갱신이 없으면 실제 선발 판별이 어려움 | 개발 1단계에서 응답 확인, 없으면 출전 시간 기준 근사 |
| 크레딧 소진 | 계정이 멈춰 시연 불가 | 작업 종료 체크리스트, ALB·Auto Scaling은 시연 직전만, 1주차 사용액 실측 |
| ALB 방치 | 세션이 꺼진 동안에도 시간 과금(하루 약 $0.78) | ALB는 세션마다 만들고 지우는 별도 스택, `session-end.ps1`이 지우고 남은 과금 리소스를 확인, 다음 세션 시작이 남은 ALB를 경고(8-b) |
| 웹 서버 교체 반복 | RDS가 꺼졌거나 늦게 떠서 헬스 체크 실패 → ASG가 끝없이 교체 | 헬스 경로는 DB를 보지 않는 readiness, 유예 600초, ASG는 RDS가 뜬 뒤에만 올리고 RDS는 ASG가 0대가 된 뒤 멈춤(8-b) |
| 웹 배포 실패 | 깨진 jar로 서비스 중단 | `deploy-asg.ps1`의 스크립트 교체: 서비스 중인 인스턴스는 축소 보호를 걸고(11-27) 새 인스턴스가 대상 그룹에서 healthy가 된 뒤에만 옛 것을 내리고, 안 되면 옛 것은 그대로 두고 옛 버전으로 되돌림. 스택은 시작 템플릿 버전만 바꿔 롤백도 인스턴스를 건드리지 않음. 마이그레이션은 추가만·나눠서(8-b) |
| 세션 제약 | 데이터 공백, 시연 직전 데이터가 오래됨 | 7일 백필, 시연 당일 절차. 경기 시간에 세션이 꺼져 있으면 공식 선발은 건너뛰고 예상 → 실제 2단계로 운영, 시연할 경기는 세션을 켜 둠 |
| football-data.org 제한 | 분당 10회, 무료 플랜은 지연 제공 | 대회 단위 목록 조회, 캐싱, 라이브 통계·공식 선발은 API-Football이 맡음 |
| API-Football 하루 100회 한도 | 경기 통계·공식 선발이 빠짐 | 경기 통계는 경기당 1회, 공식 선발은 경기당 최대 7회(35분 전부터 5분마다. 토요일 6경기면 최대 42회, 실측대로면 18~24회 + 경기 통계 6회), 호출 수 기록(9절). 학습용 과거 xG는 각자 계정으로 모아 서비스 한도와 분리 |
| 공식 선발 반영 지연 | API-Football에 킥오프 직전에야 올라오면 공식 단계가 짧거나 없음 | 실측(11-21·22 실측: 로컬 2경기는 30분 전엔 없고 25분 전 처음 보임, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장)으로 시간 창을 35분 전부터 5분마다로 확정(11-23), 적재도 5분마다. 늦으면 화면에 '공식 발표 확인 중' 표시. 크롤링은 약관 위반이라 대안으로 쓰지 않음(11-09) |
| xG 업체 불일치 | 학습(538)과 예측 입력(football-data.co.uk·API-Football)의 xG 기준이 달라 확률이 틀어짐 | 23/24·24/25 API-Football xG로 538 학습 모델을 채점해 차이 확인, 리그 평균 대비 상대값 피처 제안(모델 기획서 2절), 피처 계산 코드는 학습·예측이 공유 |
| 소스 간 ID 불일치 | 팀·선수 연결 오류 | 20개 팀 수동 매핑 테이블, 선수는 FPL id 기준 |
| 저작권·약관 | 콘텐츠 사용 문제 | RSS 제목·요약만, 기사·선수 사진 미사용, 예상 선발은 자체 계산·공식 선발은 API-Football 무료 API, 출처·고지문 |
| 투표 어뷰징 | 집계 왜곡 | 수업 범위에서 허용, 한계를 발표에서 명시 |
| VPC 안 Lambda의 외부 접근 | NAT 없이 Secrets Manager·외부 API 불가 | 외부 호출은 VPC 밖 Lambda, DB 접속 정보는 환경변수, S3는 게이트웨이 엔드포인트 |
| API 키 노출 | 키 도용, 하루 한도 소진 | 키는 .env·Secrets Manager에만 두고 코드·커밋·채팅·스크린샷에 넣지 않음. 노출되면 즉시 재발급, 키는 사람마다 각자 계정 |

## 15. 결정 기록

나중에 '왜 이렇게 했지?'를 다시 따지지 않도록, 기획 단계(2026-10-30 \~ 11-01)에서 정한 것을 이유와 함께 남긴다. 최신 결정이 위에 있다.

| 날짜 | 결정 | 이유 |
| --- | --- | --- |
| 12-01 | 선수 정보·사진·이적·경력(intent `stage-player-info.md`, 영훈 결정 ①~⑩, 계획 승인): ① 사진 짝은 API-Football 팀 명단으로 늘린다(strong 저장, weak는 나이 ±1·포지션이 맞을 때만) ② 나이 = FPL 생년월일, 국적 = football-data 팀 명단, 등번호 = API-Football 팀 명단. 생년월일은 출처별로 저장하고 서버가 고른다(기본 FPL, 1월 1일·위키데이터 2 대 1 규칙) ④⑤ 이적은 위키백과만, 3개 창, 임대 포함, 출처·라이선스 표시 ⑥ 이적 시장 기간에만 하루 1회 + 수동 ⑦ 이름 매칭은 정확 → 악센트 → 성만(생년월일·이적 날짜 근거), 생년월일 단독 단계(football-data) ⑧ 선수가 나오는 응답 9곳에 `photoUrl`·`nameKo` ⑨ 한글 이름 사전은 Claude Code가 쓰고(566명) 주요 100명은 영훈이 검수, 국적도 한글 ⑩ 경력은 위키데이터(이름 + 생년월일 둘 다 맞을 때만, 연도 수준, 지금 소속은 FPL 기준, 유스는 표시). 수집은 새 Lambda `epl-collect-player-info`(모드 4개, 예약 동시성 1), 오류 알람은 둘로 나눔 | 선수 화면이 영어 이름 + 이니셜뿐이고 사진이 절반, 나이·국적·이적이 없어 빈약했다. API-Football 이적은 금액이 없고 선수 짝이 8~20%라 쓰지 않는다(12-1 조사) |
| 11-30 | C2 규칙 변경(팀원 새 게임 화면 시안 요청, 영훈 승인): ① 시즌 특별 예측 선택지 상위 4팀 + '그 외 팀' → 상위 7팀, 대기 중이던 그 외 팀 예측은 V13이 배포 때 한 번 '규칙 변경으로 환불'(코드 경로 대신 마이그레이션) ② 시즌 예측 배수 상한 ×50(저장된 배수는 그대로, 경기 배수는 상한 없음) ③ 랭킹 상위 10명 → 50명 ④ 경기 참여 포인트 50·100·300·500 → 10~500P 10P 단위(V12 CHECK). 주간 기본 지급 기준은 50P 미만 그대로, `rules`는 추가만(`minStake`·`stakeStep`, 12-1에 팀원 화면 요청으로 `seasonMaxMultiplier`), 선택지 밖으로 밀려난 팀의 같은 시즌 예측 재전송은 통과. V12·V13은 `lock_timeout` 3초(12-1 리뷰로 10초에서 줄임) | ① 한 번뿐인 정리라 마이그레이션이 맞다: Flyway가 서버 여러 대에서도 한 번만 적용하고, 요청마다의 쿼리·영구 코드가 없고, 안 돌아오는 사용자도 바로 정리된다. 교체 중 옛 서버의 새 그 외 팀은 DB CHECK가 막는다 ② 확률 0.1% 팀이 ×865가 되던 것 ④ 원래 CHECK가 네 값만 받아 마이그레이션이 필요했다. 지급은 정수식이라 어떤 금액에서도 정확하다(전수 확인) · `lock_timeout`: 옛 서버가 도는 동안 잠금을 오래 기다리며 새 서버 시작이 멈추느니 빨리 실패해 옛 서버를 지킨다. 기다리는 동안 다른 게임 요청도 그 뒤에 줄을 서고, 실패하면 systemd가 다시 시작할 때마다 되풀이되어 짧게 둔다 |
| 11-29 | 9-b 리뷰 반영(영훈): 예측 배치의 export 단계만 실패하면(종료 코드·시간 초과) 검사를 통과한 예측 CSV는 저장하고 `ExportFailed`로 실패한다(ERROR 한 줄 + 예외라 알람 둘). predict 단계 실패·결과 검사 실패는 지금처럼 아무것도 쓰지 않는다 | 팀원 `export_outputs`의 0라운드 상태가 2026-12-11부터 멈추는데(14절), 그동안에도 경기 예측(화면의 핵심)은 갱신되게. 결과 3종은 마지막 성공 값이 보인다 |
| 11-29 | 9-b 예측 배치 Lambda `epl-predict-batch`(영훈 결정): ① 핸들러는 우리 코드 `lambdas/predict_batch/`(밑줄), 팀원 CLI(`step3_model.py --predict-only` → `export_outputs.py --stamp`)를 `MODEL_SOURCE=rds`로 실행마다 새 자식 프로세스·새 `/tmp` 폴더에서 ② 팀원 코드는 `MODEL_DATA_DIR` 한 줄만(별도 커밋) ③ 의존성은 레이어 대신 zip 동봉, 고정 입력 두 개도 zip에(sha256 고정) ④ 적재가 `match_id`·`matchId`도 받는다 ⑤ DB는 읽기 전용 사용자 `epl_predict` ⑥ 예약 06:00 UTC + session-start 6c, 예약은 적재처럼 session-start가 켜고 session-end가 끈다 ⑦ 팀원 PC 배치는 예비 | ① 팀원 코드를 고치지 않고 같은 명령을 돌려야 결과가 같다(1e-9 테스트), DATA_DIR이 import 때 정해져 '실행마다 새 폴더'는 새 프로세스여야 한다 ② Lambda는 /tmp만 쓸 수 있다. 없으면 바꾸기 전과 바이트까지 같다 ③ 쓰는 함수가 하나, Learner Lab 레이어 권한 미확인, 막히면 배포 세션에서 스택 롤백. 풀면 77.6MB(한도의 31%) ④ 예정 경기에는 API-Football 경기 ID가 없어 바꿔 줄 수 없다 ⑤ 쓰기 권한이 필요 없다 ⑥ Start Lab만 누른 날 RDS가 꺼져 실패 알람이 울린다. 15:00 KST는 전날 밤 경기 통계 적재 뒤·토요일 첫 경기 앞 |
| 11-27 | C2 예측 게임 서버(intent `stage-c2-game-server.md`, 영훈 승인): ① 정산은 웹 요청 때, 한 번만은 DB가 보장(프로필 행 잠금 → `status = 'pending'` 조건부 갱신 → 거래 내역 유일 키). `@Scheduled`·별도 Lambda 없음. 전체 정산은 랭킹이 나오는 읽기에서만, 요청 한 번에 끝난 경기 2개·시도한 프로필 200개(`max-profiles`)·150ms까지(시간 상한은 첫 프로필을 시도한 뒤 늘 적용, 11-29 리뷰. 남은 것은 다음 요청), 서버 안에서는 한 번에 하나, `SKIP LOCKED`로 사용 중인 프로필 건너뜀. 쓰기는 같은 잠금 안에서 자기 것을 먼저 정산 ② 토큰은 httpOnly 쿠키 `epl_game`(SameSite=Lax, Path=/api, 90일, SHA-256만 저장), 복구 코드 Crockford 16자(SHA-256) ③ 잔액은 캐시 + 행 잠금 + `CHECK (balance >= 0)` + 거래 내역 ④ IP 제한은 `PerMinuteLimiter`(메모리, 서버마다) — 프로필 30·복구 10, 예측 저장은 프로필당 30 ⑤ 출석·월요일 300P는 요청 때 계산(C1 규칙: 50P 미만 + 대기 예측 없음, KST 주의 첫 요청) ⑥ 업적 아이템 지급·관리자는 범위 밖, 시즌 예측은 저장만 ⑦ 연기·취소 경기 예측은 반환 후 삭제 ⑧ `epl_loader`에서 게임 테이블 권한 제외 ⑨ `X-Served-By` 헤더 | ① 서버가 여러 대라 예약 작업은 대수만큼 돈다(11-25 메모). 게임 규칙을 Java 한 곳에 두고, 동시 정산을 Testcontainers로 증명할 수 있다. 상한은 지연 정산이 한 사용자의 요청을 눈에 띄게 느리게 하지 않게(영훈 요청) ② 프론트가 고치지 않고 서버로 간다(같은 출처 fetch가 쿠키를 보냄). localStorage 토큰은 XSS로 가져갈 수 있다(PR #1 리뷰). HTTPS가 없어 Secure는 못 붙이고 평문으로 오간다(가상 포인트라 감수) ③ 같은 사람의 요청을 한 줄로 세우면 음수·이중 차감이 없고, 한 번만 받는 것은 유일 키가 막는다 ④ IP를 DB에 남기지 않는다('개인정보는 닉네임·동의만'). N대면 N배 느슨해지는 것은 뉴스 클릭과 같이 감수 ⑤ 예약 작업이 없어야 서버 여러 대에서 안전하다 ⑥ 업적 정의가 없고 발표 전에 달성할 수 없다 ⑦ 대기로 두면 주간 기본 지급을 영영 못 받는다 ⑧ 적재 코드는 게임 테이블을 쓰지 않는다(토큰 해시·잔액) ⑨ 서버 2대 이상에서 같은 쿠키로 이어지는 것을 보이는 증거 |
| 11-20 | 닉네임 프로필 + 가상 포인트 예측 게임(시작 1,000P·출석 50P·주간 300P, 참여 포인트 × 보상 배수, 보상 배수 = 1 ÷ (확률 × 1.05) 예측 시점 고정), 예측 순이익 랭킹(모델 기준선과 비교), 꾸미기 상점. 프론트 C1은 브라우저 저장, C2는 서버(같은 주소·같은 응답 모양) | 팀원과 합의(`frontend/API_PROPOSAL.md` 3·4절, `docs/intent/stage-4-frontend.md`). 10-31 '포인트 배팅 게임은 하지 않음'과 2절 제외 '개인 랭킹'을 대신한다. 용어는 '보상 배수·예측·참여 포인트'('배당·베팅·걸기' 금지) |
| 11-27 | 웹 교체에 축소 보호(`set-instance-protection`): 라운드 동안 서비스 중인 인스턴스를 보호하고, 성공하면 옛 것 하나만 풀고 원하는 대수 −1(지정 종료는 쓰지 않음), 실패하면 원하는 대수를 보호된 대수로. 새 것이 healthy가 되기 전에 끊기면 최소·보호를 그대로 두고 `Restore-AsgDeploy`로 되돌림(원래 최소는 `data/deploy-asg-state.json`). 대기 9분(헬스 유예 600초보다 짧게), healthy 2번 연속, 바꾸기 전 검사(보호 권한·최대 대수·autostop), rolling에서는 7단계 크기 복원 안 함. session-start·end가 남은 보호를 먼저 푼다 | 11-27 리뷰(D1~D14, 영훈 승인): 실패 경로가 종료 정책(OldestLaunchTemplate) 해석에 기대고 있었고, AWS 문서 문구대로라면 옛 버전이 먼저 지워져 정상 대상이 0이 될 수 있었다. 보호를 쓰면 ASG가 고를 수 있는 인스턴스가 정해진다. `detach-instances`는 기다리는 동안의 축소 알람을 못 막고, 떼어 낸 뒤 끊기면 ASG 밖에 인스턴스가 남아 쓰지 않는다. 원래 최소는 ASG 태그(권한 미확인) 대신 로컬 파일 |
| 11-27 | 뉴스 썸네일 Sky 허용 호스트를 `e0`·`e1`·`e2.365dm.com`으로(유지 결정). 적재가 매번 그 매체의 허용 호스트 밖으로 저장된 사진을 null로 바꾼다(`thumbnailsNotAllowed`) | 피드 확인(`check_news_feeds.py feeds --images`)에서 Sky 사진이 e0 53·e1 34·e2 50이라 e0만으로는 61%가 허용 밖이었다(영훈 결정: Sky 유지). 자동 null이 없으면 매체를 빼도 저장된 사진이 남아 '끄기 → 켜기 → 3일 재적재'가 필요했다 |
| 11-27 | 뉴스 조회순·검색(팀원 요청, 영훈 승인): `click_count`(V10에 함께), `POST /api/news/{id}/click`(한 문장 증가, 204·400·403·404·429), `sort=views`(최근 7일, 조회 수 → 발행 시각 → id), `q`(2~50자, 제목·한국어 제목·한국어 요약 ILIKE, `%`·`_` 이스케이프, 인덱스 없음). 누가 눌렀는지·IP는 남기지 않는다. 제한은 IP·기사당 분당 10번과 IP당 분당 300번 두 겹(메모리, 서버마다, 같은 날 리뷰 C2로 IP당 30번에서 바꿈), '같은 브라우저 하루 1회'는 프론트 localStorage | 발표장은 같은 와이파이라 'IP·기사당 1회'는 다른 사람의 클릭을 막는다. 서버가 여러 대면 대수만큼 느슨해지는 것은 감수한다(작은 `PerMinuteLimiter`라 C2 제출 제한과 합칠 수 있다). IP당 30번이면 발표장 전체가 한 공인 IP로 분당 30번을 나눠 써서 클릭이 빠진다(리뷰 C2). ALB 뒤라 IP는 `X-Forwarded-For` 마지막 값, 여러 줄이면 마지막 줄의 마지막 값(8080은 ALB 보안 그룹만 들어온다). 기사가 수천 건이라 검색 인덱스는 만들지 않는다 |
| 11-26 | 뉴스 썸네일: RSS의 media:thumbnail·media:content(image)·enclosure(image) 가운데 하나를 골라 주소만 저장(V10 `thumbnail_url`, 사진은 받지 않음). https·매체별 허용 호스트(BBC `ichef.bbci.co.uk`, Sky `e0.365dm.com`, Athletic `static01.nyt.com`, 피드 확인 대기)·500자(코드, V10 CHECK 2048자는 안전망). 폭 640에 가까운 것 → content → enclosure → thumbnail. 사진이 없어지면 옛 주소 유지. 끄는 스위치는 적재 Lambda 환경변수 `NEWS_THUMBNAILS`(off면 쓰지 않고 저장된 것도 지움). 배포는 웹(V10) 다음 Lambda, 적재 확인 버전은 9 그대로. 이로써 C2는 V11 | 영훈 결정. 스위치 후보 비교: 적재 환경변수(명령 2개·2~3분·Lambda 설정만) / 수집 환경변수 + psql로 null(명령 3개 이상·5~15분) / 백엔드 설정(8~10분·인스턴스 교체) / Lambda 설정 직접 수정(다른 환경변수를 덮고 키가 셸에 남음) → 적재 환경변수. 배포 순서 비교: (a) 뉴스 적재가 열이 있을 때만 쓰기는 죽은 코드 두 벌과 조용한 누락을 남기고 (b) 순서 바꾸기는 코드가 없고 어기면 뉴스만 크게 실패해 복구가 11-26과 같다 → (b). 확인 버전을 10으로 올리면 순서를 어겼을 때 모든 적재가 멈춘다 |
| 11-26 | `keyPlayers`·비중을 팀원 정의로 확정: 그 팀의 끝난 리그 경기마다 w = 0.5^(age/10)(age는 경기 수, 가장 최근 0), attShare = Σw(xg+xa) 비중, dfnShare = Σw·pw·출전 시간 비중(pw GKP·DEF 1, MID 0.5, FWD 0), 소수 4자리, 분모 0이면 null. 팀당 6명, att+dfn → 가중 출전 시간 → 이름(→ id), GK 포함·u·n 제외. `shareRank`는 같은 순서의 자리(공동 순위 없음). status는 FPL 코드 그대로 | 모델의 팀 값이 반감기 10경기 EWMA라 같은 가중을 쓴다(팀원). 원문의 'a→available, d→doubt, i·s→out'은 화면 뜻으로 읽었다: 다른 응답(squad·unavailable·선수 페이지)이 모두 FPL 코드이고 프론트 `lib/players.js`가 이미 같은 매핑을 한다(영훈 11-26). shareRank를 keyPlayers 순서에 맞춰 '순위 6 안 = 핵심 선수'가 되게 했다 |
| 11-26 | 뉴스 기사는 지우지 않고 계속 보관한다(11-25의 '30일 보관'을 바꿈). 적재의 30일 삭제·30일 넘은 기사 거르기·미래 `fetchedAt` 거절을 뺐다 | 적재 사용자 `epl_loader`에는 설계대로 DELETE 권한이 없어 11-26 첫 AWS 뉴스 적재가 `permission denied`로 모두 실패했다. 권한을 넓히는 대신 지우지 않는다. 하루 100건 안팎이라 발표(12-14)까지 수천 건이고, `/api/news`는 최신순 페이지라 앞 페이지가 같다(인덱스 `published_at DESC`, GIN `team_ids`) |
| 11-26 | 웹 배포는 instance refresh 대신 스크립트 교체(`deploy-asg.ps1` → `Invoke-AsgReplacement`): 대수 +1(최소도 +1) → 새 것 healthy → 최소 복구 → 옛 것 지정 종료(감소, 등록 해제 30초). 최대 대수면 멈춤, 0대면 버전만. asg.yaml에서 `AutoScalingInstanceRefresh`를 뺐다 | 11-26 Learner Lab이 `StartInstanceRefresh`를 막아 업데이트·롤백이 모두 실패했다. CloudFormation `AutoScalingRollingUpdate`도 SuspendProcesses 등 미확인 권한을 쓰고, 신호 없이는 ALB 헬스를 보지 않으며, 롤백이 다시 교체를 해 같은 실패에 빠질 수 있다. 스크립트는 11-26에 된 API(`update-auto-scaling-group`)로 되고, 실패해도 옛 인스턴스를 건드리지 않는다. 최소를 함께 올리는 것은 저부하에서 이미 ALARM인 축소 알람이 서비스 중인 옛 것을 먼저 지우지 않게 하려는 것 |
| 11-26 | (5단계) 예상 선발 rule-v1은 load-to-rds 적재 뒤에 계산한다(새 Lambda 없음). 대상은 7일 안 SCHEDULED·TIMED, 고정은 킥오프 또는 그 팀 공식 선발 도착 중 먼저. 적중 수는 같은 단계가 `hit_count`에 쓰고 공식·실제가 바뀌면 다시 센다 | 적재와 같은 잠금·같은 실행이라 AWS 작업이 없다. collect-fpl이 2시간마다라 공식 발표 뒤 FPL 상태가 예상에 섞이는 것을 막는다(공식이 먼저 온 팀은 예상 없이 2단계). intent의 'SCHEDULED'는 football-data 실데이터가 TIMED라 둘 다로 읽었다 |
| 11-26 | (5단계) `/api/players/{id}`는 새 데이터만 더하고(`photoUrl`, 비중·순위, `appearances`), `games`·`nextMatch` 같은 모양 차이는 프론트가 매핑한다. 선수 사진은 `players.apifootball_id`로 주소를 만든다(마이그레이션 없음). 슈팅(`shots`)은 저장하지 않는다(V10 없음) | 같은 값을 두 이름으로 내리면 계약이 둘이 된다. 로컬 원본의 사진 주소가 모두 같은 형식. 슈팅은 B 범위(출전 시간·골·도움·xG) 밖이고 V10·재적재·교체 선수 짝 문제가 붙는다 |
| 11-26 | (5단계) `keyPlayers`는 GK·u·n 빼고 공격 기여 비중 상위 5명, 비중은 백엔드가 조회 때 계산. 정의는 팀원이 정하고, 그 전에는 잠정식(그 팀 소속 경기의 Σ(xg+xa) 비중, GKP·DEF 출전 시간 비중)으로 둔다. 부상·결장 목록에도 같은 비중 | 이적에 맞고 분모가 팀이 실제 만든 값이라 합이 1을 넘지 않는다. 팀원 문서·프론트 문구와 같은 뜻. 팀원 배치(RdsSource)도 같은 식을 쓰면 화면과 모델 보정이 같아진다 |
| 11-26 | 서버 응답 gzip 압축(JSON·JS·CSS·HTML, 요청에 `Accept-Encoding: gzip`이 있을 때). 최소 크기 1KB는 길이를 아는 응답(정적 파일)에만 걸리고, API JSON은 chunked라 작아도 압축된다 | PR #1 리뷰 제안: JS 468KB, `/api/matches` 239KB가 압축 없이 나갔다(로컬 dev-seed `/api/matches` 9,085 → 1,438바이트). 1KB 미만은 TCP 패킷 하나라 압축 이득이 없다 |
| 11-25 | (7-1 리뷰 반영) 뉴스 요약 실패 규칙을 바꾼다: 묶음 전체의 5xx·408·연결·시간 초과는 한 번 다시 보낸 뒤 미룸(시도로 안 셈), 키 문제가 아닌 400·4xx는 설정 오류(요약 멈춤, ERROR), 안전 필터에 막히거나 같은 기사 번호가 두 번 나온 묶음은 다음 실행에서 한 건씩 (한 건으로도 막히면 그 기사만 실패 +1). 아래 '429·503은 미룸, 그 밖의 실패 3번'을 대신한다 | 묶음 전체의 실패를 기사 10건 모두의 시도로 세면 몇 시간 이어지는 500이나 기사 하나의 차단·인젝션으로 죄 없는 기사까지 영구 포기된다. 400은 다음 묶음도 같으니 기사를 소모하지 않고 멈춘다 |
| 11-25 | 뉴스 status의 '한도'는 Gemini 쪽만 partial: 우리가 정한 상한(실행당 `requestLimit`·하루 `dailyBudget`·요약 끔 `off`)으로 미룬 것만 있으면 success, Gemini 429·503·서버 오류·차단 묶음은 partial. 7-1 intent 완성 기준의 'AI 실패·한도 초과면 partial'은 Gemini 한도로 읽는다(intent는 고치지 않는다) | 우리 상한으로 미룬 기사는 다음 실행이 이어서 요약하는 정상 흐름이라 partial이면 첫 실행(72시간치 109건)마다 경고가 난다 |
| 11-25 | (7-1 리뷰 반영) `epl-collect-news` 예약 동시성 1, throttle된 예약 이벤트는 60초 안에 못 돌면 버린다(`MaximumEventAgeInSeconds` 60), session-start는 '이미 실행 중'이면 건너뛴다 | 실행 두 개가 겹치면 같은 상태를 읽고 같은 기사를 요약해 Gemini 요청이 두 배(분당 24번 > RPM 15)가 된다. 버리는 이벤트의 일은 돌고 있는 실행이 하고 있다 |
| 11-25 | (7-1 리뷰 반영) 공통 피드 팀 태깅: 여자 팀 구간(별칭 + 구단 이름 단어 + Women·WFC·Ladies)을 먼저 지우고, 다른 뜻으로도 흔한 별칭 `Forest`·`Palace`를 뺀다 | 'Newcastle United Women'이 뉴캐슬로, 'Forest Green Rovers'가 노팅엄으로 잡혔다. 20팀 모두 구단 피드가 있어 빼도 그 팀 기사는 구단 피드로 잡힌다(공통 피드 픽스처의 태그는 그대로, 테스트) |
| 11-25 | 뉴스 AI는 Gemini `gemini-3.5-flash-lite` 무료 티어(AI Studio 새 프로젝트, 결제 연결 안 함) | Learner Lab에서 Bedrock이 막혀 있다(ListFoundationModels AccessDenied, InvokeModel implicitDeny). 확인 스크립트에서 2.5 계열은 404, 3.8-flash는 503·RPD 20이고 3.5-flash-lite는 200·RPD 500이었다. RSS 공개 문장만 보내므로 무료 티어 입력 정책은 감수 |
| 11-25 | 뉴스 수집 1시간마다, 72시간 창, 요청 1번 10건·실행당 12번·최근 24시간 400번(RPD의 80%)·간격 5초. 429·503은 미룸, 그 밖의 실패 3번, 30일 보관 | 무료 한도 RPM 15·RPD 500 안에서 첫 실행의 72시간치(109건)를 한 번에 요약하고, 한도·과부하는 기사 탓이 아니라 시도로 세지 않는다 |
| 11-25 | 뉴스 팀 태깅은 수집 함수가 `feeds.json`의 팀 사전으로(`teams.aliases`·V10 없음). 5팀 이상이면 리그 전체 | Gemini 한국어 사전과 태깅 사전이 한 파일이고 `deploy-asg -AllowMigration`이 필요 없다. `teams.aliases`는 20팀 모두 비어 있었다 |
| 11-25 | collect-news 피드 일부 실패는 partial(알람 없음), 성공 피드 0개·공통 피드 둘 다 실패·시간 부족만 failed. 연속 실패 횟수를 error에 붙인다 | 피드 62개는 서로 독립이라 하나가 죽어 매시간 알람이 울리면 발표 기간에 쓸 수 없다. 오래 죽은 피드는 `sky-57 (6 runs)`로 드러난다 |
| 11-25 | collect-match-stats 늦은 재수집 호출만 실패하면 partial(알람 없음) | 그 경기는 이미 완전한 통계가 있다 |
| 11-25 | collect-match-stats: 다 온 통계를 킥오프 6시간 안에 받은 경기는 킥오프 24시간~7일 사이에 한 번 더 받는다(처음 받는 경기 뒤, 모자란 응답은 저장 안 함, 늦은 시도 2번까지) | 팀원 요청. API-Football이 xG를 나중에 고치는 경우가 있다(11-07 아스널-헐·풀럼-뉴캐슬, 예측 차이 최대 0.3%p). 늘어나는 호출은 경기당 1회라 하루 100회 안 |
| 11-25 | 부하 테스트 범위 변경: 8-b k6는 읽기 API(경기 목록·상세·라인업·예측)로 '킥오프 35분 전 공식 라인업 공개 → 접속 폭주'를 만들고, C2(예측 게임)가 생기면 예측 제출(쓰기)을 붙일 수 있는 구조로 둔다(11-03 '조회 API만'을 바꿈) | C2는 토큰 방식이라 어느 서버로 가도 이어져(무상태) 여러 대에서도 그대로 돈다. 라인업을 보고 예측을 내는 것이 실제 폭주 장면에 가깝다. 쓰기는 DB에 남으므로 붙일 때 시연 데이터 표시·정리 방법을 함께 정한다 |
| 11-25 | 8-b 구성: ALB는 세션마다 만들고 지우는 별도 스택 `epl-alb`, 웹은 상시 스택 `epl-asg`(0대일 때 무료). 서버 준비는 user data(공식 AMI + 부팅 때 설치, AMI 굽기 안 함), SSH 없음(Session Manager·콘솔 출력), 세션 중 최소 1·최대 3(녹화·발표 날 최소 2), 확장은 대상당 요청 수 600/분, k6는 영훈 PC. 예비 EC2 이름 epl-web과 헷갈리지 않게 새 리소스는 epl-asg | ALB를 계속 두면 12-14까지 약 $14로 8-b 상한 $7을 넘는다. 부팅 약 3분은 유예 600초 안이고 이미지 관리가 없다. 요청 수 기준은 k6 요청률로 대수가 정해져 시연 시점이 예측된다(CPU는 t3 크레딧·JIT로 흔들림). 최대 3은 Learner Lab 동시 9대·20대 시도 시 정지 때문 |
| 11-25 | 헬스 체크는 `/actuator/health/readiness`(DB 제외) + ASG ELB 헬스·유예 600초, 배포는 CloudFormation instance refresh(새 인스턴스 먼저, 실패하면 스택 되돌림), 마이그레이션은 expand/contract | RDS가 잠깐 안 될 때 교체가 반복되지 않게. CLI로만 새로 고치면 실패해도 ASG가 깨진 버전을 가리킨 채 남는다(설계 검증). 새로 고침 동안 옛 jar가 새 스키마에서 돈다 |
| 11-25 | (메모) C2 정산은 웹 서버 안 예약 작업으로 하지 않는다 → Lambda 또는 DB 잠금 | 웹 서버가 여러 대라 서버 안 예약 작업은 대수만큼 동시에 돈다 |
| 11-23 | collect-lineups 창 35분·5분 간격(경기당 최대 7회), 적재 예약도 5분 간격(cron 3/5, 수집 3분 뒤) | 11-21·22 실측: 로컬 2경기는 30분 전엔 없고 25분 전 처음 보임, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장. 10분 간격이면 −25분에 보인 라인업을 −20분에야 찾고, 적재가 10분 간격이면 찾은 뒤 최대 8분을 기다려 화면이 빨라지지 않는다 |
| 11-10 | 외부 요청은 리디렉션을 따라가지 않고, 주소가 바뀌면 URL 상수를 고친다. football-data.co.uk는 www 없는 주소로 바꿈. 요청 방식을 바꾸면 모든 외부 주소를 실제로 한 번씩 확인 | API 키가 다른 주소로 새는 것을 막고 주소 변경을 조용히 넘기지 않음. 가짜 서버 테스트만 통과하고 실제 football-data.co.uk 수집이 멈춘 것을 11-21 전에 찾음 |
| 11-10 | 선수 짝(players.apifootball\_id)은 강한 일치만 저장: 여러 단어 전체 이름 일치, 또는 성 + 이름 첫 글자 + 호환 포지션. 한 단어 이름은 포지션이 정확히 같을 때만. 약한 짝은 그 라인업에만 쓴다. 로컬 DB 재적재 결과 저장 361명, 저장 안 되는 선수 8명 | 틀린 짝이 한 번 저장되면 모든 경기로 퍼지고 진짜 선수를 못 찾게 됨(Henderson·Hall 사례). 저장하지 않는 선수도 그 경기에서는 제자리를 찾음 |
| 11-10 | V7: collection\_runs에 partial 상태와 details, lineups.fetched\_at. 매핑 품질 경고는 상태에 넣지 않고, 같거나 새 원본만 덮어쓰며, 빈 통계·11명이 아닌 선발은 쓰지 않는다 | 실패를 성공처럼 기록하지 않되, 경고가 너무 잦아 의미가 없어지지 않게. 다시 받은 원본이 늦게 적재돼도 좋은 값을 덮지 않게 |
| 11-09 | 3단계 리뷰 반영은 시간보다 리스크를 줄이는 쪽: 로컬에서 만들고 테스트로 확인할 수 있으면 지금, AWS 설정만 8단계(체크리스트는 17절) | 8단계가 시험 기간과 가까워 일을 몰지 않으려고. 미루는 항목은 체크리스트로 잊지 않게 |
| 11-09 | 수집 함수는 실패해도 예외 대신 status failed를 돌려주고 받은 원본은 저장한다. 남은 호출 수 기록, 같은 분 중복 실행 막기, Lambda 남은 시간 확인 | 한 경기 오류로 다른 경기의 공식 선발까지 잃지 않게, Lambda 재시도로 호출이 3배가 되지 않게, 시간 초과로 받은 것을 모두 잃지 않게 |
| 11-09 | 4단계부터 설계 선택이 많은 단계(4·5·8)는 docs/intent/의 단계별 intent(누가 쓰나·무엇·완성 기준·반드시 지킬 제약) + Claude Code plan 모드로 계획을 먼저 받고 검토 후 실행. docs/intent/mvp-scope.md는 삭제하고 범위·우선순위는 이 문서 2절만 기준. agent-skills는 단계에 맞는 것만 골라 쓰고 CLAUDE.md가 우선 | 코드 속 제약을 시작 전에 잡고(3-3a grid 500 사례), 영훈이 코드가 생기기 전에 계획을 읽으며 백엔드를 배움. 같은 내용의 요약 사본은 금방 낡음 |
| 11-09 | 실제 선발은 API-Football 라인업(포메이션·위치)으로 만들고 FPL 선발과 대조. 선수 매핑은 그 경기 FPL 선발 11명 안에서 찾고 players.apifootball\_id(V6)에 저장. 라인업 jsonb에 grid를 더하고 백엔드는 모르는 키를 무시. 공식 선발 시간 창은 60분 전부터 10분마다(잠정). 공식 라인업 크롤링은 하지 않음. CSV 팀 이름은 teams.fduk\_name(V5) | FPL에는 포메이션·위치가 없고 4줄 구분으로는 4-2-3-1을 못 그림. 후보를 11명으로 좁히면 매핑이 거의 틀리지 않음(매핑률 100%). 모르는 키 하나로 /lineups가 500이 됐던 구조를 고침. 구단 발표가 약 1시간 전. PL 약관은 재배포·DB 생성 금지, X는 스크래핑 금지 |
| 11-09 | 3단계를 3-1(뼈대·football-data.org·V4)·3-2(FPL·football-data.co.uk)·3-3(API-Football)으로 나눔. 수집 함수는 DB에 접근하지 않고 collection\_runs는 load-to-rds가 수집 함수 이름으로 기록. football-data.org는 시즌 전체 1회 호출, 득점 순위 제외. 2025/26 경기는 최근 맞대결용으로만 적재(순위는 넣지 않음). 경기 일정 화면은 이번 시즌만 | 수집 Lambda는 VPC 밖이라 RDS에 닿지 않음. 시즌 전체 1회가 호출 제한에 유리하고 멱등. 강등팀이 빠진 17팀 순위표는 오해 소지. 지난 시즌 화면은 MVP 범위 밖 |
| 11-08 | API-Football은 경기 ID 1회 조회(/fixtures?id=)로 통계·라인업을 함께 받는다. 2025/26 xG도 이 방식으로 수집해 팀원 모델에 쓴다 | 무료 플랜에서 지난 경기·2025·2026 시즌 모두 ID 조회가 되고 경기당 1회로 끝남. 여러 ID 한 번에(ids=)는 막힘 |
| 11-08 | Claude Code는 프롬프트 > docs/api/conventions.md > docs/PLAN.md 순으로 따른다(리포 CLAUDE.md에 명시, 11-08). 백엔드 구축 보고서를 단계마다 갱신 | 결정이 계속 바뀌어 리포 사본이 늦을 수 있음. 보고서는 발표·포트폴리오용 |
| 11-07 | 이번 시즌 경기별 xG는 football-data.co.uk 2026/27 CSV로 개막전부터 채우고 V4에 숫자 컬럼 추가. 23/24·24/25 API-Football xG는 업체 차이 검증용(모델 기획서 2절). 23/24 수집 완료(380경기) | 팀원 모델의 1순위 피처가 xG인데 API-Football은 지난 경기를 소급해 받을 수 없음. 538은 2023년 이후 갱신 없음 → 11-08: 경기 ID 조회로 지난 경기도 받을 수 있음을 확인, 1\~9라운드 소급 저장 |
| 11-05 | 예측 표시는 모든 API가 ‘설정 모델 → 없으면 기준선’ 한 규칙 + modelVersion. 킥오프가 지난 경기는 킥오프 전에 계산된 예측만 표시·적중·성적에 인정. 기준선 코드는 영훈, 방식은 팀원 합의 | 같은 경기인데 목록과 상세의 확률이 다르게 나오던 문제, 결과를 본 뒤 바뀐 확률이 성적을 부풀리는 것을 서버가 막음. 기준선은 모델이 늦어도 화면을 지키는 보험이라 모델 담당과 분리 |
| 11-05 | 시즌 주요 선발은 FPL 선발 기록의 최다 줄 구성 + 줄별 선발 수 상위, 포메이션 이름은 FPL로 만들지 않음. 스쿼드는 u·n 제외, 부상·결장은 i·s·d. 선수 순위는 공동 순위(1·1·3) | 1\~9라운드 실험: 상위 10명 방식은 로테이션 자리를 빠뜨림, FPL 줄 구성은 실제와 다름(맨유 4-6-0). 이적·임대 선수(FPL 106명)가 부상 칸을 채우는 문제. 네이버 방식 |
| 11-04 | 2단계를 2-1(로컬 DB)·2-2a(목록 API)·2-2b(경기 중심 API)로 나눔. DB 접근은 JPA(ddl-auto=validate) + Flyway, 팀 시드는 Flyway SQL, 응답 규칙은 docs/api/conventions.md | 연결 문제와 API 로직 문제를 따로 확인. 테이블은 Flyway만 만들어 로컬·팀원·RDS가 같은 구조. conventions.md는 팀원이 화면을 만드는 계약서 |
| 11-04 | 모델 학습 xG는 538 spi\_matches(2016/17\~2022/23) + API-Football(2023/24·2024/25). football-data.co.uk는 2026/27부터 xG 제공. 세부는 모델 기획서 2절 | 538은 CC BY 4.0이고 EPL 7시즌 xG가 거의 빠짐없음(2,660경기 중 2,659). TheStatsAPI는 유료, API Ninjas는 xG 없고 무료는 저장 금지라 제외 |
| 11-04 | ClubElo 점수 API 재확인도 502 → 영훈은 Elo 기준선 A안(직접 계산) 지지, 최종 결정은 팀원 | 이틀 연속 장애, 경기별 확률은 이미 중단. 외부 무료 소스 의존을 줄임 |
| 11-03 | 경기 통계 수집을 위해 경기 다음 날 안에 Learner Lab 세션을 한 번 켠다 | API-Football 무료 플랜은 날짜 조회가 어제·오늘·내일만 되고, 세션이 꺼지면 EventBridge도 멈춤. 더 좋은 방법(팀별 최근 경기 조회 등)은 3단계에서 확인 → 11-08: 경기 ID 조회는 지난 경기도 돼서 세션을 놓쳐도 다음에 받을 수 있음 |
| 11-03 | 기준선은 직접 계산한 Elo를 모델 기획서에 제안(팀원이 더 나은 대안을 찾으면 그것으로), 팀 한글 이름은 브라이턴만 줄임 | 1단계 확인: ClubElo Fixtures 'deactivated', Elo 점수 조회 502. 기준선은 모델 담당 영역 |
| 11-03 | 마감은 12월 19일쯤(교수님 예상), 일정 판단은 1주차 속도를 본 뒤로, 스케일링 시연 필수화는 팀원과 합의 후 결정, Spring Boot 4.1.x 사용 | 12월 10일 전후부터 시험. 3.5는 2026년 6월이 마지막 버전이고 생성 사이트가 4.x만 제공, 빈 프로젝트라 전환 비용이 작음 |
| 11-03 | MVP 우선순위 A·B(마감까지 필수)·C(여유 시), 프론트엔드는 모델 1차 완성 후 팀원과 함께, 1주차에 속도 측정 후 재판단. 확장 2는 영상 제외, 경기 중 통계로 확률 갱신 + 부하 테스트로 스케일링·밸런싱 시연 | 재평가 결과 기능 추가로 MVP 작업량이 가용 시간(12월 14일까지 약 150시간)을 넘음. 경기 영상은 중계권이 있고 Learner Lab에 GPU가 없음 |
| 11-03 | 팬 투표: 투표 전엔 참여 수만, 투표 후 비율 공개. 시즌 AI vs 팬 적중률을 AI 패널에 표시. 동률·0표·연기 경기 규칙, 부하 테스트는 조회 API만 (→ 11-25 C2가 생기면 예측 제출도) | 따라 찍기를 줄여 팬 예측을 살림, 엔터 요소 강화. 둘 다 기존 데이터로 계산돼 추가 수집 없음(구현 약 반나절) |
| 11-02 | 예측은 킥오프 전 경기만 계산(킥오프 직전 값이 확정값), 기준선은 ClubElo Fixtures 확률(1단계에서 확인), 모델 성적은 시즌 적중률 + ClubElo 대비 Log Loss, 화면 모델은 백엔드 설정값 하나 | 결과를 본 뒤 확률이 바뀌면 적중 판정이 무의미, 모델 기획서 0단계와 같은 기준선, 모델 성능 1순위를 숫자로 보여주기 위함 |
| 11-02 | 라인업에 API-Football 공식 선발 추가(확인 후), Understat 대신 API-Football 과거 시즌 통계로 xG 수집, TheSportsDB 삭제(엠블럼은 football-data.org) | 경기 ID 조회는 이번 시즌도 무료(11-02 테스트), 비공식 소스 금지 원칙, 소스 수 줄이기 |
| 11-02 | 경기 상세 2단 구조(왼쪽 경기 정보 / 오른쪽 AI), 경기 후 통계는 API-Football 무료로 MVP, 최근 맞대결 추가 | 경기 자체 정보와 AI 예측을 같은 무게로 보여주는 서비스 |
| 11-02 | 경기 목록 화면·'경기' 메뉴 삭제, 홈이 시즌 일정을 맡음 (메뉴: 홈·순위·팀·뉴스) | 홈과 기능이 겹침, 팀별 일정은 팀 상세에서 확인 |
| 11-02 | AI 성적표는 별도 화면 없이 경기 상세 AI 영역에 표시(MVP 9개). 홈은 네이버 스포츠처럼 시즌 일정 가운데 + 양쪽 주요 뉴스·순위 | 성적은 확률을 볼 때 바로 함께 보는 게 자연스럽고 화면 수가 줄어듦 |
| 11-02 | 확장 순서: 1 키워드 검색, 2 인플레이, 3 게시판. 선수 순위는 순위 페이지 탭으로 MVP에 합침(네이버 스포츠 방식, MVP 10개 유지 → 이후 AI 성적표를 경기 상세에 합쳐 9개) | 키워드 검색은 작업이 작고 활용도가 큼. 선수 순위는 이미 수집하는 players 데이터로 약 1일 |
| 11-02 | 게시판(자유/소식, 로그인 없이 닉네임+비밀번호) 확장 2로 추가(→ 이후 확장 3으로 변경), 기존 확장 2\~7은 3\~8로 | 팬끼리 의견·소식 교류 요청. 관리는 영훈이 직접 삭제, 공신력은 '사용자 작성' 표시로 뉴스와 구분. 인플레이(교수님 피드백) 다음 순서 |
| 11-02 | 선수 경기별 기록 MVP(MVP 10개 → 이후 9개), 라인업 선수 클릭은 경기 맥락 서랍, 선수 페이지는 팀 스쿼드에서만 진입. 확률 계산·부상 재예측·인플레이 모델은 모델 기획서로, 서비스는 표시·수집·스케일링만 | 맥락에 맞는 정보만 보여주는 깔끔한 UI, 담당 문서 경계를 명확히 |
| 11-02 | AI 성적표를 MVP에 추가(AI vs 팬 누적 비교 흡수, MVP 9개), 확장에 1\~9 순서 부여(1: 인플레이+스케일링 → 이후 1 키워드 검색·2 인플레이·3 게시판으로 변경), 관심 팀 설정은 확장 6 | 모델 성능 1순위를 사용자에게 보여주는 화면, MVP 후 작업 순서를 명확히 |
| 11-02 | 뉴스 한국어 제목·AI 요약을 다시 MVP로 (앞선 '확장 이동' 결정을 대체) | 한국 팬을 위한 서비스에서 뉴스가 영어로만 나오면 기획 배경(공신력 + 한국 팬에게 편한 화면)과 맞지 않음 |
| 11-02 | AWS는 영훈 계정 하나에 모두 배포, 팀원 모델·예측 코드는 리포로 전달받아 영훈이 S3·Lambda에 올림 | Learner Lab은 계정 초대 불가, 계정 2개 연결은 네트워크·권한 설정이 복잡 |
| 11-02 | 기획서를 예측 모델(팀원)과 서비스 구현(영훈) 두 문서로 분리, 예측 Lambda는 팀원 담당, 인플레이 확률은 확장으로 포함 | 담당자별로 문서를 나눠 각자 자기 범위에 집중, 연동은 DB 테이블·S3 경로로만 약속 |
| 11-02 | 비공식 소스(FotMob·SofaScore·ESPN 내부 API, 스크래핑) 사용 금지, 경기 중 팀 통계는 API-Football 무료 | 약관 위반·차단 위험. API-Football 무료로 이번 시즌 EPL 통계·라이브 조회 확인 |
| 11-02 | 예측 모델 성능을 프로젝트 1순위로: 목표는 ClubElo보다 낮은 Log Loss, 배당 확률에 최대한 근접. 모델 고도화 0\~6단계(5절) | 서비스의 핵심 가치가 확률의 품질 |
| 11-02 | 뉴스 AI 요약·키워드 검색을 확장으로 이동 (뉴스 제목·링크는 MVP 유지), MVP 8개 (→ 이후 뉴스 AI 요약은 다시 MVP, 키워드 검색은 확장 1) | 모델 성능 작업에 시간 확보 |
| 11-02 | 검색: 키워드 검색은 MVP, LLM 자연어 검색은 확장 1순위, RAG 답변형은 확장 (→ 이후 키워드 검색 확장 1, LLM 자연어 검색 확장 5, RAG 확장 7로 변경) | 과제는 기능 구현에 집중, LLM 검색은 사용자 수에 비례해 호출·비용이 늘어남 |
| 11-02 | 웹 서버는 EC2 (ECS Fargate 미사용) | Docker·ECR 추가 학습 없이 ALB·Auto Scaling 시연 가능 |
| 11-02 | DB 엔진은 PostgreSQL (RDS), Lambda 드라이버는 pg8000 | ON CONFLICT upsert·timestamptz가 멱등 백필·UTC 저장에 유리, 팀원 시안과 일치, Spring Boot는 JPA라 영향 없음 |
| 11-02 | 예상 선발에서 출전 불투명(d) 선수는 출전 가능성 50% 이상이면 포함 + 경고 배지, 50% 미만이면 제외 | FPL 값(0·25·50·75·100)으로 규칙이 숫자로 떨어짐 |
| 11-02 | 뉴스를 MVP에 포함, 1차 제목·링크 → 2차 AI 한국어 요약 순서로 개발 | 정보 허브라는 목적의 핵심 기능, 단계를 나눠 일정 리스크를 줄임 |
| 11-02 | 라인업: 경기 전 FPL 기반 자체 계산 예상 선발, 경기 후 FPL 실제 선발 + 적중 수 (→ 이후 공식 발표 후 API-Football 공식 선발 추가) | 무료·약관 문제 없는 확정 라인업 소스 없음(조사), 비용 0원·완전 자동 |
| 11-02 | 선수를 누르면 시즌 스탯·상태·남은 일정을 보여주는 선수 상세 (→ 이후 선수 페이지는 팀 스쿼드에서만, 라인업 클릭은 서랍으로 변경) | 이미 수집하는 FPL 데이터로 가능 |
| 11-02 | 서비스 목적을 '흩어진 정보 한곳에 + 승무패 확률 예측 모델 개발'로 정리 | 새벽 시간대는 표시 방식(KST)일 뿐 목적이 아님 |
| 11-01 | 수집은 세션 시작 시 7일 백필(멱등) | 실측 결과 세션 종료 시 EventBridge 스케줄이 멈춤 |
| 11-01 | 로그인·AI vs 사용자 랭킹 제외, 익명 팬 투표만 | 범위 축소, 시연 때 랭킹이 비어 보임 |
| 11-01 | 뉴스는 BBC·Sky Sports·The Athletic RSS만, AI에는 제목 + 요약문만 | 공신력, 리스크 최소화 |
| 11-01 | 네이버 뉴스, X(파브리지오 로마노) 제외 | 네이버는 출처 신뢰도, X는 API 유료·크롤링 약관 위반 |
| 11-01 | 뉴스 한국어 요약은 Gemini Flash, 수집 시 1회 | 무료 티어, 사용자 수와 무관한 호출 수 |
| 11-01 | CloudFront·Cognito 미사용, React는 EC2에서 서빙 | Learner Lab 허용 목록에 없음 |
| 11-01 | 선수·부상 데이터는 API-Football 대신 FPL API | 키 없음·한도 부담 없음, 이번 시즌 데이터 확인 |
| 11-01 | 팀 Elo는 ClubElo에서 가져옴 | 직접 계산 불필요, 외부 확률을 벤치마크로 사용 가능 |
| 11-01 | FBref 제외 | 2026년 1월 고급 통계 삭제 |
| 10-31 | 컨셉: 정보 허브 중심 + 예측 모델(B안), 포인트 배팅 게임은 하지 않음 (→ 11-20 가상 포인트 예측 게임 C1·C2로 바뀜) | 2인·6주에 맞는 범위, 서비스 정체성 명확 |
| 10-30 | 웹 API는 EC2(+ALB·Auto Scaling), 수집·예측은 Lambda | 상시 응답 vs 정해진 시간 작업으로 성격 분리, 클라우드 개념 시연 |
| 10-30 | 예상 라인업 제외, 1군 스쿼드 + 부상자 (11-02 자체 계산 방식으로 변경) | 무료 예상 라인업 소스 없음 |
| 10-30 | 리그는 EPL 한정 | 12월 중순 마감 |

## 16. 미정 사항

개발을 시작하기 전에 팀원과 합의하거나 직접 확인해야 할 항목이다.

**팀 합의**

- [ ] 컨셉 B안(정보 허브 중심 + 예측 모델, 포인트 게임 없음) 팀원 동의 (→ 11-20 합의로 가상 포인트 예측 게임이 더해져 '포인트 게임 없음'은 바뀌었다, 15절)
- [x] 역할 분담: 팀원 = 예측 모델 + 예측 Lambda, 영훈 = 백엔드·수집·AWS, 프론트엔드는 팀원이 모델 1차 완성 후 합류해 함께 (11-02 확정, 11-03 프론트 분담 추가)
- [ ] 서비스명 확정 ('EPL 프리매치'는 가칭)
- [ ] 스케일링 시연(ALB·Auto Scaling·k6 부하 테스트)을 확장 2에서 분리해 필수(A)로 올릴지 (영훈 동의, 11-03)
- [ ] 예측 결과 테이블 형식 합의 (5절, 모델 기획서 6절)
- [ ] Elo 기준선 채택: 영훈이 만든 기준선 평가 요청 (11-05)
- [ ] 538로 학습하고 다른 업체 xG로 예측해도 되는지, 23/24·24/25 검증 방식 (모델 기획서 2절). 24/25 수집 진행 상황, 25/26 데이터 전달 방식(압축)
- [ ] 팀원 시안의 '공모전 규정 확인' 문구 정리 (수업 팀플)

**직접 확인**

- [x] football-data.org 무료 토큰 발급, 이번 시즌 EPL 일정·순위 조회 확인 (11-03 완료)
- [ ] FPL 응답 확인: 부상 메모·출전 가능성, 선발 여부(`starts`), `event/{라운드}/live/`의 경기 중 갱신 여부, 등번호 유무 → 11-03 확인: 등번호는 없음, 경기 중 갱신 여부만 경기일에 확인
- [ ] football-data.co.uk 팀 이름 표기를 teams에 매핑 → 11-09 완료: teams.fduk\_name(V5)에 20팀
- [ ] 팀원 계정 크레딧 별도 여부
- [x] BBC RSS 주소와 description 포함 여부, Sky·Athletic 20개 구단 피드 주소 정리 → 11-03: 6개 피드 정상 확인. 11-25 `check_news_feeds.py`: 후보 43/43 정상(BBC 구단 20, Athletic 20), Sky 구단 15팀, 다시 돌린 probe-sky의 제목 후보로 나머지 5팀(11743·11748·11741·11715·11727) → 20팀 모두
- [x] Gemini Flash 무료 일일 한도 AI Studio에서 확인 → 11-25: gemini-3.5-flash-lite RPM 15·TPM 250K·RPD 500, gemini-3.8-flash RPM 5·RPD 20(프로젝트 단위, 태평양 시간 자정 초기화, 실패한 요청도 사용량)
- [x] football-data.org 무료 플랜에서 맞대결(head2head) 조회 가능 여부 → 11-03: 조회는 무료, 집계가 0이라 직접 계산
- [x] API-Football 공식 선발(`/fixtures/lineups?fixture=1557453`) 무료 조회는 확인(11-02), 킥오프 몇 분 전에 올라오는지 실측 → 11-21·22 실측: 로컬 2경기는 30분 전엔 없고 25분 전 처음 보임, AWS 7경기는 30분 전 확인 땐 없고 20분 전 실행에서 저장. 창 35분·5분 간격으로 확정(11-23)

* [x] 7일 백필에 쓸 API-Football 경기 ID를 어디서 얻을지(날짜 조회는 UTC 어제·오늘·내일만, season=2026 조회는 무료 플랜에서 막힘): 다른 조회 방법을 1회 호출로 먼저 확인(리뷰 반영 ③) → 11-11 확인: last·from/to·season=2026·ids 모두 막힘. 저장된 날짜 조회 + 라운드 블록 번호 추정으로 해결(11-12 완료)

## 17. Claude Code 개발 진행 가이드

이 기획서를 Markdown으로 내보내 리포지토리의 `docs/PLAN.md`에 두고, Claude Code에는 매 단계 '이 문서의 몇 절을 기준으로'라고 지정해 한 단계씩 맡긴다. 사본은 날짜가 지날 수 있으므로 문서 우선순위는 프롬프트 > 그 단계의 docs/intent/stage-\*.md(있으면) > docs/api/conventions.md > docs/PLAN.md이고, 다르면 위를 따르고 보고에 적게 한다(리포 루트 CLAUDE.md에 명시). 기획서를 고치면 다음 단계 시작 전에 사본을 다시 내보낸다.

**작업 원칙**

- 한 번에 한 단계만 요청하고, 결과를 확인한 뒤 다음 단계로 넘어간다
- 구조 변경(폴더·파일 이동)과 로직 변경을 한 요청에 섞지 않는다
- Claude Code는 로컬 커밋까지만 하고 push·pull은 사람이 확인 후 직접 한다
- 프롬프트는 보내기 전에 '불필요하거나 빠진 것'을 검토한다
- 화면 확인·반응형 검증·참고 사이트 분석은 Playwright MCP로 직접 열어보게 한다
- API 키·DB 비밀번호는 `.env`(gitignore)와 AWS 쪽 설정에만 두고 코드·커밋에 넣지 않는다
- 디자인은 Claude Design 시안을 파일 경로로 전달한다
- 단계가 끝날 때마다 백엔드 구축 보고서(현재 구축 상태만, 과정은 쓰지 않음)를 갱신한다
- 팀원이 프론트엔드에 합류하기 전에 11절 API의 응답 JSON 예시를 확정한다. 팀원은 그 예시(가짜 데이터)로 화면을 먼저 만들고, 나중에 실제 API로 바꾼다
- 설계 선택이 많은 단계(4·5·8)는 docs/intent/stage-N-\*.md에 누가 쓰나·무엇을 만드나·완성 기준·반드시 지킬 제약을 짧게 쓰고, Claude Code plan 모드로 계획을 먼저 받아 검토한 뒤 실행한다. 단계가 끝나면 intent에 '완료'를 표시하고, 바뀐 결정은 이 문서에 반영한다
- agent-skills는 단계에 맞는 것만 골라 쓴다(3단계 끝과 반영 묶음마다 code-review-and-quality, 큰 변경이면 doubt-driven-development도, 4·5단계 frontend-ui-engineering·browser-testing-with-devtools·webperf, 8단계 security-and-hardening·observability-and-instrumentation, 스케일링 performance-optimization). push·배포를 권하는 스킬은 쓰지 않고, CLAUDE.md의 반드시 규칙이 스킬보다 우선
- 다른 문서에 이 문서 내용을 요약한 사본을 두지 않는다(범위·우선순위는 2절만 기준)

* 리뷰는 Claude Code 새 대화에서 '고치지 말고 목록만' 받고, 문제를 지금 / 다음 묶음 / 해당 단계 / 하지 않음으로 나눈 뒤 반영한다. 로컬에서 만들고 테스트로 확인할 수 있는 것은 지금 고치고, AWS 설정만 8단계로 미룬다(11-09, 시간보다 리스크 줄이기 우선)
* 외부 요청 방식(리디렉션, TLS 등)을 바꾸면 모든 외부 주소를 실제로 한 번씩 호출해 확인한다(11-10, 가짜 서버 테스트만 통과하고 football-data.co.uk가 멈춘 일)

**리포지토리 구조 (제안)**

```
/backend     Spring Boot (API + React 정적 파일 서빙)
/frontend    React (Vite)
/lambdas     Python 수집·적재·예측 함수 (함수별 폴더, predict-batch는 팀원)
/model       팀원 학습 코드, 모델 파일 내보내기, collect_xg.py (과거 xG 수집)
/data        학습용 원본 데이터 (.gitignore, 커밋·공개 금지)
/infra       배포 스크립트, AWS 설정 메모
/docs        PLAN.md (이 문서), 결정 기록
```

**단계별 순서**

| 단계 | 할 일 | 완료 기준 |
| --- | --- | --- |
| 0 | 리포 세팅, `docs/PLAN.md`, `.env.example`, `.gitignore` | 빈 프로젝트들이 로컬에서 실행됨, .gitignore에 .env·data/ 포함 |
| 1 | 소스별 응답 샘플 저장, 20개 팀 ID 매핑, FPL 필드 확인(starts·live 갱신·등번호), ClubElo 확인(11-03 결과: Fixtures 중단, 점수 API 502 → docs/source-check.md) | `samples/`에 JSON·CSV, `teams` 시드 데이터, 확인 결과 기록 |
| 2 | 2-1 로컬 PostgreSQL·Flyway·팀 시드 → 2-2a 목록 조회 API 7개 → 2-2b 경기 중심 API 6개·시즌 주요 선발·공동 순위 (완료) | 11절 MVP API가 시드 데이터로 응답 |
| 3 | 3-1 공통 뼈대·일정·순위·V4 (완료) → 3-2 FPL·football-data.co.uk·V5 (완료) → 3-3a API-Football 경기 통계·실제 라인업·선수 매핑·V6 (완료) → 3-3b 공식 라인업·grid (완료) → 3단계 리뷰 반영 ① 수집·② 적재·V7 (완료, 11-10) → ③ 클라우드 대비(TLS 설정·7일 백필·시간 제한 분리·S3 테스트, 완료 11-12) → 3단계 마지막 리뷰(20개) → 묶음 A 백필·묶음 B DB·S3 (완료 11-13, pytest 437·backend 63). 수집·적재 Lambda를 로컬에서 실행 가능하게 (경기별 선수 기록, API-Football 경기 통계·공식 선발, football-data.co.uk 이번 시즌 CSV(xG·배당), FPL 선발 백필, V4 마이그레이션 포함) | 로컬 실행으로 S3 대신 폴더에 저장, DB upsert 확인 |
| 4 | docs/intent/stage-4-frontend.md + plan 모드로 계획 검토 후, React MVP 화면 (시안 비교 후 구현): 홈(시즌 일정 + 뉴스·순위 요약)·경기 상세(2단)·순위(팀/선수 탭)·팀 | 화면 동작 |
| 5 | 피치 배치 컴포넌트 + 선수 서랍 + 선수 페이지(경기별 기록 그래프) + 예상 선발(6-1절). 백엔드·적재 11-26 구현(docs/intent/stage-5-players-lineups.md): rule-v1은 load-to-rds 적재 뒤, `keyPlayers`·비중(11-26 팀원 정의)·`photoUrl`·`appearances`. 화면(라인업·서랍)은 팀원 프론트, AWS 반영은 runbook 1-e | 팀 페이지 피치, 경기 상세 라인업(예상·공식·실제)과 선수 서랍, 팀 스쿼드 → 선수 페이지 |
| 6 | Elo 기준선 예측 연결 (3단계 직후 우선 진행, 코드는 영훈) (모델 기획서 0단계를 서비스가 먼저 연결) | 예정 경기에 확률 표시, 종료 경기에 적중 배지·모델 성적 표시 |
| 7 | 팬 투표 | 투표·마감·집계 동작 |
| 7-1 | 뉴스: collect-news(RSS 제목·요약문) → Gemini 한국어 제목·요약 → 뉴스 화면 (7절). 11-25 구현(수집·적재·Lambda, docs/intent/stage-7-1-news.md), AWS 반영은 runbook 1-d | 팀별 뉴스 목록에 한국어 제목·요약과 원문 링크 표시 |
| 8 | AWS 배포(intent + plan 모드): EC2 + RDS → Lambda + EventBridge + S3 (8-a 완료) → ALB + Auto Scaling (8-b: 11-25 구현 — 스택 epl-asg·epl-alb, deploy-asg.ps1, 세션 스크립트, k6. 11-28~30 배포·예행) | ALB 주소로 전체 시연 가능. 8-b: k6로 1 → 2대 이상, 강제 종료 → 교체, scale-in, 끊김 없는 배포, 세션 종료 뒤 과금 리소스 0 |
| 9 | 팀원 모델로 교체 (predict-batch 배포) | 예정 경기에 팀원 모델 확률 표시. 이후 확장은 2절 번호 순서대로 |
| 10 | (확장 1, MVP 완료 후) 키워드 검색: 팀·선수 별칭 데이터 + /api/search + 상단 검색창 | "맨유", "Salah", "부상" 검색 시 결과 표시 |

**8단계에서 반드시 할 것 (3단계 리뷰에서 넘어온 AWS 설정)**: 8단계 intent의 '반드시 지킬 제약'과 완성 기준에 그대로 넣는다. 코드로 고칠 것은 리뷰 반영 ①②③에서 끝내고, 여기에는 설정만 남긴다

- [ ] 키 관리 결정: Learner Lab에서 Secrets Manager를 쓸 수 있는지(LabRole 권한) 확인. 쓰면 common/config.py를 바꾸고, 아니면 환경변수 그대로(유일하게 코드가 바뀔 수 있는 항목)
- [ ] VPC 안 load-to-rds가 S3를 읽을 S3 게이트웨이 엔드포인트
- [ ] 적재 Lambda 동시 실행 1개(동시 적재 때 선수 짝 UNIQUE 충돌·잠금 대기 방지)
- [ ] Lambda 비동기 재시도 0회(저장소 실패는 아직 예외라, 재시도하면 API 호출이 반복됨)
- [ ] 실행 순서 묶기: 예약 실행 주기와 날짜 조회 비용을 함께 정하고, fpl-history 적재 뒤 그날 API-Football 원본을 다시 적재(먼저 적재돼 빈 선수를 채움)
- [ ] RDS 실제 TLS 접속 확인: DB\_SSLMODE=verify-full, DB\_SSLROOTCERT=\<global-bundle.pem 경로>, CA 파일을 zip에 포함. backend DB\_URL에도 ?sslmode=verify-full&sslrootcert=… (lambdas는 DB\_URL과 DB\_SSLMODE가 어긋나면 멈춤)
- [ ] Lambda 런타임 Python 버전을 로컬(3.13)과 맞추거나 그 버전으로 테스트 1회(3.13은 TLS 인증서 검사가 더 엄격해 결과가 다를 수 있음)
- [ ] Lambda 환경변수 STORAGE=s3, 제한 시간 60초 초과(저장 여유 30초. 기본 3초면 한 번도 호출하지 않고 overTime)
- [ ] V7 이상을 적용한 뒤 적재 Lambda 배포(적재가 시작할 때 확인하고 멈춤)
- [ ] CloudWatch: 수집 결과 status failed 로그 필터와 Lambda Errors 알람(collection\_runs에 남지 않는 수집 실패를 보완)
- [ ] S3 reservations/ 자리 파일 수명 주기 규칙 + LabRole의 S3 Get·Put·List·Delete 권한 확인(Learner Lab은 역할을 만들 수 없음)
- [ ] 새 app.jar는 RDS가 준비된 뒤 EC2에 재배포
- [ ] Lambda 런타임 boto3가 IfNoneMatch를 모르면 시작 확인에서 멈춘다 → pip install "boto3>=1.35.2" -t build/<함수>로 zip에 함께 넣기
- [ ] 적재 중 연결이 끊겨 collection\_runs에 running으로 남은 행이 있는지 확인
- [ ] 8단계로 미룬 리뷰 항목: S3 쓰기 응답이 유실되면 재시도가 자기 쓰기를 412로 보는 문제, 409를 재시도할지(AWS 문서 확인)

**프롬프트 틀**

```
[목표] docs/PLAN.md 9절 기준으로 collect-fpl Lambda를 만든다.
[범위] lambdas/collect_fpl 폴더만. 다른 폴더 수정 금지.
[조건] 로컬 실행 가능, 결과는 S3 키 규칙대로 저장, 실패 시 예외 로그.
[확인] 로컬 실행 결과와 저장된 파일 경로를 보고할 것.
[커밋] 로컬 커밋까지만. push 금지.
```

## 18. 참고 자료

- [football-data.org 무료 플랜 한도 정리](https://www.thestatsapi.com/blog/football-data-org-free-tier-limits-2026)
- [FPL API 엔드포인트 정리 (2026/27)](https://dev.to/odeeb/fpl-api-endpoints-complete-reference-for-202627-5g3d)
- [ClubElo 데이터 (soccerdata 문서)](https://soccerdata.readthedocs.io/en/latest/reference/clubelo.html)
- [FBref 고급 통계 삭제 공지 (Sports Reference 블로그)](https://www.sports-reference.com/blog/category/statgeekery/)
- [AWS Academy Learner Lab 서비스 제한 문서](https://cyberlab.pacific.edu/courses/comp175/resources/aws-academy/AWS_Academy_Learner_Lab-Foundational_Services.pdf)
- [Learner Lab 세션·크레딧 안내](https://skillnation.in/posts/aws-learner-lab/)
- [스포츠 RSS 피드 목록 (Sky Sports·The Athletic)](https://feeder.co/knowledge-base/rss-content/sports-news-rss-feeds/)
- [Gemini API 무료 티어 한도](https://tinkerllm.com/blog/gemini-api-free-tier-limits-rate-quotas/)
- [DeepL API Free 한도](https://developers.deepl.com/docs/resources/usage-limits.md)
- [Guardian 개발자 키 조건](https://apify.com/scrapyx/guardian-articles-scraper.md)
- [X API 요금 (2026)](https://www.postproxy.dev/blog/x-api-pricing-2026/)
- [X 공식 임베드(oEmbed)](https://docs.x.com/x-for-websites/embedded-posts/overview)
- [Opta Analyst 프리미어리그 경기 예측](https://theanalyst.com/articles/premier-league-match-predictions)
- 팀원 시안: 승패예측 플랫폼 · 팀 공유용 시안 (2026.10, PDF)
