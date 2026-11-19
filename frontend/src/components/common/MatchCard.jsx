import { Link } from 'react-router-dom'
import { formatKstDate, formatKstTime } from '../../lib/time.js'
import TeamBadge from './TeamBadge.jsx'
import ProbBar from './ProbBar.jsx'
import styles from './MatchCard.module.css'

const FINISHED = 'FINISHED'
const LIVE = ['IN_PLAY', 'PAUSED']

// 경기 카드 (시안의 홈 시즌 일정 카드). 누르면 경기 상세로 간다
// showPrediction: 홈 시안은 확률을 빼고 깔끔하게 두었고 PLAN은 확률 막대를 넣으므로 켜고 끌 수 있게 둔다
function MatchCard({ match, showPrediction = false }) {
  const { home, away, status, kickoffAt } = match
  const done = status === FINISHED
  const live = LIVE.includes(status)

  return (
    <Link to={`/matches/${match.id}`} className={styles.card}>
      <div className={styles.teams}>
        <TeamRow team={home} score={done || live ? match.homeScore : null} />
        <TeamRow team={away} score={done || live ? match.awayScore : null} />
        {showPrediction && !done && (
          <div className={styles.prob}>
            <ProbBar prediction={match.prediction} homeLabel="홈" awayLabel="원정" compact />
          </div>
        )}
      </div>
      <div className={styles.when}>
        {status === 'POSTPONED' ? (
          <span className={styles.badge}>연기</span>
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
