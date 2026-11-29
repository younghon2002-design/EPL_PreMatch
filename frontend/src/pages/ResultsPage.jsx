import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { formatShortDateTime } from '../lib/time.js'
import { isFinished, outcome } from '../lib/rounds.js'
import { predictionPercents, probOf, topOutcome } from '../lib/prob.js'
import { shortName } from '../lib/teams.js'
import ProbBar from '../components/common/ProbBar.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import { readFeatures, xgText } from '../lib/features.js'
import styles from './ResultsPage.module.css'

const FIRST = 6
const OUTCOME_KO = { HOME: '홈승', DRAW: '무승부', AWAY: '원정승' }

// 리그 › 결과: 끝난 라운드의 경기 전 예측과 실제 결과 비교
function ResultsPage() {
  const { rounds, lastFinished, error, loading, reload } = useSeason()
  const perf = useApi((signal) => api.performance(signal), [])
  const game = useApi((signal) => api.game(signal), [])
  const finishedRounds = rounds.filter((r) => r.matches.every(isFinished))
  const [md, setMd] = useState(null)
  const [all, setAll] = useState(false)
  useEffect(() => setAll(false), [md])

  const round = finishedRounds.find((r) => r.matchday === md) ?? lastFinished
  const stats = useMemo(() => (round ? roundStats(round.matches) : null), [round])
  const extra = round ? perf.data?.rounds?.[String(round.matchday)] : null
  const xgById = Object.fromEntries((extra?.matches ?? []).map((x) => [x.matchId, x.xgReal]))

  if (loading) return <div className="page"><StateMessage kind="loading">결과를 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>
  if (!round) return <div className="page"><StateMessage>아직 끝난 라운드가 없어요</StateMessage></div>

  const list = all ? round.matches : round.matches.slice(0, FIRST)
  const idx = finishedRounds.indexOf(round)

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">{round === lastFinished ? '지난 라운드 결과' : `${round.matchday}라운드 결과`}</h1>
          <p className="page-sub">
            {round.short} · {round.matches.length}경기 · 예측은 모두 킥오프 전에 공개됐어요
          </p>
        </div>
        <div className={styles.nav}>
          <button type="button" className="btn btn-sm" disabled={idx <= 0} onClick={() => setMd(finishedRounds[idx - 1].matchday)}>
            ‹ 이전 라운드
          </button>
          <span className={styles.md}>{round.matchday}라운드</span>
          <button type="button" className="btn btn-sm" disabled={idx >= finishedRounds.length - 1} onClick={() => setMd(finishedRounds[idx + 1].matchday)}>
            다음 라운드 ›
          </button>
          <Link to="/" className="btn btn-sm">이번 라운드 예측으로</Link>
        </div>
      </div>

      <div className="tiles">
        <div className="tile">
          <p className="tile-label">적중 (가장 높게 본 결과)</p>
          <p className="tile-value">{stats.hits}<small>/ {stats.n}경기</small></p>
        </div>
        <div className="tile">
          <p className="tile-label">이변 (30% 미만이 일어남)</p>
          <p className="tile-value">{stats.upsets}경기</p>
        </div>
        <div className="tile">
          <p className="tile-label">라운드 log loss</p>
          <p className="tile-value">{stats.logLoss.toFixed(3)}</p>
          <p className="tile-note">{extra ? `Elo ${extra.logLossElo.toFixed(3)} · 낮을수록 좋아요` : '낮을수록 좋아요'}</p>
        </div>
        {/* 서버(C2)는 stats를 정의하지 않아 늘 null → 그때는 칸을 그리지 않는다 */}
        {game.data?.stats && (
          <div className="tile">
            <p className="tile-label">예측 게임 참여자 평균</p>
            <p className="tile-value">
              {game.data.stats.lastRoundAverage}
              <small>/ {game.data.stats.lastRoundMatches}</small>
            </p>
          </div>
        )}
      </div>

      <div className={styles.grid}>
        {list.map((m) => (
          <ResultCard key={m.id} match={m} xgReal={xgById[m.id]} />
        ))}
      </div>
      {!all && round.matches.length > FIRST && (
        <button type="button" className="btn btn-center" onClick={() => setAll(true)}>
          나머지 {round.matches.length - FIRST}경기 보기
        </button>
      )}
    </div>
  )
}

function roundStats(matches) {
  const withPred = matches.filter((m) => m.prediction)
  let hits = 0
  let upsets = 0
  let loss = 0
  for (const m of withPred) {
    const actual = outcome(m)
    const p = probOf(m.prediction, actual) / (m.prediction.pHome + m.prediction.pDraw + m.prediction.pAway)
    if (topOutcome(m.prediction) === actual) hits += 1
    if (p < 0.3) upsets += 1
    loss += -Math.log(p)
  }
  return { n: withPred.length, hits, upsets, logLoss: withPred.length ? loss / withPred.length : 0 }
}

function ResultCard({ match: m, xgReal }) {
  const pred = m.prediction
  const actual = outcome(m)
  const pct = predictionPercents(pred)
  const pActual = pred ? probOf(pred, actual) : null
  const hit = pred && topOutcome(pred) === actual
  const verdict = !pred ? null : hit ? ['적중', 'badge-accent'] : pActual < 0.3 ? ['이변', 'badge-warning'] : ['빗나감', '']
  const xg = xgText(readFeatures(pred?.features)) // elo 예측에는 예상 득점이 없다
  return (
    <article className={`panel ${styles.card}`}>
      <div className={styles.cardTop}>
        <span>{formatShortDateTime(m.kickoffAt)} · 종료</span>
        {verdict && <span className={`badge ${verdict[1]}`}>{verdict[0]}</span>}
      </div>
      <div className={styles.score}>
        <strong>{shortName(m.home)}</strong>
        <span className={styles.scoreNum}>{m.homeScore} - {m.awayScore}</span>
        <strong>{shortName(m.away)}</strong>
      </div>
      {pred && <ProbBar prediction={pred} variant="bar" highlight={actual} homeLabel={m.home.nameKo} awayLabel={m.away.nameKo} />}
      {pct && (
        <div className={styles.line}>
          <span>예측 {pct[0]}% · {pct[1]}% · {pct[2]}%</span>
          <span>
            실제 <strong>{OUTCOME_KO[actual]}</strong> ({Math.round(pActual * 100)}%)
          </span>
        </div>
      )}
      <div className={styles.foot}>
        <span>
          {xg ? `예상 득점 ${xg}` : ''}
          {xg && xgReal ? ` → 실제 xG ${xgReal[0].toFixed(1)} : ${xgReal[1].toFixed(1)}` : ''}
        </span>
        <Link to={`/matches/${m.id}`} className="link-btn">다시 보기</Link>
      </div>
    </article>
  )
}

export default ResultsPage
