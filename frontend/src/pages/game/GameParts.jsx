import { useState } from 'react'
import { MODEL_NAME } from '../../lib/model.js'
import { fmtPct } from '../../lib/prob.js'
import { fmtX } from '../../lib/points.js'
import { shortName } from '../../lib/teams.js'
import TeamBadge from '../../components/common/TeamBadge.jsx'
import styles from './Game.module.css'

// 예측 게임 화면들이 같이 쓰는 조각

/** 모델 기준선과 나 (랭킹 요약 카드) */
export function modelAndMe(lb) {
  const rows = [{ kind: 'model', label: MODEL_NAME, ...lb.model }]   // 서버·브라우저 이름과 상관없이 화면 이름으로
  if (lb.me) rows.unshift({ kind: 'me', label: '내 순위', ...lb.me })
  return rows
}

export function LeaderboardNote({ lb }) {
  const model = `기준선은 26/27 끝난 경기마다 자기 예측에 ${lb.model.stake}P를 썼다고 계산해요`
  if (lb.scope === 'browser') {
    return (
      <p className="note">
        {lb.me && lb.me.profit !== 0 ? (lb.meAboveModel ? '지금은 내가 모델보다 앞서요. ' : '아직 모델이 앞서요. ') : ''}
        전체 랭킹은 서버 연결 후 열려요 (지금 기록은 이 브라우저에만 있어요) · {model}
      </p>
    )
  }
  return (
    <p className="note">
      {MODEL_NAME}(기준선)보다 위에 있는 사람 <strong>{lb.aboveModel.toLocaleString()}명</strong> · {model}
      {lb.scope === 'sample' ? ' · 다른 참여자는 샘플이에요' : ''}
    </p>
  )
}

/** 시즌 특별 예측 한 줄: 엠블럼 · 팀 · 확률 막대 · 확률 · 보상 배수 · 고름 표시 (줄 전체가 버튼) */
function SeasonRow({ o, picked, disabled, onPick }) {
  const name = o.team ? shortName(o.team) : o.label
  return (
    <button
      type="button"
      className={styles.teamRow}
      aria-pressed={picked}
      aria-label={`${name} 우승 · 모델 ${fmtPct(o.p)} · 보상 ${o.multiplier.toFixed(2)}배`}
      disabled={disabled}
      onClick={onPick}
    >
      <span className={styles.teamCrest}>{o.team && <TeamBadge team={o.team} size={24} />}</span>
      <span className={styles.teamName}>{name}</span>
      <span className={styles.teamBar} aria-hidden="true">
        <span style={{ width: `${Math.max(o.p * 100, 0.5)}%` }} />
      </span>
      <strong className={styles.teamPct}>{fmtPct(o.p)}</strong>
      <span className={styles.teamX}>{fmtX(o.multiplier)}</span>
      <span className={styles.check} aria-hidden="true">{picked ? '✓' : ''}</span>
    </button>
  )
}

/**
 * 우승팀 고르기: 상위 4팀은 늘 보이고, 나머지는 '그 외 팀'을 누르면 펼친다 (11-30 시안).
 * 서버가 아직 '그 외 팀'(teamId 0) 하나로 묶어 주면 그 줄을 그대로 보여 준다
 */
export function SeasonOptions({ options, value, onPick, disabled }) {
  const [open, setOpen] = useState(false)
  const head = options.slice(0, 4)
  const rest = options.slice(4)
  const lumped = rest.length > 0 && rest.every((o) => !o.team)
  const restPicked = rest.find((o) => o.teamId === value)
  const shown = open || Boolean(restPicked)
  const row = (o) => <SeasonRow key={o.teamId} o={o} picked={value === o.teamId} disabled={disabled} onPick={() => onPick(o.teamId)} />
  return (
    <div className={styles.teamList} role="group" aria-label="우승팀 고르기">
      {head.map(row)}
      {lumped && rest.map(row)}
      {!lumped && rest.length > 0 && (
        <>
          <button
            type="button"
            className={styles.moreRow}
            aria-expanded={shown}
            data-picked={Boolean(restPicked) || undefined}
            onClick={() => setOpen(!shown)}
            disabled={Boolean(restPicked)}
          >
            <span>그 외 팀 {restPicked ? `· ${shortName(restPicked.team)} 고름` : `${rest.length}팀 더 보기`}</span>
            {!restPicked && <span className="small muted">{shown ? '접기 ▲' : '펼치기 ▼'}</span>}
          </button>
          {shown && rest.map(row)}
        </>
      )}
    </div>
  )
}

/** 참여 포인트 칩 */
export function StakeChips({ stakes, value, onPick, disabled, label = '참여 포인트' }) {
  return (
    <div className={styles.chips} role="group" aria-label={label}>
      {stakes.map((a) => (
        <button key={a} type="button" className={styles.chip} aria-pressed={value === a} disabled={disabled} onClick={() => onPick(a)}>
          {a.toLocaleString()}P
        </button>
      ))}
    </div>
  )
}
