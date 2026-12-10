import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { isFinished } from '../../lib/rounds.js'
import { kindLabel, lineupRows } from '../../lib/lineup.js'
import { absenceIcon, absenceWhy, normalizePlayer } from '../../lib/players.js'
import PlayerAvatar from '../common/PlayerAvatar.jsx'
import RatingChip from '../common/RatingChip.jsx'
import { RATING_TONES } from '../../lib/ratings.js'
import TeamBadge from '../common/TeamBadge.jsx'
import StateMessage from '../common/StateMessage.jsx'
import Segmented from '../common/Segmented.jsx'
import Pitch from './Pitch.jsx'
import PitchFull from './PitchFull.jsx'
import PlayerDrawer from './PlayerDrawer.jsx'
import styles from './Lineups.module.css'

// 경기 상세 라인업 (기획서 6-1): 예상(자체 계산) → 공식(API-Football, 킥오프 약 25분 전) → 실제 선발.
// 12-01: 설명 문구·단계(예상·공식·실제) 표시·범례를 빼고 팀 이름·선발 종류 배지·피치만 남김
// - 예상: 줄(GK→FWD) 균등 배치, 포메이션 이름 없음 · 공식·실제: grid 배치 + 포메이션 이름 + 예상 적중 수
// - 선수를 누르면 서랍 (경기 전: 상태 + 최근 5경기, 경기 후: 그 경기 스탯)
// - 오른쪽 위 한눈에 | 팀별로: 한눈에 = 두 팀을 피치 하나에 (PitchFull). 고른 보기는 이 브라우저에 기억한다
// - 12-09 시안: 피치의 출전 불투명 표시는 ?(이유는 마우스를 올리면), 맨 아래에 결장·출전 불투명 목록(경기 상세 unavailable).
//   교체 후보는 라인업 응답에 아직 없어 넣지 않았다
const VIEW_KEY = 'lineupView'
const VIEWS = [{ value: 'wide', label: '한눈에' }, { value: 'split', label: '팀별로' }]

function savedWide() {
  try {
    return localStorage.getItem(VIEW_KEY) === 'wide'
  } catch {
    return false
  }
}

function Lineups({ match, unavailable, scorers }) {
  const { data, error, loading, reload } = useApi((signal) => api.lineups(match.id, signal), [match.id])
  // 결장·출전 불투명 (경기 상세 unavailable): 목록 + 피치 ? 표시의 이유를 id로 찾는다
  const outs = useMemo(() => ({
    home: (unavailable?.home ?? []).map(normalizePlayer),
    away: (unavailable?.away ?? []).map(normalizePlayer),
  }), [unavailable])
  const why = useMemo(() => new Map([...outs.home, ...outs.away].filter((p) => p.id).map((p) => [p.id, absenceWhy(p)])), [outs])
  // 끝난 경기 표시 (12-09 시안): 골 수(경기 상세 scorers), 두 팀 통틀어 가장 높은 평점
  const marks = useMemo(() => {
    const goals = new Map([...(scorers?.home ?? []), ...(scorers?.away ?? [])].filter((s) => s.id).map((s) => [s.id, s.goals]))
    const rs = [...(data?.home?.players ?? []), ...(data?.away?.players ?? [])].map((p) => p.rating).filter((r) => r != null)
    return { why, goals, best: rs.length ? Math.max(...rs) : null }
  }, [why, scorers, data])
  const [picked, setPicked] = useState(null)
  const [wide, setWide] = useState(savedWide)
  const close = useCallback(() => setPicked(null), [])
  const changeView = (v) => {
    setWide(v === 'wide')
    try {
      localStorage.setItem(VIEW_KEY, v)
    } catch {
      // 저장이 막힌 브라우저: 이번 화면에서만 바뀐다
    }
  }
  const hasLineup = Boolean(data?.home || data?.away)
  const finished = isFinished(match)

  let body
  if (loading && !data) body = <StateMessage kind="loading">라인업을 불러오는 중입니다</StateMessage>
  else if (error) body = <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>
  else if (!hasLineup) {
    body = (
      <p className="note">
        {finished ? '이 경기는 라인업 기록이 없습니다.' : '예상 선발은 킥오프 7일 전부터 나옵니다. 공식 라인업은 킥오프 약 25분 전에 반영됩니다.'}
      </p>
    )
  } else if (wide) {
    // 보기 전환: 왼쪽(한눈에)은 왼쪽에서, 오른쪽(팀별로)은 오른쪽에서 들어온다 (시안 12-10)
    body = <div className="fx-in-l"><WideLineups data={data} match={match} onPick={setPicked} marks={marks} /></div>
  } else {
    body = (
      <div className={`${styles.cols} fx-in-r`}>
        <TeamLineup lineup={data.home} team={match.home} side="홈" onPick={setPicked} marks={marks} />
        <TeamLineup lineup={data.away} team={match.away} side="원정" onPick={setPicked} marks={marks} />
      </div>
    )
  }

  return (
    <section className="panel" id="lineups" aria-labelledby="lineups-title">
      <div className={styles.top}>
        <h2 className="panel-title" id="lineups-title">라인업</h2>
        {hasLineup && (
          <Segmented label="라인업 보기" value={wide ? 'wide' : 'split'} onChange={changeView} options={VIEWS} />
        )}
      </div>
      {body}
      {hasLineup && marks.best != null && <RatingLegend />}
      {!finished && <AbsenceList outs={outs} match={match} />}
      {picked && <PlayerDrawer key={picked} matchId={match.id} playerId={picked} onClose={close} />}
    </section>
  )
}

/** 한눈에: 위에 두 팀 이름(넓은 화면은 홈 왼쪽·원정 오른쪽, 좁은 화면은 원정 위·홈 아래) + 피치 하나 */
function WideLineups({ data, match, onPick, marks }) {
  const side = (l, team) => l && {
    label: `${l.team?.nameKo ?? team.nameKo} ${kindLabel(l.kind)}`,
    rows: withMarks(lineupRows(l), marks),
  }
  return (
    <div className={styles.wide}>
      <div className={styles.wideHome}>
        <TeamHead team={data.home?.team ?? match.home} side="홈"><KindInfo lineup={data.home} /></TeamHead>
      </div>
      <div className={styles.wideAway}>
        <TeamHead team={data.away?.team ?? match.away} side="원정" flip><KindInfo lineup={data.away} /></TeamHead>
      </div>
      <div className={styles.widePitch}>
        <PitchFull home={side(data.home, match.home)} away={side(data.away, match.away)} onPick={onPick} />
      </div>
    </div>
  )
}

function KindInfo({ lineup: l }) {
  if (!l) return null
  const predicted = l.kind === 'predicted'
  return (
    <>
      {!predicted && l.hitCount != null && <span className={styles.hitInline}>예상 적중 <strong>{l.hitCount}/11</strong></span>}
      {!predicted && l.formation && <span className={styles.formation}>{l.formation}</span>}
      <span className={`badge ${predicted ? '' : 'badge-accent'}`}>{kindLabel(l.kind)}</span>
    </>
  )
}

function TeamLineup({ lineup: l, team, side, onPick, marks }) {
  if (!l) {
    return (
      <div className={styles.team}>
        <TeamHead team={team} side={side} />
        <p className="note">아직 이 팀 라인업이 없습니다</p>
      </div>
    )
  }
  const predicted = l.kind === 'predicted'
  const rows = withMarks(lineupRows(l), marks)
  return (
    <div className={styles.team}>
      <TeamHead team={l.team ?? team} side={side}>
        <span className={`badge ${predicted ? '' : 'badge-accent'}`}>{kindLabel(l.kind)}</span>
        {!predicted && l.formation && <span className={styles.formation}>{l.formation}</span>}
      </TeamHead>
      {!predicted && l.hitCount != null && (
        <p className={styles.hit}>
          예상 적중 <strong>{l.hitCount}/11</strong>
        </p>
      )}
      <Pitch rows={rows} onPick={onPick} label={`${l.team?.nameKo ?? team.nameKo} ${kindLabel(l.kind)}`} />
    </div>
  )
}

/** 피치 자리에 출전 불투명 이유(마우스를 올리면 보인다)·골 수·최고 평점 표시를 붙인다 */
const withMarks = (rows, { why, goals, best }) => rows.map((row) => row.map((s) => ({
  ...s,
  why: s.badge === 'doubtful' && why.has(s.id) ? why.get(s.id) : s.why,
  goals: s.id ? goals.get(s.id) ?? 0 : 0,
  best: best != null && s.rating === best,
})))

/** 평점 색 구간 안내 (평점이 있는 라인업 아래) */
function RatingLegend() {
  return (
    <div className={styles.legend}>
      <span>평점 (API-Football)</span>
      {RATING_TONES.map((t) => (
        <span key={t.key} className={styles.legendItem}><RatingChip rating={t.min === -Infinity ? 0 : t.min} small>{t.range}</RatingChip>{t.label}</span>
      ))}
      <span className={styles.legendItem}><span className={styles.legendStar} aria-hidden="true">★</span>이 경기 최고 평점</span>
      <span>짧게 뛰어 평점이 없는 선수는 숫자가 없습니다</span>
    </div>
  )
}

/** 결장 · 출전 불투명 (12-09 시안): 팀별로 등번호(없으면 사진) · 이름 · 포지션 · 상태 아이콘(마우스를 올리거나 누르면 이유) */
function AbsenceList({ outs, match }) {
  return (
    <div className={styles.outs} id="absences">
      <h3 className={styles.outsTitle}>결장 · 출전 불투명</h3>
      <p className={styles.outsNote}>결장은 아직 확률 계산에 넣지 않았습니다</p>
      <div className={styles.outCols}>
        {[[match.home, outs.home, styles.homeName], [match.away, outs.away, styles.awayName]].map(([team, list, cls]) => (
          <div key={team.id ?? team.nameKo} className={styles.outCol}>
            <span className={cls}>{team.nameKo}</span>
            {list.length === 0 && <p className="note">알려진 결장이 없습니다</p>}
            {list.length > 0 && (
              <ul className="list-plain">
                {list.map((p, i) => {
                  const icon = absenceIcon(p)
                  const text = absenceWhy(p)
                  return (
                    <li key={p.id ?? i} className={styles.outItem}>
                      {p.shirtNumber != null
                        ? <span className={styles.outNum} aria-hidden="true">{p.shirtNumber}</span>
                        : <PlayerAvatar player={p} size={26} className={styles.outFace} />}
                      {p.id ? <Link to={`/players/${p.id}`} className={styles.outName}>{p.name}</Link> : <span className={styles.outName}>{p.name}</span>}
                      <span className={styles.outPos}>{p.position}</span>
                      <span className={`${styles.tip} ${styles[`ic_${icon}`]}`} tabIndex={0} aria-label={text}>
                        <OutIcon kind={icon} />
                        <span className={styles.tipBox} role="tooltip">{text}</span>
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

/** 치료 중 = 적십자, 출전 불투명 = 노란 ?, 출장 정지 = 레드카드, 스쿼드 제외 = 회색 줄 */
function OutIcon({ kind }) {
  if (kind === 'injury') return <svg width="14" height="14" viewBox="0 0 12 12" aria-hidden="true"><path d="M4 0h4v4h4v4H8v4H4V8H0V4h4z" fill="#F0524A" /></svg>
  if (kind === 'doubt') return <span className={styles.icDoubt} aria-hidden="true">?</span>
  if (kind === 'suspension') return <span className={styles.icCard} aria-hidden="true" />
  return <span className={styles.icDash} aria-hidden="true" />
}

// flip: 한눈에 보기의 원정팀 (넓은 화면에서 오른쪽 끝부터 거꾸로 놓는다)
function TeamHead({ team, side, flip, children }) {
  return (
    <div className={`${styles.head} ${flip ? styles.headFlip : ''}`}>
      <TeamBadge team={team} size={26} />
      <strong className={styles.teamName}>{team.nameKo}</strong>
      <span className="small muted">{side}</span>
      <span className={styles.headRight}>{children}</span>
    </div>
  )
}

export default Lineups
