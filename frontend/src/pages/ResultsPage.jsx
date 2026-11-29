import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client.js'
import { useSeason } from '../hooks/useSeason.js'
import { isFinished } from '../lib/rounds.js'
import { shortName } from '../lib/teams.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Icon from '../components/common/Icon.jsx'
import styles from './ResultsPage.module.css'

const Q_MAX = 30
const latestFirst = (a, b) => b.kickoffAt.localeCompare(a.kickoffAt) || b.id - a.id

/** 팀 검색: 한글 이름·짧은 이름(맨시티)·영문 이름·약칭(MCI) 안에 검색어가 있으면 (대소문자 무시) */
function teamMatches(team, q) {
  return [team.nameKo, shortName(team), team.shortName, team.name, team.tla].some((s) => typeof s === 'string' && s.toLowerCase().includes(q))
}

// 리그 › 결과 (시안 Results, 11-29): 끝난 경기의 팀과 스코어만. 처음엔 최근 라운드, 더보기로 모든 라운드(최신순)
// 돋보기로 팀을 찾으면 그 팀의 모든 라운드 결과. 줄을 누르면 경기 상세
function ResultsPage() {
  const { rounds, error, loading, reload } = useSeason()
  const [all, setAll] = useState(false)
  const [query, setQuery] = useState('')
  const q = query.trim().toLowerCase()

  // 끝난 경기가 있는 라운드만, 라운드·경기 모두 최신순 (진행 중인 라운드는 끝난 경기만)
  const done = useMemo(
    () =>
      rounds
        .map((r) => ({ ...r, matches: r.matches.filter(isFinished).sort(latestFirst) }))
        .filter((r) => r.matches.length)
        .reverse(),
    [rounds],
  )
  const wanted = (t) => !q || teamMatches(t, q)
  const found = q ? done.map((r) => ({ ...r, matches: r.matches.filter((m) => wanted(m.home) || wanted(m.away)) })).filter((r) => r.matches.length) : done
  const shown = q || all ? found : found.slice(0, 1)
  const count = found.reduce((n, r) => n + r.matches.length, 0)

  if (loading) return <div className="page"><StateMessage kind="loading">결과를 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  return (
    <div className="page">
      <div className={styles.head}>
        <div className={styles.headText}>
          <h1 className="page-title">경기 결과</h1>
          <p className={styles.sub}>
            {q
              ? `‘${query.trim()}’ 검색 · ${count}경기${count ? ' · 최근 라운드부터' : ''}`
              : '최근 라운드부터 · 경기를 누르면 상세를 볼 수 있어요'}
          </p>
        </div>
        <TeamSearch value={query} onChange={setQuery} />
      </div>

      {done.length === 0 && <StateMessage>아직 끝난 경기가 없어요</StateMessage>}
      {q && done.length > 0 && found.length === 0 && (
        <StateMessage>‘{query.trim()}’에 맞는 팀이 없어요. 아스널, 맨시티처럼 팀 이름으로 찾아 주세요</StateMessage>
      )}

      {shown.map((r) => (
        <section key={r.matchday} className={styles.round} aria-labelledby={`rs-${r.matchday}`}>
          <div className={styles.roundHead}>
            <h2 id={`rs-${r.matchday}`} className={styles.roundTitle}>{r.matchday}라운드</h2>
            <span className={styles.range}>{r.range}</span>
          </div>
          <ul className={styles.list}>
            {r.matches.map((m) => (
              <li key={m.id}>
                <ResultRow match={m} dim={q ? (t) => !wanted(t) : null} />
              </li>
            ))}
          </ul>
        </section>
      ))}

      {!q && !all && found.length > 1 && (
        <button type="button" className={styles.more} onClick={() => setAll(true)}>
          더보기 · 이전 라운드 전체
        </button>
      )}
      {!q && all && found.length > 1 && <p className={styles.end}>{found.at(-1).matchday}라운드까지 모두 봤어요</p>}
    </div>
  )
}

/** 돋보기만 보이다가 마우스를 올리거나 누르면 옆으로 열리는 검색 칸 (뉴스 검색과 같은 방식) */
function TeamSearch({ value, onChange }) {
  return (
    <form role="search" className={styles.search} data-open={value !== '' || undefined} onSubmit={(e) => e.preventDefault()}>
      <Icon name="search" size={17} className={styles.searchIcon} />
      <input
        type="search"
        aria-label="팀 검색"
        placeholder="팀 이름으로 결과 찾기"
        maxLength={Q_MAX}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && onChange('')}
      />
      {value !== '' && (
        <button type="button" className={styles.searchClear} aria-label="검색어 지우기" onClick={() => onChange('')}>
          <Icon name="close" size={14} />
        </button>
      )}
    </form>
  )
}

/** 한 줄: 홈 팀 · 스코어 · 원정 팀. 이긴 팀 굵게, 진 팀과 (검색 중) 고르지 않은 팀은 흐리게 */
function ResultRow({ match: m, dim }) {
  const homeWin = m.homeScore > m.awayScore
  const awayWin = m.awayScore > m.homeScore
  const homeDim = Boolean(dim?.(m.home))
  const awayDim = Boolean(dim?.(m.away))
  const cls = (win, lose, off) => [styles.team, win && !off && styles.win, (lose || off) && styles.lose].filter(Boolean).join(' ')
  return (
    <Link to={`/matches/${m.id}`} className={styles.row}
      aria-label={`${m.home.nameKo} ${m.homeScore} 대 ${m.awayScore} ${m.away.nameKo}, 경기 상세 보기`}>
      <span className={`${cls(homeWin, awayWin, homeDim)} ${styles.homeSide}`}>
        <TeamName team={m.home} />
        <TeamBadge team={m.home} size={24} />
      </span>
      <span className={styles.score}>
        <span className={awayWin || homeDim ? styles.lose : undefined}>{m.homeScore}</span>
        <span className={styles.dash}>-</span>
        <span className={homeWin || awayDim ? styles.lose : undefined}>{m.awayScore}</span>
      </span>
      <span className={cls(awayWin, homeWin, awayDim)}>
        <TeamBadge team={m.away} size={24} />
        <TeamName team={m.away} />
      </span>
    </Link>
  )
}

/** 넓은 화면은 한글 전체 이름, 좁은 화면은 짧은 이름(맨시티) */
function TeamName({ team }) {
  return (
    <span className={styles.name}>
      <span className={styles.full}>{team.nameKo}</span>
      <span className={styles.short} aria-hidden="true">{shortName(team)}</span>
    </span>
  )
}

export default ResultsPage
