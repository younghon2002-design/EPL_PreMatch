import SubTabs from './SubTabs.jsx'
import styles from './SectionHero.module.css'

// 섹션 헤더: 상단 메뉴 갈래의 제목·설명 + 하위 탭 (시안의 'Premier League' 영역)
function SectionHero({ menu }) {
  const { hero, tabs } = menu
  return (
    <section className={styles.hero} aria-label={hero.title}>
      <div className={styles.inner}>
        <div className={styles.head}>
          <span className={hero.titleFont === 'league' ? `${styles.title} ${styles.league}` : styles.title}>{hero.title}</span>
          <span className={styles.kicker}>{hero.kicker}</span>
        </div>
        {tabs.length > 0 && <SubTabs tabs={tabs} label={`${hero.title} 하위 메뉴`} />}
      </div>
    </section>
  )
}

export default SectionHero
