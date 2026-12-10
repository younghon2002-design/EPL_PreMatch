import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { store } from '../api/local/store.js'
import { useAuth } from '../context/auth.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { NEWS_SORTS, NEWS_V2_ON, countClick, matchesQuery, newsView, recommend } from '../lib/news.js'
import { nextMatch } from '../lib/rounds.js'
import { formatRelative, formatShortDateTime, kstDateKey } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import Icon from '../components/common/Icon.jsx'
import { NEWS_DEFAULT_IMAGE, teamHeroImage } from '../config/images.js'
import styles from './NewsPage.module.css'

const SIZE = 12          // 왼쪽 목록 한 번에 받는 기사 수 (맨 앞 1건은 주요 뉴스 카드)
const FAV_SIZE = 8       // 응원 팀 칸: 처음 3건, 화살표로 펼치면 8건까지
const FAV_FOLDED = 3
const REC_LIMIT = 3
const Q_MIN = 2
const Q_MAX = 50
const BIG_PHOTO_MIN = 800   // 이보다 좁은 사진은 큰 카드에 늘리지 않는다 (BBC 썸네일 240px)
const FAV_KEY = 'news:team'   // 이 브라우저에 저장하는 응원 팀 (null = 고르지 않음, 없으면 프로필 응원 팀)

// 리그 › 주요 뉴스 (시안 News, 11-26 확정)
// - 맨 위: 주요 뉴스 1건을 폭 전체 카드로. 평소엔 제목만, 마우스를 올리거나 포커스하면 요약·팀·원문 보기
//   (주요 기사 표시가 API에 없어서 가장 최신 기사. 기사 사진(imageUrl)이 오기 전에는 팀 엠블럼 배경)
// - 정렬: 최신순 · 조회순(VITE_NEWS_V2=on, 최근 7일 많이 눌린 순) · 돋보기 검색(V2면 서버 q, 아니면 불러온 기사 안에서)
// - 오른쪽: 내 응원 팀 기사(3건, 화살표로 펼치기) · 추천 3건(다음 상대 기사 → 최신 기사)
// 제목·요약은 AI 출력이라 텍스트로만 그리고, 링크·사진 주소는 http(s)일 때만 쓴다 (lib/news.js newsView)
function NewsPage() {
  const { user } = useAuth()
  const [sort, setSort] = useState('latest')
  const [query, setQuery] = useState('')
  const [pages, setPages] = useState(1)
  const [storedFav, setStoredFav] = useState(() => store.get(FAV_KEY, undefined))
  const favId = storedFav === undefined ? user?.teamId ?? null : storedFav

  const teams = useApi((signal) => api.teams(signal), [])
  const season = useSeason()
  // '기사 더 보기'로 늘린 페이지까지 한 번에 받는다 (앞 페이지는 client 캐시라 다시 받지 않는다)
  // → 목록을 effect 안에서 쌓지 않아도 된다 (lint set-state-in-effect)
  const list = useApi(async (signal) => {
    const res = []
    for (let p = 0; p < pages; p += 1) res.push(await api.news({ page: p, size: SIZE, ...(sort === 'views' ? { sort } : {}) }, signal))
    return res
  }, [pages, sort])
  const items = useMemo(() => {
    const seen = new Set()
    return (list.data ?? []).flatMap((r) => r.items).filter((n) => !seen.has(n.id) && seen.add(n.id))
  }, [list.data])
  const hasNext = list.data?.at(-1)?.hasNext ?? false
  const changeSort = (key) => {
    setSort(key)
    setPages(1)
  }

  const searching = query.trim() !== ''
  // 서버 검색 q는 2~50자 (입력칸 maxLength 50, 한 글자는 보내지 않고 안내)
  const tooShort = NEWS_V2_ON && searching && query.trim().length < Q_MIN
  const q = useDebounced(query.trim(), 300)
  const serverSearch = useApi(
    (signal) => (NEWS_V2_ON && q.length >= Q_MIN ? api.news({ q: q.slice(0, Q_MAX), size: 30 }, signal) : Promise.resolve(null)),
    [q],
  )
  const found = useMemo(() => {
    if (!searching) return []
    if (NEWS_V2_ON) return serverSearch.data?.items ?? []
    return items.filter((n) => matchesQuery(n, query))
  }, [items, query, searching, serverSearch.data])
  const popular = useApi((signal) => (NEWS_V2_ON ? api.news({ sort: 'views', size: 10 }, signal) : Promise.resolve(null)), [])
  // 주요 뉴스 카드는 정렬과 상관없이 가장 최신 기사 (최신순 첫 페이지와 같은 주소라 client 캐시로 다시 받지 않는다)
  const latestFirst = useApi((signal) => api.news({ page: 0, size: SIZE }, signal), [])
  const lead = latestFirst.data?.items?.[0] ?? null
  // 최신순 목록에서는 주요 뉴스와 겹치는 첫 기사를 빼고, 조회순은 순위가 어긋나지 않게 그대로 둔다
  const rest = useMemo(() => (sort === 'latest' ? items.filter((n) => n.id !== lead?.id) : items), [items, lead, sort])
  const groups = useMemo(() => (sort === 'latest' ? groupByDay(rest) : [['', rest]]), [rest, sort])

  // 응원 팀과 다음 상대
  const favTeam = (teams.data?.items ?? []).find((t) => t.id === favId) ?? null
  const next = favId ? nextMatch(season.items, favId) : null
  const opponent = next ? (next.home.id === favId ? next.away : next.home) : null
  const favNews = useApi((signal) => (favId ? api.news({ team: favId, size: FAV_SIZE }, signal) : Promise.resolve(null)), [favId])
  const oppNews = useApi((signal) => (opponent ? api.news({ team: opponent.id, size: 6 }, signal) : Promise.resolve(null)), [opponent?.id])
  const recs = recommend({ favId, opponent, opponentNews: oppNews.data?.items ?? [], popular: popular.data?.items ?? [], latest: items,
    exclude: lead ? [lead.id] : [], limit: REC_LIMIT })

  const chooseFav = (id) => {
    store.set(FAV_KEY, id)
    setStoredFav(id)
  }

  return (
    <div className="page">
      <h1 className="page-title">주요 뉴스</h1>

      {!searching && lead && <LeadArticle n={lead} />}

      <div className={styles.bar}>
        {searching && (
          <p className={styles.found} role="status">
            {tooShort
              ? '두 글자 이상 입력해 주세요'
              : NEWS_V2_ON && (serverSearch.loading || q !== query.trim())
              ? `‘${query.trim()}’ 찾는 중…`
              : `‘${query.trim()}’ 검색 결과 ${found.length}건${!NEWS_V2_ON && hasNext ? ' · 지금까지 불러온 기사 중' : ''}`}
          </p>
        )}
        <div className={styles.tools}>
          <NewsSearch value={query} onChange={setQuery} />
          {NEWS_SORTS.length > 1 && (
            <div className={styles.sorts} role="group" aria-label="정렬">
              {NEWS_SORTS.map((o) => (
                <button key={o.key} type="button" aria-pressed={sort === o.key} onClick={() => changeSort(o.key)}>{o.label}</button>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="split">
        <div className={styles.main}>
          {list.loading && items.length === 0 && <StateMessage kind="loading">뉴스를 불러오는 중입니다</StateMessage>}
          {list.error && <StateMessage kind="error" onRetry={list.reload}>{errorMessage(list.error)}</StateMessage>}
          {!list.loading && !list.error && items.length === 0 && <StateMessage>아직 뉴스가 없습니다</StateMessage>}

          {searching ? (
            found.length > 0 ? (
              <ul className="list-plain">
                {found.map((n) => <li key={n.id} className={`${styles.item} fx-row`}><Article n={n} /></li>)}
              </ul>
            ) : (
              items.length > 0 && !tooShort && !(NEWS_V2_ON && (serverSearch.loading || q !== query.trim())) && (
                <StateMessage>‘{query.trim()}’ 검색 결과가 없습니다. 팀이나 선수 이름으로 다시 찾아보세요</StateMessage>
              )
            )
          ) : (
            groups.map(([label, group], gi) => (
              <section key={label || gi} aria-label={label || '최근 7일 많이 본 순'}>
                {label && <h2 className={styles.day}>{label}</h2>}
                <ul className="list-plain">
                  {group.map((n, i) => (
                    <li key={n.id} className={`${styles.item} fx-row`}>
                      <Article n={n} rank={sort === 'views' ? i + 1 : null} />
                    </li>
                  ))}
                </ul>
              </section>
            ))
          )}

          {hasNext && !(searching && NEWS_V2_ON) && (
            <button type="button" className="btn btn-center" disabled={list.loading} onClick={() => setPages((p) => p + 1)}>
              기사 더 보기
            </button>
          )}
        </div>

        <aside>
          <FavTeamNews
            team={favTeam}
            favId={favId}
            teams={teams.data?.items ?? []}
            news={favNews}
            profileTeam={user?.team ?? null}
            onChoose={chooseFav}
          />
          <RecommendedNews recs={recs} favTeam={favTeam} />
        </aside>
      </div>

      <p className={styles.notice}>제목·요약은 AI가 한국어로 정리했습니다 · 기사 원문과 사진은 각 언론사 사이트에 있습니다</p>
    </div>
  )
}

/** 기사 링크 (원문 주소가 안전할 때만). 누르면 새 탭이 열리기 직전에 클릭 수를 보낸다 (하루 한 번, lib/news countClick) */
function NewsLink({ n, href, className, children, ...rest }) {
  if (!href) return <span className={className}>{children}</span>
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={className} onClick={() => countClick(n.id)} onAuxClick={() => countClick(n.id)} {...rest}>
      {children}
    </a>
  )
}

const when = (iso) => (Date.now() - new Date(iso).getTime() < 86400000 ? formatRelative(iso) : formatShortDateTime(iso))

/**
 * 주요 뉴스: 폭 전체 카드
 * - 기사 사진이 크면(가로 800px 이상) 카드 전체 배경, 작으면(BBC는 240px) 흐린 배경 + 오른쪽에 원래 크기로 작게
 * - 사진 오른쪽 위에 © 언론사
 * - 사진이 없으면 관련 팀 대문 이미지 → 구단 엠블럼, 팀이 없는 리그 전체 기사는 기본 이미지
 */
function LeadArticle({ n }) {
  const v = newsView(n)
  const [broken, setBroken] = useState(false)
  const [small, setSmall] = useState(false)
  const photo = v.image && !broken ? v.image : null
  const teamImg = teamHeroImage(n.teams?.[0]?.tla)
  return (
    <NewsLink n={n} href={v.href} className={`${styles.hero} fx-card fx-zoom`}>
      {photo ? (
        <>
          <img
            className={small ? styles.heroBlur : `${styles.heroImg} fx-img`}
            src={photo}
            alt=""
            referrerPolicy="no-referrer"
            onLoad={(e) => setSmall(e.currentTarget.naturalWidth < BIG_PHOTO_MIN)}
            onError={() => setBroken(true)}
          />
          {small && <img className={styles.heroInset} src={photo} alt="" referrerPolicy="no-referrer" />}
          <span className={styles.heroCredit}>© {v.source}</span>
        </>
      ) : teamImg ? (
        <img className={`${styles.heroImg} fx-img`} src={teamImg} alt="" />
      ) : n.teams?.length ? (
        <span className={styles.heroCrests} aria-hidden="true">
          {n.teams.slice(0, 2).map((t) => <TeamBadge key={t.id} team={t} size={150} />)}
        </span>
      ) : (
        <img className={`${styles.heroImg} fx-img`} src={NEWS_DEFAULT_IMAGE} alt="" />
      )}
      <span className={styles.heroShade} aria-hidden="true" />
      <span className={styles.heroBody}>
        <span className={styles.heroMeta}>
          <span className={styles.heroBadge}>주요 뉴스</span> {v.source} · {when(n.publishedAt)}
        </span>
        <span className={styles.heroTitle}>{v.headline}</span>
        <span className={styles.heroMore}>
          {v.summary && <span className={styles.heroDesc}>{v.summary}</span>}
          <span className={styles.heroFoot}>
            <Tags teams={n.teams} light />
            {v.href && <span className={styles.heroLink}>원문 보기 <Icon name="external" size={14} /></span>}
          </span>
        </span>
      </span>
    </NewsLink>
  )
}

function Article({ n, rank }) {
  const v = newsView(n)
  return (
    <article className={styles.row}>
      <div className={styles.rowText}>
        <p className={styles.meta}>
          {rank && <strong>{rank}위 ·</strong>} {v.source} · {when(n.publishedAt)}
          {rank && typeof n.clickCount === 'number' && <> · 조회 {n.clickCount.toLocaleString('ko-KR')}회</>}
        </p>
        <h3 className={styles.title}>
          <NewsLink n={n} href={v.href}>{v.headline}</NewsLink>
        </h3>
        {v.summary && <p className={styles.desc}>{v.summary}</p>}
        <Tags teams={n.teams} />
      </div>
      <Thumb n={n} v={v} className={styles.thumb} badge={44} />
    </article>
  )
}

/**
 * 기사 사진 + © 언론사. 없거나 못 불러오면 관련 팀 대문 이미지 → 구단 엠블럼,
 * 팀이 없는 리그 전체 기사는 기본 이미지
 */
function Thumb({ n, v, className, badge }) {
  const [broken, setBroken] = useState(false)
  if (v.image && !broken) {
    return (
      <span className={`${className} ${styles.photo}`}>
        <img src={v.image} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
        <span className={styles.credit}>© {v.source}</span>
      </span>
    )
  }
  // 대체 카드 (Athletic은 사진이 거의 없어서 기사 1/3쯤이 이걸 쓴다 → 사진 카드처럼 보이게)
  // 팀 대표 이미지가 있으면 깔고 엠블럼을 얹는다. 리그 전체 기사는 기본 그림. 큰 칸엔 아래에 언론사 이름
  const ts = (n.teams ?? []).slice(0, 2)
  const teamImg = teamHeroImage(ts[0]?.tla)
  const bg = teamImg ?? (ts.length ? null : NEWS_DEFAULT_IMAGE)
  return (
    <span className={`${className} ${styles.fallback}`} aria-hidden="true">
      {bg && <img className={styles.fallbackImg} src={bg} alt="" loading="lazy" />}
      {ts.length > 0 && (
        <span className={styles.fallbackCrests}>
          {ts.map((t) => <TeamBadge key={t.id} team={t} size={ts.length > 1 ? Math.round(badge * 0.8) : badge} />)}
        </span>
      )}
      {badge >= 40 && <span className={styles.fallbackSrc}>{v.source}</span>}
    </span>
  )
}

function Tags({ teams, light }) {
  if (!teams?.length) return null
  return (
    <span className={styles.tags}>
      {teams.map((t) => <span key={t.id} className={light ? styles.tagLight : 'badge'}>{shortName(t)}</span>)}
    </span>
  )
}

/** 돋보기 버튼. 마우스를 올리거나 누르면 옆으로 열리고, 검색어가 있으면 열린 채로 둔다 */
function NewsSearch({ value, onChange }) {
  return (
    <form role="search" className={styles.search} data-open={value !== '' || undefined} onSubmit={(e) => e.preventDefault()}>
      <Icon name="search" size={17} className={styles.searchIcon} />
      <input
        type="search"
        aria-label="뉴스 검색"
        placeholder="팀, 선수, 키워드 검색"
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

/** 오른쪽 위: 내 응원 팀 기사. 팀 이름 옆 화살표로 3건 ↔ 8건, '팀 바꾸기'로 고르기 */
function FavTeamNews({ team, favId, teams, news, profileTeam, onChoose }) {
  const [picking, setPicking] = useState(false)
  const [open, setOpen] = useState(false)
  const showPicker = picking || !favId
  const all = news.data?.items ?? []
  const shown = all.slice(0, open ? FAV_SIZE : FAV_FOLDED)
  const name = team ? shortName(team) : ''

  const choose = (id) => {
    onChoose(id)
    setPicking(false)
    setOpen(false)
  }

  return (
    <section className={`panel ${styles.side}`} aria-labelledby="fav-news">
      <div className={styles.sideHead}>
        <h2 id="fav-news" className={styles.sideTitle}>
          <Icon name="star" size={16} />
          {favId ? `${name || '내 응원 팀'} 뉴스` : '내 응원 팀 뉴스'}
          {favId && !showPicker && all.length > FAV_FOLDED && (
            <button
              type="button"
              className={styles.more}
              aria-expanded={open}
              aria-controls="fav-news-list"
              aria-label={open ? `${name} 기사 접기` : `${name} 기사 더 보기`}
              title={open ? '접기' : '기사 더 보기'}
              data-open={open || undefined}
              onClick={() => setOpen((o) => !o)}
            >
              <Icon name="chevron" size={16} stroke={2.4} />
            </button>
          )}
        </h2>
        {favId != null && (
          <button type="button" className="btn btn-sm" aria-expanded={showPicker} onClick={() => setPicking((p) => !p)}>
            <Icon name="sliders" size={14} /> {picking ? '닫기' : '팀 바꾸기'}
          </button>
        )}
      </div>

      {showPicker ? (
        <div className={styles.picker}>
          <p className={styles.note}>응원하는 팀을 고르면 그 팀 기사만 여기에 모아 보여 줍니다</p>
          <div className={styles.pickGrid} role="group" aria-label="응원 팀">
            {teams.map((t) => (
              <button key={t.id} type="button" aria-pressed={t.id === favId} onClick={() => choose(t.id)}>
                <TeamBadge team={t} size={22} /> {shortName(t)}
              </button>
            ))}
          </div>
          <p className={styles.note}>
            이 브라우저에 저장됩니다{profileTeam ? ` · 프로필 응원 팀은 ${shortName(profileTeam)}` : ''}
          </p>
          {favId != null && (
            <button type="button" className={styles.textBtn} onClick={() => choose(null)}>응원 팀 설정 지우기</button>
          )}
        </div>
      ) : (
        <>
          {news.loading && !news.data && <p className={styles.note}>불러오는 중입니다</p>}
          {news.error && <p className={styles.note}>{errorMessage(news.error)}</p>}
          {news.data && all.length === 0 && <p className={styles.note}>아직 {name} 기사가 없습니다</p>}
          <ul id="fav-news-list" className="list-plain">
            {shown.map((n) => <li key={n.id}><SideArticle n={n} /></li>)}
          </ul>
        </>
      )}
    </section>
  )
}

/** 오른쪽 아래: 추천 3건 (다음 상대 기사 → 최신 기사) */
function RecommendedNews({ recs, favTeam }) {
  if (!recs.length) return null
  return (
    <section className={`panel ${styles.side}`} aria-labelledby="rec-news">
      <div className={styles.sideHeadCol}>
        <h2 id="rec-news" className={styles.sideTitle}>추천</h2>
        <p className={styles.note}>
          {recs.some((r) => r.reason !== '최신 기사') ? `${shortName(favTeam)}의 다음 상대 기사와 최신 기사입니다` : '최신 기사입니다'}
        </p>
      </div>
      <ul className="list-plain">
        {recs.map(({ n, reason }) => <li key={n.id}><SideArticle n={n} reason={reason} /></li>)}
      </ul>
    </section>
  )
}

function SideArticle({ n, reason }) {
  const v = newsView(n)
  return (
    <article className={styles.sideItem}>
      <div className={styles.sideText}>
        {reason && <span className={styles.reason}>{reason}</span>}
        <span className={styles.sideSource}>{v.source}</span>
        <h3 className={styles.sideItemTitle}><NewsLink n={n} href={v.href}>{v.headline}</NewsLink></h3>
        <span className={styles.sideSource}>{when(n.publishedAt)}</span>
      </div>
      <Thumb n={n} v={v} className={styles.sideThumb} badge={34} />
    </article>
  )
}

/** 입력이 멈춘 뒤 ms만큼 지나면 값을 넘긴다 (서버 검색을 글자마다 부르지 않게) */
function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function groupByDay(list) {
  const today = kstDateKey(new Date().toISOString())
  const yesterday = kstDateKey(new Date(Date.now() - 86400000).toISOString())
  const map = new Map()
  for (const n of list) {
    const k = kstDateKey(n.publishedAt)
    const label = k === today ? '오늘' : k === yesterday ? '어제' : `${Number(k.slice(5, 7))}월 ${Number(k.slice(8))}일`
    if (!map.has(label)) map.set(label, [])
    map.get(label).push(n)
  }
  return [...map.entries()]
}

export default NewsPage
