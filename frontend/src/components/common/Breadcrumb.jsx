import { Link } from 'react-router-dom'
import styles from './Breadcrumb.module.css'

// 상세 화면 위의 경로 (예: 팀 레이팅 › 아스날)
function Breadcrumb({ items }) {
  return (
    <nav aria-label="현재 위치" className={styles.crumb}>
      {items.map((it, i) => (
        <span key={i} className={styles.part}>
          {i > 0 && <span className={styles.sep} aria-hidden="true">›</span>}
          {it.to ? <Link to={it.to}>{it.label}</Link> : <span aria-current="page">{it.label}</span>}
        </span>
      ))}
    </nav>
  )
}

export default Breadcrumb
