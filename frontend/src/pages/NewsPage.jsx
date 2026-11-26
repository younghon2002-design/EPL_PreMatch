import { useEffect, useMemo, useState } from 'react'
import { api, NEWS_MAX_SIZE } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { pickFeatured } from '../lib/featured.js'
import { formatRelative, formatShortDateTime, kstDateKey } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import Icon from '../components/common/Icon.jsx'
import { externalHref, plainText } from '../lib/safe.js'
import styles from './NewsPage.module.css'

const SOURCE = { bbc: 'BBC Sport', sky: 'Sky Sports', athletic: 'The Athletic' }
const SIZE = 8

// 리그 › 뉴스 (PLAN 7절): 팀 필터, 최신순. 한국어 제목·AI 요약 + 원문 링크. 기사 이미지는 쓰지 않는다
// 제목·요약은 AI 출력이라 텍스트로만 그리고(plainText), 원문 링크는 http(s) 주소일 때만 건다(externalHref)
function NewsPage() {
  const [team, setTeam] = useState('')
  const [pages, setPages] = useState(1)
  const [items, setItems] = useState([])
  const [hasNext, setHasNext] = useState(false)
  const teams = useApi((signal) => api.teams(signal), [])
  const season = useSeason()
  const all = useApi((signal) => api.news({ size: NEWS_MAX_SIZE }, signal), [])   // 오른쪽 '경기 뉴스' 건수용 (최근 50건 기준)
  const { data, error, loading, reload } = useApi((signal) => api.news({ team, page: pages - 1, size: SIZE }, signal), [team, pages])

  useEffect(() => {
    setPages(1)
  }, [team])

  useEffect(() => {
    if (!data) return
    setItems((prev) => (data.page === 0 ? data.items : [...prev, ...data.items.filter((n) => !prev.some((p) => p.id === n.id))]))
    setHasNext(data.hasNext)
  }, [data])

  const [lead, ...rest] = items
  const groups = useMemo(() => groupByDay(rest), [rest])
  const roundMatches = pickFeatured(season.current)

  return (
    <div className="page">
      <div>
        <h1 className="page-title">뉴스</h1>
        <p className="page-sub">1시간마다 갱신 · 최신순 · 기사를 누르면 언론사 원문으로 이동해요</p>
      </div>

      <div className="chips" role="group" aria-label="팀 필터">
        <button type="button" className="chip" aria-pressed={team === ''} onClick={() => setTeam('')}>전체</button>
        {(teams.data?.items ?? []).map((t) => (
          <button key={t.id} type="button" className="chip" aria-pressed={team === String(t.id)} onClick={() => setTeam(String(t.id))}>
            {shortName(t)}
          </button>
        ))}
      </div>

      <div className="split">
        <div className={styles.main}>
          {loading && items.length === 0 && <StateMessage kind="loading">뉴스를 불러오는 중이에요</StateMessage>}
          {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
          {!loading && !error && items.length === 0 && <StateMessage>아직 이 팀의 뉴스가 없어요</StateMessage>}
          {lead && <LeadArticle n={lead} />}
          {groups.map(([label, list]) => (
            <section key={label} aria-label={label}>
              <h2 className={styles.day}>{label}</h2>
              <ul className="list-plain">
                {list.map((n) => (
                  <li key={n.id} className={styles.item}>
                    <Article n={n} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {hasNext && (
            <button type="button" className="btn btn-center" disabled={loading} onClick={() => setPages((p) => p + 1)}>
              기사 더 보기
            </button>
          )}
        </div>

        <aside>
          {roundMatches.length > 0 && (
            <section className="panel">
              <h2 className="panel-title">이번 라운드 경기 뉴스</h2>
              <ul className={`list-plain ${styles.side}`}>
                {roundMatches.map((m) => {
                  const n = (all.data?.items ?? []).filter((x) => x.teams.some((t) => t.id === m.home.id || t.id === m.away.id)).length
                  return (
                    <li key={m.id}>
                      <button type="button" onClick={() => setTeam(String(m.home.id))}>
                        <strong>{shortName(m.home)} vs {shortName(m.away)}</strong>
                        <span>최근 기사 {n}건</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </section>
          )}
          <section className="panel">
            <h2 className="panel-title">뉴스 출처</h2>
            <p className={styles.src}>
              BBC Sport · Sky Sports · The Athletic의 RSS를 모아요. 기사 저작권은 각 언론사에 있고, 한국어 제목과 AI 요약만 보여주며 본문은 원문 사이트에서 볼 수 있어요.
            </p>
          </section>
        </aside>
      </div>
    </div>
  )
}

/** 기사 한 건의 글·링크를 안전한 값으로 (제목은 한국어 제목 → 원문 제목 순) */
function view(n) {
  const title = plainText(n.title)
  const titleKo = plainText(n.titleKo)
  return { headline: titleKo || title, orig: titleKo ? title : '', summary: plainText(n.summaryKo), href: externalHref(n.url),
    source: SOURCE[n.source] ?? plainText(n.source) }
}

/** 원문 링크가 안전하면 링크, 아니면 글만 */
function TitleLink({ href, children }) {
  if (!href) return children
  return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
}

function LeadArticle({ n }) {
  const v = view(n)
  return (
    <article className={`panel ${styles.lead}`}>
      <p className={styles.meta}>
        <span className="badge badge-accent">주요 뉴스</span> {v.source} · {formatRelative(n.publishedAt)}
      </p>
      <h2 className={styles.leadTitle}>
        <TitleLink href={v.href}>{v.headline}</TitleLink>
      </h2>
      {v.orig && <p className={styles.orig}>{v.orig}</p>}
      {v.summary && <p className={styles.desc}>{v.summary}</p>}
      <div className={styles.leadFoot}>
        <Tags teams={n.teams} />
        {v.href && (
          <a href={v.href} target="_blank" rel="noopener noreferrer" className="link-btn">
            원문 보기 <Icon name="external" size={14} />
          </a>
        )}
      </div>
    </article>
  )
}

function Article({ n }) {
  const v = view(n)
  const recent = Date.now() - new Date(n.publishedAt).getTime() < 86400000
  return (
    <article>
      <p className={styles.meta}>
        {v.source} · {recent ? formatRelative(n.publishedAt) : formatShortDateTime(n.publishedAt)}
      </p>
      <h3 className={styles.title}>
        <TitleLink href={v.href}>{v.headline}</TitleLink>
      </h3>
      {v.summary && <p className={styles.desc}>{v.summary}</p>}
      <Tags teams={n.teams} />
    </article>
  )
}

function Tags({ teams }) {
  if (!teams?.length) return null
  return (
    <span className={styles.tags}>
      {teams.map((t) => (
        <span key={t.id} className="badge">{shortName(t)}</span>
      ))}
    </span>
  )
}

function groupByDay(items) {
  const today = kstDateKey(new Date().toISOString())
  const yesterday = kstDateKey(new Date(Date.now() - 86400000).toISOString())
  const map = new Map()
  for (const n of items) {
    const k = kstDateKey(n.publishedAt)
    const label = k === today ? '오늘' : k === yesterday ? '어제' : `${Number(k.slice(5, 7))}월 ${Number(k.slice(8))}일`
    if (!map.has(label)) map.set(label, [])
    map.get(label).push(n)
  }
  return [...map.entries()]
}

export default NewsPage
