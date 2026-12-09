import { Link } from 'react-router-dom'
import TeamBadge from '../common/TeamBadge.jsx'
import Form from '../common/Form.jsx'
import styles from './TableCompare.module.css'

// 리그 순위 비교 (시안 Detail 12-09). 경기 상세 comparison = {home, away} 두 팀 순위표 행 (둘 다 없으면 null)
const signed = (n) => (n > 0 ? `+${n}` : String(n))

function TableCompare({ comparison, match: m }) {
  const h = comparison?.home
  const a = comparison?.away
  if (!h || !a) return null
  // better: 'high' 큰 쪽이 앞섬, 'low' 작은 쪽이 앞섬, null 비교 안 함
  const rows = [
    ['순위', `${h.position}위`, `${a.position}위`, h.position, a.position, 'low'],
    ['승점', h.points, a.points, h.points, a.points, 'high'],
    ['승 · 무 · 패', `${h.won} · ${h.draw} · ${h.lost}`, `${a.won} · ${a.draw} · ${a.lost}`, 0, 0, null],
    ['득점 · 실점', `${h.goalsFor} · ${h.goalsAgainst}`, `${a.goalsFor} · ${a.goalsAgainst}`, 0, 0, null],
    ['득실차', signed(h.goalDiff), signed(a.goalDiff), h.goalDiff, a.goalDiff, 'high'],
  ]
  const lead = (x, y, better) => (better === 'high' ? x > y : better === 'low' ? x < y : false)

  return (
    <section className="panel" id="table" aria-labelledby="table-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="table-title">리그 순위 비교</h2>
          <p className="panel-sub">지금 순위표 기준 · 앞선 쪽을 굵게 표시합니다</p>
        </div>
        <Link to="/standings" className="link-btn">전체 순위 보기</Link>
      </div>
      <div className={styles.heads}>
        <span className={styles.team}><TeamBadge team={m.home} size={24} /><strong className={styles.home}>{m.home.nameKo}</strong></span>
        <span className={`${styles.team} ${styles.right}`}><strong className={styles.away}>{m.away.nameKo}</strong><TeamBadge team={m.away} size={24} /></span>
      </div>
      <dl className={styles.rows}>
        {rows.map(([label, hv, av, hn, an, better]) => (
          <div key={label} className={styles.row}>
            <dt>{label}</dt>
            <dd className={`${styles.val} ${lead(hn, an, better) ? styles.leadHome : ''}`}>
              <span className="sr-only">{m.home.nameKo} </span>{hv}
            </dd>
            <dd className={`${styles.val} ${styles.valAway} ${lead(an, hn, better) ? styles.leadAway : ''}`}>
              <span className="sr-only">{m.away.nameKo} </span>{av}
            </dd>
          </div>
        ))}
        {(h.form || a.form) && (
          <div className={styles.row}>
            <dt>최근 5경기</dt>
            {[h, a].map((r, i) => (
              <dd key={i} className={`${styles.val} ${i ? styles.valAway : ''}`}>
                <span className={styles.form}><Form results={r.form} /></span>
              </dd>
            ))}
          </div>
        )}
      </dl>
    </section>
  )
}

export default TableCompare
