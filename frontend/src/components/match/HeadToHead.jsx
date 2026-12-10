import { Link } from 'react-router-dom'
import { formatShortDate } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import TeamBadge from '../common/TeamBadge.jsx'
import styles from './HeadToHead.module.css'

const seasonLabel = (s) => (s ? `${String(s).slice(2)}/${String(s + 1).slice(2)}` : '')

// 경기 상세 라인업 바로 아래: 최근 5경기 맞대결 (12-01).
// API headToHead = 이 경기 킥오프 이전의 종료된 맞대결 최근 5개(시즌 무관, 최신순), homeWins·awayWins는 **이 경기의** 홈·원정팀 기준
function HeadToHead({ match: m, h2h }) {
  const list = h2h?.matches ?? []
  const total = list.length
  return (
    <section className="panel" id="h2h" aria-labelledby="h2h-title">
      <h2 className="panel-title" id="h2h-title">최근 맞대결</h2>
      {total === 0 ? (
        <p className="note">두 팀의 최근 맞대결 기록이 없습니다.</p>
      ) : (
        <>
          <div className={styles.summary}>
            <span className={styles.side}>
              <TeamBadge team={m.home} size={24} />
              <strong>{shortName(m.home)}</strong>
              <b className={styles.homeN}>{h2h.homeWins}승</b>
            </span>
            <span className={styles.draws}>무 {h2h.draws}</span>
            <span className={`${styles.side} ${styles.sideAway}`}>
              <b className={styles.awayN}>{h2h.awayWins}승</b>
              <strong>{shortName(m.away)}</strong>
              <TeamBadge team={m.away} size={24} />
            </span>
          </div>
          <div className={styles.bar} role="img" aria-label={`최근 ${total}경기 ${m.home.nameKo} ${h2h.homeWins}승, 무승부 ${h2h.draws}, ${m.away.nameKo} ${h2h.awayWins}승`}>
            {h2h.homeWins > 0 && <span className={styles.barHome} style={{ flexGrow: h2h.homeWins }} />}
            {h2h.draws > 0 && <span className={styles.barDraw} style={{ flexGrow: h2h.draws }} />}
            {h2h.awayWins > 0 && <span className={styles.barAway} style={{ flexGrow: h2h.awayWins }} />}
          </div>
          <ol className={styles.list}>
            {list.map((x) => {
              const winner = x.homeScore > x.awayScore ? 'home' : x.homeScore < x.awayScore ? 'away' : null
              const body = (
                <>
                  <span className={styles.date}>
                    {seasonLabel(x.season)} · {formatShortDate(x.kickoffAt)}
                  </span>
                  <span className={`${styles.team} ${winner === 'home' ? styles.win : ''}`}>
                    <span className={styles.name}>{shortName(x.home)}</span>
                    <TeamBadge team={x.home} size={20} />
                  </span>
                  <span className={styles.score}>
                    {x.homeScore} : {x.awayScore}
                  </span>
                  <span className={`${styles.team} ${styles.teamAway} ${winner === 'away' ? styles.win : ''}`}>
                    <TeamBadge team={x.away} size={20} />
                    <span className={styles.name}>{shortName(x.away)}</span>
                  </span>
                </>
              )
              // 지난 시즌 기록(fduk_results)은 경기 상세가 없어서 id가 없다 → 링크 없이 보여 준다
              return (
                <li key={x.id ?? `${x.season}-${x.kickoffAt}-${x.home?.id}`}>
                  {x.id ? (
                    <Link to={`/matches/${x.id}`} className={`${styles.row} fx-row`}>{body}</Link>
                  ) : (
                    <div className={`${styles.row} ${styles.static}`}>{body}</div>
                  )}
                </li>
              )
            })}
          </ol>
        </>
      )}
    </section>
  )
}

export default HeadToHead
