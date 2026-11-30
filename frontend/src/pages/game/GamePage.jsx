import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { isOpen } from '../../lib/rounds.js'
import { fmtPct, probOf, topOutcome } from '../../lib/prob.js'
import { fmtP, fmtX, payout } from '../../lib/points.js'
import { formatShortDateTime } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import { MODEL_NAME } from '../../lib/model.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import { Leaderboard, PayoutLine, Rules, SeasonOptions, SimLink, StakePicker } from './GameParts.jsx'
import styles from './Game.module.css'

const KEY = { HOME: 'home', DRAW: 'draw', AWAY: 'away' }

// 예측 게임 › 이번 라운드 예측 (시안 Game): 결과를 고르고 참여 포인트를 정해 맞히면 참여 포인트 × 보상 배수를 받는다
function GamePage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.nickname, walletVersion])
  const [picks, setPicks] = useState({}) // matchId → {choice, stake}
  const [season, setSeason] = useState({ teamId: null, stake: 100 })
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  // 마감 판단에 쓰는 지금 시각: 화면을 그릴 때마다 시계를 읽지 않고, 게임 데이터를 받을 때마다 새로 정한다 (lint react/purity)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!data) return
    setNow(Date.now())
    setPicks(Object.fromEntries(Object.entries(data.myPicks ?? {}).map(([id, b]) => [id, { choice: b.choice, stake: b.stake }])))
    setSeason(data.seasonPick ? { teamId: data.seasonPick.teamId, stake: data.seasonPick.stake } : { teamId: null, stake: data.rules.seasonStakes[0] })
  }, [data])

  const matches = useMemo(() => data?.round.matches ?? [], [data])
  const sums = useMemo(() => {
    let stake = 0
    let win = 0
    let refund = 0
    for (const m of matches) {
      const b = picks[m.id]
      if (!b?.choice) continue
      stake += b.stake
      win += payout(b.stake, m.multiplier[KEY[b.choice]])
      refund += data?.myPicks?.[m.id]?.stake ?? 0
    }
    return { stake, win, refund }
  }, [picks, matches, data])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">예측 게임을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const balance = data.balance ?? 0
  const over = user && sums.stake - sums.refund > balance
  const changed = matches.some((m) => {
    const b = picks[m.id]
    const prev = data.myPicks?.[m.id]
    return b?.choice && (!prev || prev.choice !== b.choice || prev.stake !== b.stake)
  })

  const setPick = (m, patch) => {
    setMsg(null)
    setPicks((all) => ({ ...all, [m.id]: { stake: data.rules.stakes[1], ...all[m.id], ...patch } }))
  }

  // 바뀐 예측만 보낸다 (서버 권장, 11-29). 킥오프가 지난 예측까지 다시 보내지 않으니 마감 검사에 걸리지 않는다
  const save = async () => {
    setBusy(true)
    setMsg(null)
    try {
      const payload = Object.fromEntries(
        Object.entries(picks).filter(([id, b]) => {
          const prev = data.myPicks?.[id]
          return b.choice && (!prev || prev.choice !== b.choice || prev.stake !== b.stake)
        }),
      )
      await api.savePicks(payload)
      setMsg({ ok: true, text: '예측을 저장했어요. 킥오프 전까지 바꿀 수 있어요' })
      await refresh()
    } catch (e) {
      if (e.status === 409 && /^match \S+: closed$/.test(e.detail ?? '')) {
        // 서버는 경기 상태·배수를 최대 10초 늦게 보여 줄 수 있다 → 다시 읽어서 마감된 경기를 보여 준다
        setMsg({ ok: false, text: '그사이 마감된 경기가 있어요. 화면을 새로 불러왔으니 다시 확인해 주세요' })
        reload()
      } else {
        setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족해요' : errorMessage(e) })
      }
    } finally {
      setBusy(false)
    }
  }

  const saveSeason = async () => {
    setMsg(null)
    try {
      await api.saveSeasonPick(season.teamId, season.stake)
      setMsg({ ok: true, text: '시즌 특별 예측을 저장했어요' })
      await refresh()
    } catch (e) {
      if (e.detail === 'season pick: closed') {
        setMsg({ ok: false, text: '시즌 특별 예측이 마감됐어요' })
        reload()
      } else {
        setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족해요' : errorMessage(e) })
      }
    }
  }

  // 시즌 예측 마감 (서버가 주는 seasonDeadline, 지나면 저장이 409)
  const seasonClosed = data.seasonDeadline ? new Date(data.seasonDeadline).getTime() <= now : false
  const seasonOpt = data.seasonOptions.find((o) => o.teamId === season.teamId)

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">{MODEL_NAME}를 이겨라</h1>
          <p className="page-sub">결과를 고르고 참여 포인트를 정해 보세요. 맞히면 참여 포인트 × 보상 배수를 받아요</p>
        </div>
        {user && (
          <div className={styles.sums}>
            <div><span>보유 포인트</span><strong className={styles.gold}>{fmtP(balance)}</strong></div>
            <div><span>이번 참여 포인트</span><strong>{fmtP(sums.stake)}</strong></div>
            <div><span>모두 맞히면</span><strong className={styles.accent}>{fmtP(sums.win)}</strong></div>
          </div>
        )}
      </div>
      {!user && <LoginGate>닉네임만 정하면 시작 보상 1,000P로 예측 게임을 할 수 있어요</LoginGate>}

      <div className="split">
        <div className={styles.col}>
          <section className={`panel ${styles.seasonBox}`} aria-labelledby="season-title">
            <div className="panel-head">
              <h2 className="panel-title" id="season-title">시즌 특별 예측 · 26/27 우승팀은?</h2>
              <span className="small muted">시즌이 끝나면 참여 포인트 × 보상 배수를 받아요</span>
            </div>
            {data.seasonPick && (
              <p className={styles.current}>
                지금 예측: <strong>{data.seasonPick.name}</strong> {fmtP(data.seasonPick.stake)} (보상 {fmtX(data.seasonPick.multiplier)})
              </p>
            )}
            {data.seasonOptions.length === 0 && <p className="note">시즌 시뮬레이션이 준비되면 열려요</p>}
            {data.seasonDeadline && (
              <p className="small muted">
                {seasonClosed ? '시즌 특별 예측은 마감됐어요' : `${formatShortDateTime(data.seasonDeadline)}까지 예측하거나 바꿀 수 있어요`}
              </p>
            )}
            <SeasonOptions options={data.seasonOptions} value={season.teamId} onPick={(teamId) => setSeason((s) => ({ ...s, teamId }))} disabled={!user || seasonClosed} />
            <div className={styles.stakeRow}>
              <StakePicker stakes={data.rules.seasonStakes} value={season.stake} onPick={(stake) => setSeason((s) => ({ ...s, stake }))} disabled={!user || seasonClosed} />
              <PayoutLine stake={season.teamId !== null ? season.stake : 0} multiplier={seasonOpt?.multiplier} />
            </div>
            <div className={styles.saveRow}>
              <SimLink />
              <button type="button" className="btn btn-sm" disabled={!user || season.teamId === null || seasonClosed} onClick={saveSeason}>
                {seasonClosed ? '마감' : '시즌 예측 저장'}
              </button>
            </div>
          </section>

          <h2 className={styles.h2}>{data.round.matchday}라운드 주요 매치 예측</h2>
          {matches.length === 0 && <StateMessage>이번 라운드에 예측할 경기가 아직 없어요</StateMessage>}
          {matches.map((m) => {
            const open = isOpen(m) && new Date(m.kickoffAt).getTime() > now
            const model = topOutcome(m.prediction)
            const b = picks[m.id] ?? {}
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
                    <button key={c} type="button" className={styles.opt} aria-pressed={b.choice === c} disabled={!open || !user} onClick={() => setPick(m, { choice: c })}>
                      <strong>{label}</strong>
                      <span>
                        모델 {fmtPct(probOf(m.prediction, c))} · 보상 <b>{fmtX(m.multiplier[KEY[c]])}</b>
                      </span>
                      {model === c && <em className={styles.modelPick}>모델의 예측</em>}
                    </button>
                  ))}
                </div>
                <div className={styles.stakeRow}>
                  <StakePicker stakes={data.rules.stakes} value={b.stake ?? data.rules.stakes[1]} onPick={(stake) => setPick(m, { stake })} disabled={!open || !user} />
                  <PayoutLine stake={b.choice ? b.stake : 0} multiplier={b.choice ? m.multiplier[KEY[b.choice]] : null} />
                </div>
              </section>
            )
          })}
          {over && <p className={styles.errBox} role="alert">보유 포인트보다 많이 쓸 수 없어요. 참여 포인트를 줄여 주세요</p>}
          <div className={styles.saveRow}>
            {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
            <button type="button" className="btn btn-primary" disabled={!user || busy || !changed || over} onClick={save}>
              {sums.stake ? `${fmtP(sums.stake)}로 예측 저장하기` : '예측 저장하기'}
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
