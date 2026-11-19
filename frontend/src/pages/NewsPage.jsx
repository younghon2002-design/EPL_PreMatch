import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { formatRelative } from '../lib/time.js'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './NewsPage.module.css'

const SOURCE = { bbc: 'BBC', sky: 'Sky Sports', athletic: 'The Athletic' }

// 뉴스 (1차). 한국어 제목·요약이 아직 없으면 원문 제목을 보여준다. 팀 필터는 다음 작업
function NewsPage() {
  const { data, error, loading, reload } = useApi((signal) => api.news({}, signal), [])
  const items = data?.items ?? []

  return (
    <div className="page">
      <h1 className="page-title">뉴스</h1>
      {loading && <StateMessage kind="loading">뉴스를 불러오는 중이에요</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {!loading && !error && items.length === 0 && <StateMessage>아직 모은 뉴스가 없어요</StateMessage>}
      <ul className={styles.list}>
        {items.map((n) => (
          <li key={n.id}>
            <a href={n.url} target="_blank" rel="noopener noreferrer" className={styles.item}>
              <span className={styles.meta}>
                {SOURCE[n.source] ?? n.source} · {formatRelative(n.publishedAt)}
              </span>
              <span className={styles.title}>{n.titleKo ?? n.title}</span>
              {n.titleKo && <span className={styles.orig}>{n.title}</span>}
              {n.summaryKo && <span className={styles.summary}>{n.summaryKo}</span>}
              {n.teams.length > 0 && (
                <span className={styles.tags}>
                  {n.teams.map((t) => (
                    <span key={t.id} className={styles.tag}>{t.nameKo}</span>
                  ))}
                </span>
              )}
            </a>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default NewsPage
