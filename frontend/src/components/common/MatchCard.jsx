import { Link } from 'react-router-dom'
import { formatKstDate, formatKstTime } from '../../lib/time.js'
import { isFinished } from '../../lib/rounds.js'
import TeamBadge from './TeamBadge.jsx'
import styles from './MatchCard.module.css'

const LIVE = ['IN_PLAY', 'PAUSED']

// 경기 카드 (시안의 홈 시즌 일정 카드). 홈은 확률 없이 일정만 깔끔하게 보여주고, 누르면 경기 상세로 간다
function MatchCard({ match }) {
  const { home, away, status, kickoffAt } = match
  const done = isFinished(match)
  const live = LIVE.includes(status)

  return (
    <Link to={`/matches/${match.id}`} className={styles.card}>
      <div className={styles.teams}>
        <TeamRow team={home} score={done || live ? match.homeScore : null} />
        <TeamRow team={away} score={done || live ? match.awayScore : null} />
      </div>
      <div className={styles.when}>
        {status === 'POSTPONED' || status === 'CANCELLED' ? (
          <span className={styles.badge}>{status === 'POSTPONED' ? '연기' : '취소'}</span>
        ) : live ? (
          <span className={styles.live}>경기 중</span>
        ) : done ? (
          <span className={styles.ended}>종료</span>
        ) : null}
        <span className={styles.date}>{formatKstDate(kickoffAt)}</span>
        {!done && <span className={styles.time}>{formatKstTime(kickoffAt)}</span>}
      </div>
    </Link>
  )
}

function TeamRow({ team, score }) {
  return (
    <span className={styles.row}>
      <TeamBadge team={team} />
      <span className={styles.name}>{team.nameKo ?? team.shortName}</span>
      {score !== null && score !== undefined && <span className={styles.score}>{score}</span>}
    </span>
  )
}

export default MatchCard
