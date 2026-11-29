import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client.js'
import { useSeason } from '../hooks/useSeason.js'
import { derbyName, pickFeatured, rankedByElo } from '../lib/featured.js'
import { formatKstDate, formatKstTime, kstDateKey } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import MatchCard from '../components/common/MatchCard.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Icon from '../components/common/Icon.jsx'
import Segmented from '../components/common/Segmented.jsx'
import styles from './HomePage.module.css'

const STEP = 3 // 다가오는 경기: 한 번에 보여줄 라운드 수 (시안: 3라운드씩 + 더보기)
const SCOPES = [{ value: 'upcoming', label: '다가오는 경기' }, { value: 'all', label: '시즌 전체' }]
const GROUPS = [{ value: 'round', label: '라운드별' }, { value: 'date', label: '날짜별' }]
const DEFAULTS = { q: '', teamId: '', scope: 'upcoming', group: 'round' }

/** 팀 검색: 한글 이름·짧은 이름(맨시티)·영문 이름·약칭(MCI) 안에 검색어가 있으면 (대소문자 무시) */
function teamMatches(team, query) {
  const q = query.trim().toLowerCase()
  if (!q) return true
  return [team.nameKo, shortName(team), team.shortName, team.name, team.tla].some((s) => typeof s === 'string' && s.toLowerCase().includes(q))
}

// 리그 › 일정 (홈): 주요 매치(두 팀 Elo 합 상위 5경기) + 시즌 일정
// 시즌 일정 (시안 Main, 11-29 일정 탭을 합침): 필터 버튼(마우스를 올리면 오른쪽에 열림) 안에
// 팀 검색 · 팀 · 다가오는 경기(아직 안 끝난 첫 라운드부터 3라운드씩)/시즌 전체(남은 라운드 전부) · 라운드별/날짜별
function HomePage() {
  const { items, rounds, current, error, loading, reload } = useSeason()
  const [shown, setShown] = useState(STEP)
  const [filter, setFilter] = useState(DEFAULTS)
  const featured = useMemo(() => pickFeatured(current), [current])

  const teams = useMemo(() => {
    const map = new Map()
    items.forEach((m) => [m.home, m.away].forEach((t) => map.set(t.id, t)))
    return [...map.values()].sort((a, b) => a.nameKo.localeCompare(b.nameKo, 'ko'))
  }, [items])
  const { q, teamId, scope, group } = filter
  const team = teams.find((t) => t.id === Number(teamId))
  const filtering = Boolean(team || q.trim())
  const wanted = (t) => (!team || t.id === team.id) && teamMatches(t, q)

  const start = current ? rounds.indexOf(current) : rounds.length   // 다 끝났으면 남은 라운드 없음
  const left = rounds
    .slice(start)
    .map((r) => ({ ...r, matches: filtering ? r.matches.filter((m) => wanted(m.home) || wanted(m.away)) : r.matches }))
    .filter((r) => r.matches.length)
  const visible = scope === 'all' ? left : left.slice(0, shown)
  const hasMore = scope === 'upcoming' && shown < left.length
  const doneUpTo = start > 0 ? rounds[start - 1].matchday : 0   // 이 라운드까지는 다 끝남 → 결과 탭
  const byDate = group === 'date'

  const change = (patch) => {
    setFilter((f) => ({ ...f, ...patch }))
    setShown(STEP)
  }
  const active = [team, q.trim(), scope === 'all', byDate].filter(Boolean).length
  const summary = [
    team && `${team.nameKo} 경기`,
    q.trim() && `‘${q.trim()}’ 검색`,
    scope === 'all' ? `시즌 전체 · 남은 ${left.length}개 라운드` : '다가오는 경기',
    byDate && '날짜별',
    '한국 시간 기준',
  ].filter(Boolean).join(' · ')

  return (
    <div className="page">
      {loading && <StateMessage kind="loading">경기 일정을 불러오는 중이에요</StateMessage>}
      {error && (
        <StateMessage kind="error" onRetry={reload}>
          {errorMessage(error)}
        </StateMessage>
      )}
      {featured.length > 0 && <Featured matches={featured} matchday={current.matchday} />}

      <section id="schedule" className={styles.schedule} aria-labelledby="schedule-title">
        <div className={styles.scheduleHead}>
          <div className={styles.scheduleTitle}>
            <h1 id="schedule-title" className="page-title">시즌 일정</h1>
            <p className={styles.summary}>{summary}</p>
          </div>
          <ScheduleFilter filter={filter} teams={teams} active={active} onChange={change}
            onReset={() => change(DEFAULTS)} />
        </div>

        {scope === 'all' && doneUpTo > 0 && (
          <Link to="/results" className={styles.doneLink}>
            <span>
              <strong>{doneUpTo === 1 ? '1라운드' : `1–${doneUpTo}라운드`}</strong> · 끝난 경기의 점수와 예측 적중은 결과 탭에서 볼 수 있어요
            </span>
            <span className={styles.doneGo}>결과 보기 <Icon name="chevron" size={14} /></span>
          </Link>
        )}
        {!loading && !error && rounds.length === 0 && <StateMessage>아직 등록된 경기가 없어요</StateMessage>}
        {!loading && !error && rounds.length > 0 && left.length === 0 && (
          <StateMessage>
            {q.trim() ? `‘${q.trim()}’에 맞는 경기가 없어요. 아스널, 맨시티처럼 팀 이름으로 찾아 주세요` : filtering ? '조건에 맞는 남은 경기가 없어요' : '남은 경기가 없어요'}
          </StateMessage>
        )}

        {visible.map((r) => (
          <section key={r.matchday} className={styles.round} aria-labelledby={`md-${r.matchday}`}>
            <h2 id={`md-${r.matchday}`} className={byDate ? `${styles.roundTitle} ${styles.roundLine}` : styles.roundTitle}>
              {r.matchday}라운드 <span className={styles.range}>{r.range}</span>
            </h2>
            {byDate ? (
              groupByDay(r.matches).map((list) => (
                <div key={kstDateKey(list[0].kickoffAt)} className={styles.day}>
                  <h3 className={styles.dayTitle}>{formatKstDate(list[0].kickoffAt)}</h3>
                  <div className={`${styles.grid} ${styles.gridTight}`}>
                    {list.map((m) => (
                      <MatchCard key={m.id} match={m} showDate={false} dim={filtering ? (t) => !wanted(t) : undefined} />
                    ))}
                  </div>
                </div>
              ))
            ) : (
              <div className={styles.grid}>
                {r.matches.map((m) => (
                  <MatchCard key={m.id} match={m} dim={filtering ? (t) => !wanted(t) : undefined} />
                ))}
              </div>
            )}
          </section>
        ))}

        {hasMore && (
          <button type="button" className={styles.more} onClick={() => setShown((n) => n + STEP)}>
            더보기
          </button>
        )}
        {!loading && !error && left.length > 0 && !hasMore && (
          <p className={styles.end}>이후 라운드 일정은 발표되는 대로 추가돼요</p>
        )}
      </section>
      <p className={styles.note}>한국 시간 기준 · 경기를 누르면 승무패 예측을 볼 수 있어요 · 일정은 리그 사정에 따라 바뀔 수 있어요</p>
    </div>
  )
}

/**
 * 필터 버튼: 마우스를 올리거나 키보드로 들어가면 열리고(CSS), 누르면 열린 채로 고정된다(터치는 누르기로 연다).
 * 필터를 하나라도 바꾸면 고정한다: 결과에 따라 화면 길이가 바뀌어 마우스가 밖으로 밀려도 닫히지 않게.
 * 고정된 창은 닫기 · 필터 버튼 · 창 밖 누르기 · Esc로 닫는다. 넓은 화면은 일정 오른쪽 빈칸에 열려 일정을 가리지 않는다
 */
function ScheduleFilter({ filter, teams, active, onChange, onReset }) {
  const [pinned, setPinned] = useState(false)
  const box = useRef(null)
  const panelId = useId()

  useEffect(() => {
    if (!pinned) return undefined
    const onDown = (e) => {
      if (box.current && !box.current.contains(e.target)) setPinned(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setPinned(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [pinned])

  const set = (patch) => {
    onChange(patch)
    setPinned(true)
  }

  return (
    <div ref={box} className={pinned ? `${styles.filter} ${styles.filterOpen}` : styles.filter}>
      <button type="button" className={active ? `${styles.filterBtn} ${styles.filterBtnOn}` : styles.filterBtn}
        aria-expanded={pinned} aria-controls={panelId} onClick={() => setPinned((v) => !v)}>
        <Icon name="sliders" size={16} />
        필터
        {active > 0 && <span className={styles.filterCount} aria-label={`켜진 조건 ${active}개`}>{active}</span>}
      </button>
      <div id={panelId} className={styles.panelWrap}>
        <div className={styles.panel} role="group" aria-label="일정 필터">
          <label className={styles.field}>
            <span className={styles.fieldLabel}>팀 검색</span>
            <span className={styles.search}>
              <Icon name="search" size={16} className={styles.searchIcon} />
              <input type="search" value={filter.q} placeholder="맨시티, 토트넘처럼 입력" autoComplete="off"
                maxLength={30} onChange={(e) => set({ q: e.target.value })} />
              {filter.q && (
                <button type="button" className={styles.clear} aria-label="검색어 지우기" onClick={() => set({ q: '' })}>
                  <Icon name="close" size={14} />
                </button>
              )}
            </span>
          </label>
          <label className={styles.field}>
            <span className={styles.fieldLabel}>팀</span>
            <select className="select" value={filter.teamId} onChange={(e) => set({ teamId: e.target.value })}>
              <option value="">전체 {teams.length || 20}팀</option>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>{t.nameKo}</option>
              ))}
            </select>
          </label>
          <div className={styles.field}>
            <span className={styles.fieldLabel}>보기 범위</span>
            <Segmented label="보기 범위" value={filter.scope} onChange={(v) => set({ scope: v })} options={SCOPES} />
          </div>
          <div className={styles.field}>
            <span className={styles.fieldLabel}>묶어 보기</span>
            <Segmented label="묶어 보기" value={filter.group} onChange={(v) => set({ group: v })} options={GROUPS} />
          </div>
          <div className={styles.panelFoot}>
            {active > 0 && (
              <button type="button" className={styles.reset} onClick={() => { onReset(); setPinned(true) }}>
                필터 초기화
              </button>
            )}
            {pinned && (
              <button type="button" className="btn btn-sm" onClick={() => setPinned(false)}>
                닫기
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

/** 한 라운드 경기를 한국 날짜별로 (킥오프 순서는 groupByMatchday가 이미 맞춰 둠) */
function groupByDay(matches) {
  const map = new Map()
  for (const m of matches) {
    const k = kstDateKey(m.kickoffAt)
    if (!map.has(k)) map.set(k, [])
    map.get(k).push(m)
  }
  return [...map.values()]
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
