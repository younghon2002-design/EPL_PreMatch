import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { bestRated, layoutXi, pickXiRound } from '../lib/bestXi.js'
import { POS_KO, normalizePlayer, pitchNames } from '../lib/players.js'
import { RATING_TONES, fmtRating } from '../lib/ratings.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import RoundPicker from '../components/common/RoundPicker.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import RatingChip from '../components/common/RatingChip.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import { ringColor } from '../config/teamColors.js'
import styles from './BestXiPage.module.css'

// 피치 위 선수 한 명의 너비(피치 너비 대비). 줄 안 최소 간격도 이 값이라 이웃 선수와 겹치지 않는다 (CSS .token width와 같게)
const TOKEN_WIDTH = 0.18

/** 응답 players → 화면 선수. 이름은 normalizePlayer, position은 FPL 값(GKP·DEF·MID·FWD) 그대로(배치·골키퍼 테두리), posKo는 표시용 */
function toPlayers(xi) {
  return (xi.players ?? []).map((p) => {
    const n = normalizePlayer(p)
    return { ...n, position: p.position, posKo: POS_KO[n.position] ?? p.position }
  })
}
const POS_TABS = [['', '전체'], ['gkp', '골키퍼'], ['def', '수비수'], ['mid', '미드필더'], ['fwd', '공격수']]

// 리그 › 베스트 11 (12-09 팀 탭에서 옮김, 시안 bestxi 12-09): FPL 라운드 점수 상위 11명 (GET /api/best-xi · /rounds/{n} · /selections).
// 라운드는 FPL 게임위크라 경기 일정의 라운드와 다를 수 있다. 팀은 선정 당시 소속, 이름·사진은 지금 값
function BestXiPage() {
  const index = useApi((signal) => api.bestXi(signal), [])
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const rounds = index.data?.rounds ?? []
  const latest = index.data?.latest ?? null
  const round = pickXiRound(params.get('round'), latest?.round ?? null)
  const detail = useApi((signal) => (round && round !== latest?.round ? api.bestXiRound(round, signal) : Promise.resolve(null)), [round, latest?.round])
  const xi = round === latest?.round ? latest : detail.data?.round === round ? detail.data : null

  if (index.loading && !index.data) return <div className="page"><StateMessage kind="loading">베스트 11을 불러오는 중입니다</StateMessage></div>
  if (index.error) return <div className="page"><StateMessage kind="error" onRetry={index.reload}>{errorMessage(index.error)}</StateMessage></div>

  // 화살표·select는 홈 일정처럼 히스토리를 늘리지 않게 replace. 다른 화면에서 ?round=N 주소로 들어올 수 있다
  const go = (n) => navigate({ search: `?round=${n}` }, { replace: true })
  const pickerRounds = rounds.map((r) => ({ matchday: r, dots: r === latest?.round ? '최신' : undefined }))
  const missing = detail.error?.status === 404
  const players = xi ? toPlayers(xi) : []
  const best = bestRated(players)

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">베스트 11</h1>
          <p className="page-sub">라운드마다 FPL 점수가 가장 높은 11명 · 배지는 그 라운드 경기 평점</p>
        </div>
        {rounds.length > 0 && round != null && (
          <RoundPicker rounds={pickerRounds} value={round} total={latest.round} onChange={go} />
        )}
      </div>

      {rounds.length === 0 ? (
        <StateMessage>아직 확정된 라운드가 없습니다. 라운드 점수가 확정되면 나옵니다</StateMessage>
      ) : (
        <div className={styles.layout}>
          <section className={styles.pitchCol} aria-labelledby="xi-title">
            <h2 className="sr-only" id="xi-title">{round}라운드 베스트 11</h2>
            {detail.loading && !xi && <StateMessage kind="loading">{round}라운드를 불러오는 중입니다</StateMessage>}
            {missing && <StateMessage>{round}라운드 베스트 11은 저장되지 않았습니다</StateMessage>}
            {detail.error && !missing && <StateMessage kind="error" onRetry={detail.reload}>{errorMessage(detail.error)}</StateMessage>}
            {xi && <RoundXi xi={xi} players={players} best={best} />}
          </section>
          <aside className={styles.aside}>
            {xi?.topPlayer && <TopPlayer round={xi.round} p={xi.topPlayer} />}
            <Selections />
          </aside>
        </div>
      )}
      <p className="note">선정 기준: FPL(Fantasy Premier League) 라운드 점수. 라운드는 FPL 게임위크라 연기 경기가 있으면 경기 일정의 라운드와 다를 수 있습니다. 평점은 그 라운드 경기의 API-Football 평점(두 경기를 치른 라운드는 평균)이고, 선수 자리는 이번 시즌 그 라운드까지 실제 선발 자리의 평균입니다(선발 3경기 미만이면 줄 안에 고르게) · 출처: FPL, API-Football</p>
    </div>
  )
}

/** 라운드 피치 (시안 왼쪽): 실제 피치 선 위에 11명. 줄(앞뒤)은 FPL 포지션, 줄 안 자리는 평소 자리(lib/bestXi.js layoutXi) */
function RoundXi({ xi, players, best }) {
  const names = pitchNames(players)
  const shortBySlot = new Map(players.map((p) => [p.slot, names.get(p) ?? p.name]))
  const placed = layoutXi(players, { minGap: TOKEN_WIDTH })
  return (
    <>
      <div className={styles.pitch} role="group" aria-label={`${xi.round}라운드 베스트 11 (${xi.formation}) · FPL 합계 ${xi.totalPoints}점`}>
        <span className={styles.touch} aria-hidden="true" />
        <span className={styles.half} aria-hidden="true" />
        <span className={styles.circle} aria-hidden="true" />
        <span className={`${styles.box} ${styles.boxTop}`} aria-hidden="true" />
        <span className={`${styles.goalBox} ${styles.boxTop}`} aria-hidden="true" />
        <span className={`${styles.box} ${styles.boxBottom}`} aria-hidden="true" />
        <span className={`${styles.goalBox} ${styles.boxBottom}`} aria-hidden="true" />
        {xi.formation && <span className={styles.formation}>{xi.formation}</span>}
        <span className={styles.total}>FPL 합계 {xi.totalPoints}점</span>
        {placed.map((p) => (
          <XiToken key={p.id ?? p.slot} p={p} short={shortBySlot.get(p.slot)} best={best?.slot === p.slot} />
        ))}
      </div>
      <div className={styles.legend}>
        <span className={styles.legendTones}>
          {RATING_TONES.map((t) => (
            <span key={t.key}><RatingChip rating={t.min === -Infinity ? 5 : t.min} small>{t.range}</RatingChip></span>
          ))}
          <span><RatingChip rating={null} small className={styles.chipNone} /> 평점 없음</span>
        </span>
        <span>★ 라운드 최고 평점 · 아래 숫자는 FPL 점수 · 팀은 그 라운드 당시 소속</span>
      </div>
    </>
  )
}

/** 피치 위 선수: 사진 테두리 = 팀 색(골키퍼 주황), 오른쪽 아래 = 그 라운드 팀 엠블럼, 오른쪽 위 = 경기 평점, 아래 = 짧은 이름 · FPL 점수 */
function XiToken({ p, short, best }) {
  const team = p.team ? shortName(p.team) : ''
  const label = `${p.name} · ${team} · 평점 ${p.rating == null ? '없음' : fmtRating(p.rating)} · FPL ${p.points}점${best ? ' · 라운드 최고 평점' : ''}`
  const style = { left: `${(p.left * 100).toFixed(2)}%`, top: `${(p.top * 100).toFixed(2)}%`, '--ring': ringColor(p.team, p.position === 'GKP') }
  const body = (
    <>
      <span className={styles.face}>
        <PlayerAvatar player={p} size={null} className={styles.faceImg} />
        <span className={styles.crest}><TeamBadge team={p.team} size={16} /></span>
        <span className={styles.rate}>
          <RatingChip rating={p.rating} className={`${styles.chip} ${p.rating == null ? styles.chipNone : ''}`}>
            {p.rating == null ? '–' : `${fmtRating(p.rating)}${best ? ' ★' : ''}`}
          </RatingChip>
        </span>
      </span>
      <span className={styles.tName}>{short}</span>
      <span className={styles.tPts}>{p.points}점</span>
    </>
  )
  return p.id ? (
    <Link to={`/players/${p.id}`} className={styles.token} style={style} title={p.name} aria-label={`${label} 기록 보기`}>{body}</Link>
  ) : (
    <span className={styles.token} style={style} title={p.name} role="img" aria-label={label}>{body}</span>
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
