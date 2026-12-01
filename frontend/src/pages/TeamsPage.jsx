import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage, isNotReady } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { nextMatch, teamForm } from '../lib/rounds.js'
import { predictionPercents } from '../lib/prob.js'
import { formatShortDate } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import Form from '../components/common/Form.jsx'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import ModelPending from '../components/common/ModelPending.jsx'
import RatingMap from '../components/charts/RatingMap.jsx'
import styles from './TeamsPage.module.css'

const SORTS = {
  elo: (a, b) => b.elo - a.elo,
  att: (a, b) => b.att - a.att,
  dfn: (a, b) => a.dfn - b.dfn,
}

// 팀 › 팀 레이팅: 공격력·수비력(상대 보정 xG)과 Elo
function TeamsPage() {
  const { data, error, loading, reload } = useApi((signal) => api.ratings(signal), [])
  const { items: matches } = useSeason()
  const [sort, setSort] = useState('elo')
  const [all, setAll] = useState(false)
  const rows = useMemo(() => [...(data?.items ?? [])].sort(SORTS[sort]), [data, sort])

  if (loading) return <div className="page"><StateMessage kind="loading">팀 레이팅을 불러오는 중입니다</StateMessage></div>
  if (isNotReady(error)) return <div className="page"><ModelPending what="팀 레이팅" /></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">팀 레이팅</h1>
          <p className="page-sub">
            각 경기 전까지의 기록으로 계산한 공격력·수비력·Elo · {formatShortDate(data.asOf)} 기준 ·{' '}
            <Link to="/matchup">가상 매치업 해보기</Link>
          </p>
        </div>
        <Segmented label="정렬" value={sort} onChange={setSort}
          options={[{ value: 'elo', label: 'Elo 순' }, { value: 'att', label: '공격력 순' }, { value: 'dfn', label: '수비력 순' }]} />
      </div>

      <div className={styles.layout}>
        <section className="panel" aria-labelledby="map-title">
          <h2 className="panel-title" id="map-title">공격력 × 수비력 지도</h2>
          <p className="panel-sub">오른쪽일수록 공격이, 위쪽일수록 수비가 강합니다 · 엠블럼에 마우스를 올리거나 한 번 누르면 아래에 팀이 나오고, 클릭하거나 한 번 더 누르면 팀 정보로 갑니다</p>
          <RatingMap items={data.items} />
        </section>

        <section className="panel" aria-label="팀 레이팅 표">
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>#</th>
                  <th>팀</th>
                  <th className="num">공격력</th>
                  <th className="num">수비력</th>
                  <th className="num">Elo</th>
                  <th>최근 5경기</th>
                  <th>다음 경기</th>
                </tr>
              </thead>
              <tbody>
                {(all ? rows : rows.slice(0, 10)).map((t, i) => {
                  const next = nextMatch(matches, t.team.id)
                  return (
                    <tr key={t.team.id}>
                      <td className="muted">{i + 1}</td>
                      <td>
                        <Link to={`/teams/${t.team.id}`} className={styles.team}>
                          <TeamBadge team={t.team} size={26} /> {shortName(t.team)}
                        </Link>
                      </td>
                      <td className="num strong">{t.att.toFixed(2)}</td>
                      <td className="num strong">{t.dfn.toFixed(2)}</td>
                      <td className="num strong">{t.elo}</td>
                      <td><Form results={teamForm(matches, t.team.id)} /></td>
                      <td className={styles.next}>{next ? <NextCell match={next} teamId={t.team.id} /> : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className={styles.foot}>
            <span className="note">공격력은 높을수록, 수비력은 낮을수록 강합니다</span>
            <button type="button" className="btn btn-sm" onClick={() => setAll((v) => !v)}>
              {all ? '10팀만 보기' : '20팀 전체 보기'}
            </button>
          </div>
        </section>
      </div>
    </div>
  )
}

function NextCell({ match: m, teamId }) {
  const home = m.home.id === teamId
  const opp = home ? m.away : m.home
  const pct = predictionPercents(m.prediction)
  const win = pct ? (home ? pct[0] : pct[2]) : null
  const label = `vs ${opp.nameKo} (${home ? '홈' : '원정'})${win !== null ? ` · 승 ${win}%` : ''}`
  return (
    <Link to={`/matches/${m.id}`} className={styles.nextLink} title={label} aria-label={`다음 경기 ${label}`}>
      <span className={styles.vs}>vs</span>
      <TeamBadge team={opp} size={24} />
      {win !== null && <span>· 승 {win}%</span>}
    </Link>
  )
}

export default TeamsPage
