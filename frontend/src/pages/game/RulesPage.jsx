import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import { MODEL_NAME } from '../../lib/model.js'
import {
  CHECKIN_BONUS, MATCH_STAKE_STEP, MAX_MATCH_STAKE, MIN_MATCH_STAKE, REFILL_BELOW, SEASON_MAX_MULTIPLIER, SIGNUP_BONUS, WEEKLY_REFILL, multiplierOf, payout,
} from '../../lib/points.js'
import styles from './Game.module.css'

const steps = (r) => [
  ['경기 고르기', '이번 라운드 주요 매치에서 승·무·패 중 하나를 누릅니다. 같은 걸 다시 누르면 빠집니다'],
  ['포인트 정하기', `오른쪽 아래 내 예측에서 예측당 참여 포인트를 직접 입력합니다. ${r.step}P 단위로 최대 ${r.max.toLocaleString()}P까지 걸 수 있습니다`],
  ['저장하기', '저장 버튼을 눌러야 예측이 확정됩니다. 킥오프 전까지는 언제든 바꿀 수 있습니다'],
  ['결과 확인', '경기가 끝나면 결과에 따라 포인트가 들어옵니다. 지난 예측은 내 기록에서 볼 수 있습니다'],
]

// 예시: 모델이 58%로 본 결과에 100P
const EX_P = 0.58
const EX_X = multiplierOf(EX_P)
const EX_WIN = payout(100, EX_X)

// 예측 게임 › 규칙 (시안 GameRules, 11-30): 예측 참여 화면 옆에 있던 포인트 규칙을 따로 풀어 쓴 화면
function RulesPage() {
  // 참여 포인트 범위·시즌 배수 상한은 서버 규칙(rules)을 따른다. 못 받으면 이 화면의 기본값 (12-01 리뷰 N4)
  const { data } = useApi((signal) => api.game(signal), [])
  const rules = data?.rules ?? {}
  const r = {
    min: rules.minStake ?? MIN_MATCH_STAKE,
    max: rules.maxStake ?? MAX_MATCH_STAKE,
    step: rules.stakeStep ?? MATCH_STAKE_STEP,
    seasonMax: rules.seasonMaxMultiplier ?? SEASON_MAX_MULTIPLIER,
    // 시즌 참여 포인트를 범위로 받는 서버(seasonStakeStep, 12-09)면 예측당 참여 포인트를 그대로 쓴다. 아니면 서버가 주는 고정 값 목록
    seasonStakes: rules.seasonStakeStep ? null : rules.seasonStakes ?? null,
  }
  const seasonMax = Number(Number(r.seasonMax).toFixed(2)) // 서버는 50.00(BigDecimal) → ×50으로
  return (
    <div className="page">
      <div className={styles.narrow}>
        <div>
          <h1 className="page-title">예측 게임은 이렇게 합니다</h1>
          <p className="page-sub">경기 결과를 맞혀 포인트를 모으고, {MODEL_NAME}보다 높은 순위에 올라 보세요. 포인트는 이 사이트 안에서만 쓰는 가상 포인트입니다</p>
        </div>

        <section className={styles.rulesCard} aria-labelledby="rules-steps">
          <h2 id="rules-steps">예측 순서</h2>
          <div className={styles.steps}>
            {steps(r).map(([title, text], i) => (
              <div key={title} className={styles.step}>
                <span>{i + 1}</span>
                <strong>{title}</strong>
                <p>{text}</p>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.rulesCard} aria-labelledby="rules-reward">
          <h2 id="rules-reward">보상 계산</h2>
          <div className={styles.formula}>보상 배수 = 1 ÷ (모델 확률 × 1.05)</div>
          <ul className={styles.ruleList}>
            <li>맞히면 <strong>참여 포인트 × 보상 배수</strong>를 받습니다 (참여 포인트 포함)</li>
            <li>틀리면 참여 포인트는 사라집니다</li>
            <li>모델이 낮게 본 결과일수록 배수가 큽니다</li>
            <li>배수는 예측한 시점 값으로 고정됩니다. 나중에 확률이 바뀌어도 그대로입니다</li>
            <li>여러 경기를 고르면 경기마다 따로 계산합니다. 한 경기만 맞혀도 그 경기 보상은 받습니다</li>
          </ul>
          <div className={styles.example}>
            <span className="small muted">예시</span>
            <p>
              모델이 어떤 결과를 58%로 봤다면 배수는 1 ÷ (0.58 × 1.05) = <strong>×{EX_X.toFixed(2)}</strong>입니다. 100P를 걸고 맞히면{' '}
              <strong>{EX_WIN}P</strong>를 받아 순이익은 <strong>+{EX_WIN - 100}P</strong>, 틀리면 −100P입니다
            </p>
          </div>
        </section>

        <section className={styles.rulesCard} aria-labelledby="rules-season">
          <h2 id="rules-season">시즌 특별 예측</h2>
          <ul className={styles.ruleList}>
            <li>우승 확률 상위 7팀 중 한 팀을 고릅니다. 4팀 아래 '그 외 팀'을 펼치면 3팀이 더 나옵니다</li>
            <li>보상 배수는 <strong>최대 ×{seasonMax}</strong>입니다. 확률이 아주 낮은 팀도 ×{seasonMax}을 넘지 않습니다</li>
            <li>
              {r.seasonStakes
                ? `참여 포인트는 ${r.seasonStakes.map((n) => `${n.toLocaleString()}P`).join(' · ')} 중 하나여야 하고, 경기 예측과 함께 저장합니다`
                : '참여 포인트는 내 예측의 예측당 참여 포인트를 그대로 쓰고, 경기 예측과 함께 저장합니다'}
            </li>
            <li>마감 전까지 바꿀 수 있고, 시즌이 끝나면 참여 포인트 × 보상 배수로 정산됩니다</li>
          </ul>
        </section>

        <section className={styles.rulesCard} aria-labelledby="rules-rank">
          <h2 id="rules-rank">랭킹</h2>
          <ul className={styles.ruleList}>
            <li>예측 순이익(받은 포인트 − 참여 포인트)이 큰 순서입니다. 출석·시작 보상은 들어가지 않습니다</li>
            <li>{MODEL_NAME}(기준선)는 매 경기 자기 예측에 50P를 썼다고 계산합니다. 기준선보다 위에 있으면 모델을 이긴 것입니다</li>
          </ul>
        </section>

        <section className={styles.rulesCard} aria-labelledby="rules-points">
          <h2 id="rules-points">포인트</h2>
          <ul className={styles.ruleList}>
            <li>시작 보상 {SIGNUP_BONUS.toLocaleString()}P · 매일 출석 {CHECKIN_BONUS}P · 예측 적중으로 받습니다</li>
            <li>{REFILL_BELOW}P보다 적고 결과를 기다리는 경기 예측이 없으면(시즌 특별 예측은 상관없습니다) 그 주(월요일 시작)에 처음 들어올 때 {WEEKLY_REFILL}P를 다시 드립니다</li>
            <li>돈으로 충전하거나 현금·상품으로 바꿀 수 없고, 다른 사람에게 보낼 수 없습니다</li>
            <li>치장에서만 씁니다</li>
          </ul>
          <Link to="/shop" className="link-btn">치장하러 가기</Link>
        </section>

        <Link to="/game" className={`btn btn-primary ${styles.cta}`}>예측 참여하러 가기</Link>
      </div>
    </div>
  )
}

export default RulesPage
