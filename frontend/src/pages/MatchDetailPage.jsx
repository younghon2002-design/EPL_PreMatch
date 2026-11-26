import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { daysLeft, formatShortDateTime } from '../lib/time.js'
import { MULTIPLIER_NOTICE, historyReason, predictionPercents, toPercents } from '../lib/prob.js'
import { summarize } from '../lib/poisson.js'
import { isFinished, isOpen, outcome } from '../lib/rounds.js'
import { STATUS_BADGE, absenceLine, normalizePlayer, statusLabel } from '../lib/players.js'
import { josa } from '../lib/teams.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import ProbBar from '../components/common/ProbBar.jsx'
import ProbCards from '../components/common/ProbCards.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import Icon from '../components/common/Icon.jsx'
import ShareDialog from '../components/match/ShareDialog.jsx'
import Lineups from '../components/match/Lineups.jsx'
import styles from './MatchDetailPage.module.css'

const SECTIONS = [
  ['overview', '개요'],
  ['scores', '스코어 확률표'],
  ['factors', '확률의 근거'],
  ['fans', '사용자 픽'],
  ['history', '확률 변화'],
  ['lineups', '라인업'],
  ['absences', '결장·부상'],
]

// 경기 상세 (시안 Detail · MobileDetail). 확률은 표시용 예측(match.prediction) 하나만 쓴다
function MatchDetailPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.match(id, signal), [id])
  const [sharing, setSharing] = useState(false)

  if (loading && !data) return <div className="page"><StateMessage kind="loading">경기 정보를 불러오는 중이에요</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 경기가 없어요.' : errorMessage(error)}
        </StateMessage>
        <Link to="/" className="link-btn">이번 라운드로 돌아가기</Link>
      </div>
    )
  }

  const m = data.match
  const pred = m.prediction
  const f = pred?.features
  const names = { home: m.home.nameKo, away: m.away.nameKo }

  return (
    <div className="page">
      <div className="head-row">
        <Breadcrumb items={[{ label: `${m.matchday}라운드`, to: isFinished(m) ? '/results' : '/' }, { label: `${names.home} vs ${names.away}` }]} />
        {pred && (
          <button type="button" className="btn" onClick={() => setSharing(true)}>
            <Icon name="share" size={16} /> 예측 공유하기
          </button>
        )}
      </div>

      <Header match={m} result={data.result} />

      {pred ? (
        <>
          <nav className={styles.sections} aria-label="경기 상세 바로가기">
            {SECTIONS.map(([key, label]) => (
              <a key={key} href={`#${key}`}>{label}</a>
            ))}
          </nav>
          <Overview match={m} features={f} unavailable={data.unavailable} />
          <div className={styles.twoCol}>
            {f && <ScoreTable features={f} names={names} />}
            {f && <Factors features={f} names={names} />}
          </div>
          <FansVsModel match={m} vote={data.vote} result={data.result} names={names} />
          <ProbHistory history={data.predictionHistory ?? []} names={names} />
        </>
      ) : (
        <StateMessage>AI 확률 준비 중이에요. 예측은 킥오프 14일 전에 공개돼요.</StateMessage>
      )}
      <Lineups match={m} />
      <Absences unavailable={data.unavailable} names={names} finished={isFinished(m)} />

      <div className={styles.footNote}>
        <span>아직 반영되지 않은 것: 컵 대회 일정, 날씨, 심판</span>
        <span>
          {MULTIPLIER_NOTICE}
          {pred ? ` · 모델 버전 ${pred.modelVersion} · 계산 ${formatShortDateTime(pred.predictedAt)}` : ''}
        </span>
      </div>
      {sharing && <ShareDialog match={m} onClose={() => setSharing(false)} />}
    </div>
  )
}

function Header({ match: m, result }) {
  const pred = m.prediction
  const f = pred?.features
  const done = isFinished(m)
  const left = daysLeft(m.kickoffAt)
  const status =
    m.status === 'POSTPONED' ? '연기' : done ? '종료' : ['IN_PLAY', 'PAUSED'].includes(m.status) ? '경기 중' : left

  return (
    <section className={`panel ${styles.header}`} id="overview">
      <p className={styles.meta}>
        프리미어리그 · {formatShortDateTime(m.kickoffAt)}
        {status ? ` · ${status}` : ''}
        {done && result && (
          <span className={`badge ${result.aiHit ? 'badge-accent' : ''} ${styles.hit}`}>{result.aiHit ? 'AI 적중' : 'AI 빗나감'}</span>
        )}
      </p>
      <div className={styles.teams}>
        <TeamSide team={m.home} side="홈" />
        <div className={styles.center}>
          {done ? (
            <>
              <span className={styles.centerLabel}>최종 스코어</span>
              <span className={styles.score}>
                {m.homeScore} : {m.awayScore}
              </span>
              {f && <span className={styles.centerSub}>예상 득점 {f.xgHome.toFixed(2)} : {f.xgAway.toFixed(2)}</span>}
            </>
          ) : f ? (
            <>
              <span className={styles.centerLabel}>예상 득점</span>
              <span className={styles.score}>
                {f.xgHome.toFixed(2)} : {f.xgAway.toFixed(2)}
              </span>
            </>
          ) : (
            <span className={styles.score}>VS</span>
          )}
        </div>
        <TeamSide team={m.away} side="원정" />
      </div>
      {pred && (
        <>
          <ProbBar prediction={pred} homeLabel={m.home.nameKo} awayLabel={m.away.nameKo} variant="thick" highlight={done ? outcome(m) : null} />
          <ProbCards prediction={pred} homeName={m.home.nameKo} awayName={m.away.nameKo} />
          {done && <p className={styles.preNote}>킥오프 전 마지막 예측이에요 ({formatShortDateTime(pred.predictedAt)} 계산)</p>}
        </>
      )}
    </section>
  )
}

function TeamSide({ team, side }) {
  return (
    <Link to={`/teams/${team.id}`} className={styles.side}>
      <TeamBadge team={team} size={64} />
      <span className={styles.teamName}>{team.nameKo}</span>
      <span className={styles.sideLabel}>{side}</span>
    </Link>
  )
}

function Overview({ match: m, features: f, unavailable }) {
  const s = f ? summarize(f.xgHome, f.xgAway) : null
  const outs = [...(unavailable?.home ?? []), ...(unavailable?.away ?? [])].map(normalizePlayer)
  const applied = outs.filter((p) => p.status === 'out').length
  return (
    <div className="tiles three">
      <div className="tile">
        <p className="tile-label">가장 가능성 높은 스코어</p>
        <p className="tile-value">
          {s ? s.likelyScore.replace('-', ' - ') : '—'}
          {s && <small>{(s.pLikely * 100).toFixed(1)}%</small>}
        </p>
        {isFinished(m) && <p className="tile-note">실제 {m.homeScore} - {m.awayScore}</p>}
      </div>
      <div className="tile">
        <p className="tile-label">3골 이상 (오버 2.5)</p>
        <p className="tile-value">{f ? `${Math.round(f.pOver25 * 100)}%` : '—'}</p>
        {isFinished(m) && <p className="tile-note">실제 {m.homeScore + m.awayScore}골</p>}
      </div>
      <div className="tile">
        <p className="tile-label">결장 반영</p>
        <p className={styles.tileText}>
          {outs.length ? `확정 결장 ${applied}명 반영 · 출전 의심 ${outs.length - applied}명` : '반영할 결장 없음'}
        </p>
        <p className="tile-note">출전 의심은 확정되면 다시 계산해요</p>
      </div>
    </div>
  )
}

// 스코어 확률표 0~4골 (확률은 예상 득점으로 다시 계산: 모델과 같은 포아송 방식)
function ScoreTable({ features: f, names }) {
  const M = useMemo(() => summarize(f.xgHome, f.xgAway).matrix, [f.xgHome, f.xgAway])
  const N = 5
  const max = Math.max(...M.slice(0, N).flatMap((r) => r.slice(0, N)))
  return (
    <section className="panel" id="scores" aria-labelledby="scores-title">
      <h2 className="panel-title" id="scores-title">스코어 확률표</h2>
      <p className="panel-sub">칸이 진할수록 나올 가능성이 높은 스코어예요 (단위 %)</p>
      <div className="table-wrap">
        <table className={styles.matrix}>
          <thead>
            <tr>
              <th scope="col" className={styles.corner}>
                {names.home} ↓<br />
                {names.away} →
              </th>
              {Array.from({ length: N }, (_, j) => (
                <th key={j} scope="col">{j}골</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: N }, (_, i) => (
              <tr key={i}>
                <th scope="row">{i}골</th>
                {Array.from({ length: N }, (_, j) => {
                  const v = M[i][j]
                  return (
                    <td key={j} style={{ '--heat': (0.12 + 0.88 * (v / max)).toFixed(3) }} className={v === max ? styles.best : ''}>
                      {(v * 100).toFixed(1)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={styles.legend}>
        대각선 위 = {names.away} 승 · 대각선 = 무승부 · 대각선 아래 = {names.home} 승
      </p>
    </section>
  )
}

function Factors({ features: f, names }) {
  const rows = [
    { label: '공격력 (상대 보정 xG 득점)', note: '경기당 만들어 내는 기회의 질 · 높을수록 강해요', h: f.attHome, a: f.attAway, fmt: (v) => v.toFixed(2), better: 'high', max: 2.6 },
    { label: '수비력 (상대 보정 xG 실점)', note: '경기당 내주는 기회의 질 · 낮을수록 강해요 (막대는 강한 쪽이 길게)', h: f.dfnHome, a: f.dfnAway, fmt: (v) => v.toFixed(2), better: 'low', max: 2.6 },
    { label: 'Elo 레이팅', note: '실제 결과로 쌓은 전력 점수', h: f.eloHome, a: f.eloAway, fmt: (v) => String(v), better: 'high', min: 1350, max: 1950 },
  ]
  const bar = (r, v) => {
    if (r.better === 'low') return Math.max(0.06, Math.min(1, (r.max - v) / (r.max - 0.5)))
    const lo = r.min ?? 0
    return Math.max(0.06, Math.min(1, (v - lo) / (r.max - lo)))
  }
  const wins = rows.map((r) => (r.better === 'low' ? r.a < r.h : r.a > r.h))
  const awayWins = wins.filter(Boolean).length
  const leader = awayWins >= 2 ? names.away : names.home
  const count = awayWins >= 2 ? awayWins : 3 - awayWins
  const summary =
    count === 3
      ? `${josa(leader, '이', '가')} 공격·수비·Elo 세 지표에서 모두 앞서요.`
      : `${josa(leader, '이', '가')} 세 지표 중 ${count}개에서 앞서요.`
  return (
    <section className="panel" id="factors" aria-labelledby="factors-title">
      <h2 className="panel-title" id="factors-title">확률의 근거</h2>
      <p className="panel-sub">경기 전까지의 기록으로 계산한 두 팀의 지표</p>
      <div className={styles.factors}>
        {rows.map((r) => (
          <div key={r.label} className={styles.factor}>
            <div className={styles.factorTop}>
              <strong className={styles.homeVal}>{r.fmt(r.h)}</strong>
              <span>{r.label}</span>
              <strong className={styles.awayVal}>{r.fmt(r.a)}</strong>
            </div>
            <div className={styles.factorBars} aria-hidden="true">
              <span className={styles.trackL}><i style={{ width: `${bar(r, r.h) * 100}%` }} /></span>
              <span className={styles.trackR}><i style={{ width: `${bar(r, r.a) * 100}%` }} /></span>
            </div>
            <p className={styles.factorNote}>{r.note}</p>
          </div>
        ))}
      </div>
      <p className={styles.summary}>{summary} 홈 이점은 모델의 홈·원정 득점 식에 따로 들어가 있어요.</p>
    </section>
  )
}

// 모델 vs 사용자(팬 투표). PLAN 6절: 로그인 없이 1클릭, 이 브라우저에서 투표하면 버튼을 막고 비율을 공개한다
function FansVsModel({ match: m, vote: initial, result, names }) {
  const key = `voted:${m.id}`
  const [vote, setVote] = useState(initial)
  const [mine, setMine] = useState(() => {
    try {
      return localStorage.getItem(key)
    } catch {
      return null
    }
  })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const open = isOpen(m) && vote?.open !== false
  const reveal = Boolean(mine) || !open
  const model = predictionPercents(m.prediction)
  const fans = vote?.total ? toPercents([vote.home, vote.draw, vote.away].map((v) => v / vote.total)) : null

  const send = async (choice) => {
    setBusy(true)
    setErr(null)
    try {
      const v = await api.vote(m.id, choice)
      setVote((prev) => ({ ...prev, ...v }))
      setMine(choice)
      try {
        localStorage.setItem(key, choice)
      } catch {
        /* 저장 못 해도 이번 화면에서는 막는다 */
      }
    } catch (e) {
      setErr(e.status === 409 ? '투표가 마감된 경기예요.' : errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  let insight = null
  if (reveal && fans && model) {
    const diffs = fans.map((v, i) => v - model[i])
    const i = diffs.map(Math.abs).indexOf(Math.max(...diffs.map(Math.abs)))
    const label = [`${names.home} 승리`, '무승부', `${names.away} 승리`][i]
    insight = diffs[i] === 0 ? '사용자들과 모델의 생각이 거의 같아요.' : `사용자들은 ${josa(label, '을', '를')} 모델보다 ${Math.abs(diffs[i])}%p ${diffs[i] > 0 ? '더 높게' : '더 낮게'} 봐요.`
  }

  return (
    <section className="panel" id="fans" aria-labelledby="fans-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="fans-title">모델 vs 사용자들</h2>
          <p className="panel-sub">
            팬 투표 {vote?.total?.toLocaleString() ?? 0}명의 픽 비율과 모델 확률 비교
            {!reveal && ' · 픽하면 사용자 비율이 공개돼요'}
          </p>
        </div>
        <Link to="/game" className="link-btn">예측 게임으로</Link>
      </div>

      {open && !mine && (
        <div className={styles.voteRow} role="group" aria-label="나도 픽하기">
          {[['HOME', `${names.home} 승`], ['DRAW', '무승부'], ['AWAY', `${names.away} 승`]].map(([c, label]) => (
            <button key={c} type="button" className="btn" disabled={busy} onClick={() => send(c)}>
              {label}
            </button>
          ))}
        </div>
      )}
      {mine && <p className={styles.voted}>내 픽: {{ HOME: `${names.home} 승`, DRAW: '무승부', AWAY: `${names.away} 승` }[mine]}</p>}
      {!open && <p className="note">킥오프 후에는 픽할 수 없어요{result?.fanPick ? ` · 사용자 다수 픽 ${result.fanHit ? '적중' : '빗나감'}` : ''}</p>}
      {err && <p className={styles.err} role="alert">{err}</p>}

      <div className={styles.compare}>
        <CompareRow label="모델" pct={model} />
        {reveal && fans && <CompareRow label="사용자들" pct={fans} soft />}
      </div>
      {insight && <p className={styles.insight}>{insight}</p>}
    </section>
  )
}

function CompareRow({ label, pct, soft }) {
  if (!pct) return null
  const top = pct.indexOf(Math.max(...pct))
  return (
    <div className={styles.compareRow}>
      <span className={styles.compareLabel}>{label}</span>
      <div className={`${styles.compareBar} ${soft ? styles.soft : ''}`} aria-hidden="true">
        <span className={styles.cH} style={{ width: `${pct[0]}%` }} />
        <span className={styles.cD} style={{ width: `${pct[1]}%` }} />
        <span className={styles.cA} style={{ width: `${pct[2]}%` }} />
      </div>
      <span className={styles.compareNums}>
        {pct.map((v, i) => (
          <span key={i}>
            {i > 0 && ' · '}
            {i === top ? <strong>{v}</strong> : v}
          </span>
        ))}
      </span>
    </div>
  )
}

function ProbHistory({ history, names }) {
  if (!history.length) return null
  return (
    <section className="panel" id="history" aria-labelledby="history-title">
      <h2 className="panel-title" id="history-title">확률 변화 기록</h2>
      <p className="panel-sub">새 경기 결과가 들어와 다시 계산될 때 확률이 바뀐 경우만 남겨요 (확률이 같은 계산은 접어요)</p>
      <ol className={styles.history}>
        {history.map((h, i) => {
          const pct = toPercents([h.pHome, h.pDraw, h.pAway])
          const prev = i > 0 ? toPercents([history[i - 1].pHome, history[i - 1].pDraw, history[i - 1].pAway]) : null
          const dh = prev ? pct[0] - prev[0] : 0
          const da = prev ? pct[2] - prev[2] : 0
          const big = Math.abs(dh) >= Math.abs(da) ? [names.home, dh] : [names.away, da]
          return (
            <li key={h.predictedAt} className={styles.hItem}>
              <span className={styles.hWhen}>{formatShortDateTime(h.predictedAt)}</span>
              <strong className={styles.hReason}>{historyReason(h.reason)}</strong>
              <ProbBar prediction={h} homeLabel={names.home} awayLabel={names.away} variant="bar" />
              <span className={styles.hNums}>
                {pct[0]}% · {pct[1]}% · {pct[2]}%
                {prev && big[1] !== 0 && (
                  <span className={big[1] > 0 ? styles.up : styles.down}>
                    {' '}
                    {big[0]} {big[1] > 0 ? '▲' : '▼'}
                    {Math.abs(big[1])}
                  </span>
                )}
              </span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function Absences({ unavailable, names, finished }) {
  if (finished) return null
  const home = (unavailable?.home ?? []).map(normalizePlayer)
  const away = (unavailable?.away ?? []).map(normalizePlayer)
  return (
    <section className="panel" id="absences" aria-labelledby="abs-title">
      <h2 className="panel-title" id="abs-title">결장·부상</h2>
      <p className="panel-sub">확정된 결장은 확률에 반영돼요 · 출전 의심은 확정되면 반영</p>
      <div className={styles.absCols}>
        {[[names.home, home, styles.homeVal], [names.away, away, styles.awayVal]].map(([name, list, cls]) => (
          <div key={name}>
            <p className={`${styles.absTeam} ${cls}`}>{name}</p>
            {list.length === 0 && <p className="note">알려진 결장이 없어요</p>}
            <ul className="list-plain">
              {list.map((p) => (
                <li key={p.id} className={styles.absItem}>
                  <div>
                    {p.id ? <Link to={`/players/${p.id}`} className={styles.absName}>{p.name}</Link> : <span className={styles.absName}>{p.name}</span>}
                    <span className={styles.absLine}>{absenceLine(p)}</span>
                  </div>
                  <span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  )
}

export default MatchDetailPage
