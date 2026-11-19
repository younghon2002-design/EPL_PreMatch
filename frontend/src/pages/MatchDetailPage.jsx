import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { formatKstDate, formatKstTime } from '../lib/time.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import ProbBar from '../components/common/ProbBar.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './MatchDetailPage.module.css'

// 경기 상세 (뼈대). 2단 구조(왼쪽 경기 정보 / 오른쪽 AI 패널)와 팬 투표는 다음 작업에서 채운다 (PLAN 3절)
function MatchDetailPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.match(id, signal), [id])

  if (loading) return <div className="page"><StateMessage kind="loading">경기 정보를 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>{errorMessage(error)}</StateMessage></div>

  const { match } = data
  const done = match.status === 'FINISHED'
  return (
    <div className="page">
      <nav aria-label="위치" className={styles.crumb}>
        <Link to="/">리그</Link> › <span>{match.matchday}라운드</span>
      </nav>
      <section className={styles.head}>
        <TeamSide team={match.home} />
        <div className={styles.center}>
          {done ? (
            <span className={styles.score}>
              {match.homeScore} : {match.awayScore}
            </span>
          ) : (
            <span className={styles.time}>{formatKstTime(match.kickoffAt)}</span>
          )}
          <span className={styles.date}>{formatKstDate(match.kickoffAt)}</span>
        </div>
        <TeamSide team={match.away} />
      </section>
      <section className={styles.panel} aria-label="AI 승무패 확률">
        <h2 className={styles.panelTitle}>AI 승무패 확률</h2>
        <ProbBar prediction={match.prediction} homeLabel={match.home.nameKo} awayLabel={match.away.nameKo} />
      </section>
      <StateMessage>2단 구조(경기 정보 · AI 패널)와 팬 투표는 다음 작업에서 채워요</StateMessage>
    </div>
  )
}

function TeamSide({ team }) {
  return (
    <Link to={`/teams/${team.id}`} className={styles.side}>
      <TeamBadge team={team} size={64} />
      <span className={styles.teamName}>{team.nameKo}</span>
    </Link>
  )
}

export default MatchDetailPage
