import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client.js'
import { useSeason } from '../hooks/useSeason.js'
import { formatKstTime, formatShortDate, kstDateKey } from '../lib/time.js'
import { isFinished } from '../lib/rounds.js'
import { shortName } from '../lib/teams.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import ProbBar from '../components/common/ProbBar.jsx'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './FixturesPage.module.css'

const OPEN_DAYS = 14 // 예측은 킥오프 14일 전에 공개

// 리그 › 일정: 라운드 → 날짜별로 묶고, 공개된 예측은 확률 막대로 보여준다
function FixturesPage() {
  const { items, rounds, error, loading, reload } = useSeason()
  const [teamId, setTeamId] = useState('')
  const [scope, setScope] = useState('upcoming')

  const teams = useMemo(() => {
    const map = new Map()
    items.forEach((m) => [m.home, m.away].forEach((t) => map.set(t.id, t)))
    return [...map.values()].sort((a, b) => a.nameKo.localeCompare(b.nameKo, 'ko'))
  }, [items])

  const shown = rounds
    .map((r) => ({
      ...r,
      matches: r.matches.filter((m) => !teamId || m.home.id === Number(teamId) || m.away.id === Number(teamId)),
    }))
    .filter((r) => r.matches.length && (scope === 'all' || r.matches.some((m) => !isFinished(m))))

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">일정</h1>
          <p className="page-sub">한국 시간 기준 · 예측은 킥오프 {OPEN_DAYS}일 전에 공개돼요</p>
        </div>
        <div className={styles.controls}>
          <label className={styles.teamPick}>
            <span>팀</span>
            <select className="select" value={teamId} onChange={(e) => setTeamId(e.target.value)}>
              <option value="">전체 20팀</option>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>{t.nameKo}</option>
              ))}
            </select>
          </label>
          <Segmented label="보기 범위" value={scope} onChange={setScope}
            options={[{ value: 'upcoming', label: '다가오는 경기' }, { value: 'all', label: '시즌 전체' }]} />
        </div>
      </div>

      {loading && <StateMessage kind="loading">일정을 불러오는 중이에요</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {!loading && !error && shown.length === 0 && <StateMessage>보여줄 경기가 없어요</StateMessage>}

      {shown.map((r) => {
        const done = r.matches.every(isFinished)
        const open = r.matches.every((m) => m.prediction)
        const days = groupByDay(r.matches)
        return (
          <section key={r.matchday} className={styles.round} aria-labelledby={`fx-${r.matchday}`}>
            <div className={styles.roundHead}>
              <h2 id={`fx-${r.matchday}`} className={styles.roundTitle}>
                {r.matchday}라운드 <span>· {r.short}</span>
              </h2>
              <span className={`badge ${done ? '' : open ? 'badge-accent' : ''}`}>{done ? '종료' : open ? '예측 공개' : '예측 공개 전'}</span>
            </div>
            {days.map(([day, list]) => (
              <div key={day} className={styles.day}>
                <h3 className={styles.dayTitle}>{formatShortDate(list[0].kickoffAt)}</h3>
                <div className={styles.grid}>
                  {list.map((m) => (
                    <FixtureRow key={m.id} match={m} />
                  ))}
                </div>
              </div>
            ))}
          </section>
        )
      })}
      <p className="note">모든 확률은 참고용 통계이며 베팅 정보가 아니에요. 연기·일정 변경은 매일 반영돼요.</p>
    </div>
  )
}

function FixtureRow({ match: m }) {
  const done = isFinished(m)
  const openAt = new Date(new Date(m.kickoffAt).getTime() - OPEN_DAYS * 86400000).toISOString()
  return (
    <Link to={`/matches/${m.id}`} className={styles.row}>
      <span className={styles.time}>{done ? '종료' : m.status === 'POSTPONED' ? '연기' : m.status === 'CANCELLED' ? '취소' : formatKstTime(m.kickoffAt)}</span>
      <span className={styles.teams}>
        <span className={styles.team}>
          <TeamBadge team={m.home} size={22} /> {shortName(m.home)}
          {done && <b className={styles.score}>{m.homeScore}</b>}
        </span>
        <span className={styles.team}>
          <TeamBadge team={m.away} size={22} /> {shortName(m.away)}
          {done && <b className={styles.score}>{m.awayScore}</b>}
        </span>
      </span>
      <span className={styles.right}>
        {m.prediction ? (
          <ProbBar prediction={m.prediction} />
        ) : (
          <span className={styles.openAt}>예측 공개 {formatShortDate(openAt).replace(/\(.\)/, '')}</span>
        )}
      </span>
    </Link>
  )
}

function groupByDay(matches) {
  const map = new Map()
  for (const m of matches) {
    const k = kstDateKey(m.kickoffAt)
    if (!map.has(k)) map.set(k, [])
    map.get(k).push(m)
  }
  return [...map.entries()]
}

export default FixturesPage
