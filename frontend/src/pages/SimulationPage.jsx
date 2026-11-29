import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage, isNotReady } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { fmtPct } from '../lib/prob.js'
import { shortName } from '../lib/teams.js'
import { MODEL_NAME } from '../lib/model.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import ModelPending from '../components/common/ModelPending.jsx'
import LineChart from '../components/charts/LineChart.jsx'
import styles from './SimulationPage.module.css'

const LINE_COLORS = ['var(--accent)', 'var(--prob-away)', 'var(--text-muted)']

// 리그 › 시즌 예측: 남은 경기를 모델(PLUS xG) 확률로 10,000번 시뮬레이션한 결과
// 오른쪽 우승 확률 변화·가장 중요한 경기는 팀 이름 대신 엠블럼 (시안 Simulation, 11-29)
/** k라운드 뒤 우승 확률. 모델 파일은 items[{team, p}] (팀은 서버가 우리 팀 객체로 바꿔 줌), 예전 mock은 title{TLA: p} */
function titleAt(s, team) {
  if (s.items) return s.items.find((x) => x.team?.id === team.id)?.p ?? null
  return s.title?.[team.tla] ?? null
}

function SimulationPage() {
  const { data, error, loading, reload } = useApi((signal) => api.simulation(signal), [])
  const { items: matches } = useSeason()
  const [all, setAll] = useState(false)

  if (loading) return <div className="page"><StateMessage kind="loading">시즌 예측을 불러오는 중이에요</StateMessage></div>
  if (isNotReady(error)) return <div className="page"><ModelPending what="시즌 예측" /></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const rows = all ? data.items : data.items.slice(0, 10)
  const top3 = [...data.items].sort((a, b) => b.title - a.title).slice(0, 3)
  const key = data.keyMatch
  const keyMatch = key && matches.find((m) => m.id === key.matchId)
  const keyTeam = keyMatch ? [keyMatch.home, keyMatch.away].find((t) => t.id === key.team?.id) ?? key.team : null   // 엠블럼이 있는 우리 팀 객체

  return (
    <div className="page">
      <div>
        <p className="eyebrow">{data.afterRound}라운드 종료 기준</p>
        <h1 className="page-title">시즌 예측</h1>
        <p className="page-sub">
          남은 {data.remaining}경기를 {MODEL_NAME} 확률로 {data.simulations.toLocaleString()}번 시뮬레이션한 결과예요
        </p>
      </div>

      <div className="split">
        <section className="panel" aria-label="팀별 시즌 예측">
          <div className="table-wrap">
            <table className={`tbl ${styles.table}`}>
              <thead>
                <tr>
                  <th>팀</th>
                  <th className="num">현재 승점</th>
                  <th className="num">예상 최종</th>
                  <th className="num">우승</th>
                  <th className="num">챔스권 (4위 이내)</th>
                  <th className="num">강등</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.team.id}>
                    <td>
                      <Link to={`/teams/${r.team.id}`} className={styles.team}>
                        <TeamBadge team={r.team} size={24} /> {shortName(r.team)}
                      </Link>
                    </td>
                    <td className="num muted">{r.points}</td>
                    <td className="num strong">{Math.round(r.expectedPoints)}</td>
                    <Heat p={r.title} />
                    <Heat p={r.top4} />
                    <Heat p={r.relegation} warm />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className={styles.tableFoot}>
            <span className="note">칸이 진할수록 확률이 높아요</span>
            <button type="button" className="btn btn-sm" onClick={() => setAll((v) => !v)}>
              {all ? '10팀만 보기' : '20팀 전체 보기'}
            </button>
          </div>
        </section>

        <aside>
          <section className="panel">
            <h2 className="panel-title">우승 확률 변화</h2>
            <LineChart
              label="라운드별 우승 확률"
              height={180}
              series={top3.map((t, i) => ({
                name: `${t.team.nameKo} ${fmtPct(t.title)}`,
                icon: <TeamBadge team={t.team} size={18} />,
                legend: fmtPct(t.title),
                color: LINE_COLORS[i],
                values: data.titleTrend.map((s) => titleAt(s, t.team)),
              }))}
              xLabels={data.titleTrend.map((s) => (s.afterRound === 0 ? '개막 전' : `${s.afterRound}R`))}
              yTicks={[0, 0.25, 0.5, 0.75, 1]}
              format={(v) => `${Math.round(v * 100)}%`}
            />
          </section>
          {key && keyMatch && (
            <section className="panel">
              <h2 className="panel-title">이번 라운드 가장 중요한 경기</h2>
              <Link to={`/matches/${key.matchId}`} className={styles.key}>
                <strong className={styles.keyTeams}>
                  <TeamBadge team={keyMatch.home} size={30} />
                  <span className={styles.vs}>vs</span>
                  <TeamBadge team={keyMatch.away} size={30} />
                  <span className="sr-only">{keyMatch.home.nameKo} 대 {keyMatch.away.nameKo}</span>
                </strong>
                <span className={styles.keyText}>
                  <span className={styles.keyBadge} title={keyTeam.nameKo}><TeamBadge team={keyTeam} size={18} /></span>
                  <span className="sr-only">{keyTeam.nameKo}</span>
                  이기면 우승 확률 {fmtPct(key.base)} → {fmtPct(key.ifWin)}, 지면 → {fmtPct(key.ifLose)}
                </span>
              </Link>
            </section>
          )}
          <p className="note">시뮬레이션은 매 라운드가 끝난 뒤 다시 돌려요. 승점이 같으면 득실차 → 다득점 → 무작위 순으로 정해요.</p>
        </aside>
      </div>
    </div>
  )
}

function Heat({ p, warm }) {
  const a = Math.min(1, Math.sqrt(p))
  return (
    <td className="num">
      <span className={`${styles.heat} ${warm ? styles.warm : ''}`} style={{ '--a': `${Math.round(a * 85)}%` }}>
        {fmtPct(p)}
      </span>
    </td>
  )
}

export default SimulationPage
