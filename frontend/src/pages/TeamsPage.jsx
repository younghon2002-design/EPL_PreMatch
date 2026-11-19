import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './TeamsPage.module.css'

function TeamsPage() {
  const { data, error, loading, reload } = useApi((signal) => api.teams(signal), [])
  const teams = [...(data?.items ?? [])].sort((a, b) => a.nameKo.localeCompare(b.nameKo, 'ko'))

  return (
    <div className="page">
      <h1 className="page-title">팀</h1>
      {loading && <StateMessage kind="loading">팀 목록을 불러오는 중이에요</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      <div className={styles.grid}>
        {teams.map((t) => (
          <Link key={t.id} to={`/teams/${t.id}`} className={styles.card}>
            <TeamBadge team={t} size={40} />
            <span className={styles.name}>{t.nameKo}</span>
          </Link>
        ))}
      </div>
    </div>
  )
}

export default TeamsPage
