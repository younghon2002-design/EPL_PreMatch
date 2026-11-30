import { useCallback, useState } from 'react'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { isFinished } from '../../lib/rounds.js'
import { STAGES, kindLabel, lineupSlot, rowsByGrid, rowsByLine } from '../../lib/lineup.js'
import TeamBadge from '../common/TeamBadge.jsx'
import StateMessage from '../common/StateMessage.jsx'
import Pitch from './Pitch.jsx'
import PlayerDrawer from './PlayerDrawer.jsx'
import styles from './Lineups.module.css'

// 경기 상세 라인업 (기획서 6-1): 예상(자체 계산) → 공식(API-Football, 킥오프 약 25분 전) → 실제 선발
// - 예상: 줄(GK→FWD) 균등 배치, 포메이션 이름 없음 · 공식·실제: grid 배치 + 포메이션 이름 + 예상 적중 수
// - 선수를 누르면 서랍 (경기 전: 상태 + 최근 5경기, 경기 후: 그 경기 스탯)
function Lineups({ match }) {
  const { data, error, loading, reload } = useApi((signal) => api.lineups(match.id, signal), [match.id])
  const [picked, setPicked] = useState(null)
  const close = useCallback(() => setPicked(null), [])
  const finished = isFinished(match)

  let body
  if (loading && !data) body = <StateMessage kind="loading">라인업을 불러오는 중입니다</StateMessage>
  else if (error) body = <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>
  else if (!data?.home && !data?.away) {
    body = (
      <p className="note">
        {finished ? '이 경기는 라인업 기록이 없습니다.' : '예상 선발은 킥오프 7일 전부터 나옵니다. 공식 라인업은 킥오프 약 25분 전에 반영됩니다.'}
      </p>
    )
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
      <h2 className="panel-title" id="lineups-title">라인업</h2>
      <p className="panel-sub">선수를 누르면 {finished ? '이 경기 기록' : '상태와 최근 5경기 기록'}이 보입니다</p>
      {body}
      {picked && <PlayerDrawer key={picked} matchId={match.id} playerId={picked} onClose={close} />}
    </section>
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
  const changed = l.players.some((p) => p.inPredicted === false)
  const doubtful = l.players.some((p) => p.badge === 'doubtful')
  const unknown = l.players.some((p) => p.id == null)
  return (
    <div className={styles.team}>
      <TeamHead team={l.team ?? team} side={side}>
        <span className={`badge ${predicted ? '' : 'badge-accent'}`}>{kindLabel(l.kind)}</span>
        {!predicted && l.formation && <span className={styles.formation}>{l.formation}</span>}
      </TeamHead>
      <ol className={styles.stages} aria-label="라인업 단계">
        {STAGES.map(([k, label]) => (
          <li key={k} className={k === l.kind ? styles.now : l.available?.includes(k) ? styles.done : ''}
            aria-current={k === l.kind ? 'step' : undefined}>
            {label}
          </li>
        ))}
      </ol>
      {predicted ? (
        <p className={styles.notice}>
          <strong>자체 계산 예상 선발 · 공식 발표 아님</strong>
          <span>공식 라인업은 킥오프 약 25분 전 반영</span>
        </p>
      ) : (
        l.hitCount != null && (
          <p className={styles.hit}>
            예상 적중 <strong>{l.hitCount}/11</strong>
          </p>
        )
      )}
      <Pitch rows={rows} onPick={onPick} label={`${l.team?.nameKo ?? team.nameKo} ${kindLabel(l.kind)}`} />
      {(changed || doubtful || unknown || l.players.length < 11) && (
        <ul className={`list-plain ${styles.legend}`}>
          {changed && <li><i className={styles.keyChanged} aria-hidden="true" /> 예상과 다른 선수</li>}
          {doubtful && <li><i className={styles.keyWarn} aria-hidden="true">!</i> 출전 불투명</li>}
          {unknown && <li><i className={styles.keyUnknown} aria-hidden="true" /> 선수 정보를 찾지 못한 자리</li>}
          {l.players.length < 11 && <li>채울 선수가 없어 {l.players.length}명만 있습니다</li>}
        </ul>
      )}
    </div>
  )
}

function TeamHead({ team, side, children }) {
  return (
    <div className={styles.head}>
      <TeamBadge team={team} size={26} />
      <strong className={styles.teamName}>{team.nameKo}</strong>
      <span className="small muted">{side}</span>
      <span className={styles.headRight}>{children}</span>
    </div>
  )
}

export default Lineups
