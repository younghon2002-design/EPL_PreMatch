import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { isOpen } from '../../lib/rounds.js'
import { fmtPct, probOf, topOutcome } from '../../lib/prob.js'
import { fmtP, payout } from '../../lib/points.js'
import { formatShortDateTime } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import { Leaderboard, PayoutLine, Rules, SeasonOptions, SimLink, StakePicker } from './GameParts.jsx'
import styles from './Game.module.css'

const ODDS_KEY = { HOME: 'home', DRAW: 'draw', AWAY: 'away' }

// 예측 게임 › 이번 라운드 픽 (시안 Game): 결과를 고르고 포인트를 걸어 맞히면 건 포인트 × 배당을 받는다
function GamePage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.email, walletVersion])
  const [bets, setBets] = useState({}) // matchId → {choice, stake}
  const [season, setSeason] = useState({ teamId: null, stake: 100 })
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!data) return
    setBets(Object.fromEntries(Object.entries(data.myBets ?? {}).map(([id, b]) => [id, { choice: b.choice, stake: b.stake }])))
    setSeason(data.seasonBet ? { teamId: data.seasonBet.teamId, stake: data.seasonBet.stake } : { teamId: null, stake: data.rules.seasonStakes[0] })
  }, [data])

  const matches = useMemo(() => data?.round.matches ?? [], [data])
  const sums = useMemo(() => {
    let stake = 0
    let win = 0
    let refund = 0
    for (const m of matches) {
      const b = bets[m.id]
      if (!b?.choice) continue
      stake += b.stake
      win += payout(b.stake, m.odds[ODDS_KEY[b.choice]])
      refund += data?.myBets?.[m.id]?.stake ?? 0
    }
    return { stake, win, refund }
  }, [bets, matches, data])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">예측 게임을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const balance = data.balance ?? 0
  const over = user && sums.stake - sums.refund > balance
  const changed = matches.some((m) => {
    const b = bets[m.id]
    const prev = data.myBets?.[m.id]
    return b?.choice && (!prev || prev.choice !== b.choice || prev.stake !== b.stake)
  })

  const setBet = (m, patch) => {
    setMsg(null)
    setBets((all) => ({ ...all, [m.id]: { stake: data.rules.stakes[1], ...all[m.id], ...patch } }))
  }

  const save = async () => {
    setBusy(true)
    setMsg(null)
    try {
      const payload = Object.fromEntries(Object.entries(bets).filter(([, b]) => b.choice))
      await api.saveBets(payload)
      setMsg({ ok: true, text: '픽을 저장했어요. 킥오프 전까지 바꿀 수 있어요' })
      await refresh()
    } catch (e) {
      setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족해요' : errorMessage(e) })
    } finally {
      setBusy(false)
    }
  }

  const saveSeason = async () => {
    setMsg(null)
    try {
      await api.saveSeasonBet(season.teamId, season.stake)
      setMsg({ ok: true, text: '시즌 특별 예측을 저장했어요' })
      await refresh()
    } catch (e) {
      setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족해요' : errorMessage(e) })
    }
  }

  const seasonOpt = data.seasonOptions.find((o) => o.teamId === season.teamId)

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">모델을 이겨라</h1>
          <p className="page-sub">결과를 고르고 포인트를 걸어 보세요. 맞히면 건 포인트 × 배당을 받아요</p>
        </div>
        {user && (
          <div className={styles.sums}>
            <div><span>보유 포인트</span><strong className={styles.gold}>{fmtP(balance)}</strong></div>
            <div><span>이번에 거는 포인트</span><strong>{fmtP(sums.stake)}</strong></div>
            <div><span>모두 맞히면</span><strong className={styles.accent}>{fmtP(sums.win)}</strong></div>
          </div>
        )}
      </div>
      {!user && <LoginGate>로그인하면 가입 보상 1,000P로 예측 게임을 할 수 있어요</LoginGate>}

      <div className="split">
        <div className={styles.col}>
          <section className={`panel ${styles.seasonBox}`} aria-labelledby="season-title">
            <div className="panel-head">
              <h2 className="panel-title" id="season-title">시즌 특별 예측 · 26/27 우승팀은?</h2>
              <span className="small muted">시즌이 끝나면 건 포인트 × 배당을 받아요</span>
            </div>
            {data.seasonBet && (
              <p className={styles.current}>
                지금 건 예측: <strong>{data.seasonBet.name}</strong> {fmtP(data.seasonBet.stake)} (배당 {data.seasonBet.odds.toFixed(2)})
              </p>
            )}
            <SeasonOptions options={data.seasonOptions} value={season.teamId} onPick={(teamId) => setSeason((s) => ({ ...s, teamId }))} disabled={!user} />
            <div className={styles.stakeRow}>
              <StakePicker stakes={data.rules.seasonStakes} value={season.stake} onPick={(stake) => setSeason((s) => ({ ...s, stake }))} disabled={!user} />
              <PayoutLine stake={season.teamId !== null ? season.stake : 0} odds={seasonOpt?.odds} />
            </div>
            <div className={styles.saveRow}>
              <SimLink />
              <button type="button" className="btn btn-sm" disabled={!user || season.teamId === null} onClick={saveSeason}>
                시즌 예측 저장
              </button>
            </div>
          </section>

          <h2 className={styles.h2}>{data.round.matchday}라운드 주요 매치 픽</h2>
          {matches.length === 0 && <StateMessage>이번 라운드에 픽할 경기가 아직 없어요</StateMessage>}
          {matches.map((m) => {
            const open = isOpen(m) && new Date(m.kickoffAt) > new Date()
            const model = topOutcome(m.prediction)
            const b = bets[m.id] ?? {}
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
                  {opts.map(([c, label]) => (
                    <button key={c} type="button" className={styles.opt} aria-pressed={b.choice === c} disabled={!open || !user} onClick={() => setBet(m, { choice: c })}>
                      <strong>{label}</strong>
                      <span>
                        모델 {fmtPct(probOf(m.prediction, c))} · 배당 <b>{m.odds[ODDS_KEY[c]].toFixed(2)}</b>
                      </span>
                      {model === c && <em className={styles.modelPick}>모델의 픽</em>}
                    </button>
                  ))}
                </div>
                <div className={styles.stakeRow}>
                  <StakePicker stakes={data.rules.stakes} value={b.stake ?? data.rules.stakes[1]} onPick={(stake) => setBet(m, { stake })} disabled={!open || !user} />
                  <PayoutLine stake={b.choice ? b.stake : 0} odds={b.choice ? m.odds[ODDS_KEY[b.choice]] : null} />
                </div>
              </section>
            )
          })}
          {over && <p className={styles.errBox} role="alert">보유 포인트보다 많이 걸 수 없어요. 건 포인트를 줄여 주세요</p>}
          <div className={styles.saveRow}>
            {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
            <button type="button" className="btn btn-primary" disabled={!user || busy || !changed || over} onClick={save}>
              {sums.stake ? `${fmtP(sums.stake)} 걸고 픽 저장하기` : '픽 저장하기'}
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
