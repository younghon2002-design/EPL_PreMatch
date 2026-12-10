import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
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

// 레이팅 지도: 공격력·수비력(상대 보정 xG)과 Elo 지도 + 표 (12-10 메뉴 개편 전의 '팀 레이팅' 화면)
function RatingView() {
  const { data, error, loading, reload } = useApi((signal) => api.ratings(signal), [])
  const { items: matches } = useSeason()
  const [sort, setSort] = useState('elo')
  const [all, setAll] = useState(false)
  const rows = useMemo(() => [...(data?.items ?? [])].sort(SORTS[sort]), [data, sort])

  if (loading) return <StateMessage kind="loading">팀 레이팅을 불러오는 중입니다</StateMessage>
  if (isNotReady(error)) return <ModelPending what="팀 레이팅" />
  if (error) return <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>

  return (
    <div className={styles.view}>
      <div className="head-row">
        <p className="page-sub">
          {formatShortDate(data.asOf)} 기준 · <Link to="/matchup">가상 매치업 해보기</Link>
        </p>
        <Segmented label="정렬" value={sort} onChange={setSort}
          options={[{ value: 'elo', label: 'Elo 순' }, { value: 'att', label: '공격력 순' }, { value: 'dfn', label: '수비력 순' }]} />
      </div>

      <div className={styles.layout}>
        <section className="panel" aria-labelledby="map-title">
          <h2 className="panel-title" id="map-title">공수 밸런스</h2>
          <p className="panel-sub">오른쪽은 공격, 위쪽은 수비가 강한 팀</p>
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
            <span className="note">수비력은 낮을수록 강합니다</span>
            <button type="button" className="btn btn-sm" onClick={() => setAll((v) => !v)}>
              {all ? '10팀만 보기' : '20팀 전체 보기'}
            </button>
          </div>
        </section>
      </div>
    </div>
  )
}

const VIEWS = [{ value: 'list', label: '목록' }, { value: 'map', label: '레이팅 지도' }]

/**
 * 팀·선수 › 팀 (12-10 메뉴 개편 A안): 처음에는 20팀을 순위표 순서로 (로고 + 이름만),
 * '레이팅 지도'를 누르면 공수 밸런스 지도와 레이팅 표. 보기는 주소(?view=map)에 남겨 새로고침·공유해도 그대로
 */
function TeamsPage() {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'map' ? 'map' : 'list'
  const setView = (v) => setParams(v === 'map' ? { view: 'map' } : {}, { replace: true })

  return (
    <div className="page">
      <h1 className="sr-only">팀</h1>
      <div className="head-row">
        <Segmented label="보기" value={view} onChange={setView} options={VIEWS} />
      </div>
      {/* 오른쪽 버튼(지도)은 오른쪽에서, 왼쪽(목록)은 왼쪽에서 들어온다 */}
      {view === 'map' ? (
        <div className="fx-in-r"><RatingView /></div>
      ) : (
        <div className="fx-in-l"><TeamList /></div>
      )}
    </div>
  )
}

/** 20팀 목록: 순위표 순서, 카드에는 엠블럼과 이름만 */
function TeamList() {
  const { data, error, loading, reload } = useApi((signal) => api.standings(signal), [])
  if (loading) return <StateMessage kind="loading">팀 목록을 불러오는 중입니다</StateMessage>
  if (error) return <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>
  const rows = data?.items ?? []
  if (rows.length === 0) return <StateMessage>아직 팀 목록이 없습니다</StateMessage>
  return (
    <ul className={`list-plain ${styles.grid}`} aria-label="20개 구단">
      {rows.map((r) => (
        <li key={r.team.id}>
          <Link to={`/teams/${r.team.id}`} className={`${styles.card} fx-card`}>
            <TeamBadge team={r.team} size={36} />
            <span className={styles.cardName}>{r.team.nameKo}</span>
          </Link>
        </li>
      ))}
    </ul>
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
