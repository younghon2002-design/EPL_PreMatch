import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client.js'
import { useSeason } from '../hooks/useSeason.js'
import { derbyName, pickFeatured, rankedByElo } from '../lib/featured.js'
import { formatKstDate, formatKstTime } from '../lib/time.js'
import MatchCard from '../components/common/MatchCard.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Icon from '../components/common/Icon.jsx'
import styles from './HomePage.module.css'

const STEP = 3 // 한 번에 보여줄 라운드 수 (시안: 3라운드씩 + 더보기)
const NOTICE_MS = 6000 // 다른 화면이 넘긴 한 줄 알림을 보여 주는 시간

// 리그 › 일정 (홈, 11-29 일정 탭을 합침): 주요 매치(두 팀 Elo 합 상위 5경기) + 시즌 일정 (아직 안 끝난 첫 라운드부터 3라운드씩)
function HomePage() {
  const { rounds, current, error, loading, reload } = useSeason()
  const [shown, setShown] = useState(STEP)
  const featured = useMemo(() => pickFeatured(current), [current])
  const { pathname, search, hash, state } = useLocation()
  const navigate = useNavigate()

  // 한 줄 알림: 다른 화면이 navigate('/', { state: { notice } })로 넘긴 문구 (예: 프로필 삭제 뒤). 사이트에 토스트가 따로 없어서 홈 위쪽에 한 줄.
  // 홈이 열릴 때 한 번만 담아 두고 주소의 state는 바로 지운다 → 새로고침·뒤로 가기로 다시 나오지 않는다. NOTICE_MS 뒤 사라진다
  const [notice, setNotice] = useState(() => (typeof state?.notice === 'string' ? state.notice : null))
  useEffect(() => {
    if (state?.notice) navigate({ pathname, search, hash }, { replace: true, state: null })
  }, [state, pathname, search, hash, navigate])
  useEffect(() => {
    if (!notice) return
    const t = setTimeout(() => setNotice(null), NOTICE_MS)
    return () => clearTimeout(t)
  }, [notice])

  // 예전 /fixtures 주소(→ /#schedule): ScrollToTop은 0.3초 뒤 한 번만 찾으니, 경기 일정이 늦게 오면 다 불러온 뒤 한 번 더
  useEffect(() => {
    if (!loading && hash === '#schedule') document.getElementById('schedule')?.scrollIntoView({ block: 'start' })
  }, [loading, hash])

  const start = current ? rounds.indexOf(current) : 0
  const visible = rounds.slice(start, start + shown)
  const hasMore = start + shown < rounds.length

  return (
    <div className="page">
      {notice && <p className={styles.notice} role="status">{notice}</p>}
      {loading && <StateMessage kind="loading">경기 일정을 불러오는 중입니다</StateMessage>}
      {error && (
        <StateMessage kind="error" onRetry={reload}>
          {errorMessage(error)}
        </StateMessage>
      )}
      {featured.length > 0 && <Featured matches={featured} matchday={current.matchday} />}

      {/* id: 예전 /fixtures 주소는 여기로 온다 (App.jsx) */}
      <h1 id="schedule" className={`page-title ${styles.scheduleTitle}`}>시즌 일정</h1>
      {!loading && !error && rounds.length === 0 && <StateMessage>아직 등록된 경기가 없습니다</StateMessage>}

      {visible.map((r) => (
        <section key={r.matchday} className={styles.round} aria-labelledby={`md-${r.matchday}`}>
          <h2 id={`md-${r.matchday}`} className={styles.roundTitle}>
            {r.matchday}라운드 <span className={styles.range}>{r.range}</span>
          </h2>
          <div className={styles.grid}>
            {r.matches.map((m) => (
              <MatchCard key={m.id} match={m} />
            ))}
          </div>
        </section>
      ))}

      {hasMore && (
        <button type="button" className={styles.more} onClick={() => setShown((n) => n + STEP)}>
          더보기
        </button>
      )}
      {!loading && !error && rounds.length > 0 && !hasMore && (
        <p className={styles.end}>이후 라운드 일정은 발표되는 대로 추가됩니다</p>
      )}
      <p className={styles.note}>한국 시간 기준 · 경기를 누르면 승무패 예측을 볼 수 있습니다 · 일정은 리그 사정에 따라 변경될 수 있습니다</p>
    </div>
  )
}

// 주요 매치: 왼쪽 큰 카드 + 오른쪽 목록(누르면 큰 카드가 바뀜). 모바일은 큰 카드 + 가로로 넘기는 칩
function featuredNote(matches) {
  const n = rankedByElo(matches)
  if (n === matches.length) return `두 팀 Elo 합 상위 ${n}경기`
  if (n === 0) return `킥오프 순 ${matches.length}경기`
  return `Elo 합 상위 ${n}경기 + 킥오프 순`
}

function Featured({ matches, matchday }) {
  const [selectedId, setSelectedId] = useState(matches[0].id)
  const m = matches.find((x) => x.id === selectedId) ?? matches[0]
  const derby = derbyName(m)

  return (
    <section className={styles.featured} aria-labelledby="featured-title">
      <h2 id="featured-title" className="sr-only">
        이번 라운드 주요 매치
      </h2>
      <article className={styles.hero}>
        <div className={styles.heroTop}>
          <span className="badge badge-accent">주요 매치</span>
          {derby && <span className={`badge badge-warning ${styles.mobileOnly}`}>{derby}</span>}
          <span className={styles.heroWhen}>
            {matchday}라운드 · {formatKstDate(m.kickoffAt)} {formatKstTime(m.kickoffAt)}
          </span>
        </div>
        <div className={styles.heroBody}>
          <HeroTeam team={m.home} />
          <div className={styles.heroCenter}>
            <span className={styles.vs}>VS</span>
            <span className={styles.heroTime}>{formatKstTime(m.kickoffAt)}</span>
            <span className={styles.heroDate}>{formatKstDate(m.kickoffAt)}</span>
            {derby && <span className={`badge badge-warning ${styles.desktopOnly}`}>{derby}</span>}
          </div>
          <HeroTeam team={m.away} />
        </div>
        <div className={styles.heroActions}>
          <Link to={`/matches/${m.id}`} className="btn btn-light btn-pill">
            승무패 예측 보기 <Icon name="chevron" size={16} />
          </Link>
        </div>
      </article>

      <div className={styles.list}>
        <div className={styles.listHead}>
          <span>이번 라운드 주요 매치</span>
          <span className={styles.listNote}>{featuredNote(matches)}</span>
        </div>
        <ul className={styles.items}>
          {matches.map((x) => (
            <li key={x.id}>
              <button type="button" className={x.id === m.id ? `${styles.item} ${styles.itemOn}` : styles.item}
                aria-pressed={x.id === m.id} onClick={() => setSelectedId(x.id)}>
                <span className={styles.itemBadges}>
                  <TeamBadge team={x.home} size={22} />
                  <TeamBadge team={x.away} size={22} />
                </span>
                <span className={styles.itemText}>
                  <span className={styles.itemLabel}>{x.id === m.id ? '지금 보는 경기' : `${matchday}라운드`}</span>
                  <span className={styles.itemName}>
                    {x.home.nameKo} vs {x.away.nameKo}
                  </span>
                  <span className={styles.itemWhen}>
                    {formatKstDate(x.kickoffAt)} {formatKstTime(x.kickoffAt)}
                  </span>
                </span>
                <span className={styles.chipName}>
                  {x.home.tla} vs {x.away.tla}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function HeroTeam({ team }) {
  return (
    <Link to={`/teams/${team.id}`} className={styles.heroTeam}>
      <TeamBadge team={team} size={68} />
      <span className={styles.heroName}>{team.nameKo}</span>
    </Link>
  )
}

export default HomePage
