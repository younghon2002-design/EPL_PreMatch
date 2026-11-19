import { useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import MatchCard from '../components/common/MatchCard.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './TeamPage.module.css'

// 팀 상세 (뼈대). 스쿼드·부상은 다음 작업, 시즌 주요 선발 피치는 5단계
function TeamPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.team(id, signal), [id])

  if (loading) return <div className="page"><StateMessage kind="loading">팀 정보를 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>{errorMessage(error)}</StateMessage></div>

  const { team, upcomingMatches } = data
  return (
    <div className="page">
      <header className={styles.head}>
        <TeamBadge team={team} size={72} />
        <div>
          <h1 className="page-title">{team.nameKo}</h1>
          <p className={styles.sub}>{team.name}</p>
        </div>
      </header>
      <section className={styles.section}>
        <h2 className={styles.h2}>남은 경기</h2>
        {upcomingMatches.length === 0 ? (
          <StateMessage>남은 경기가 없어요</StateMessage>
        ) : (
          <div className={styles.grid}>
            {upcomingMatches.map((m) => (
              <MatchCard key={m.id} match={m} />
            ))}
          </div>
        )}
      </section>
      <StateMessage>스쿼드 · 부상 · 팀 뉴스는 다음 작업에서 채워요</StateMessage>
    </div>
  )
}

export default TeamPage
