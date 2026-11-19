import { useMemo, useState } from 'react'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { formatKstDate } from '../lib/time.js'
import MatchCard from '../components/common/MatchCard.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './HomePage.module.css'

const STEP = 3 // 한 번에 보여줄 라운드 수 (시안: 3라운드씩 + 더보기)

// 홈 · 시즌 일정. 아직 안 끝난 경기가 있는 첫 라운드부터 3라운드씩 보여준다
// TODO(stage-4 정할 것 5): 주요 매치 영역은 선정 규칙이 정해지면 위에 붙인다
function HomePage() {
  const { data, error, loading, reload } = useApi((signal) => api.matches({}, signal), [])
  const [shown, setShown] = useState(STEP)

  const rounds = useMemo(() => groupByMatchday(data?.items ?? []), [data])
  const start = useMemo(() => {
    const i = rounds.findIndex((r) => r.matches.some((m) => m.status !== 'FINISHED'))
    return i === -1 ? Math.max(rounds.length - 1, 0) : i
  }, [rounds])
  const visible = rounds.slice(start, start + shown)
  const hasMore = start + shown < rounds.length

  return (
    <div className="page">
      <h1 className="page-title">시즌 일정</h1>
      {loading && <StateMessage kind="loading">경기 일정을 불러오는 중이에요</StateMessage>}
      {error && (
        <StateMessage kind="error" onRetry={reload}>
          {errorMessage(error)}
        </StateMessage>
      )}
      {!loading && !error && rounds.length === 0 && <StateMessage>아직 등록된 경기가 없어요</StateMessage>}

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
        <p className={styles.end}>이후 라운드 일정은 발표되는 대로 추가돼요</p>
      )}
      <p className={styles.note}>한국 시간 기준 · 경기를 누르면 승무패 예측을 볼 수 있어요</p>
    </div>
  )
}

function groupByMatchday(items) {
  const map = new Map()
  for (const m of items) {
    if (!map.has(m.matchday)) map.set(m.matchday, [])
    map.get(m.matchday).push(m)
  }
  return [...map.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([matchday, matches]) => {
      const sorted = [...matches].sort((a, b) => a.kickoffAt.localeCompare(b.kickoffAt) || a.id - b.id)
      const first = formatKstDate(sorted[0].kickoffAt)
      const last = formatKstDate(sorted.at(-1).kickoffAt)
      return { matchday, matches: sorted, range: first === last ? first : `${first} – ${last}` }
    })
}

export default HomePage
