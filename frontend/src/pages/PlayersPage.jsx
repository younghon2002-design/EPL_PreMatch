import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { POS_KO, normalizePlayer } from '../lib/players.js'
import { shortName } from '../lib/teams.js'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import styles from './PlayersPage.module.css'

const SORTS = [
  { value: 'goals', label: '득점', unit: '골' },
  { value: 'assists', label: '도움', unit: '도움' },
  { value: 'points', label: '공격포인트', unit: '골 + 도움' },
]
const COLS = [['goals', '골'], ['assists', '도움'], ['points', '공격포인트']]

// 팀 › 선수 순위 (시안 Players 12-09): GET /api/players?sort=goals|assists|points. points는 골 + 도움(FPL 포인트 아님).
// 기준값이 같으면 같은 순위(rank), 출전 시간이 적은 선수가 위
function PlayersPage() {
  const [sort, setSort] = useState('goals')
  const { data, error, loading, reload } = useApi((signal) => api.playerRanking({ sort, limit: 20 }, signal), [sort])
  const unit = SORTS.find((s) => s.value === sort).unit
  const rows = (data?.items ?? []).map((r) => ({ ...normalizePlayer(r), rank: r.rank, value: r[sort] }))

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">선수 순위</h1>
          <p className="page-sub">이번 시즌 리그 경기 기준 · 상위 20명</p>
        </div>
        <Segmented label="순위 기준" value={sort} onChange={setSort} options={SORTS} />
      </div>

      {loading && !data && <StateMessage kind="loading">선수 순위를 불러오는 중입니다</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {data && rows.length === 0 && <StateMessage>아직 기록이 없습니다</StateMessage>}

      {rows.length > 0 && (
        <>
          <section className={styles.podium} aria-label="1~3위">
            {rows.slice(0, 3).map((p, i) => (
              <Link key={p.id ?? i} to={p.id ? `/players/${p.id}` : '#'} className={`${styles.card} fx-card ${i === 0 ? styles.first : ''}`}>
                <span className={`${styles.rank} ${styles[`m${p.rank}`] ?? ''}`}>{p.rank}</span>
                <PlayerAvatar player={p} size={52} className={styles.face} />
                <span className={styles.who}>
                  <strong>{p.name}</strong>
                  <span className="small muted">{p.team ? shortName(p.team) : ''} · {POS_KO[p.position] ?? p.position}</span>
                </span>
                <span className={styles.big}>
                  <strong>{p.value}</strong>
                  <span className="small muted">{unit}</span>
                </span>
              </Link>
            ))}
          </section>

          <section className="panel" aria-label={`선수 순위 (${SORTS.find((s) => s.value === sort).label})`}>
            <div className="table-wrap">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>선수</th>
                    <th>팀</th>
                    {COLS.map(([k, label]) => (
                      <th key={k} className={`num ${k === sort ? styles.on : ''}`} aria-sort={k === sort ? 'descending' : undefined}>{label}</th>
                    ))}
                    <th className="num">출전 시간</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((p, i) => (
                    <tr key={p.id ?? i}>
                      <td className={`${styles.rankCell} ${styles[`m${p.rank}`] ?? ''}`}>{p.rank}</td>
                      <td>
                        {p.id ? (
                          <Link to={`/players/${p.id}`} className={styles.player}><PlayerCell p={p} /></Link>
                        ) : (
                          <span className={styles.player}><PlayerCell p={p} /></span>
                        )}
                      </td>
                      <td>
                        {p.team && (
                          <Link to={`/teams/${p.team.id}`} className={styles.team}>
                            <TeamBadge team={p.team} size={22} /> {shortName(p.team)}
                          </Link>
                        )}
                      </td>
                      {COLS.map(([k]) => (
                        <td key={k} className={`num ${k === sort ? styles.onCell : 'muted'}`}>{p[k]}</td>
                      ))}
                      <td className="num muted">{(p.minutes ?? 0).toLocaleString()}분</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <p className="note">공격포인트 = 골 + 도움입니다. 기준값이 같으면 같은 순위이고, 출전 시간이 적은 선수가 위에 옵니다 · 선수 기록: FPL</p>
        </>
      )}
    </div>
  )
}

function PlayerCell({ p }) {
  return (
    <>
      <PlayerAvatar player={p} size={32} className={styles.face} />
      <span className={styles.who}>
        <strong>{p.name}</strong>
        <span className="small muted">{POS_KO[p.position] ?? p.position}</span>
      </span>
    </>
  )
}

export default PlayersPage
