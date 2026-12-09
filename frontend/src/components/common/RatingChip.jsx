import { fmtRating, ratingTone } from '../../lib/ratings.js'
import styles from './RatingChip.module.css'

/** 평점 칩 (색 구간별). 평점이 없으면 '—' (small: 피치 위 작은 배지, children: 글자를 바꿀 때 — 범례) */
function RatingChip({ rating, small = false, className = '', children }) {
  const tone = ratingTone(rating)
  return (
    <span className={`${styles.chip} ${small ? styles.small : ''} ${tone ? styles[tone.key] : styles.none} ${className}`}>
      {children ?? fmtRating(rating)}
    </span>
  )
}

export default RatingChip
