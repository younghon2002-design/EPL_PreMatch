import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { isOpen } from '../../lib/rounds.js'
import { DEFAULT_STAKE, MATCH_STAKE_STEP, MAX_MATCH_STAKE, MIN_MATCH_STAKE, comboMultiplierOf, fmtP, fmtX, payout } from '../../lib/points.js'
import { formatKstTime, formatShortDate, formatShortDateTime, timeLeft } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import TeamBadge from '../../components/common/TeamBadge.jsx'
import { SeasonOptions } from './GameParts.jsx'
import styles from './Game.module.css'

const KEY = { HOME: 'home', DRAW: 'draw', AWAY: 'away' }
const CHOICES = [['HOME', '승'], ['DRAW', '무'], ['AWAY', '패']]

// 예측 게임 › 예측 참여 (시안 Game, 11-30): 위는 시즌 우승팀, 아래는 이번 라운드 주요 매치 카드.
// 경기 카드에서는 승·무·패만 고르고, 참여 포인트는 오른쪽 '내 예측' 패널에서 직접 입력한다 (12-09: 예측당 참여 포인트, 10P 단위 10~50,000P.
// 새로 고르거나 결과를 바꾼 예측마다 같은 포인트, 예측마다 따로 정산. 이미 저장한 예측은 포인트를 바꿔도 그대로 둔다:
// 다시 저장하면 지금 배수로 바뀌기 때문, 12-01 리뷰 M1). 시즌 우승팀도 고르면 패널에 담기고 같은 예측당 참여 포인트로 함께 저장한다.
// 12-19 조합(폴더): 새로 담은 경기가 2개 이상이면 하나의 조합으로 저장한다. 참여 포인트는 한 번, 배수는 곱, 모두 맞혀야 받는다.
// 조합으로 저장한 경기는 바꿀 수 없다(서버 409 match N: in combo). 저장된 예측의 결과를 바꾸는 것은 예전처럼 따로 저장한다
function GamePage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.nickname, walletVersion])
  const [picks, setPicks] = useState({}) // matchId → choice (화면에서 고른 것. 저장된 예측은 data.myPicks)
  // 예측당 참여 포인트 입력칸 글자 (null = 아직 안 건드림 → 기본값). 비워 둘 수 있고, 규칙에 안 맞으면 저장을 막는다 (12-09)
  const [amountText, setAmountText] = useState(null)
  const [seasonTeam, setSeasonTeam] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  // 마감 판단에 쓰는 지금 시각: 게임 데이터를 받을 때마다 새로 정한다 (lint react/purity)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!data) return
    setNow(Date.now())
    setPicks(Object.fromEntries(Object.entries(data.myPicks ?? {}).map(([id, b]) => [id, b.choice])))
    setAmountText(null)
    setSeasonTeam(data.seasonPick?.teamId ?? null)
  }, [data])

  const matches = useMemo(() => data?.round.matches ?? [], [data])
  const openOf = (m) => isOpen(m) && new Date(m.kickoffAt).getTime() > now

  // 기본 예측당 참여 포인트: 저장된 예측 중 가장 최근 것, 없으면 서버 기본값(없으면 100P)
  const baseAmount = useMemo(() => {
    const saved = Object.values(data?.myPicks ?? {}).sort((a, b) => String(b.at).localeCompare(String(a.at)))[0]
    return saved?.stake ?? data?.rules.defaultStake ?? DEFAULT_STAKE
  }, [data])
  const stake = amountText === null ? baseAmount : /^\d+$/.test(amountText) ? Number(amountText) : 0

  // 내 예측 패널: 열린 경기 중 고른 것. 저장된 그대로면 saved, 새로 골랐거나 결과를 바꿨으면 dirty.
  // 경기당 포인트를 바꿔도 저장된 예측은 dirty가 되지 않는다 (저장 때 고정한 배수를 지킨다, 12-01 리뷰 M1)
  const slip = useMemo(() => {
    const rows = []
    for (const m of matches) {
      const choice = picks[m.id]
      if (!choice || !(isOpen(m) && new Date(m.kickoffAt).getTime() > now)) continue
      const saved = data?.myPicks?.[m.id]
      const dirty = !saved || saved.choice !== choice
      const st = dirty ? stake : saved.stake
      const mult = dirty ? m.multiplier[KEY[choice]] : saved.multiplier
      rows.push({ m, choice, saved, dirty, stake: st, mult, win: payout(st, mult), refund: dirty && saved ? saved.stake : 0 })
    }
    return rows
  }, [matches, picks, data, stake, now])

  const asideRef = useRef(null)
  const slipRef = useRef(null)
  const slipY = useFollowSlip(asideRef, slipRef, [slip.length, msg, Boolean(data), seasonTeam])
  const slipSeen = useInView(slipRef, Boolean(data))

  if (loading && !data) return <div className="page"><StateMessage kind="loading">예측 게임을 불러오는 중입니다</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const balance = data.balance ?? 0
  // 예측당 참여 포인트 범위는 서버 규칙을 따른다 (지금 서버 10~500P, 12-09 시안 10~50,000P)
  const rules = data.rules
  const range = { min: rules.minStake ?? MIN_MATCH_STAKE, max: rules.maxStake ?? MAX_MATCH_STAKE, step: rules.stakeStep ?? MATCH_STAKE_STEP }
  const inRange = (n, r) => Number.isInteger(n) && n >= r.min && n <= r.max && n % r.step === 0
  const stakeOk = inRange(stake, range)
  const typeAmount = (e) => {
    setMsg(null)
    setAmountText(e.target.value.replace(/[^0-9]/g, '').slice(0, String(range.max).length))
  }
  const dirtyRows = slip.filter((r) => r.dirty)
  // 저장된 예측의 결과만 바꾼 것(따로 저장)과 새로 담은 것(2개 이상이면 조합)
  const changedRows = dirtyRows.filter((r) => r.saved)
  const newRows = dirtyRows.filter((r) => !r.saved)
  const newCombo = newRows.length >= 2
  const newComboMult = newCombo ? comboMultiplierOf(newRows.map((r) => r.mult)) : 0
  // 이미 저장된 조합: 조합마다 한 번씩 (참여 포인트·보상이 조합 단위). 다른 경기가 틀려 끝난 조합은 합계에서 뺀다
  const isComboLeg = (r) => !r.dirty && r.saved?.combo
  const savedCombos = [...new Map(slip.filter((r) => isComboLeg(r) && r.saved.comboStatus === 'pending').map((r) => [r.saved.combo, r.saved])).values()]
  const singleRows = slip.filter((r) => !isComboLeg(r) && !(newCombo && !r.saved))

  // 시즌 우승팀 (패널 맨 위 한 줄). 마감 뒤에는 담지 않는다
  const seasonClosed = data.seasonDeadline ? new Date(data.seasonDeadline).getTime() <= now : false
  const seasonOpt = !seasonClosed ? data.seasonOptions.find((o) => o.teamId === seasonTeam) : null
  const seasonSaved = data.seasonPick
  // 시즌 예측도 예측당 참여 포인트를 쓴다. 저장한 팀 그대로면 저장한 포인트·배수를 지킨다 (경기 예측과 같은 M1 원칙)
  const seasonDirty = Boolean(seasonOpt) && !(seasonSaved && seasonSaved.teamId === seasonTeam)
  const seasonStake = seasonDirty ? stake : seasonSaved?.stake ?? stake
  // 시즌 참여 포인트를 범위로 받는 서버(seasonStakeStep)면 같은 범위, 아니면 서버의 고정 값 목록(seasonStakes) 중 하나여야 한다
  const seasonList = rules.seasonStakeStep ? null : rules.seasonStakes ?? null
  const seasonStakeOk = seasonList ? seasonList.includes(seasonStake) : inRange(seasonStake, {
    min: rules.seasonMinStake ?? range.min, max: rules.seasonMaxStake ?? range.max, step: rules.seasonStakeStep ?? range.step,
  })
  const seasonMult = seasonOpt ? (seasonDirty ? seasonOpt.multiplier : seasonSaved.multiplier) : 0
  const seasonName = seasonOpt ? (seasonOpt.team ? shortName(seasonOpt.team) : seasonOpt.label) : null

  const count = slip.length + (seasonOpt ? 1 : 0)
  const changes = dirtyRows.length + (seasonDirty ? 1 : 0)
  const total = singleRows.reduce((s, r) => s + r.stake, 0) + savedCombos.reduce((s, c) => s + c.stake, 0)
    + (newCombo ? stake : 0) + (seasonOpt ? seasonStake : 0)
  const win = singleRows.reduce((s, r) => s + r.win, 0) + savedCombos.reduce((s, c) => s + payout(c.stake, c.comboMultiplier), 0)
    + (newCombo ? payout(stake, newComboMult) : 0) + (seasonOpt ? payout(seasonStake, seasonMult) : 0)
  const spend = changedRows.reduce((s, r) => s + r.stake - r.refund, 0) + (newCombo ? stake : newRows.reduce((s, r) => s + r.stake, 0))
    + (seasonDirty ? seasonStake - (seasonSaved?.stake ?? 0) : 0)
  const over = user && spend > balance
  // 새로 저장할 예측이 있는데 포인트가 규칙에 안 맞으면 저장을 막고 빨간 안내를 띄운다
  const badAmount = (dirtyRows.length > 0 || seasonDirty) && !stakeOk
  const badSeason = seasonDirty && stakeOk && !seasonStakeOk
  const blocked = over || badAmount || badSeason

  const choose = (m, c) => {
    setMsg(null)
    setPicks((all) => {
      const saved = data.myPicks?.[m.id]
      // 조합으로 저장한 경기는 바꿀 수 없다
      if (saved?.combo) return all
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

  // 바뀐 예측만 보낸다 (서버 권장, 11-29). 킥오프가 지난 예측까지 다시 보내지 않으니 마감 검사에 걸리지 않는다.
  // 시즌 우승팀이 바뀌었으면 이어서 따로 저장한다 (API가 다름)
  const save = async () => {
    setBusy(true)
    setMsg(null)
    let picksSaved = false
    const body = (rows) => Object.fromEntries(rows.map((r) => [r.m.id, { choice: r.choice, stake: r.stake }]))
    try {
      // 저장된 예측의 결과 변경은 따로, 새로 담은 것은 2개 이상이면 조합으로 (API를 두 번 부른다)
      if (changedRows.length) {
        await api.savePicks(body(changedRows))
        picksSaved = true
      }
      if (newRows.length) {
        await api.savePicks(body(newRows), newCombo)
        picksSaved = true
      }
      if (seasonDirty) await api.saveSeasonPick(seasonTeam, seasonStake)
      setMsg({ ok: true, text: newCombo ? '예측을 저장했습니다. 조합으로 저장한 경기는 바꿀 수 없습니다' : '예측을 저장했습니다. 경기는 킥오프 전까지 바꿀 수 있습니다' })
      await refresh()
    } catch (e) {
      if (e.detail === 'combo: only new picks' || /^match \S+: in combo$/.test(e.detail ?? '')) {
        setMsg({ ok: false, text: '조합으로 저장한 경기는 바꿀 수 없습니다. 화면을 새로 불러왔으니 다시 확인해 주세요' })
        reload()
      } else if (picksSaved) {
        // 앞의 저장은 됐고 뒤가 실패 (API가 따로라서): 저장된 상태·보유 포인트를 다시 읽는다 (12-01 리뷰 M2)
        const why = e.detail === 'season pick: closed' ? '시즌 특별 예측이 마감됐습니다' : e.detail?.startsWith('balance') ? '보유 포인트가 부족합니다' : errorMessage(e)
        setMsg({ ok: false, text: `일부 예측만 저장했습니다 (${why}). 저장된 예측을 다시 확인해 주세요` })
        await refresh()
      } else if (e.status === 409 && /^match \S+: closed$/.test(e.detail ?? '')) {
        // 서버는 경기 상태·배수를 최대 10초 늦게 보여 줄 수 있다 → 다시 읽어서 마감된 경기를 보여 준다
        setMsg({ ok: false, text: '그사이 마감된 경기가 있습니다. 화면을 새로 불러왔으니 다시 확인해 주세요' })
        reload()
      } else if (e.detail === 'season pick: closed') {
        setMsg({ ok: false, text: '시즌 특별 예측이 마감됐습니다' })
        reload()
      } else {
        setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '보유 포인트가 부족합니다' : errorMessage(e) })
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      {!user && <LoginGate>닉네임만 정하면 시작 보상 1,000P로 예측 게임을 할 수 있습니다</LoginGate>}

      <div className={styles.layout}>
        <div className={styles.col}>
          <section className={styles.seasonCard} aria-labelledby="season-title">
            <div className={styles.seasonHead}>
              <div className={styles.seasonTitleBox}>
                <div className={styles.tags}>
                  <span className={styles.tagAccent}>시즌 특별 예측</span>
                  {data.seasonDeadline && (
                    <span className={styles.tag}>{seasonClosed ? '마감됐습니다' : `마감 ${formatShortDateTime(data.seasonDeadline)}`}</span>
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
              <p className="note">시즌 시뮬레이션이 준비되면 열립니다</p>
            ) : (
              <SeasonOptions options={data.seasonOptions} value={seasonTeam} onPick={(teamId) => { setMsg(null); setSeasonTeam((t) => (t === teamId && !data.seasonPick ? null : teamId)) }} disabled={!user || seasonClosed} />
            )}
          </section>

          <div className={styles.roundBand}>
            <h2 className={styles.roundTag}>{data.round.matchday}라운드 주요 매치</h2>
            <span className="small sub">{matches.length}경기</span>
          </div>
          {matches.length === 0 && <StateMessage>이번 라운드에 예측할 경기가 아직 없습니다</StateMessage>}
          <div className={styles.cards}>
            {matches.map((m) => {
              const open = openOf(m)
              const choice = picks[m.id]
              const saved = data.myPicks?.[m.id]
              const row = slip.find((r) => r.m.id === m.id)
              return (
                <article key={m.id} className={`${styles.card} fx-card`} data-picked={Boolean(choice) || undefined} aria-label={`${m.home.nameKo} vs ${m.away.nameKo}`}>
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
                          disabled={!open || !user || !mult || Boolean(saved?.combo)}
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
                      {row?.dirty ? '내 예측에 담김 · 저장해야 확정됩니다' : saved?.combo ? `조합으로 저장됨 · ${fmtX(saved.comboMultiplier)}` : saved ? `저장됨 · ${fmtP(saved.stake)}` : ''}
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
              <span className={styles.slipMeta}>
                <span className="small sub">{count ? `${count}개 담음` : '비어 있습니다'}</span>
                <Link to="/game/me" className={styles.allLink}>전체 기록 ›</Link>
              </span>
            </div>
            {count === 0 && <p className={styles.slipEmpty}>시즌 우승팀이나 경기의 승·무·패를 고르면 여기에 담깁니다</p>}
            {count > 0 && (
              <ul className={styles.slipList}>
                {seasonOpt && (
                  <li className={styles.seasonItem}>
                    <span className={styles.slipText}>
                      <span className={styles.slipMatch}>시즌 우승 예측</span>
                      <span>
                        <strong>{seasonName} 우승</strong> <b>{fmtX(seasonMult)}</b>
                        {!seasonDirty && <em> · 저장됨 {fmtP(seasonStake)}</em>}
                      </span>
                    </span>
                    {seasonDirty && (
                      <button
                        type="button"
                        className={styles.remove}
                        aria-label={seasonSaved ? '저장된 시즌 예측으로 되돌리기' : '시즌 예측 빼기'}
                        onClick={() => { setMsg(null); setSeasonTeam(seasonSaved?.teamId ?? null) }}
                      >
                        ×
                      </button>
                    )}
                  </li>
                )}
                {slip.map((r) => {
                  const pick = r.choice === 'HOME' ? `${shortName(r.m.home)} 승` : r.choice === 'AWAY' ? `${shortName(r.m.away)} 승` : '무승부'
                  return (
                    <li key={r.m.id}>
                      <span className={styles.slipText}>
                        <span className={styles.slipMatch}>{shortName(r.m.home)} vs {shortName(r.m.away)}</span>
                        <span>
                          <strong>{pick}</strong> <b>{fmtX(r.mult)}</b>
                          {!r.dirty && (r.saved?.combo ? <em> · 조합 {fmtX(r.saved.comboMultiplier)}</em> : <em> · 저장됨 {fmtP(r.stake)}</em>)}
                          {r.dirty && !r.saved && newCombo && <em> · 조합</em>}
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
                <label htmlFor="slip-amount">{newCombo ? '조합 참여 포인트' : '예측당 참여 포인트'}</label>
                <span className={styles.amountBox}>
                  <input
                    id="slip-amount"
                    className={styles.amount}
                    type="text"
                    inputMode="numeric"
                    autoComplete="off"
                    value={amountText ?? String(baseAmount)}
                    onChange={typeAmount}
                    onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
                    disabled={!user}
                    aria-describedby={badAmount || badSeason ? 'slip-amount-hint' : undefined}
                    aria-invalid={badAmount || undefined}
                  />
                  P
                </span>
              </div>
              {badAmount && (
                <span id="slip-amount-hint" className={styles.amountBad} role="alert">
                  {range.step}P 단위로 {range.min.toLocaleString()}~{range.max.toLocaleString()}P를 넣어 주세요
                </span>
              )}
              {badSeason && (
                <span id="slip-amount-hint" className={styles.amountBad} role="alert">
                  시즌 예측은 {seasonList.map((n) => `${n.toLocaleString()}P`).join(' · ')} 중 하나로만 걸 수 있습니다
                </span>
              )}
              {newCombo && <div className={styles.slipLine}><span>조합 배수 ({newRows.length}경기)</span><strong>{fmtX(newComboMult)}</strong></div>}
              <div className={styles.slipLine}><span>총 참여 포인트</span><strong>{fmtP(total)}</strong></div>
              <div className={styles.slipLine}><span>모두 맞히면</span><strong className={styles.accent}>{fmtP(win)}</strong></div>
              {user && <div className={`${styles.slipLine} ${styles.slipBalance}`}><span>보유 포인트</span><span>{fmtP(balance)}</span></div>}
              {over && <p className={styles.errBox} role="alert">보유 포인트보다 많이 쓸 수 없습니다. 참여 포인트를 줄여 주세요</p>}
              {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
              <p className={styles.slipNote}>새로 2경기 이상 담으면 하나의 조합으로 저장됩니다. 참여 포인트는 한 번만 걸고 배수는 곱해지며, 모두 맞혀야 받습니다. 조합으로 저장한 경기는 바꿀 수 없습니다</p>
            </div>
            <button type="button" className={styles.saveBtn} disabled={!user || busy || changes === 0 || blocked} onClick={save}>
              {!changes ? '예측 저장하기' : newCombo ? `조합(${newRows.length}경기)${changes > newRows.length ? ` 외 ${changes - newRows.length}개` : ''} 저장하기` : `${changes}개 예측 저장하기`}
            </button>
          </section>
        </aside>
      </div>

      {/* 좁은 화면에서는 내 예측 패널이 맨 아래라 저장 없이 떠나기 쉽다 → 저장 안 한 게 있으면 아래에 띄운다 (12-01 리뷰 M4) */}
      {user && changes > 0 && !slipSeen && (
        <div className={styles.saveBar} role="region" aria-label="저장하지 않은 예측">
          <button type="button" className={styles.saveBarText} onClick={() => slipRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })}>
            저장하지 않은 예측 <strong>{changes}개</strong> ›
          </button>
          <button
            type="button"
            className={styles.saveBarBtn}
            disabled={busy || blocked}
            onClick={() => { slipRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); save() }}
          >
            저장하기
          </button>
        </div>
      )}
    </div>
  )
}

/** 요소가 화면에 보이는지 (저장 바를 숨길 때). 넓은 화면(961px 이상)에서는 패널이 늘 따라오니 '보임'으로 친다 */
function useInView(ref, ready) {
  const [seen, setSeen] = useState(true)
  useEffect(() => {
    const el = ref.current
    if (!ready || !el || typeof IntersectionObserver === 'undefined') return undefined
    const wide = window.matchMedia('(min-width: 961px)')
    let visible = true
    const apply = () => setSeen(wide.matches || visible)
    const io = new IntersectionObserver(([en]) => { visible = en.isIntersecting; apply() }, { threshold: 0.15 })
    io.observe(el)
    wide.addEventListener('change', apply)
    return () => {
      io.disconnect()
      wide.removeEventListener('change', apply)
    }
  }, [ref, ready])
  return seen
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
