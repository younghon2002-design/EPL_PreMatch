import { Link } from 'react-router-dom'
import SubTabs from './SubTabs.jsx'
import Icon from '../common/Icon.jsx'
import { useSeason } from '../../hooks/useSeason.js'
import { useApi } from '../../hooks/useApi.js'
import { api } from '../../api/endpoints.js'
import { formatShortDateTime } from '../../lib/time.js'
import { LEAGUE_LOGO } from '../../config/images.js'
import styles from './SectionHero.module.css'

// 섹션 헤더: 상단 메뉴 갈래의 로고·제목·설명 + 오른쪽 버튼 + 하위 탭. 모바일에서는 하위 탭만 남긴다 (시안 Mobile)
function SectionHero({ menu }) {
  const { hero, tabs } = menu
  return (
    <section className={styles.hero} aria-label={hero.title}>
      <div className={styles.inner}>
        <div className={styles.top}>
          {hero.logo && LEAGUE_LOGO ? (
            <img className={styles.logo} src={LEAGUE_LOGO} alt="" width="52" height="64" />
          ) : (
            <span className={styles.icon}>
              <Icon name={menu.icon} size={24} />
            </span>
          )}
          <div className={styles.head}>
            <span className={hero.titleFont === 'league' ? `${styles.title} ${styles.league}` : styles.title}>{hero.title}</span>
            <span className={styles.kicker}>
              {hero.kicker === 'season' ? <SeasonKicker /> : hero.kicker === 'game' ? <GameKicker /> : hero.kicker}
            </span>
          </div>
          {hero.action === 'alerts' && (
            <Link to="/alerts" className={`btn btn-pill btn-sm ${styles.action}`}>
              <Icon name="bell" size={16} /> 알림 받기
            </Link>
          )}
        </div>
        {tabs.length > 0 && <SubTabs tabs={tabs} label={`${hero.title} 하위 메뉴`} />}
      </div>
    </section>
  )
}

function SeasonKicker() {
  const { current, predictedAt } = useSeason()
  return (
    <>
      2026/27 시즌{current ? ` · ${current.matchday}라운드` : ''}
      {predictedAt ? ` · 예측 업데이트 ${formatShortDateTime(predictedAt)}` : ''}
    </>
  )
}

function GameKicker() {
  const { data } = useApi((signal) => api.leaderboard(signal), [])
  return <>가상 포인트로 승무패 맞히기 · 랭킹, 규칙, 치장{data?.participants ? ` · 참여자 ${data.participants.toLocaleString()}명` : ''}</>
}

export default SectionHero
