import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { POS_KO, normalizePlayer } from '../lib/players.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import styles from './BestXiPage.module.css'

const LINES = ['GKP', 'DEF', 'MID', 'FWD']
const POS_TABS = [['', '전체'], ['gkp', '골키퍼'], ['def', '수비수'], ['mid', '미드필더'], ['fwd', '공격수']]
const STAR = 'M12 2.5 L14.9 8.6 L21.5 9.3 L16.5 13.8 L17.9 20.4 L12 17 L6.1 20.4 L7.5 13.8 L2.5 9.3 L9.1 8.6 Z'

// 팀 › 베스트 11 (시안 BestXI 12-09): FPL 라운드 점수 상위 11명 (GET /api/best-xi · /rounds/{n} · /selections).
// 라운드는 FPL 게임위크라 경기 일정의 라운드와 다를 수 있다. 팀은 선정 당시 소속, 이름·사진은 지금 값
function BestXiPage() {
  const index = useApi((signal) => api.bestXi(signal), [])
  const [picked, setPicked] = useState(null) // null = 최신 라운드
  const rounds = index.data?.rounds ?? []
  const latest = index.data?.latest ?? null
  const round = picked ?? latest?.round ?? null
  const detail = useApi((signal) => (round && round !== latest?.round ? api.bestXiRound(round, signal) : Promise.resolve(null)), [round, latest?.round])
  const xi = round === latest?.round ? latest : detail.data?.round === round ? detail.data : null

  if (index.loading && !index.data) return <div className="page"><StateMessage kind="loading">베스트 11을 불러오는 중입니다</StateMessage></div>
  if (index.error) return <div className="page"><StateMessage kind="error" onRetry={index.reload}>{errorMessage(index.error)}</StateMessage></div>

  const at = rounds.indexOf(round)
  const go = (r) => setPicked(r)

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">베스트 11</h1>
          <p className="page-sub">라운드마다 FPL 점수가 가장 높은 11명 · 라운드 점수가 확정되면 올라옵니다</p>
        </div>
        {rounds.length > 0 && (
          <div className={styles.picker}>
            <button type="button" className={styles.arrow} aria-label="이전 라운드" disabled={at <= 0} onClick={() => go(rounds[at - 1])}>‹</button>
            <label>
              <span className="sr-only">라운드</span>
              <select value={round ?? ''} onChange={(e) => go(Number(e.target.value))}>
                {[...rounds].reverse().map((r) => (
                  <option key={r} value={r}>{r}라운드{r === latest?.round ? ' (최신)' : ''}</option>
                ))}
              </select>
            </label>
            <button type="button" className={styles.arrow} aria-label="다음 라운드" disabled={at < 0 || at >= rounds.length - 1} onClick={() => go(rounds[at + 1])}>›</button>
          </div>
        )}
      </div>

      {rounds.length === 0 ? (
        <StateMessage>아직 확정된 라운드가 없습니다. 라운드 점수가 확정되면 나옵니다</StateMessage>
      ) : (
        <div className={styles.layout}>
          <section className="panel" aria-labelledby="xi-title">
            {detail.loading && !xi && <StateMessage kind="loading">{round}라운드를 불러오는 중입니다</StateMessage>}
            {detail.error && <StateMessage kind="error" onRetry={detail.reload}>{errorMessage(detail.error)}</StateMessage>}
            {xi && <RoundXi xi={xi} />}
          </section>
          <aside className={styles.aside}>
            {xi?.topPlayer && <TopPlayer round={xi.round} p={xi.topPlayer} />}
            <Selections />
          </aside>
        </div>
      )}
      <p className="note">선정 기준: FPL(Fantasy Premier League) 라운드 점수. 라운드는 FPL 게임위크라 연기 경기가 있으면 경기 일정의 라운드와 다를 수 있습니다 · 출처: FPL</p>
    </div>
  )
}

/** 라운드 피치: 아래 골키퍼부터 줄마다. 선수마다 점수(금색 칩), 라운드 최고 선수는 별 */
function RoundXi({ xi }) {
  const top = xi.topPlayer?.id
  const players = (xi.players ?? []).map((p) => ({ ...normalizePlayer(p), points: p.points, fpl: p.position, mvp: p.id != null && p.id === top }))
  const lines = LINES.map((l) => players.filter((p) => p.fpl === l)).filter((l) => l.length)
  return (
    <>
      <div className={styles.xiHead}>
        <h2 className="panel-title" id="xi-title">{xi.round}라운드 베스트 11</h2>
        {xi.formation && <span className={styles.formation}>{xi.formation}</span>}
        <span className={styles.total}>11명 합계 <strong>{xi.totalPoints}점</strong></span>
      </div>
      <div className={styles.pitch} role="group" aria-label={`${xi.round}라운드 베스트 11 (${xi.formation})`}>
        <span className={styles.arc} aria-hidden="true" />
        <span className={styles.box} aria-hidden="true" />
        <div className={styles.lines}>
          {lines.map((l, i) => (
            <div key={i} className={styles.line}>
              {l.map((p) => <XiToken key={p.id ?? p.name} p={p} />)}
            </div>
          ))}
        </div>
      </div>
      <div className={styles.legend}>
        <span><span className={styles.ptsSample}>12</span> 그 라운드 FPL 점수 (두 경기를 치른 라운드는 합계)</span>
        <span><svg width="11" height="11" viewBox="0 0 24 24" aria-hidden="true"><path d={STAR} fill="currentColor" /></svg> 라운드 최고 선수</span>
        <span>팀은 그 라운드 당시 소속</span>
      </div>
    </>
  )
}

function XiToken({ p }) {
  const label = `${p.name} · ${p.team ? shortName(p.team) : ''} · ${p.points}점${p.mvp ? ' · 라운드 최고 선수' : ''}`
  const body = (
    <>
      <span className={`${styles.disc} ${p.mvp ? styles.mvpDisc : ''}`}>
        <PlayerAvatar player={p} size={null} className={styles.discFace} />
        <span className={styles.pts} aria-hidden="true">{p.points}</span>
        {p.mvp && (
          <span className={styles.star} aria-hidden="true">
            <svg width="11" height="11" viewBox="0 0 24 24"><path d={STAR} fill="currentColor" /></svg>
          </span>
        )}
      </span>
      <span className={styles.tName}>{p.name}</span>
      <span className={styles.tTeam}>{p.team ? shortName(p.team) : ''}</span>
    </>
  )
  return p.id ? (
    <Link to={`/players/${p.id}`} className={styles.token} aria-label={`${label} 기록 보기`}>{body}</Link>
  ) : (
    <span className={styles.token} role="img" aria-label={label}>{body}</span>
  )
}

function TopPlayer({ round, p: raw }) {
  const p = normalizePlayer(raw)
  const inner = (
    <>
      <PlayerAvatar player={p} size={64} className={styles.mvpFace} />
      <span className={styles.mvpWho}>
        <strong>{p.name}</strong>
        <span className="small muted">{p.team ? shortName(p.team) : ''} · {POS_KO[p.position] ?? p.position}</span>
      </span>
      <span className={styles.mvpPts}><strong>{raw.points}</strong><span>점</span></span>
    </>
  )
  return (
    <section className={styles.mvp} aria-labelledby="mvp-title">
      <h2 id="mvp-title" className={styles.mvpTitle}>{round}라운드 최고 선수</h2>
      {p.id ? <Link to={`/players/${p.id}`} className={styles.mvpRow}>{inner}</Link> : <div className={styles.mvpRow}>{inner}</div>}
    </section>
  )
}

/** 이번 시즌 베스트 11에 가장 많이 든 선수 (선정 당시 포지션으로 거른다) */
function Selections() {
  const [pos, setPos] = useState('')
  const { data, error, loading, reload } = useApi((signal) => api.bestXiSelections({ position: pos || undefined, limit: 8 }, signal), [pos])
  const rows = (data?.items ?? []).map((r) => ({ ...normalizePlayer(r), rank: r.rank, selections: r.selections, points: r.points, lastRound: r.lastRound }))
  return (
    <section className="panel" aria-labelledby="sel-title">
      <h2 className="panel-title" id="sel-title">이번 시즌 가장 많이 뽑힌 선수</h2>
      <p className="panel-sub">베스트 11에 든 횟수 순 · 같으면 든 라운드 점수 합이 큰 순</p>
      <div className={styles.posTabs} role="group" aria-label="포지션">
        {POS_TABS.map(([v, label]) => (
          <button key={v || 'all'} type="button" aria-pressed={pos === v} onClick={() => setPos(v)}>{label}</button>
        ))}
      </div>
      {loading && !data && <p className="note">불러오는 중입니다</p>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {data && rows.length === 0 && <p className="note">아직 뽑힌 선수가 없습니다</p>}
      <ol className={styles.selList}>
        {rows.map((p, i) => {
          const inner = (
            <>
              <span className={`${styles.selRank} ${styles[`m${p.rank}`] ?? ''}`}>{p.rank}</span>
              <PlayerAvatar player={p} size={32} className={styles.selFace} />
              <span className={styles.selWho}>
                <strong>{p.name}</strong>
                <span className="small muted">{p.team ? shortName(p.team) : ''} · {POS_KO[p.position] ?? p.position} · 최근 {p.lastRound}R</span>
              </span>
              <span className={styles.selNum}><strong>{p.selections}회</strong><span className="small muted">{p.points}점</span></span>
            </>
          )
          return (
            <li key={p.id ?? i}>
              {p.id ? <Link to={`/players/${p.id}`} className={styles.selRow}>{inner}</Link> : <div className={styles.selRow}>{inner}</div>}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

export default BestXiPage
