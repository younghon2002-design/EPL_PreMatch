import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { bestRated, byRating, layoutXi, pickXiRound } from '../lib/bestXi.js'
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

/** 응답 players → 화면 선수. 이름은 normalizePlayer, position은 FPL 값(GKP·DEF·MID·FWD) 그대로(배치·골키퍼 테두리), posKo는 표시용 */
function toPlayers(xi) {
  return (xi.players ?? []).map((p) => {
    const n = normalizePlayer(p)
    return { ...n, position: p.position, posShort: n.position, posKo: POS_KO[n.position] ?? p.position }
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
          <div className={styles.side}>
            {xi && <TopCard xi={xi} best={best} />}
            <StatsCard players={players} best={best} />
          </div>
        </div>
      )}
      <p className="note">선정 기준: FPL(Fantasy Premier League) 라운드 점수. 라운드는 FPL 게임위크라 연기 경기가 있으면 경기 일정의 라운드와 다를 수 있습니다. 평점은 그 라운드 경기의 API-Football 평점(두 경기를 치른 라운드는 평균)이고, 선수 자리는 이번 시즌 그 라운드까지 실제 선발 자리의 평균으로 정합니다. 미드필더는 그 평균으로 두 줄로 나눌 수 있고(피치 왼쪽 위 포메이션은 그린 줄 기준), 줄 안에서는 평소 좌우 순서대로 고르게 놓습니다(선발 3경기 미만이면 FPL 순서) · 출처: FPL, API-Football</p>
    </div>
  )
}

/**
 * 라운드 피치 (시안 왼쪽): 실제 피치 선 위에 11명 (lib/bestXi.js layoutXi). 줄은 FPL 포지션(MID만 평소 자리 usualY로 두 줄이 될 수 있다),
 * 줄 안은 평소 좌우 순서(usualX)대로 고르게. 표시 포메이션은 줄별 인원(예: 4-2-3-1), FPL 포메이션(예: 4-5-1)은 title·aria-label에
 */
function RoundXi({ xi, players, best }) {
  const names = pitchNames(players)
  const shortBySlot = new Map(players.map((p) => [p.slot, names.get(p) ?? p.name]))
  const { players: placed, formation, rows } = layoutXi(players)
  const fplFormation = xi.formation ? `FPL 포메이션 ${xi.formation}` : null
  return (
    <>
      <div className={`${styles.pitch} ${rows >= 5 ? styles.dense : ''}`} role="group" aria-label={`${xi.round}라운드 베스트 11 (${[formation, fplFormation].filter(Boolean).join(' · ')}) · FPL 합계 ${xi.totalPoints}점`}>
        <span className={styles.touch} aria-hidden="true" />
        <span className={styles.half} aria-hidden="true" />
        <span className={styles.circle} aria-hidden="true" />
        <span className={`${styles.box} ${styles.boxTop}`} aria-hidden="true" />
        <span className={`${styles.goalBox} ${styles.boxTop}`} aria-hidden="true" />
        <span className={`${styles.box} ${styles.boxBottom}`} aria-hidden="true" />
        <span className={`${styles.goalBox} ${styles.boxBottom}`} aria-hidden="true" />
        {formation && <span className={styles.formation} title={fplFormation ?? undefined}>{formation}</span>}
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
  // 너비 = 그 줄 선수 간격 1/(n+1) (최대 30%) - 2px: 이름 배경이 이웃 선수와 닿지 않는 가장 넓은 폭. 넘치면 말줄임(전체 이름은 title)
  const width = `calc(${(Math.min(100 / ((p.cols ?? 5) + 1), 30)).toFixed(3)}% - 2px)`
  const cls = `${styles.token} ${p.cols >= 5 ? styles.crowd : ''}`
  const style = { left: `${(p.left * 100).toFixed(2)}%`, top: `${(p.top * 100).toFixed(2)}%`, width, '--ring': ringColor(p.team, p.position === 'GKP') }
  const body = (
    <>
      <span className={styles.face}>
        <PlayerAvatar player={p} size={null} className={styles.faceImg} />
        <span className={styles.crest}><TeamBadge team={p.team} size={16} /></span>
        <span className={styles.rate}>
          <RatingChip rating={p.rating} className={`${styles.chip} ${p.rating == null ? styles.chipNone : ''}`}>
            {fmtRating(p.rating)}{p.rating != null && best ? ' ★' : ''}
          </RatingChip>
        </span>
      </span>
      <span className={styles.tName}>{short}</span>
      <span className={styles.tPts}>{p.points}점</span>
    </>
  )
  return p.id ? (
    <Link to={`/players/${p.id}`} className={cls} style={style} title={p.name} aria-label={`${label} 기록 보기`}>{body}</Link>
  ) : (
    <span className={cls} style={style} title={p.name} role="img" aria-label={label}>{body}</span>
  )
}

/** 사진 + 팀 색 테두리 (골키퍼 주황). 오른쪽 패널의 작은 얼굴 */
function RingFace({ p, size }) {
  return (
    <span className={styles.ringFace} style={{ '--ring': ringColor(p.team, p.position === 'GKP' || p.position === 'GK'), width: size, height: size }}>
      <PlayerAvatar player={p} size={null} className={styles.faceImg} />
    </span>
  )
}

/** ★ 라운드 최고 평점 카드 (시안 오른쪽 위). 평점이 모두 없으면 FPL 최고 선수(topPlayer) */
function TopCard({ xi, best }) {
  const byFpl = !best
  const p = best ?? { ...normalizePlayer(xi.topPlayer), position: xi.topPlayer.position, points: xi.topPlayer.points }
  const posKo = POS_KO[normalizePlayer({ position: p.position }).position] ?? p.position
  const inner = (
    <>
      <RingFace p={p} size={64} />
      <span className={styles.topWho}>
        <span className={styles.topKicker}>{byFpl ? `${xi.round}라운드 최고 FPL 점수` : `★ ${xi.round}라운드 최고 평점`}</span>
        <strong>{p.name}</strong>
        <span className={styles.topMeta}>{p.team ? shortName(p.team) : ''} · {posKo}{byFpl ? '' : ` · FPL ${p.points}점`}</span>
      </span>
      {byFpl ? (
        <span className={styles.topPts}><strong>{p.points}</strong>점</span>
      ) : (
        <RatingChip rating={p.rating} className={styles.topRate} />
      )}
    </>
  )
  return p.id ? (
    <Link to={`/players/${p.id}`} className={styles.top} aria-label={`${byFpl ? `${xi.round}라운드 최고 FPL 점수` : `${xi.round}라운드 최고 평점 ${fmtRating(p.rating)}`} ${p.name} 기록 보기`}>{inner}</Link>
  ) : (
    <div className={styles.top}>{inner}</div>
  )
}

const STAT_TABS = [['rating', '이 라운드 평점 순'], ['picks', '시즌 최다 선정']]

/** 통계 카드: 탭 '이 라운드 평점 순 │ 시즌 최다 선정'. 탭 바꿔도 시즌 탭의 포지션 칩은 그대로 (둘 다 그려 두고 숨김) */
function StatsCard({ players, best }) {
  const [tab, setTab] = useState('rating')
  const onKey = (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return
    e.preventDefault()
    const i = STAT_TABS.findIndex(([k]) => k === tab)
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? STAT_TABS.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + STAT_TABS.length) % STAT_TABS.length
    setTab(STAT_TABS[n][0])
    document.getElementById(`xi-tab-${STAT_TABS[n][0]}`)?.focus()
  }
  return (
    <section className={styles.stats} aria-label="베스트 11 통계">
      <div className={styles.tabs} role="tablist" aria-label="통계" data-tab={tab} onKeyDown={onKey}>
        {STAT_TABS.map(([k, label]) => (
          <button key={k} id={`xi-tab-${k}`} type="button" role="tab" aria-selected={tab === k} aria-controls={`xi-panel-${k}`}
            tabIndex={tab === k ? 0 : -1} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      <div id="xi-panel-rating" className="fx-in-l" role="tabpanel" aria-labelledby="xi-tab-rating" hidden={tab !== 'rating'}>
        <RatingRanks players={players} best={best} />
      </div>
      <div id="xi-panel-picks" className="fx-in-r" role="tabpanel" aria-labelledby="xi-tab-picks" hidden={tab !== 'picks'}>
        <Selections />
      </div>
    </section>
  )
}

/** 이 라운드 11명을 경기 평점 순으로 (없으면 끝, 같으면 FPL 점수 순) */
function RatingRanks({ players, best }) {
  if (!players.length) return <p className="note">이 라운드 선수를 불러오는 중입니다</p>
  return (
    <ol className={styles.rankList}>
      {byRating(players).map((p, i) => {
        const inner = (
          <>
            <span className={styles.rankNo}>{i + 1}</span>
            <RingFace p={p} size={30} />
            <span className={styles.rankWho}>
              <strong>{p.name}</strong>
              <span>{p.team ? shortName(p.team) : ''}</span>
            </span>
            <span className={styles.rankPos}>{p.posShort}</span>
            <RatingChip rating={p.rating} className={`${styles.rankRate} ${p.rating == null ? styles.chipNone : ''}`}>
              {fmtRating(p.rating)}{p.rating != null && best?.slot === p.slot ? ' ★' : ''}
            </RatingChip>
          </>
        )
        return (
          <li key={p.id ?? p.slot}>
            {p.id ? <Link to={`/players/${p.id}`} className={`${styles.rankRow} fx-row`}>{inner}</Link> : <div className={styles.rankRow}>{inner}</div>}
          </li>
        )
      })}
    </ol>
  )
}

/** 이번 시즌 베스트 11에 가장 많이 든 선수 (선정 당시 포지션으로 거른다) */
function Selections() {
  const [pos, setPos] = useState('')
  const { data, error, loading, reload } = useApi((signal) => api.bestXiSelections({ position: pos || undefined, limit: 8 }, signal), [pos])
  const rows = (data?.items ?? []).map((r) => ({ ...normalizePlayer(r), rank: r.rank, selections: r.selections, points: r.points, lastRound: r.lastRound }))
  return (
    <>
      <p className={styles.selSub}>이번 시즌 베스트 11에 든 횟수 순 · 같으면 든 라운드 점수 합이 큰 순</p>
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
              {p.id ? <Link to={`/players/${p.id}`} className={`${styles.selRow} fx-row`}>{inner}</Link> : <div className={styles.selRow}>{inner}</div>}
            </li>
          )
        })}
      </ol>
    </>
  )
}

export default BestXiPage
