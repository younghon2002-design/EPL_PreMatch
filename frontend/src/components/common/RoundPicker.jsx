import Icon from './Icon.jsx'
import styles from './RoundPicker.module.css'

/**
 * 라운드 선택기 (홈 일정 시안 E): [<] [N라운드 ▾ / 날짜 · N / 38] [>]
 * 가운데 글자는 보이기만 하고(aria-hidden), 그 위를 투명한 네이티브 select가 덮는다 → 키보드·모바일 선택창은 브라우저 것 그대로
 * rounds: groupByMatchday 결과, value: 고른 라운드 번호, current: 지금 라운드 번호, total: 고를 수 있는 라운드 수
 */
function RoundPicker({ rounds, value, current, total, onChange }) {
  const byNumber = new Map(rounds.map((r) => [r.matchday, r]))
  const dots = byNumber.get(value)?.dots
  const numbers = Array.from({ length: total }, (_, i) => i + 1)
  const optionLabel = (n) => [`${n}라운드`, byNumber.get(n)?.dots, n === current && '이번 라운드'].filter(Boolean).join(' · ')

  return (
    <div className={styles.picker}>
      <button type="button" className={styles.arrow} aria-label="이전 라운드" disabled={value <= 1} onClick={() => onChange(value - 1)}>
        <Icon name="back" size={18} />
      </button>
      <div className={styles.center}>
        <span className={styles.label} aria-hidden="true">
          <span className={styles.name}>
            {value}라운드
            {value === current && <span className={styles.dot} />}
            <Icon name="chevron" size={13} stroke={2.2} className={styles.caret} />
          </span>
          <span className={styles.sub}>
            {dots ? `${dots} · ` : ''}
            {value} / {total}
          </span>
        </span>
        <select className={styles.select} aria-label="라운드 선택" value={value} onChange={(e) => onChange(Number(e.target.value))}>
          {numbers.map((n) => (
            <option key={n} value={n}>
              {optionLabel(n)}
            </option>
          ))}
        </select>
      </div>
      <button type="button" className={styles.arrow} aria-label="다음 라운드" disabled={value >= total} onClick={() => onChange(value + 1)}>
        <Icon name="chevron" size={18} />
      </button>
    </div>
  )
}

export default RoundPicker
