import { useMemo, useState } from 'react'
import { api } from '../api/endpoints.js'
import { errorMessage, isNotReady } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { expectedGoals, summarize } from '../lib/poisson.js'
import ProbBar from '../components/common/ProbBar.jsx'
import ProbCards from '../components/common/ProbCards.jsx'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import ModelPending from '../components/common/ModelPending.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import styles from './MatchupPage.module.css'

// 팀 › 가상 매치업: 두 팀의 현재 레이팅을 모델 식에 넣어 바로 계산 (결장 정보는 빠짐)
function MatchupPage() {
  const { data, error, loading, reload } = useApi((signal) => api.ratings(signal), [])
  const [homeId, setHomeId] = useState(null)
  const [awayId, setAwayId] = useState(null)
  const [venue, setVenue] = useState('home')

  const items = useMemo(() => [...(data?.items ?? [])].sort((a, b) => a.team.nameKo.localeCompare(b.team.nameKo, 'ko')), [data])
  const byElo = data?.items ?? []
  const home = items.find((t) => t.team.id === homeId) ?? byElo[0]
  const away = items.find((t) => t.team.id === awayId) ?? byElo[1]

  const result = useMemo(() => {
    if (!data?.model || !home || !away || home.team.id === away.team.id) return null
    const [lh, la] = expectedGoals(data.model, home, away, venue === 'neutral')
    return { lh, la, ...summarize(lh, la) }
  }, [data, home, away, venue])

  if (loading) return <div className="page"><StateMessage kind="loading">팀 레이팅을 불러오는 중입니다</StateMessage></div>
  if (isNotReady(error)) return <div className="page"><ModelPending what="팀 레이팅" /></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>
  if (!home || !away) return <div className="page"><StateMessage>팀 레이팅이 두 팀 이상 있어야 비교할 수 있습니다</StateMessage></div>

  return (
    <div className={`page ${styles.narrow}`}>
      <div>
        <h1 className="page-title">가상 매치업</h1>
        <p className="page-sub">지금 두 팀이 붙으면 어떤 결과가 나올지 현재 공격력·수비력·Elo로 바로 계산합니다</p>
      </div>

      <section className="panel">
        <div className={styles.pickers}>
          <label className="field">
            {venue === 'neutral' ? 'A팀' : '홈팀'}
            <select className="select" value={home.team.id} onChange={(e) => setHomeId(Number(e.target.value))}>
              {items.map((t) => (
                <option key={t.team.id} value={t.team.id}>{t.team.nameKo}</option>
              ))}
            </select>
          </label>
          <label className="field">
            {venue === 'neutral' ? 'B팀' : '원정팀'}
            <select className="select" value={away.team.id} onChange={(e) => setAwayId(Number(e.target.value))}>
              {items.map((t) => (
                <option key={t.team.id} value={t.team.id}>{t.team.nameKo}</option>
              ))}
            </select>
          </label>
          <div className="field">
            경기장
            <Segmented label="경기장" value={venue} onChange={setVenue}
              options={[{ value: 'home', label: '홈 경기장' }, { value: 'neutral', label: '중립 경기장' }]} />
          </div>
        </div>

        {!result ? (
          <p className={styles.warn} role="alert">서로 다른 두 팀을 골라 주세요</p>
        ) : (
          <div className={styles.result} aria-live="polite">
            <div className={styles.goals}>
              <strong className={styles.teamHead}><TeamBadge team={home.team} size={44} />{home.team.nameKo}</strong>
              <div className={styles.center}>
                <span className="muted small">예상 득점</span>
                <span className={styles.xg}>
                  {result.lh.toFixed(2)} : {result.la.toFixed(2)}
                </span>
                <span className="muted small">가장 가능성 높은 스코어 {result.likelyScore}</span>
              </div>
              <strong className={`${styles.teamHead} ${styles.right}`}>{away.team.nameKo}<TeamBadge team={away.team} size={44} /></strong>
            </div>
            <ProbBar prediction={result} variant="thick" homeLabel={home.team.nameKo} awayLabel={away.team.nameKo} />
            <ProbCards prediction={result} homeName={home.team.nameKo} awayName={away.team.nameKo} showMultiplier={false}
              homeIcon={<TeamBadge team={home.team} size={18} />} awayIcon={<TeamBadge team={away.team} size={18} />} />
          </div>
        )}
      </section>
      <p className="note">
        간이 계산입니다: 실제 경기 예측과 같은 식(공격력·상대 수비력·Elo 차이 → 예상 득점 → 스코어 확률표)을 쓰지만 결장 정보는 빠져 있습니다.
        중립 경기장은 홈·원정을 바꿔 두 번 계산한 값의 중간입니다. 실제 경기가 아니라 예측 게임과는 관계없습니다.
      </p>
    </div>
  )
}

export default MatchupPage
