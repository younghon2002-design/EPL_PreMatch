import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { isOpen } from '../../lib/rounds.js'
import { fmtP, fmtX, payout } from '../../lib/points.js'
import { formatKstTime, formatShortDate, formatShortDateTime, timeLeft } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import { MODEL_NAME } from '../../lib/model.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import TeamBadge from '../../components/common/TeamBadge.jsx'
import { SeasonOptions, StakeChips } from './GameParts.jsx'
import styles from './Game.module.css'

const KEY = { HOME: 'home', DRAW: 'draw', AWAY: 'away' }
const CHOICES = [['HOME', '승'], ['DRAW', '무'], ['AWAY', '패']]

// 예측 게임 › 예측 참여 (시안 Game, 11-30): 위는 시즌 우승팀, 아래는 이번 라운드 주요 매치 카드.
// 경기 카드에서는 승·무·패만 고르고, 참여 포인트는 오른쪽 '내 예측' 패널에서 한 번에 정한다 (고른 경기마다 같은 포인트, 경기마다 따로 정산)
function GamePage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.nickname, walletVersion])
  const [picks, setPicks] = useState({}) // matchId → choice (화면에서 고른 것. 저장된 예측은 data.myPicks)
  const [amount, setAmount] = useState(null) // 경기당 참여 포인트 (null = 아직 안 건드림)
  const [season, setSeason] = useState({ teamId: null, stake: 100 })
  const [msg, setMsg] = useState(null)
  const [seasonMsg, setSeasonMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  // 마감 판단에 쓰는 지금 시각: 게임 데이터를 받을 때마다 새로 정한다 (lint react/purity)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!data) return
    setNow(Date.now())
    setPicks(Object.fromEntries(Object.entries(data.myPicks ?? {}).map(([id, b]) => [id, b.choice])))
    setAmount(null)
    setSeason(data.seasonPick ? { teamId: data.seasonPick.teamId, stake: data.seasonPick.stake } : { teamId: null, stake: data.rules.seasonStakes[0] })
  }, [data])

  const matches = useMemo(() => data?.round.matches ?? [], [data])
  const openOf = (m) => isOpen(m) && new Date(m.kickoffAt).getTime() > now

  // 기본 경기당 참여 포인트: 저장된 예측 중 가장 최근 것, 없으면 두 번째 칩(100P)
  const baseAmount = useMemo(() => {
    const saved = Object.values(data?.myPicks ?? {}).sort((a, b) => String(b.at).localeCompare(String(a.at)))[0]
    return saved?.stake ?? data?.rules.stakes[1] ?? 100
  }, [data])
  const stake = amount ?? baseAmount

  // 내 예측 패널: 열린 경기 중 고른 것. 저장된 그대로면 saved, 결과를 바꿨거나(또는 포인트를 바꿨으면) dirty
  const slip = useMemo(() => {
    const rows = []
    for (const m of matches) {
      const choice = picks[m.id]
      if (!choice || !(isOpen(m) && new Date(m.kickoffAt).getTime() > now)) continue
      const saved = data?.myPicks?.[m.id]
      const dirty = !saved || saved.choice !== choice || (amount !== null && saved.stake !== amount)
      const st = dirty ? stake : saved.stake
      const mult = dirty ? m.multiplier[KEY[choice]] : saved.multiplier
      rows.push({ m, choice, saved, dirty, stake: st, mult, win: payout(st, mult), refund: dirty && saved ? saved.stake : 0 })
    }
    return rows
  }, [matches, picks, data, amount, stake, now])

  const asideRef = useRef(null)
  const slipRef = useRef(null)
  const slipY = useFollowSlip(asideRef, slipRef, [slip.length, msg, Boolean(data)])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">예측 게임을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const balance = data.balance ?? 0
  const dirtyRows = slip.filter((r) => r.dirty)
  const total = slip.reduce((s, r) => s + r.stake, 0)
  const win = slip.reduce((s, r) => s + r.win, 0)
  const spend = dirtyRows.reduce((s, r) => s + r.stake - r.refund, 0)
  const over = user && spend > balance

  const choose = (m, c) => {
    setMsg(null)
    setPicks((all) => {
      const saved = data.myPicks?.[m.id]
      // 같은 걸 다시 누르면 빼기. 이미 저장한 예측은 뺄 수 없다 (서버에 취소가 없음) → 그대로 둔다
      if (all[m.id] === c) return saved ? all : { ...all, [m.id]: undefined }
      return { ...all, [m.id]: c }
    })
  }
  // 패널의 ×: 새로 담은 건 빼고, 저장된 예측을 바꾼 건 저장된 결과로 되돌린다
  const unpick = (r) => {
    setMsg(null)
    setPicks((all) => ({ ...all, [r.m.id]: r.saved ? r.saved.choice : undefined }))
  }

  // 바뀐 예측만 보낸다 (서버 권장, 11-29). 킥오프가 지난 예측까지 다시 보내지 않으니 마감 검사에 걸리지 않는다
  const save = async () => {
    setBusy(true)
    setMsg(null)
    try {
      await api.savePicks(Object.fromEntries(dirtyRows.map((r) => [r.m.id, { choice: r.choice, stake: r.stake }])))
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
    setSeasonMsg(null)
    try {
      await api.saveSeasonPick(season.teamId, season.stake)
      setSeasonMsg({ ok: true, text: '시즌 특별 예측을 저장했어요' })
      await refresh()
    } catch (e) {
      if (e.detail === 'season pick: closed') {
        setSeasonMsg({ ok: false, text: '시즌 특별 예측이 마감됐어요' })
        reload()
      } else {
        setSeasonMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족해요' : errorMessage(e) })
      }
    }
  }

  // 시즌 예측 마감 (서버가 주는 seasonDeadline, 지나면 저장이 409)
  const seasonClosed = data.seasonDeadline ? new Date(data.seasonDeadline).getTime() <= now : false
  const seasonOpt = data.seasonOptions.find((o) => o.teamId === season.teamId)
  const seasonSame = data.seasonPick && data.seasonPick.teamId === season.teamId && data.seasonPick.stake === season.stake
  const seasonName = seasonOpt ? (seasonOpt.team ? shortName(seasonOpt.team) : seasonOpt.label) : null

  return (
    <div className="page">
      {!user && <LoginGate>닉네임만 정하면 시작 보상 1,000P로 예측 게임을 할 수 있어요</LoginGate>}

      <div className={styles.layout}>
        <div className={styles.col}>
          <section className={styles.seasonCard} aria-labelledby="season-title">
            <div className={styles.seasonHead}>
              <div className={styles.seasonTitleBox}>
                <div className={styles.tags}>
                  <span className={styles.tagAccent}>시즌 특별 예측</span>
                  {data.seasonDeadline && (
                    <span className={styles.tag}>{seasonClosed ? '마감됐어요' : `마감 ${formatShortDateTime(data.seasonDeadline)}`}</span>
                  )}
                </div>
                <h2 className={styles.seasonTitle} id="season-title">26/27 우승팀은?</h2>
              </div>
              <Link to="/simulation" className={styles.simBtn}>시즌 시뮬레이션 보기 ›</Link>
            </div>
            {data.seasonPick && (
              <p className={styles.current}>
                지금 예측: <strong>{data.seasonPick.name}</strong> {fmtP(data.seasonPick.stake)} (보상 {fmtX(data.seasonPick.multiplier)})
              </p>
            )}
            {data.seasonOptions.length === 0 ? (
              <p className="note">시즌 시뮬레이션이 준비되면 열려요</p>
            ) : (
              <SeasonOptions options={data.seasonOptions} value={season.teamId} onPick={(teamId) => { setSeasonMsg(null); setSeason((s) => ({ ...s, teamId: s.teamId === teamId && !data.seasonPick ? null : teamId })) }} disabled={!user || seasonClosed} />
            )}
            <div className={styles.stakeBox}>
              <span className={styles.stakeHint}>팀을 눌러 고르고 참여 포인트를 정하세요</span>
              <StakeChips stakes={data.rules.seasonStakes} value={season.stake} onPick={(s) => { setSeasonMsg(null); setSeason((x) => ({ ...x, stake: s })) }} disabled={!user || seasonClosed} />
              <strong className={seasonOpt ? styles.seasonResult : styles.seasonResultMuted}>
                {seasonOpt ? `${seasonName}에 ${fmtP(season.stake)} → 맞히면 ${fmtP(payout(season.stake, seasonOpt.multiplier))}` : '아직 고르지 않았어요'}
              </strong>
              <button type="button" className="btn btn-sm" disabled={!user || !seasonOpt || seasonClosed || seasonSame} onClick={saveSeason}>
                {seasonClosed ? '마감' : '시즌 예측 저장'}
              </button>
            </div>
            {seasonMsg && <p className={seasonMsg.ok ? styles.ok : styles.err} role="status">{seasonMsg.text}</p>}
            <p className={styles.footnote}>확률은 {MODEL_NAME}가 남은 경기를 시뮬레이션한 우승 확률이에요 · 라운드마다 갱신 · 보상 배수는 고른 시점 값으로 고정</p>
          </section>

          <p className={styles.hint}>승·무·패를 누르면 오른쪽 내 예측에 담겨요 · 킥오프 전까지 바꿀 수 있어요</p>
          <div className={styles.roundBand}>
            <h2 className={styles.roundTag}>{data.round.matchday}라운드 주요 매치</h2>
            <span className="small muted">{matches.length}경기</span>
          </div>
          {matches.length === 0 && <StateMessage>이번 라운드에 예측할 경기가 아직 없어요</StateMessage>}
          <div className={styles.cards}>
            {matches.map((m) => {
              const open = openOf(m)
              const choice = picks[m.id]
              const saved = data.myPicks?.[m.id]
              const row = slip.find((r) => r.m.id === m.id)
              return (
                <article key={m.id} className={styles.card} data-picked={Boolean(choice) || undefined} aria-label={`${m.home.nameKo} vs ${m.away.nameKo}`}>
                  <div className={styles.cardTop}>
                    <span>{formatShortDate(m.kickoffAt)}</span>
                    <span className={styles.left}>{open ? timeLeft(m.kickoffAt, now) : '마감'}</span>
                  </div>
                  <div className={styles.teams}>
                    <span className={styles.side}>
                      <TeamBadge team={m.home} size={22} />
                      <strong>{shortName(m.home)}</strong>
                    </span>
                    <span className={styles.kick}>{formatKstTime(m.kickoffAt)}</span>
                    <span className={`${styles.side} ${styles.sideAway}`}>
                      <strong>{shortName(m.away)}</strong>
                      <TeamBadge team={m.away} size={22} />
                    </span>
                  </div>
                  <div className={styles.opts} role="group" aria-label="결과 고르기">
                    {CHOICES.map(([c, label]) => {
                      const mult = m.multiplier?.[KEY[c]]
                      const full = c === 'HOME' ? `${m.home.nameKo} 승` : c === 'AWAY' ? `${m.away.nameKo} 승` : '무승부'
                      return (
                        <button
                          key={c}
                          type="button"
                          className={styles.opt}
                          aria-pressed={choice === c}
                          aria-label={`${full} · 보상 ${mult ? mult.toFixed(2) + '배' : '없음'}`}
                          disabled={!open || !user || !mult}
                          onClick={() => choose(m, c)}
                        >
                          <strong>{label}</strong>
                          <span>{mult ? mult.toFixed(2) : '—'}</span>
                          {choice === c && <i className={styles.tick} aria-hidden="true">✓</i>}
                        </button>
                      )
                    })}
                  </div>
                  <div className={styles.cardFoot}>
                    <span className={styles.cardNote}>
                      {row?.dirty ? '내 예측에 담김 · 저장해야 확정돼요' : saved ? `저장됨 · ${fmtP(saved.stake)}` : ''}
                    </span>
                    <Link to={`/matches/${m.id}`} className={styles.detail}>상세 ›</Link>
                  </div>
                </article>
              )
            })}
          </div>
        </div>

        <aside className={styles.aside} ref={asideRef}>
          <section className={styles.slip} ref={slipRef} style={{ transform: `translateY(${slipY}px)` }} aria-labelledby="slip-title">
            <div className={styles.slipHead}>
              <h2 id="slip-title">내 예측</h2>
              <span className="small muted">{slip.length ? `${slip.length}경기 담음` : '비어 있어요'}</span>
            </div>
            {slip.length === 0 && <p className={styles.slipEmpty}>경기에서 승·무·패를 고르면 여기에 담겨요</p>}
            {slip.length > 0 && (
              <ul className={styles.slipList}>
                {slip.map((r) => {
                  const pick = r.choice === 'HOME' ? `${shortName(r.m.home)} 승` : r.choice === 'AWAY' ? `${shortName(r.m.away)} 승` : '무승부'
                  return (
                    <li key={r.m.id}>
                      <span className={styles.slipText}>
                        <span className={styles.slipMatch}>{shortName(r.m.home)} vs {shortName(r.m.away)}</span>
                        <span>
                          <strong>{pick}</strong> <b>{fmtX(r.mult)}</b>
                          {!r.dirty && <em> · 저장됨 {fmtP(r.stake)}</em>}
                        </span>
                      </span>
                      {r.dirty && (
                        <button type="button" className={styles.remove} aria-label={`${shortName(r.m.home)} vs ${shortName(r.m.away)} ${r.saved ? '저장된 예측으로 되돌리기' : '예측 빼기'}`} onClick={() => unpick(r)}>
                          ×
                        </button>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
            <div className={styles.slipBody}>
              <div className={styles.slipLine}>
                <span>경기당 참여 포인트</span>
                <strong>{fmtP(stake)}</strong>
              </div>
              <StakeChips stakes={data.rules.stakes} value={stake} onPick={(a) => { setMsg(null); setAmount(a) }} disabled={!user} label="경기당 참여 포인트" />
              <div className={styles.slipLine}><span>총 참여 포인트</span><strong>{fmtP(total)}</strong></div>
              <div className={styles.slipLine}><span>모두 맞히면</span><strong className={styles.accent}>{fmtP(win)}</strong></div>
              {user && <div className={`${styles.slipLine} ${styles.slipBalance}`}><span>보유 포인트</span><span>{fmtP(balance)}</span></div>}
              {over && <p className={styles.errBox} role="alert">보유 포인트보다 많이 쓸 수 없어요. 참여 포인트를 줄여 주세요</p>}
              {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
              <p className={styles.slipNote}>고른 경기마다 같은 포인트를 걸고, 경기마다 따로 계산해요. 한 경기만 맞혀도 그 경기 보상은 받아요</p>
            </div>
            <button type="button" className={styles.saveBtn} disabled={!user || busy || dirtyRows.length === 0 || over} onClick={save}>
              {dirtyRows.length ? `${dirtyRows.length}경기 예측 저장하기` : '예측 저장하기'}
            </button>
          </section>
        </aside>
      </div>
    </div>
  )
}

/**
 * 내 예측 패널 위치: 처음엔 오른쪽 맨 위, 오른쪽 칸이 화면 위로 지나가면 화면 아래쪽으로 부드럽게 내려와 따라온다 (11-30 시안).
 * 한 줄 배치(960px 이하)에서는 따라오지 않는다
 */
function useFollowSlip(asideRef, slipRef, deps) {
  const [y, setY] = useState(0)
  useLayoutEffect(() => {
    const update = () => {
      const aside = asideRef.current
      const slip = slipRef.current
      if (!aside || !slip) return
      if (window.matchMedia('(max-width: 960px)').matches) {
        setY(0)
        return
      }
      const r = aside.getBoundingClientRect()
      const h = slip.offsetHeight
      let next = 0
      if (r.top < 16) next = Math.max(0, Math.min(window.innerHeight - h - 16 - r.top, r.height - h))
      setY(Math.round(next))
    }
    update()
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', update)
    return () => {
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return y
}

export default GamePage
