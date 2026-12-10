import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { formatShortDate } from '../lib/time.js'
import { normalizePlayer } from '../lib/players.js'
import { attackSummary, defenseSummary, metricRow, rankTone } from '../lib/teamSeason.js'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import styles from '../components/team/TeamSeason.module.css'

const RES = { W: '승', D: '무', L: '패' }
const TONE = { good: styles.good, mid: styles.mid, bad: styles.bad }

// 팀 › 시즌 상세 지표 (12-10 시안 TeamStats): 요약 → 최근 5경기·팀 평점 → 홈 vs 원정 → 공격·수비 → 경기 운영·파울·카드
// 데이터는 GET /api/teams/{id}/season-stats 하나. 순위·리그 평균은 경기당 값 기준(서버), 흰 선은 리그 평균
function TeamStatsPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.teamSeasonStats(id, signal), [id])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">시즌 기록을 불러오는 중입니다</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 팀이 없습니다.' : errorMessage(error)}
        </StateMessage>
      </div>
    )
  }

  const { team, record: rec, metrics: m, home, away, recent, rating } = data
  const crumbs = [{ label: '팀 레이팅', to: '/teams' }, { label: team.nameKo, to: `/teams/${team.id}` }, { label: '시즌 상세 지표' }]
  if (!rec || rec.played === 0) {
    return (
      <div className="page">
        <Breadcrumb items={crumbs} />
        <StateMessage>이번 시즌 끝난 경기가 아직 없습니다</StateMessage>
      </div>
    )
  }

  const gd = m.goalsFor.value - m.goalsAgainst.value
  const att = attackSummary(m)
  const dfn = defenseSummary(m)
  const rows = (list) => list.filter(Boolean)
  const attack = rows([
    metricRow(m, 'goalsFor', '경기당 득점', { max: 3 }),
    metricRow(m, 'xg', '경기당 기대 득점(xG)', { max: 3 }),
    metricRow(m, 'shots', '경기당 슈팅', { dec: 1, max: 22 }),
    metricRow(m, 'shotsOnTarget', '경기당 유효 슈팅', { dec: 1, max: 8, note: m.shots?.value ? `슈팅의 ${Math.round((m.shotsOnTarget.value / m.shots.value) * 100)}%` : null }),
  ])
  const defense = rows([
    metricRow(m, 'goalsAgainst', '경기당 실점', { max: 3 }),
    metricRow(m, 'xga', '경기당 기대 실점(xGA)', { max: 3 }),
    metricRow(m, 'shotsAgainst', '경기당 상대 슈팅', { dec: 1, max: 22 }),
    metricRow(m, 'cleanSheets', '클린시트', { show: 'total', unit: '경기', max: 1, note: `${rec.played}경기 중 ${Math.round((m.cleanSheets.value / rec.played) * 100)}%` }),
  ])
  const play = rows([
    metricRow(m, 'possession', '점유율', { show: 'pct', max: 100 }),
    metricRow(m, 'passAccuracy', '패스 성공률', { show: 'pct', max: 100 }),
    metricRow(m, 'corners', '경기당 코너킥', { dec: 1, max: 10 }),
  ])
  const discipline = rows([
    metricRow(m, 'fouls', '경기당 파울', { dec: 1, max: 16 }),
    metricRow(m, 'yellowCards', '경고', { show: 'total', unit: '장', max: 3, note: m.yellowCards?.perMatch != null ? `경기당 ${m.yellowCards.perMatch.toFixed(2)}` : null }),
    metricRow(m, 'redCards', '퇴장', { show: 'total', unit: '장', max: 0.4 }),
  ])

  return (
    <div className="page">
      <div className={styles.page}>
        <Breadcrumb items={crumbs} />

        <div className={styles.title}>
          <div className={styles.titleTeam}>
            <TeamBadge team={team} size={52} />
            <div>
              <h1>{team.nameKo} 시즌 상세 지표</h1>
              <p>이번 시즌 리그 {rec.played}경기 기준{data.asOf && ` · ${formatShortDate(data.asOf)} 경기까지`} · 순위는 20팀 중 · 흰 선은 리그 평균</p>
            </div>
          </div>
          <Link to={`/teams/${team.id}`} className="btn">‹ 팀 상세로</Link>
        </div>

        <section className={styles.summary} aria-label="시즌 요약">
          <div className={styles.sumTile}><span>성적</span><strong>{rec.won}승 {rec.draw}무 {rec.lost}패</strong><em>승점 {rec.points}</em></div>
          <div className={styles.sumTile}><span>득점</span><strong>{m.goalsFor.value}</strong><em>경기당 {m.goalsFor.perMatch.toFixed(2)} · 리그 {m.goalsFor.rank}위</em></div>
          <div className={styles.sumTile}><span>실점</span><strong>{m.goalsAgainst.value}</strong><em>경기당 {m.goalsAgainst.perMatch.toFixed(2)} · 리그 {m.goalsAgainst.rank}위</em></div>
          <div className={styles.sumTile}><span>득실차</span><strong className={gd > 0 ? styles.good : gd < 0 ? styles.bad : undefined}>{gd > 0 ? `+${gd}` : gd}</strong><em>득점 {m.goalsFor.value} · 실점 {m.goalsAgainst.value}</em></div>
          {m.possession?.value != null && <div className={styles.sumTile}><span>점유율</span><strong>{m.possession.value.toFixed(1)}%</strong><em>리그 {m.possession.rank}위</em></div>}
        </section>

        <div className={styles.row2}>
          <section className="panel" aria-labelledby="form-title">
            <div className={styles.cardHead}>
              <h2 className="panel-title" id="form-title">최근 {recent.length}경기</h2>
              <span className="small muted">승점 <strong>{recent.reduce((s, g) => s + (g.result === 'W' ? 3 : g.result === 'D' ? 1 : 0), 0)}</strong> / {recent.length * 3} · 오른쪽이 최근</span>
            </div>
            <div className={styles.form5}>
              {[...recent].reverse().map((g) => (
                <Link key={g.matchId} to={`/matches/${g.matchId}`} className={`${styles.formItem} fx-card`} title={`vs ${g.opponent.nameKo} (${g.venue === 'HOME' ? '홈' : '원정'})`}>
                  <TeamBadge team={g.opponent} size={32} />
                  <span className="sr-only">vs {g.opponent.nameKo}</span>
                  <strong>{g.goalsFor}-{g.goalsAgainst}</strong>
                  <span className="form"><span className={g.result}>{RES[g.result]}</span></span>
                  <small>{formatShortDate(g.kickoffAt)}<br />{g.venue === 'HOME' ? '홈' : '원정'}</small>
                </Link>
              ))}
            </div>
          </section>

          {rating?.value != null && (
            <section className="panel" aria-labelledby="rating-title">
              <div className={styles.cardHead}>
                <h2 className="panel-title" id="rating-title">팀 평점</h2>
                {rating.rank != null && <b className={`small ${TONE[rankTone(rating.rank)]}`}>리그 {rating.rank}위</b>}
              </div>
              <div className={styles.ratingBig}>
                <strong>{rating.value.toFixed(2)}</strong>
                <span>선수 경기 평점 평균{rating.leagueAvg != null && ` · 리그 평균 ${rating.leagueAvg.toFixed(2)}`}</span>
              </div>
              {rating.top?.length > 0 && (
                <>
                  <span className="small muted">평점 상위 선수</span>
                  <ol className={styles.topList}>
                    {rating.top.map((t, i) => {
                      const p = normalizePlayer(t.player)
                      return (
                        <li key={p.id}>
                          <Link to={`/players/${p.id}`} className={styles.topItem}>
                            <span>{i + 1}</span>
                            <strong>{p.name}</strong>
                            <small>{t.ratedMatches}경기</small>
                            <span className={styles.chip}>{t.rating.toFixed(2)}</span>
                          </Link>
                        </li>
                      )
                    })}
                  </ol>
                </>
              )}
            </section>
          )}
        </div>

        <HomeAway home={home} away={away} />

        <div className={styles.grid2}>
          <MetricCard id="att" title="공격" rows={attack} summary={att} />
          <MetricCard id="dfn" title="수비" rows={defense} summary={dfn} />
          <MetricCard id="play" title="경기 운영" rows={play} />
          <MetricCard id="disc" title="파울·카드" rows={discipline} />
        </div>

        <p className={styles.foot}>
          경기 기록 출처: API-Football · 리그 평균은 20팀 평균 · 순위는 경기당 값 기준이고, 실점·기대 실점·상대 슈팅·파울·카드는 적은 팀이 1위입니다 ·
          한 줄 요약은 숫자로 만든 문장입니다
        </p>
      </div>
    </div>
  )
}

function MetricCard({ id, title, rows, summary }) {
  if (rows.length === 0) return null
  return (
    <section className="panel" aria-labelledby={`m-${id}`}>
      <div className={styles.cardHead}>
        <h2 className="panel-title" id={`m-${id}`}>{title}</h2>
        <span className={styles.legend}><i aria-hidden="true" />리그 평균</span>
      </div>
      {rows.map((r) => (
        <div key={r.key} className={styles.mRow}>
          <div className={styles.mTop}>
            <span>{r.label}{r.note && <small>{r.note}</small>}</span>
            <span><strong>{r.value}</strong><b className={TONE[r.tone]}>{r.rank ?? '—'}위</b></span>
          </div>
          <span className={styles.track} role="img" aria-label={r.aria}>
            <span className={styles.fill} style={{ width: `${r.w}%`, background: r.better ? 'var(--success)' : 'var(--text-muted)' }} />
            {r.avg != null && <span className={styles.tick} style={{ left: `${r.avg}%` }} />}
          </span>
        </div>
      ))}
      {summary && (
        <div className={`${styles.oneLine} ${styles[summary.tone]}`}>
          <span>한 줄 요약</span>
          <p>{summary.text}</p>
        </div>
      )}
    </section>
  )
}

// 홈 vs 원정: 가운데 항목, 왼쪽 홈(파랑)·오른쪽 원정(주황), 더 좋은 쪽 숫자를 굵게
function HomeAway({ home, away }) {
  if (!home?.played && !away?.played) return null
  const per = (side, k) => (side?.played ? side[k] / side.played : null)
  const xgPer = (side) => (side?.xgMatches ? side.xg / side.xgMatches : null)
  const ROWS = [
    ['경기당 승점', per(home, 'points'), per(away, 'points'), 3, (v) => v.toFixed(2)],
    ['승률', per(home, 'won'), per(away, 'won'), 1, (v) => `${Math.round(v * 100)}%`],
    ['경기당 득점', per(home, 'goalsFor'), per(away, 'goalsFor'), 3, (v) => v.toFixed(2)],
    ['경기당 실점', per(home, 'goalsAgainst'), per(away, 'goalsAgainst'), 3, (v) => v.toFixed(2), true],
    ['경기당 xG', xgPer(home), xgPer(away), 3, (v) => v.toFixed(2)],
  ]
  const rec = (s) => `${s.played}경기 · ${s.won}승 ${s.draw}무 ${s.lost}패`
  return (
    <section className="panel" aria-labelledby="ha-title">
      <h2 className="panel-title" id="ha-title">홈 vs 원정</h2>
      <div className={styles.haHead}>
        <div><i className={styles.dot} style={{ background: 'var(--prob-home)', marginLeft: 0 }} /><strong>홈</strong> <span>{rec(home)}</span></div>
        <div><span>{rec(away)}</span> <strong>원정</strong><i className={styles.dot} style={{ background: 'var(--prob-away)', marginRight: 0 }} /></div>
      </div>
      {ROWS.map(([label, h, a, max, fmt, lower]) => {
        if (h == null && a == null) return null
        const hb = h != null && a != null && (lower ? h < a : h > a)
        const ab = h != null && a != null && (lower ? a < h : a > h)
        return (
          <div key={label} className={styles.haRow} role="img" aria-label={`${label} 홈 ${h == null ? '—' : fmt(h)}, 원정 ${a == null ? '—' : fmt(a)}`}>
            <b style={{ fontWeight: hb ? 800 : 500 }}>{h == null ? '—' : fmt(h)}</b>
            <span className={styles.haBarL}><i style={{ width: `${Math.min(100, ((h ?? 0) / max) * 100)}%`, background: 'var(--prob-home)' }} /></span>
            <span>{label}</span>
            <span className={styles.haBarR}><i style={{ width: `${Math.min(100, ((a ?? 0) / max) * 100)}%`, background: 'var(--prob-away)' }} /></span>
            <b style={{ fontWeight: ab ? 800 : 500 }}>{a == null ? '—' : fmt(a)}</b>
          </div>
        )
      })}
    </section>
  )
}

export default TeamStatsPage
