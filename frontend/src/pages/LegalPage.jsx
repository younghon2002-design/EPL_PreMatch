import styles from './LegalPage.module.css'

const NAV = [
  ['notice', '참고용 고지'],
  ['data', '데이터 출처·라이선스'],
  ['logo', '로고·상표 고지'],
  ['terms', '이용약관'],
  ['privacy', '개인정보처리방침'],
  ['cookies', '쿠키 정책'],
  ['feedback', '피드백·버그 신고'],
]

// 모델 › 데이터·고지 (시안 Legal). 약관 본문은 [ ] 자리 표시로 두고 팀이 채운다
function LegalPage() {
  return (
    <div className="page">
      <div className={styles.layout}>
        <nav className={`panel ${styles.side}`} aria-label="고지 목차">
          {NAV.map(([id, label]) => (
            <a key={id} href={`#${id}`}>{label}</a>
          ))}
        </nav>
        <div className={styles.body}>
          <h1 className="page-title">고지 및 정책</h1>
          <section id="notice" className="panel">
            <h2 className={styles.h2}>참고용 고지</h2>
            <p>
              이 서비스의 승무패 확률과 배당은 통계 모델이 계산한 참고용 정보예요. 배당은 확률을 이해하기 쉽게 바꾼 가상의 숫자이며, 어떤 베팅 사업자와도 연결되지 않고 금전 거래를 제공하지 않아요. 예측 게임의 포인트는 현금이나 상품으로 바꿀 수 없어요. 비상업 학습 목적의 수업 프로젝트예요.
            </p>
          </section>
          <section id="data" className="panel">
            <h2 className={styles.h2}>데이터 출처·라이선스</h2>
            <dl className={styles.list}>
              <dt>FiveThirtyEight 클럽 축구 데이터 (2016/17–2022/23)</dt>
              <dd>
                경기 결과·xG · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a> 라이선스에 따라 출처를 표기해요
              </dd>
              <dt>API-Football (2023/24–현재)</dt>
              <dd>경기 일정·결과·xG·선수 기록 · [제공사 이용약관에 따른 표기 문구]</dd>
              <dt>football-data.org · Fantasy Premier League</dt>
              <dd>경기 일정·순위·팀 정보 · 부상·결장 정보</dd>
              <dt>football-data.co.uk</dt>
              <dd>과거 경기 결과·배당 · 모델 검증의 비교 기준으로만 사용해요</dd>
              <dt>BBC Sport · Sky Sports · The Athletic</dt>
              <dd>뉴스 제목과 링크 (RSS) · 본문은 가져오지 않아요</dd>
            </dl>
          </section>
          <section id="logo" className="panel">
            <h2 className={styles.h2}>로고·상표 고지</h2>
            <p>
              리그와 구단의 이름·로고는 각 권리자의 상표이며, 경기와 팀을 식별하기 위한 목적으로만 표시해요. 이 서비스는 프리미어리그 및 각 구단과 제휴하지 않았어요. 권리자의 요청이 있으면 즉시 삭제해요. 문의: [연락처 이메일]
            </p>
          </section>
          <section id="terms" className="panel">
            <div className={styles.head}>
              <h2 className={styles.h2}>이용약관</h2>
              <span className="small muted">시행일 [YYYY-MM-DD]</span>
            </div>
            <p>[이용약관 본문 · 서비스 목적, 회원 가입·탈퇴, 예측 게임 포인트 규칙, 금지 행위, 책임의 한계 등]</p>
          </section>
          <section id="privacy" className="panel">
            <div className={styles.head}>
              <h2 className={styles.h2}>개인정보처리방침</h2>
              <span className="small muted">시행일 [YYYY-MM-DD]</span>
            </div>
            <div className="table-wrap">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>수집 항목</th>
                    <th>목적</th>
                    <th>보관 기간</th>
                  </tr>
                </thead>
                <tbody>
                  <tr><td>이메일, 닉네임</td><td>로그인, 순위표 표시</td><td>[기간]</td></tr>
                  <tr><td>예측 기록, 포인트</td><td>예측 게임 운영</td><td>[기간]</td></tr>
                  <tr><td>응원 팀, 알림 설정</td><td>맞춤 알림</td><td>[기간]</td></tr>
                </tbody>
              </table>
            </div>
            <p className="note">[제3자 제공, 파기 절차, 이용자 권리, 개인정보 보호책임자 연락처] · 팬 투표는 로그인 없이 익명으로 집계해요</p>
          </section>
          <section id="cookies" className="panel">
            <h2 className={styles.h2}>쿠키 정책</h2>
            <dl className={styles.cookies}>
              <dt>필수</dt>
              <dd>로그인 유지, 보안 · 끌 수 없어요</dd>
              <dt>기능</dt>
              <dd>응원 팀, 투표 여부, 화면 설정 기억 (브라우저 저장소)</dd>
              <dt>분석</dt>
              <dd>쓰지 않아요</dd>
            </dl>
          </section>
          <section id="feedback" className="panel">
            <h2 className={styles.h2}>피드백·버그 신고</h2>
            <p>
              잘못된 확률·일정, 화면 오류를 발견하면{' '}
              <a href="https://github.com/younghon2002-design/EPL_PreMatch/issues" target="_blank" rel="noopener noreferrer">GitHub 이슈</a>
              로 알려 주세요. 문의: [연락처 이메일]
            </p>
          </section>
        </div>
      </div>
    </div>
  )
}

export default LegalPage
