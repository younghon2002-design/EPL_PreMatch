import { Link } from 'react-router-dom'
import { fmtPct } from '../../lib/prob.js'
import styles from './Game.module.css'

// 예측 게임 화면들이 같이 쓰는 조각

/** 시즌 순위 카드 (상위 3명 + 모델 + 나) */
export function Leaderboard({ lb, limit = 3, title = '시즌 순위' }) {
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
            <strong>{r.points.toLocaleString()}</strong>
          </li>
        ))}
        <li className={styles.model}>
          <span className={styles.rank}>{lb.model.rank}</span>
          <span className={styles.lbName}>{lb.model.name}</span>
          <strong>{lb.model.points.toLocaleString()}</strong>
        </li>
        {lb.me && (
          <li className={styles.me}>
            <span className={styles.rank}>{lb.me.rank.toLocaleString()}</span>
            <span className={styles.lbName}>나 ({lb.me.name})</span>
            <strong>{lb.me.points.toLocaleString()}</strong>
          </li>
        )}
      </ol>
      <p className="note">
        모델보다 위에 있는 사람 <strong>{lb.aboveModel.toLocaleString()}명</strong> / 참여자 {lb.participants.toLocaleString()}명
      </p>
    </section>
  )
}

export function Rules() {
  return (
    <section className="panel">
      <h2 className="panel-title">점수 규칙</h2>
      <p className={styles.rules}>
        맞힌 경기마다 100 × (1 − 모델 확률)점. 모델이 70%로 본 결과는 30점, 15%로 본 이변은 85점이에요.
      </p>
      <p className="note">킥오프 전까지 바꿀 수 있어요 · 포인트는 현금이나 상품으로 바꿀 수 없어요</p>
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
            모델 {fmtPct(o.p)} · {o.points}점
          </span>
        </button>
      ))}
    </div>
  )
}

export function SimLink() {
  return (
    <Link to="/simulation" className="link-btn">
      모델의 시즌 시뮬레이션 보기
    </Link>
  )
}
