import { Link } from 'react-router-dom'
import { goalsGap } from '../../lib/teamSeason.js'
import styles from './TeamSeason.module.css'

const pct = (v) => `${Math.round(v)}%`

// 팀 상세 › 시즌 지표 (12-10 시안 Team): 점유율 · 득점(기대 득점 대비) · 클린시트. 막대의 흰 선은 리그 평균
function SeasonTiles({ stats, teamId }) {
  const m = stats?.metrics
  const played = stats?.record?.played ?? 0
  if (!m || played === 0) return null
  const poss = m.possession
  const gf = m.goalsFor
  const xg = m.xg
  const cs = m.cleanSheets
  const gap = goalsGap(m)
  // 득점 막대: 실제 득점 ÷ 기대 득점 (기대보다 많으면 가득, 민트)
  const ratio = xg?.value ? Math.min(100, (gf.value / xg.value) * 100) : null
  const csRate = cs.perMatch != null ? cs.perMatch * 100 : null
  const csAvg = cs.leagueAvg != null ? cs.leagueAvg * 100 : null
  const tone = (r) => (r == null ? styles.mid : r <= 10 ? styles.good : styles.mid)

  return (
    <section className="panel" aria-labelledby="season-title">
      <div className={styles.head}>
        <div>
          <h2 className="panel-title" id="season-title">시즌 지표</h2>
          <p className="panel-sub">이번 시즌 {played}경기 기준 · 순위는 20팀 중</p>
        </div>
        <Link to={`/teams/${teamId}/stats`} className={styles.more}>상세 지표 <span aria-hidden="true">›</span></Link>
      </div>
      <div className={styles.tiles}>
        {poss?.value != null && (
          <div className={styles.tile}>
            <span className={styles.tileTop}>점유율<b className={tone(poss.rank)}>리그 {poss.rank}위</b></span>
            <span className={styles.tileValue}><strong>{poss.value.toFixed(1)}%</strong></span>
            <span className={styles.tileBar}>
              <span className={styles.track} role="img" aria-label={`점유율 ${poss.value.toFixed(1)}%, 리그 평균 ${poss.leagueAvg}%`}>
                <span className={styles.fill} style={{ width: `${Math.min(100, poss.value)}%`, background: 'var(--accent)' }} />
                {poss.leagueAvg != null && <span className={styles.tick} style={{ left: `${poss.leagueAvg}%` }} />}
              </span>
              흰 선 = 리그 평균 {pct(poss.leagueAvg)}
            </span>
          </div>
        )}
        <div className={styles.tile}>
          <span className={styles.tileTop}>득점<b className={tone(gf.rank)}>리그 {gf.rank}위</b></span>
          <span className={styles.tileValue}>
            <strong>{gf.value}골</strong>
            {xg?.value != null && <span>기대 득점 {xg.value.toFixed(1)}</span>}
          </span>
          {ratio != null && gap != null && (
            <span className={styles.tileBar}>
              <span className={styles.track} role="img" aria-label={`기대 득점 대비 실제 득점 ${Math.round(ratio)}%`}>
                <span className={styles.fill} style={{ width: `${ratio}%`, background: gap >= 0 ? 'var(--success)' : 'var(--gold)' }} />
              </span>
              {Math.abs(gap) < 1.5 ? (
                <span>기대만큼 넣었습니다</span>
              ) : gap < 0 ? (
                <span>기대보다 <strong>{Math.abs(gap).toFixed(1)}골 적게</strong> 넣었습니다</span>
              ) : (
                <span>기대보다 <strong className={styles.up}>{gap.toFixed(1)}골 더</strong> 넣었습니다</span>
              )}
            </span>
          )}
        </div>
        <div className={styles.tile}>
          <span className={styles.tileTop}>클린시트<b className={tone(cs.rank)}>리그 {cs.rank}위</b></span>
          <span className={styles.tileValue}><strong>{cs.value}경기</strong></span>
          {csRate != null && (
            <span className={styles.tileBar}>
              <span className={styles.track} role="img" aria-label={`클린시트 비율 ${pct(csRate)}, 리그 평균 ${csAvg != null ? pct(csAvg) : '—'}`}>
                <span className={styles.fill} style={{ width: `${Math.min(100, csRate)}%`, background: 'var(--success)' }} />
                {csAvg != null && <span className={styles.tick} style={{ left: `${Math.min(100, csAvg)}%` }} />}
              </span>
              {played}경기 중 {pct(csRate)}{csAvg != null && ` · 흰 선 = 리그 평균 ${pct(csAvg)}`}
            </span>
          )}
        </div>
      </div>
    </section>
  )
}

export default SeasonTiles
