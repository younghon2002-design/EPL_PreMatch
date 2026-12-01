import styles from './Pitch.module.css'

// 한 팀 선발을 세로 피치에 그린다. 아래가 골키퍼, 위가 공격 방향. 왼쪽 = 그 팀의 왼쪽(왼쪽 풀백 쪽)
// rows: 골키퍼 줄부터 앞쪽 줄까지 [[자리, ...], ...]. 자리 = {key, id, name, badge, changed, unknown}
// onPick(id): 선수를 누르면 (id가 없는 자리는 누를 수 없다). 줄 나누기는 lib/lineup.js

function short(name) {
  const n = (name ?? '').replace(/[[\]]/g, '').trim()
  if (!n) return '?'
  const num = /^선수\s*(\d+)$/.exec(n) // 샘플 자리 표시 '[선수 3]' → 3
  if (num) return num[1]
  if (/^[가-힣]/.test(n)) return n.replace(/\s+/g, '').slice(0, 2)
  const words = n.split(/\s+/)
  return words.length > 1 ? words.map((w) => w[0]).join('').slice(0, 2).toUpperCase() : n.slice(0, 3).toUpperCase()
}

function Pitch({ rows, onPick, label }) {
  return (
    <div className={styles.pitch} role="group" aria-label={label}>
      <span className={styles.half} aria-hidden="true" />
      <span className={styles.box} aria-hidden="true" />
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
  const marks = [s.badge === 'doubtful' && '출전 불투명', s.changed && '예상과 다른 선수', s.unknown && '선수 정보를 찾지 못한 자리']
    .filter(Boolean)
    .join(', ')
  const body = (
    <>
      <span className={`${styles.disc} ${s.changed ? styles.changed : ''} ${s.unknown ? styles.unknown : ''}`}>
        {s.unknown ? '?' : short(s.name)}
        {s.badge === 'doubtful' && <span className={styles.warn} aria-hidden="true">!</span>}
      </span>
      <span className={styles.name}>{name}</span>
      {s.changed && <span className={styles.tag}>바뀜</span>}
    </>
  )
  const aria = marks ? `${name} (${marks})` : name
  if (s.id && onPick) {
    return (
      <button type="button" className={styles.token} onClick={() => onPick(s.id)} aria-label={`${aria} 기록 보기`}>
        {body}
      </button>
    )
  }
  return (
    <span className={styles.token} aria-label={aria} role="img">
      {body}
    </span>
  )
}

export default Pitch
