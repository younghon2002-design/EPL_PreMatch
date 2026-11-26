import { NavLink } from 'react-router-dom'
import styles from './SubTabs.module.css'

function SubTabs({ tabs, label }) {
  return (
    <nav aria-label={label} className={styles.tabs}>
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} end className={({ isActive }) => (isActive ? `${styles.tab} ${styles.active}` : styles.tab)}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}

export default SubTabs
