import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { isFinished, nextMatch, outcome } from '../lib/rounds.js'
import { shortName } from '../lib/teams.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import Form from '../components/common/Form.jsx'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './StandingsPage.module.css'

// 리그 › 순위. 전체는 /api/standings, 홈·원정은 끝난 경기로 직접 계산한다
// 표를 페이지 폭에 꽉 차게, 최근 5경기 옆에 다음 상대 엠블럼 (시안 Standings, 11-29)
function StandingsPage() {
  const { data, error, loading, reload } = useApi((signal) => api.standings(signal), [])
  const season = useSeason()
  const [view, setView] = useState('all')

  const rows = useMemo(() => {
    if (view === 'all') return data?.items ?? []
    return splitTable(season.items, view)
  }, [view, data, season.items])

  const played = data?.items?.[0]?.played

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">순위</h1>
          <p className="page-sub">{season.lastFinished ? `${season.lastFinished.matchday}라운드 종료 기준` : '시즌 진행 중'}{played ? ` · 팀당 ${played}경기` : ''}</p>
        </div>
        <Segmented label="순위 기준" value={view} onChange={setView}
          options={[{ value: 'all', label: '전체' }, { value: 'home', label: '홈' }, { value: 'away', label: '원정' }]} />
      </div>

      <section className="panel" aria-label="순위표">
        {loading && <StateMessage kind="loading">순위를 불러오는 중입니다</StateMessage>}
        {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
        {!loading && !error && rows.length === 0 && <StateMessage>아직 순위가 없습니다</StateMessage>}
        {rows.length > 0 && (
          <div className="table-wrap">
            <table className={`tbl ${styles.table}`}>
              <thead>
                <tr>
                  <th>#</th>
                  <th>팀</th>
                  <th className={`num ${styles.ptsEarly}`}>승점</th>
                  <th className="num">경기</th>
                  <th className="num">승</th>
                  <th className="num">무</th>
                  <th className="num">패</th>
                  <th className="num">득실</th>
                  <th className="num">득실차</th>
                  <th className={`num ${styles.ptsLate}`}>승점</th>
                  <th className={styles.formCol}>최근 5경기</th>
                  <th className={styles.nextCol}>다음 상대</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.team.id}>
                    <td>
                      <span className={`${styles.pos} ${zone(r.position, view)}`}>{r.position}</span>
                    </td>
                    <td>
                      <Link to={`/teams/${r.team.id}`} className={styles.team}>
                        <TeamBadge team={r.team} size={24} />
                        {shortName(r.team)}
                      </Link>
                    </td>
                    <td className={`num strong ${styles.ptsEarly}`}>{r.points}</td>
                    <td className="num sub">{r.played}</td>
                    <td className="num">{r.won}</td>
                    <td className="num">{r.draw}</td>
                    <td className="num">{r.lost}</td>
                    <td className="num sub">{r.goalsFor}:{r.goalsAgainst}</td>
                    <td className="num">{r.goalDiff > 0 ? `+${r.goalDiff}` : r.goalDiff}</td>
                    <td className={`num strong ${styles.ptsLate}`}>{r.points}</td>
                    <td className={styles.formCol}><Form results={r.form} /></td>
                    <td className={styles.nextCol}><NextOpponent match={nextMatch(season.items, r.team.id)} teamId={r.team.id} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {view === 'all' && (
          <p className={styles.legend}>
            <span className={styles.cl}>챔피언스리그 (1–4위)</span>
            <span className={styles.uel}>유로파리그 (5위)</span>
            <span className={styles.rel}>강등 (18–20위)</span>
          </p>
        )}
      </section>
    </div>
  )
}

/** 다음 경기 상대 엠블럼 (누르면 그 경기 상세). 남은 경기가 없으면 '-' */
function NextOpponent({ match: m, teamId }) {
  if (!m) return <span className="muted">-</span>
  const home = m.home.id === teamId
  const opp = home ? m.away : m.home
  const label = `다음 경기 vs ${opp.nameKo} (${home ? '홈' : '원정'})`
  return (
    <Link to={`/matches/${m.id}`} className={styles.next} title={label} aria-label={label}>
      <TeamBadge team={opp} size={26} />
    </Link>
  )
}

function zone(pos, view) {
  if (view !== 'all') return ''
  if (pos <= 4) return styles.zCl
  if (pos === 5) return styles.zUel
  if (pos >= 18) return styles.zRel
  return ''
}

// 홈 또는 원정 경기만으로 만든 순위표
function splitTable(items, side) {
  const map = new Map()
  const done = items.filter(isFinished).sort((a, b) => a.kickoffAt.localeCompare(b.kickoffAt))
  for (const m of done) {
    const team = side === 'home' ? m.home : m.away
    const gf = side === 'home' ? m.homeScore : m.awayScore
    const ga = side === 'home' ? m.awayScore : m.homeScore
    const o = outcome(m)
    const res = o === 'DRAW' ? 'D' : (o === 'HOME') === (side === 'home') ? 'W' : 'L'
    const r = map.get(team.id) ?? { team, played: 0, won: 0, draw: 0, lost: 0, goalsFor: 0, goalsAgainst: 0, form: [] }
    r.played += 1
    r.won += res === 'W'
    r.draw += res === 'D'
    r.lost += res === 'L'
    r.goalsFor += gf
    r.goalsAgainst += ga
    r.form.push(res)
    map.set(team.id, r)
  }
  return [...map.values()]
    .map((r) => ({ ...r, goalDiff: r.goalsFor - r.goalsAgainst, points: r.won * 3 + r.draw, form: r.form.slice(-5) }))
    .sort((a, b) => b.points - a.points || b.goalDiff - a.goalDiff || b.goalsFor - a.goalsFor)
    .map((r, i) => ({ ...r, position: i + 1 }))
}

export default StandingsPage
