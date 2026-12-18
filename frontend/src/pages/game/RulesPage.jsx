import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import { MODEL_NAME } from '../../lib/model.js'
import {
  CHECKIN_BONUS, MATCH_STAKE_STEP, MAX_MATCH_STAKE, MIN_MATCH_STAKE, REFILL_BELOW, SEASON_MAX_MULTIPLIER, SIGNUP_BONUS, WEEKLY_REFILL, multiplierOf, payout,
} from '../../lib/points.js'
import styles from './RulesPage.module.css'

// 예시: 모델이 58%로 본 결과에 100P
const EX_P = 0.58
const EX_X = multiplierOf(EX_P)
const EX_WIN = payout(100, EX_X)

const STEPS = [
  ['경기 고르기', '이번 라운드 주요 매치에서 승·무·패 중 하나를 누릅니다. 다시 누르면 빠집니다'],
  ['포인트 정하기', '오른쪽 아래 내 예측에 예측당 참여 포인트를 입력합니다'],
  ['저장하기', '저장을 눌러야 예측이 확정됩니다'],
  ['결과 확인', '경기가 끝나면 포인트가 들어오고, 마이페이지에서 볼 수 있습니다'],
]

// 질문 묶음 → 질문(id, 질문, 답). 답은 서버 규칙(r)으로 만든다
function groups(r, seasonMax) {
  return [
    {
      id: 'join', title: '참여하기', items: [
        ['howto', '어떻게 참여하나요?', (
          <ol className={styles.steps}>
            {STEPS.map(([t, d], i) => (
              <li key={t}><span className={styles.stepNo}>{i + 1}</span><span><strong>{t}</strong><span className={styles.stepText}>{d}</span></span></li>
            ))}
          </ol>
        )],
        ['stake', '얼마나 걸 수 있나요?', (
          <p>예측마다 <strong>{r.step}P 단위로 {r.min.toLocaleString()}P부터 {r.max.toLocaleString()}P까지</strong> 직접 입력합니다. 고른 경기마다 같은 참여 포인트가 들어갑니다.</p>
        )],
        ['change', '예측을 바꿀 수 있나요?', (
          <p>네, <strong>킥오프 전까지</strong>는 언제든 바꿀 수 있습니다. 바꾼 뒤에도 저장을 눌러야 반영됩니다.</p>
        )],
      ],
    },
    {
      id: 'reward', title: '보상', items: [
        ['calc', '보상은 어떻게 계산하나요?', (
          <>
            <p>맞히면 <strong>참여 포인트 × 보상 배수</strong>를 받습니다(참여 포인트 포함). 틀리면 참여 포인트는 사라집니다.</p>
            <div className={styles.chips}>
              <span>×{EX_X.toFixed(2)}에 100P · 맞히면 <strong className={styles.plus}>+{EX_WIN - 100}P</strong></span>
              <span>틀리면 <strong className={styles.minus}>−100P</strong></span>
            </div>
          </>
        )],
        ['mult', '배수는 왜 경기마다 다른가요?', (
          <>
            <p>모델이 낮게 본 결과일수록 배수가 큽니다. 맞히기 어려운 쪽에 걸수록 더 많이 받는 셈입니다.</p>
            <div className={styles.formula}>보상 배수 = 1 ÷ (모델 확률 × 1.05)</div>
            <p className={styles.note}>예: 모델이 58%로 본 결과라면 1 ÷ (0.58 × 1.05) = ×{EX_X.toFixed(2)}</p>
          </>
        )],
        ['fixed', '예측한 뒤에 확률이 바뀌면요?', (
          <p>배수는 <strong>예측한 시점 값으로 고정</strong>됩니다. 나중에 확률이 바뀌어도 그대로입니다.</p>
        )],
        ['each', '여러 경기를 고르면 다 맞혀야 하나요?', (
          <>
            <p>네. 새로 2경기 이상을 함께 저장하면 <strong>하나의 조합</strong>이 됩니다. 참여 포인트는 한 번만 걸고, <strong>배수는 경기 배수를 모두 곱한 값</strong>입니다. 모두 맞혀야 받고, 하나라도 틀리면 조합 전체가 빗나감입니다.</p>
            <p className={styles.note}>예: ×3.07 경기와 ×3.53 경기를 묶으면 ×10.83. 100P를 걸면 모두 맞혔을 때 1,083P를 받습니다. 연기·취소된 경기는 조합에서 빠지고 남은 경기 배수로 다시 계산합니다. 조합으로 저장한 경기는 바꿀 수 없습니다.</p>
          </>
        )],
      ],
    },
    {
      id: 'season', title: '시즌 특별 예측', items: [
        ['what', '시즌 특별 예측은 뭔가요?', (
          <p>이번 시즌 <strong>우승할 팀 하나</strong>를 고르는 예측입니다. 우승 확률 상위 7팀 중에서 고르고, 4팀 아래 '그 외 팀'을 펼치면 3팀이 더 나옵니다. 마감 전까지 바꿀 수 있고, 시즌이 끝나면 정산됩니다.</p>
        )],
        ['sx', '시즌 특별 예측의 배수는요?', (
          <p>
            경기 예측과 같은 방식으로 계산하지만 <strong>최대 ×{seasonMax}</strong>입니다.{' '}
            {r.seasonStakes
              ? `참여 포인트는 ${r.seasonStakes.map((n) => `${n.toLocaleString()}P`).join(' · ')} 중 하나입니다.`
              : '참여 포인트는 내 예측의 예측당 참여 포인트를 그대로 씁니다.'}
          </p>
        )],
      ],
    },
    {
      id: 'points', title: '랭킹 · 포인트', items: [
        ['rank', '랭킹은 어떻게 정해지나요?', (
          <p><strong>예측 순이익(받은 포인트 − 참여 포인트)</strong>이 큰 순서입니다. 출석·시작 보상은 랭킹에 들어가지 않습니다.</p>
        )],
        ['base', `${MODEL_NAME} 기준선은 뭔가요?`, (
          <p>우리 모델 {MODEL_NAME}도 매 경기 자기 예측에 50P를 건다고 계산한 성적입니다. <strong>기준선보다 위에 있으면 모델을 이긴 것</strong>입니다.</p>
        )],
        ['earn', '포인트는 어떻게 받나요?', (
          <p>
            시작 보상 <strong>{SIGNUP_BONUS.toLocaleString()}P</strong>, 매일 출석 <strong>{CHECKIN_BONUS}P</strong>, 그리고 예측 적중으로 받습니다.
            포인트가 {REFILL_BELOW}P보다 적고 결과를 기다리는 경기 예측이 없으면(시즌 특별 예측은 상관없습니다), 그 주(월요일 시작)에 처음 들어올 때 <strong>{WEEKLY_REFILL}P</strong>를 다시 드립니다.
          </p>
        )],
        ['cash', '포인트를 돈으로 바꿀 수 있나요?', (
          <>
            <p>아니요. 충전·현금화·상품 교환·선물이 모두 안 되는 가상 포인트입니다. <strong>치장</strong>에서만 씁니다.</p>
            <Link to="/shop" className="link-btn">치장하러 가기 ›</Link>
          </>
        )],
      ],
    },
  ]
}

// 예측 게임 › 규칙 (시안 GameRules, 12-10 Q&A): 왼쪽 질문 묶음, 질문을 누르면 답이 펼쳐진다 (처음엔 '어떻게 참여하나요?'만)
function RulesPage() {
  // 참여 포인트 범위·시즌 배수 상한은 서버 규칙(rules)을 따른다. 못 받으면 이 화면의 기본값 (12-01 리뷰 N4)
  const { data } = useApi((signal) => api.game(signal), [])
  const rules = data?.rules ?? {}
  const r = {
    min: rules.minStake ?? MIN_MATCH_STAKE,
    max: rules.maxStake ?? MAX_MATCH_STAKE,
    step: rules.stakeStep ?? MATCH_STAKE_STEP,
    // 시즌 참여 포인트를 범위로 받는 서버(seasonStakeStep, 12-09)면 예측당 참여 포인트를 그대로 쓴다. 아니면 서버가 주는 고정 값 목록
    seasonStakes: rules.seasonStakeStep ? null : rules.seasonStakes ?? null,
  }
  const seasonMax = Number(Number(rules.seasonMaxMultiplier ?? SEASON_MAX_MULTIPLIER).toFixed(2)) // 서버는 50.00(BigDecimal) → ×50으로
  const list = groups(r, seasonMax)
  const ids = list.flatMap((g) => g.items.map(([id]) => id))
  const [open, setOpen] = useState({ howto: true })
  const allOpen = ids.every((id) => open[id])
  const toggle = (id) => setOpen((o) => ({ ...o, [id]: !o[id] }))
  const toggleAll = () => setOpen(allOpen ? {} : Object.fromEntries(ids.map((id) => [id, true])))
  const jump = (e, id) => {
    e.preventDefault()
    document.getElementById(`rules-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <div className="page">
      <div className={styles.wrap}>
        <div className={styles.head}>
          <h1 className="page-title">예측 게임, 이렇게 합니다</h1>
          <button type="button" className="btn btn-sm" onClick={toggleAll}>{allOpen ? '모두 접기' : '모두 펼치기'}</button>
        </div>

        <div className={styles.layout}>
          <nav className={styles.nav} aria-label="질문 묶음">
            {list.map((g) => (
              <a key={g.id} href={`#rules-${g.id}`} onClick={(e) => jump(e, g.id)}>
                {g.title}<span>{g.items.length}</span>
              </a>
            ))}
          </nav>

          <div className={styles.groups}>
            {list.map((g) => (
              <section key={g.id} className={styles.group} aria-labelledby={`rules-${g.id}`}>
                <h2 id={`rules-${g.id}`} className={styles.groupTitle}>{g.title}</h2>
                {g.items.map(([id, q, a]) => (
                  <div key={id} className={open[id] ? `${styles.item} ${styles.itemOpen}` : styles.item}>
                    <button type="button" className={styles.q} onClick={() => toggle(id)} aria-expanded={Boolean(open[id])} aria-controls={`rules-a-${id}`}>
                      <span className={styles.qMark} aria-hidden="true">Q</span>
                      <strong>{q}</strong>
                      <span className={styles.sign} aria-hidden="true">{open[id] ? '−' : '+'}</span>
                    </button>
                    {open[id] && (
                      <div id={`rules-a-${id}`} className={styles.a}>
                        <span className={styles.aMark} aria-hidden="true">A</span>
                        <div className={styles.aBody}>{a}</div>
                      </div>
                    )}
                  </div>
                ))}
              </section>
            ))}

            <div className={styles.cta}>
              <span>
                <strong>준비됐으면 바로 시작해 보세요</strong>
                <span>이번 라운드 주요 매치가 기다리고 있습니다</span>
              </span>
              <Link to="/game" className="btn btn-primary">예측 참여하러 가기</Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default RulesPage
