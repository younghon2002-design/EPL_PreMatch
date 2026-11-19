import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { isOpen } from '../../lib/rounds.js'
import { fmtPct, pickPoints, probOf, topOutcome } from '../../lib/prob.js'
import { formatShortDateTime } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import { Leaderboard, Rules, SeasonOptions, SimLink } from './GameParts.jsx'
import styles from './Game.module.css'

// 예측 게임 › 이번 라운드 픽 (시안 Game): 주요 매치 5경기의 결과를 골라 모델과 겨룬다
function GamePage() {
  const { user } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.nickname])
  const [picks, setPicks] = useState({})
  const [season, setSeason] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!data) return
    setPicks(data.myPicks ?? {})
    setSeason(data.seasonPick ?? null)
  }, [data])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">예측 게임을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const matches = data.round.matches
  const chosen = matches.filter((m) => picks[m.id]).length
  const maxPts = matches.reduce((s, m) => (picks[m.id] ? s + pickPoints(probOf(m.prediction, picks[m.id])) : s), 0)

  const choose = (m, c) => {
    setMsg(null)
    setPicks((p) => ({ ...p, [m.id]: c }))
  }

  const save = async () => {
    setBusy(true)
    setMsg(null)
    try {
      await api.savePicks(picks)
      if (season !== (data.seasonPick ?? null)) await api.saveSeasonPick(season)
      setMsg({ ok: true, text: '픽을 저장했어요. 킥오프 전까지 바꿀 수 있어요' })
    } catch (e) {
      setMsg({ ok: false, text: errorMessage(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">모델을 이겨라</h1>
          <p className="page-sub">결과를 골라 보세요. 모델이 낮게 본 결과를 맞힐수록 점수가 커요</p>
        </div>
        <p className={styles.counter}>
          선택 <strong>{chosen}</strong> / {matches.length}경기
          <br />
          모두 맞히면 <strong className={styles.accent}>{maxPts}점</strong>
        </p>
      </div>
      {!user && <LoginGate />}

      <div className="split">
        <div className={styles.col}>
          <section className={`panel ${styles.seasonBox}`}>
            <div className="panel-head">
              <h2 className="panel-title">시즌 특별 예측 · 26/27 우승팀은?</h2>
              <span className="small muted">맞히면 (1 − 모델 확률) × 500점</span>
            </div>
            <SeasonOptions options={data.seasonOptions} value={season} onPick={setSeason} disabled={!user} />
            <SimLink />
          </section>

          <h2 className={styles.h2}>{data.round.matchday}라운드 픽</h2>
          {matches.length === 0 && <StateMessage>이번 라운드에 픽할 경기가 아직 없어요</StateMessage>}
          {matches.map((m) => {
            const open = isOpen(m) && new Date(m.kickoffAt) > new Date()
            const model = topOutcome(m.prediction)
            const opts = [
              ['HOME', `${shortName(m.home)} 승`],
              ['DRAW', '무승부'],
              ['AWAY', `${shortName(m.away)} 승`],
            ]
            return (
              <section key={m.id} className={`panel ${styles.match}`} aria-label={`${m.home.nameKo} vs ${m.away.nameKo}`}>
                <div className={styles.matchHead}>
                  <Link to={`/matches/${m.id}`} className={styles.matchTitle}>
                    {shortName(m.home)} vs {shortName(m.away)}
                  </Link>
                  <span className="small muted">{open ? `${formatShortDateTime(m.kickoffAt)} 마감` : '마감'}</span>
                </div>
                <div className={styles.opts} role="group" aria-label="결과 고르기">
                  {opts.map(([c, label]) => {
                    const p = probOf(m.prediction, c)
                    return (
                      <button key={c} type="button" className={styles.opt} aria-pressed={picks[m.id] === c} disabled={!open || !user} onClick={() => choose(m, c)}>
                        <strong>{label}</strong>
                        <span>
                          모델 {fmtPct(p)} · 맞히면 <b>{pickPoints(p)}점</b>
                        </span>
                        {model === c && <em className={styles.modelPick}>모델의 픽</em>}
                      </button>
                    )
                  })}
                </div>
              </section>
            )
          })}
          <div className={styles.saveRow}>
            {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
            <button type="button" className="btn btn-primary" disabled={!user || busy || chosen === 0} onClick={save}>
              픽 저장하기
            </button>
          </div>
        </div>
        <aside>
          <Leaderboard lb={data.leaderboard} />
          <Rules />
        </aside>
      </div>
    </div>
  )
}

export default GamePage
