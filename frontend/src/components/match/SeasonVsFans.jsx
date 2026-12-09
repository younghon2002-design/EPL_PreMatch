import styles from './SeasonVsFans.module.css'

/** 이번 시즌 누가 더 잘 맞혔나 (accuracy.vsFans: 팬 투표가 있던 끝난 경기, 팬은 가장 많이 고른 결과로 채점, 12-09 시안) */
function SeasonVsFans({ season, model, heading = 'h3' }) {
  if (!season?.matchCount) return null
  const H = heading
  const pct = (r) => (r == null ? '—' : `${Math.round(r * 1000) / 10}%`)
  const rows = [[model, season.aiRate, season.aiHits, styles.seasonModel], ['사용자들', season.fanRate, season.fanHits, styles.seasonFans]]
  return (
    <div className={styles.season}>
      <div className={styles.seasonHead}>
        <H className={styles.seasonTitle}>이번 시즌 누가 더 잘 맞혔나</H>
        <span className="small muted">팬 투표가 있던 끝난 경기 {season.matchCount}개 · 사용자는 가장 많이 고른 결과로 채점</span>
      </div>
      {rows.map(([label, rate, hits, cls]) => (
        <div key={label} className={styles.seasonRow}>
          <span className={styles.seasonLabel}>{label}</span>
          <span className={styles.seasonTrack} aria-hidden="true"><span className={cls} style={{ width: `${(rate ?? 0) * 100}%` }} /></span>
          <span className={styles.seasonVal}><strong>{pct(rate)}</strong> <span className="muted">{hits}경기</span></span>
        </div>
      ))}
    </div>
  )
}

export default SeasonVsFans
