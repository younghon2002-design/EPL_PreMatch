import PlayerAvatar from '../common/PlayerAvatar.jsx'
import RatingChip from '../common/RatingChip.jsx'
import { fmtRating } from '../../lib/ratings.js'
import styles from './Pitch.module.css'

// 한 팀 선발을 세로 피치에 그린다. 아래가 골키퍼, 위가 공격 방향. 왼쪽 = 그 팀의 왼쪽(왼쪽 풀백 쪽)
// rows: 골키퍼 줄부터 앞쪽 줄까지 [[자리, ...], ...]. 자리 = {key, id, name, fullName, photoUrl, shirtNumber, badge, changed, unknown}
// name은 피치에 보일 짧은 이름(lib/players.js pitchNames), fullName은 전체 이름(title·aria-label)
// 원판 안은 선수 사진(없거나 못 불러오면 이니셜), 왼쪽 아래에 등번호 (12-01 선수 정보)
// onPick(id): 선수를 누르면 (id가 없는 자리는 누를 수 없다). 줄 나누기는 lib/lineup.js
// 12-09 시안: 평점(rating)은 오른쪽 위 색 칩, 그 경기 최고 평점(best)은 오른쪽 아래 별, 골(goals)은 왼쪽 위 공

function Pitch({ rows, onPick, label }) {
  return (
    <div className={styles.pitch} role="group" aria-label={label}>
      <span className={styles.frame} aria-hidden="true" />
      <span className={styles.half} aria-hidden="true" />
      <span className={styles.spot} aria-hidden="true" />
      <span className={styles.arc} aria-hidden="true" />
      <span className={styles.box} aria-hidden="true" />
      <span className={styles.six} aria-hidden="true" />
      <div className={styles.rows}>
        {rows.map((row, i) => (
          <div key={i} className={styles.row}>
            {row.map((s) => (
              <Token key={s.key} slot={s} onPick={onPick} />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

/** 피치 위 선수 한 명 (PitchFull도 같이 쓴다) */
export function Token({ slot: s, onPick }) {
  const name = s.unknown ? '미확인' : s.name
  const full = s.unknown ? name : s.fullName ?? s.name
  const marks = [s.rating != null && `평점 ${fmtRating(s.rating)}`, s.goals > 0 && `${s.goals}골`, s.best && '이 경기 최고 평점',
    s.badge === 'doubtful' && (s.why ?? '출전 불투명'), s.changed && '예상과 다른 선수', s.unknown && '선수 정보를 찾지 못한 자리']
    .filter(Boolean)
    .join(', ')
  const body = (
    <>
      <span className={`${styles.disc} ${s.changed ? styles.changed : ''} ${s.unknown ? styles.unknown : ''}`}>
        {s.unknown ? '?' : <PlayerAvatar player={{ photoUrl: s.photoUrl, name: full }} size={null} className={styles.face} />}
        {s.shirtNumber != null && !s.unknown && <span className={styles.num} aria-hidden="true">{s.shirtNumber}</span>}
        {s.badge === 'doubtful' && <span className={styles.warn} aria-hidden="true">?</span>}
        {s.rating != null && <span className={styles.rate} aria-hidden="true"><RatingChip rating={s.rating} small /></span>}
        {s.best && (
          <span className={styles.best} aria-hidden="true">
            <svg width="10" height="10" viewBox="0 0 24 24"><path d="M12 2.5 L14.9 8.6 L21.5 9.3 L16.5 13.8 L17.9 20.4 L12 17 L6.1 20.4 L7.5 13.8 L2.5 9.3 L9.1 8.6 Z" fill="currentColor" /></svg>
          </span>
        )}
        {s.goals > 0 && (
          <span className={styles.goal} aria-hidden="true">
            <svg width="12" height="12" viewBox="0 0 24 24"><path d="M12 2 A10 10 0 1 0 12.001 2 Z M12 7.2 L15.6 9.8 L14.2 14 H9.8 L8.4 9.8 Z" fill="currentColor" fillRule="evenodd" /></svg>
            {s.goals > 1 && <b>{s.goals}</b>}
          </span>
        )}
      </span>
      <span className={styles.name}>{name}</span>
      {s.changed && <span className={styles.tag}>바뀜</span>}
    </>
  )
  const aria = marks ? `${full} (${marks})` : full
  // 마우스를 올리면 이름과 출전 불투명 이유 (12-09 시안: ? 표시)
  const title = s.unknown ? undefined : s.badge === 'doubtful' ? `${full} · ${s.why ?? '출전 불투명'}` : full
  if (s.id && onPick) {
    return (
      <button type="button" className={styles.token} onClick={() => onPick(s.id)} aria-label={`${aria} 기록 보기`} title={title}>
        {body}
      </button>
    )
  }
  return (
    <span className={styles.token} aria-label={aria} role="img" title={title}>
      {body}
    </span>
  )
}

export default Pitch
