import { Link } from 'react-router-dom'
import { fmtPct } from '../../lib/prob.js'
import { MAX_MATCH_STAKE, POINTS_NOTICE, fmtP, payout } from '../../lib/points.js'
import styles from './Game.module.css'

// 예측 게임 화면들이 같이 쓰는 조각

/** 시즌 포인트 순위 카드 (상위 3명 + 모델 + 나) */
export function Leaderboard({ lb, limit = 3, title = '시즌 포인트 순위' }) {
  if (!lb) return null
  const rows = lb.top.slice(0, limit)
  return (
    <section className="panel">
      <h2 className="panel-title">{title}</h2>
      <ol className={styles.lb}>
        {rows.map((r) => (
          <li key={r.rank}>
            <span className={styles.rank}>{r.rank}</span>
            <span className={styles.lbName}>{r.name}</span>
            <strong>{fmtP(r.points)}</strong>
          </li>
        ))}
        <li className={styles.model}>
          <span className={styles.rank}>{lb.model.rank}</span>
          <span className={styles.lbName}>{lb.model.name}</span>
          <strong>{fmtP(lb.model.points)}</strong>
        </li>
        {lb.me && (
          <li className={styles.me}>
            <span className={styles.rank}>{lb.me.rank.toLocaleString()}</span>
            <span className={styles.lbName}>나 ({lb.me.name})</span>
            <strong>{fmtP(lb.me.points)}</strong>
          </li>
        )}
      </ol>
      <p className="note">
        모델보다 위에 있는 사람 <strong>{lb.aboveModel.toLocaleString()}명</strong> / 참여자 {lb.participants.toLocaleString()}명 · 모델은
        매 경기 자기 픽에 {lb.model.stake}P를 건다고 계산해요
      </p>
    </section>
  )
}

export function Rules() {
  return (
    <section className="panel">
      <h2 className="panel-title">포인트 규칙</h2>
      <ul className={styles.rules}>
        <li>맞히면 건 포인트 × 배당을 받아요 (건 포인트 포함)</li>
        <li>틀리면 건 포인트는 사라져요</li>
        <li>한 경기 최대 {MAX_MATCH_STAKE}P · 킥오프 전까지 바꿀 수 있어요</li>
        <li>배당 = 1 ÷ (모델 확률 × 1.05)</li>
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
            모델 {fmtPct(o.p)} · 배당 <b>{o.odds.toFixed(2)}</b>
          </span>
        </button>
      ))}
    </div>
  )
}

/** 걸 포인트 고르기 */
export function StakePicker({ stakes, value, onPick, disabled, label = '걸 포인트' }) {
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
export function PayoutLine({ stake, odds }) {
  if (!stake || !odds) return <span className={styles.payout}>결과를 먼저 골라 주세요</span>
  return (
    <span className={styles.payout}>
      {stake.toLocaleString()}P × {odds.toFixed(2)} → 맞히면 <strong>{fmtP(payout(stake, odds))}</strong>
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
