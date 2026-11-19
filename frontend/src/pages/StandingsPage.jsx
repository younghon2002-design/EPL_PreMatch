import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './StandingsPage.module.css'

const FORM = { W: '승', D: '무', L: '패' }

// 순위 · 팀 순위 (1차). 선수 순위 탭은 C 등급이라 여유 시 (PLAN 2절)
function StandingsPage() {
  const { data, error, loading, reload } = useApi((signal) => api.standings(signal), [])
  const rows = data?.items ?? []

  return (
    <div className="page">
      <h1 className="page-title">순위</h1>
      {loading && <StateMessage kind="loading">순위표를 불러오는 중이에요</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {!loading && !error && rows.length === 0 && <StateMessage>순위표가 아직 없어요</StateMessage>}
      {rows.length > 0 && (
        <div className={styles.box}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col" className={styles.left}>#</th>
                <th scope="col" className={styles.left}>팀</th>
                <th scope="col">경기</th>
                <th scope="col">승</th>
                <th scope="col">무</th>
                <th scope="col">패</th>
                <th scope="col">득실차</th>
                <th scope="col">승점</th>
                <th scope="col" className={styles.left}>최근 5경기</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.team.id}>
                  <td className={styles.left}>{r.position}</td>
                  <td className={styles.left}>
                    <Link to={`/teams/${r.team.id}`} className={styles.team}>
                      <TeamBadge team={r.team} size={24} />
                      <span>{r.team.nameKo}</span>
                    </Link>
                  </td>
                  <td>{r.played}</td>
                  <td>{r.won}</td>
                  <td>{r.draw}</td>
                  <td>{r.lost}</td>
                  <td>{r.goalDiff > 0 ? `+${r.goalDiff}` : r.goalDiff}</td>
                  <td className={styles.pts}>{r.points}</td>
                  <td className={styles.left}>
                    <span className={styles.form}>
                      {(r.form ?? '').split(',').filter(Boolean).map((f, i) => (
                        <span key={i} className={`${styles.pill} ${styles[f] ?? ''}`}>{FORM[f] ?? f}</span>
                      ))}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default StandingsPage
