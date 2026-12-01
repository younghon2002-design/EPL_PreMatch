import { useCallback, useState } from 'react'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { isFinished } from '../../lib/rounds.js'
import { kindLabel, lineupSlot, rowsByGrid, rowsByLine } from '../../lib/lineup.js'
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
const VIEW_KEY = 'lineupView'
const VIEWS = [{ value: 'wide', label: '한눈에' }, { value: 'split', label: '팀별로' }]

function savedWide() {
  try {
    return localStorage.getItem(VIEW_KEY) === 'wide'
  } catch {
    return false
  }
}

function Lineups({ match }) {
  const { data, error, loading, reload } = useApi((signal) => api.lineups(match.id, signal), [match.id])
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
    body = <WideLineups data={data} match={match} onPick={setPicked} />
  } else {
    body = (
      <div className={styles.cols}>
        <TeamLineup lineup={data.home} team={match.home} side="홈" onPick={setPicked} />
        <TeamLineup lineup={data.away} team={match.away} side="원정" onPick={setPicked} />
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
      {picked && <PlayerDrawer key={picked} matchId={match.id} playerId={picked} onClose={close} />}
    </section>
  )
}

/** 한눈에: 위에 두 팀 이름(넓은 화면은 홈 왼쪽·원정 오른쪽, 좁은 화면은 원정 위·홈 아래) + 피치 하나 */
function WideLineups({ data, match, onPick }) {
  const side = (l, team) => l && {
    label: `${l.team?.nameKo ?? team.nameKo} ${kindLabel(l.kind)}`,
    rows: (l.kind === 'predicted' ? rowsByLine(l.players) : rowsByGrid(l.players)).map((row) => row.map(lineupSlot)),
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

function TeamLineup({ lineup: l, team, side, onPick }) {
  if (!l) {
    return (
      <div className={styles.team}>
        <TeamHead team={team} side={side} />
        <p className="note">아직 이 팀 라인업이 없습니다</p>
      </div>
    )
  }
  const predicted = l.kind === 'predicted'
  const rows = (predicted ? rowsByLine(l.players) : rowsByGrid(l.players)).map((row) => row.map(lineupSlot))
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
