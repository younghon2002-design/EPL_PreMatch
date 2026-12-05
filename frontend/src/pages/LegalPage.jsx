import { GAME_SERVER } from '../api/local/index.js'
import { MATCH_STAKE_STEP, MAX_MATCH_STAKE, MIN_MATCH_STAKE, SEASON_MAX_MULTIPLIER, SEASON_STAKES } from '../lib/points.js'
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
              이 서비스의 승무패 확률은 통계 모델이 계산한 참고용 정보입니다. 예측 게임의 보상 배수는 확률로 만든 포인트 계산용 숫자이며, 어떤 베팅 사업자와도 연결되지 않고 금전 거래를 제공하지 않습니다. 포인트는 무료로만 받고 충전·현금화·상품 교환·선물이 안 됩니다. 비상업 학습 목적의 수업 프로젝트입니다.
            </p>
          </section>
          <section id="data" className="panel">
            <h2 className={styles.h2}>데이터 출처·라이선스</h2>
            <dl className={styles.list}>
              <dt>FiveThirtyEight 클럽 축구 데이터 (2016/17–2022/23)</dt>
              <dd>
                경기 결과·xG · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a> 라이선스에 따라 출처를 표기합니다
              </dd>
              <dt>API-Football (2023/24–현재)</dt>
              <dd>경기 일정·결과·xG·선수 기록·선수 사진·등번호 · [제공사 이용약관에 따른 표기 문구]</dd>
              <dt>football-data.org · Fantasy Premier League</dt>
              <dd>경기 일정·순위·팀 정보 · 부상·결장 정보 · 선수 생년월일·국적</dd>
              <dt>위키백과 (영어판)</dt>
              <dd>
                이적·임대 기록 · <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.ko" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a> 라이선스에 따라 이적이 나오는 화면마다 출처와 원문 링크를 표기합니다
              </dd>
              <dt>위키데이터</dt>
              <dd>
                선수 경력(소속 팀 이력)·생년월일 · <a href="https://creativecommons.org/publicdomain/zero/1.0/deed.ko" target="_blank" rel="noopener noreferrer">CC0</a>
              </dd>
              <dt>football-data.co.uk</dt>
              <dd>과거 경기 결과·배당사 배당 · 모델 검증의 비교 기준으로만 사용합니다</dd>
              <dt>BBC Sport · Sky Sports · The Athletic</dt>
              <dd>뉴스 제목과 링크 (RSS) · 본문은 가져오지 않습니다</dd>
            </dl>
          </section>
          <section id="logo" className="panel">
            <h2 className={styles.h2}>로고·상표 고지</h2>
            <p>
              리그와 구단의 이름·로고는 각 권리자의 상표이며, 경기와 팀을 식별하기 위한 목적으로만 표시합니다. 이 서비스는 프리미어리그 및 각 구단과 제휴하지 않았습니다. 권리자의 요청이 있으면 즉시 삭제합니다. 문의: [연락처 이메일]
            </p>
          </section>
          <section id="terms" className="panel">
            <div className={styles.head}>
              <h2 className={styles.h2}>이용약관</h2>
              <span className="small muted">시행일 [YYYY-MM-DD]</span>
            </div>
            <p>[이용약관 본문 · 서비스 목적, 프로필 만들기·삭제, 금지 행위, 책임의 한계 등]</p>
            <h3 className={styles.h3}>예측 게임 포인트 규칙</h3>
            <ul className={styles.rules}>
              <li>포인트는 시작 보상 1,000P, 매일 출석 50P, 예측 적중으로만 받습니다. 50P보다 적고 결과를 기다리는 경기 예측이 없으면(시즌 특별 예측은 상관없습니다) 그 주(월요일 시작)에 처음 들어올 때 300P를 드립니다</li>
              <li>경기마다 {MATCH_STAKE_STEP}P 단위로 {MIN_MATCH_STAKE}~{MAX_MATCH_STAKE}P를 정해 참여합니다. 맞히면 참여 포인트 × 보상 배수(소수점 버림)를 받고, 틀리면 참여 포인트는 사라집니다</li>
              <li>시즌 특별 예측은 우승 확률 상위 7팀 중 한 팀을 {SEASON_STAKES.map((n) => `${n.toLocaleString()}P`).join('·')} 중 하나로 고릅니다. 보상 배수는 최대 ×{SEASON_MAX_MULTIPLIER}입니다</li>
              <li>보상 배수 = 1 ÷ (모델 확률 × 1.05)이고, 예측한 시점 값으로 고정됩니다. 킥오프 전까지 바꿀 수 있습니다</li>
              <li>랭킹은 예측 순이익(받은 포인트 − 참여 포인트) 순입니다. 출석·시작 보상은 랭킹에 들어가지 않습니다</li>
              <li>포인트는 꾸미기 상점에서만 씁니다. 충전·환불·현금화·선물은 없습니다</li>
            </ul>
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
                  <tr><td>닉네임</td><td>프로필, 순위표 표시</td><td>[기간]</td></tr>
                  <tr><td>예측 기록, 포인트</td><td>예측 게임 운영</td><td>[기간]</td></tr>
                  <tr><td>응원 팀, 알림 설정</td><td>맞춤 알림</td><td>[기간]</td></tr>
                </tbody>
              </table>
            </div>
            <p className="note">
              [제3자 제공, 파기 절차, 이용자 권리, 개인정보 보호책임자 연락처] · 이메일·비밀번호는 받지 않습니다 ·{' '}
              {GAME_SERVER
                ? '닉네임·약관 동의·응원 팀·알림 설정과 예측 게임 기록·포인트는 서버에 저장되고, 복구 코드로 다른 기기에서도 다시 불러올 수 있습니다'
                : '지금은 프로필·포인트가 브라우저 저장소에만 있습니다'}{' '}
              · 팬 투표는 프로필 없이 익명으로 집계합니다
            </p>
          </section>
          <section id="cookies" className="panel">
            <h2 className={styles.h2}>쿠키 정책</h2>
            <dl className={styles.cookies}>
              <dt>필수</dt>
              <dd>
                {GAME_SERVER
                  ? '프로필 유지·보안 쿠키 epl_game (마지막 사용 뒤 90일 보관, 스크립트가 읽을 수 없음) · 끌 수 없습니다'
                  : '프로필 유지, 보안 · 끌 수 없습니다'}
              </dd>
              <dt>기능</dt>
              <dd>
                {GAME_SERVER
                  ? '투표 여부, 화면 설정(뉴스에서 고른 팀 포함) 기억 (브라우저 저장소) · 프로필의 응원 팀은 서버에 저장됩니다'
                  : '응원 팀, 투표 여부, 화면 설정 기억 (브라우저 저장소)'}
              </dd>
              <dt>분석</dt>
              <dd>쓰지 않습니다</dd>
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
