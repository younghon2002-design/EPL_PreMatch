import { Link } from 'react-router-dom'
import { fmtPct } from '../../lib/prob.js'
import { MAX_MATCH_STAKE, POINTS_NOTICE, fmtP, fmtProfit, fmtX, payout } from '../../lib/points.js'
import { MODEL_NAME } from '../../lib/model.js'
import styles from './Game.module.css'

// 예측 게임 화면들이 같이 쓰는 조각

/** 예측 순이익 순위 카드 (상위 3명 + 모델 + 나). scope가 browser면 나와 모델만 (C1: 서버 전) */
export function Leaderboard({ lb, limit = 3, title = '예측 순이익 순위' }) {
  if (!lb) return null
  const rows = lb.top.slice(0, limit)
  const rank = (r) => (r === null || r === undefined ? '—' : r.toLocaleString())
  return (
    <section className="panel">
      <h2 className="panel-title">{title}</h2>
      <ol className={styles.lb}>
        {rows.map((r) => (
          <li key={r.name}>
            <span className={styles.rank}>{r.rank}</span>
            <span className={styles.lbName}>{r.name}</span>
            <strong>{fmtProfit(r.profit)}</strong>
          </li>
        ))}
        {modelAndMe(lb).map((r) => (
          <li key={r.kind} className={r.kind === 'me' ? styles.me : styles.model}>
            <span className={styles.rank}>{rank(r.rank)}</span>
            <span className={styles.lbName}>{r.label}</span>
            <strong>{fmtProfit(r.profit)}</strong>
          </li>
        ))}
      </ol>
      <LeaderboardNote lb={lb} />
    </section>
  )
}

/** 모델 기준선과 나를 순이익 순으로 (표 아래 두 줄) */
export function modelAndMe(lb) {
  const rows = [{ kind: 'model', label: `${MODEL_NAME} (기준선)`, ...lb.model }]   // 서버·브라우저 이름과 상관없이 화면 이름으로
  if (lb.me) rows.push({ kind: 'me', label: `나 (${lb.me.name})`, ...lb.me })
  return rows.sort((a, b) => b.profit - a.profit)
}

export function LeaderboardNote({ lb }) {
  const model = `모델은 26/27 끝난 경기마다 자기 예측에 ${lb.model.stake}P를 썼다고 계산해요`
  if (lb.scope === 'browser') {
    return (
      <p className="note">
        {lb.me && lb.me.profit !== 0 ? (lb.meAboveModel ? '지금은 내가 모델보다 앞서요. ' : '아직 모델이 앞서요. ') : ''}
        전체 랭킹은 서버 연결 후 열려요 (지금 기록은 이 브라우저에만 있어요) · {model}
      </p>
    )
  }
  return (
    <p className="note">
      모델보다 위에 있는 사람 <strong>{lb.aboveModel.toLocaleString()}명</strong> / 참여자 {lb.participants.toLocaleString()}명 · {model}
      {lb.scope === 'sample' ? ' · 다른 참여자는 샘플이에요' : ''}
    </p>
  )
}

export function Rules() {
  return (
    <section className="panel">
      <h2 className="panel-title">포인트 규칙</h2>
      <ul className={styles.rules}>
        <li>맞히면 참여 포인트 × 보상 배수를 받아요 (참여 포인트 포함)</li>
        <li>틀리면 참여 포인트는 사라져요</li>
        <li>한 경기 최대 {MAX_MATCH_STAKE}P · 킥오프 전까지 바꿀 수 있어요</li>
        <li>보상 배수 = 1 ÷ (모델 확률 × 1.05) · 예측한 시점 값으로 고정</li>
        <li>랭킹은 예측 순이익(받은 포인트 − 참여 포인트) 순이에요</li>
      </ul>
      <p className="note">{POINTS_NOTICE}. 꾸미기 상점에서만 써요.</p>
      <Link to="/shop" className="link-btn">꾸미기 상점 가기</Link>
    </section>
  )
}

/** 시즌 특별 예측 선택지 */
export function SeasonOptions({ options, value, onPick, disabled }) {
  return (
    <div className={styles.seasonOpts} role="group" aria-label="우승팀 고르기">
      {options.map((o) => (
        <button key={o.teamId} type="button" className={styles.seasonOpt} aria-pressed={value === o.teamId} disabled={disabled} onClick={() => onPick(o.teamId)}>
          <strong>{o.team?.nameKo ?? o.label}</strong>
          <span>
            모델 {fmtPct(o.p)} · 보상 <b>{fmtX(o.multiplier)}</b>
          </span>
        </button>
      ))}
    </div>
  )
}

/** 참여 포인트 고르기 */
export function StakePicker({ stakes, value, onPick, disabled, label = '참여 포인트' }) {
  return (
    <div className={styles.stakes} role="group" aria-label={label}>
      <span className={styles.stakeLabel}>{label}</span>
      {stakes.map((a) => (
        <button key={a} type="button" className={styles.stake} aria-pressed={value === a} disabled={disabled} onClick={() => onPick(a)}>
          {a.toLocaleString()}P
        </button>
      ))}
    </div>
  )
}

/** "100P × 1.63 → 맞히면 163P" */
export function PayoutLine({ stake, multiplier }) {
  if (!stake || !multiplier) return <span className={styles.payout}>결과를 먼저 골라 주세요</span>
  return (
    <span className={styles.payout}>
      {stake.toLocaleString()}P × {multiplier.toFixed(2)} → 맞히면 <strong>{fmtP(payout(stake, multiplier))}</strong>
    </span>
  )
}

export function SimLink() {
  return (
    <Link to="/simulation" className="link-btn">
      모델의 시즌 시뮬레이션 보기
    </Link>
  )
}
