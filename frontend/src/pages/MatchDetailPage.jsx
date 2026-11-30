import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { daysLeft, daysUntil, formatShortDateTime } from '../lib/time.js'
import { MULTIPLIER_NOTICE, historyReason, predictionPercents, toPercents } from '../lib/prob.js'
import { readFeatures, scoreSummary, xgText } from '../lib/features.js'
import { isFinished, isOpen, outcome } from '../lib/rounds.js'
import { STATUS_BADGE, absenceLine, normalizePlayer, statusLabel } from '../lib/players.js'
import { josa } from '../lib/teams.js'
import { modelName } from '../lib/model.js'
import TeamBadge from '../components/common/TeamBadge.jsx'
import ProbBar from '../components/common/ProbBar.jsx'
import ProbCards from '../components/common/ProbCards.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import Icon from '../components/common/Icon.jsx'
import ShareDialog from '../components/match/ShareDialog.jsx'
import Lineups from '../components/match/Lineups.jsx'
import styles from './MatchDetailPage.module.css'

// 경기 상세 (시안 Detail · MobileDetail). 확률은 표시용 예측(match.prediction) 하나만 쓴다
// 예측이 없거나(null) features가 모델마다 달라도(elo: Elo만, xg-poisson: 예상 득점까지) 있는 것만 그린다
function MatchDetailPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.match(id, signal), [id])
  const [sharing, setSharing] = useState(false)

  if (loading && !data) return <div className="page"><StateMessage kind="loading">경기 정보를 불러오는 중입니다</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 경기가 없습니다.' : errorMessage(error)}
        </StateMessage>
        <Link to="/" className="link-btn">일정으로 돌아가기</Link>
      </div>
    )
  }

  const m = data.match
  const pred = m.prediction
  const f = readFeatures(pred?.features)
  const rows = pred ? factorRows(f) : []
  const history = pred ? data.predictionHistory ?? [] : []
  const names = { home: m.home.nameKo, away: m.away.nameKo }
  // 순서 (시안 11-26 확정): 결론(개요) → 이유(근거) → 선수(라인업·결장) → 참여(사용자 픽) → 세부 숫자(스코어표·변화 기록)
  const sections = [
    ['overview', '개요', true],
    ['factors', '확률의 근거', rows.length > 0],
    ['lineups', '라인업', true],
    ['absences', '결장·부상', !isFinished(m)],
    ['fans', '사용자 픽', true],
    ['scores', '스코어 확률표', f.hasXg],
    ['history', '확률 변화', history.length > 0],
  ].filter((x) => x[2])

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

      <Header match={m} result={data.result} features={f} rows={rows} names={names} />

      <nav className={styles.sections} aria-label="경기 상세 바로가기">
        {sections.map(([key, label]) => (
          <a key={key} href={`#${key}`}>{label}</a>
        ))}
      </nav>
      {pred ? <Overview match={m} features={f} unavailable={data.unavailable} /> : <NoPrediction match={m} />}
      {rows.length > 0 && <Factors rows={rows} names={names} />}
      <Lineups match={m} />
      <Absences unavailable={data.unavailable} names={names} finished={isFinished(m)} />
      <FansVsModel match={m} vote={data.vote} result={data.result} names={names} />
      {f.hasXg && <ScoreTable features={f} names={names} />}
      <ProbHistory history={history} names={names} />

      <div className={styles.footNote}>
        <span>아직 확률에 넣지 않은 것: 결장·라인업, 컵 대회 일정, 날씨, 심판</span>
        <span>
          {MULTIPLIER_NOTICE}
          {pred ? ` · ${modelName(pred.modelVersion)} (버전 ${pred.modelVersion}) · 계산 ${formatShortDateTime(pred.predictedAt)}` : ''}
        </span>
      </div>
      {sharing && <ShareDialog match={m} onClose={() => setSharing(false)} />}
    </div>
  )
}

function Header({ match: m, result, features: f, rows, names }) {
  const pred = m.prediction
  const xg = xgText(f)
  const done = isFinished(m)
  const left = daysLeft(m.kickoffAt)
  const status =
    m.status === 'POSTPONED' ? '연기' : m.status === 'CANCELLED' ? '취소' : done ? '종료' : ['IN_PLAY', 'PAUSED'].includes(m.status) ? '경기 중' : left

  return (
    <section className={`panel ${styles.header}`} id="overview">
      <p className={styles.meta}>
        프리미어리그 · {formatShortDateTime(m.kickoffAt)}
        {status ? ` · ${status}` : ''}
        {done && typeof result?.aiHit === 'boolean' && (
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
              {xg && <span className={styles.centerSub}>예상 득점 {xg}</span>}
            </>
          ) : xg ? (
            <>
              <span className={styles.centerLabel}>예상 득점</span>
              <span className={styles.score}>{xg}</span>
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
          {done && <p className={styles.preNote}>킥오프 전 마지막 예측입니다 ({formatShortDateTime(pred.predictedAt)} 계산)</p>}
        </>
      )}
      {pred && isOpen(m) && (
        <>
          <div className={styles.callout}>
            <p className={styles.oneLine}>
              {oneLine(pred, rows, names)}
              {rows.length > 0 && <> <a href="#factors" className={styles.whyLink}>근거 보기</a></>}
            </p>
            <Link to="/game" className={`btn btn-primary ${styles.cta}`}>
              이 경기 예측하기 <Icon name="chevron" size={14} stroke={2.4} />
            </Link>
          </div>
          <a href="#lineups" className={styles.lineupNote}>
            <span className="badge">라인업</span>
            <span>예상 선발을 먼저 보여 주고, 공식 라인업이 발표되면 바꿔 보여 줍니다</span>
            <strong>라인업 보기</strong>
          </a>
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

const FACTOR_SHORT = ['공격력', '수비력', 'Elo']

/** 개요 한 줄 요약: 가장 높은 결과 + 그 팀이 앞서는 지표 (지표가 없으면 확률만) */
function oneLine(pred, rows, names) {
  const [h, d, a] = predictionPercents(pred)
  if (d >= h && d >= a) return '두 팀 전력이 비슷해서 무승부 가능성이 가장 높습니다.'
  const fav = h >= a ? 'home' : 'away'
  const team = names[fav]
  const leads = rows
    .filter((r) => r.h !== r.a && (r.better === 'low' ? r.h < r.a : r.h > r.a) === (fav === 'home'))
    .map((r) => FACTOR_SHORT[['att', 'dfn', 'elo'].indexOf(r.key)])
  const result = fav === 'home' ? '홈 승리' : '원정 승리'
  if (!leads.length) return `${team} 쪽 ${result} 가능성이 가장 높습니다.`
  const all = leads.length === rows.length && rows.length > 1 ? '모두 ' : ''
  return `${josa(team, '이', '가')} ${leads.join('·')}에서 ${all}앞서 ${result} 가능성이 가장 높습니다.`
}

// 예측이 없을 때 상태별 안내 (종료·진행 중 경기에 '14일 전 공개'가 나오지 않게)
function NoPrediction({ match: m }) {
  const days = daysUntil(m.kickoffAt)
  const text =
    m.status === 'POSTPONED'
      ? '연기된 경기입니다. 새 일정이 정해지면 예측을 다시 계산합니다.'
      : m.status === 'CANCELLED'
        ? '취소된 경기입니다.'
        : !isOpen(m)
        ? '이 경기는 킥오프 전 AI 예측 기록이 없습니다.'
        : days > 14
          ? '예측은 킥오프 14일 전에 공개됩니다.'
          : 'AI 확률 준비 중입니다. 다음 계산 때 나옵니다.'
  return <StateMessage>{text}</StateMessage>
}

function Overview({ match: m, features: f, unavailable }) {
  const s = scoreSummary(f)
  const likely = s ? s.likelyScore : f.likelyScore
  const over = f.pOver25 ?? s?.pOver25 ?? null
  const outs = [...(unavailable?.home ?? []), ...(unavailable?.away ?? [])].map(normalizePlayer)
  const applied = outs.filter((p) => p.status === 'out').length
  const tiles = [
    likely && (
      <div className="tile" key="likely">
        <p className="tile-label">가장 가능성 높은 스코어</p>
        <p className="tile-value">
          {likely.replace('-', ' - ')}
          {s && <small>{(s.pLikely * 100).toFixed(1)}%</small>}
        </p>
        {isFinished(m) && <p className="tile-note">실제 {m.homeScore} - {m.awayScore}</p>}
      </div>
    ),
    over != null && (
      <div className="tile" key="over">
        <p className="tile-label">3골 이상 (오버 2.5)</p>
        <p className="tile-value">{Math.round(over * 100)}%</p>
        {isFinished(m) && <p className="tile-note">실제 {m.homeScore + m.awayScore}골</p>}
      </div>
    ),
    !isFinished(m) && ( // 결장은 지금 상태라 끝난 경기에는 보이지 않는다
      <div className="tile" key="abs">
        <p className="tile-label">결장 정보</p>
        <p className={styles.tileText}>
          {outs.length ? `확정 결장 ${applied}명 · 출전 의심 ${outs.length - applied}명` : '알려진 결장 없음'}
        </p>
        <p className="tile-note">결장은 아직 확률 계산에 넣지 않았습니다</p>
      </div>
    ),
  ].filter(Boolean)
  if (!tiles.length) return null
  return <div className={`tiles ${tiles.length === 3 ? 'three' : ''}`}>{tiles}</div>
}

// 스코어 확률표 0~4골 (확률은 예상 득점으로 다시 계산: 모델과 같은 포아송 방식)
function ScoreTable({ features: f, names }) {
  const M = useMemo(() => scoreSummary(f).matrix, [f])
  const N = 5
  const max = Math.max(...M.slice(0, N).flatMap((r) => r.slice(0, N)))
  return (
    <section className="panel" id="scores" aria-labelledby="scores-title">
      <h2 className="panel-title" id="scores-title">스코어 확률표</h2>
      <p className="panel-sub">칸이 진할수록 나올 가능성이 높은 스코어입니다 (단위 %)</p>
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

// 확률의 근거: 두 팀 값이 모두 숫자인 지표만 (elo 예측이면 Elo 한 줄)
function factorRows(f) {
  return [
    { key: 'att', label: '공격력 (상대 보정 xG 득점)', note: '경기당 만들어 내는 기회의 질 · 높을수록 강합니다', h: f.attHome, a: f.attAway, fmt: (v) => v.toFixed(2), better: 'high', max: 2.6 },
    { key: 'dfn', label: '수비력 (상대 보정 xG 실점)', note: '경기당 내주는 기회의 질 · 낮을수록 강합니다 (막대는 강한 쪽이 길게)', h: f.dfnHome, a: f.dfnAway, fmt: (v) => v.toFixed(2), better: 'low', max: 2.6 },
    { key: 'elo', label: 'Elo 레이팅', note: '실제 결과로 쌓은 전력 점수', h: f.eloHome, a: f.eloAway, fmt: (v) => String(Math.round(v)), better: 'high', min: 1350, max: 1950 },
  ].filter((r) => r.h != null && r.a != null)
}

function Factors({ rows, names }) {
  const bar = (r, v) => {
    if (r.better === 'low') return Math.max(0.06, Math.min(1, (r.max - v) / (r.max - 0.5)))
    const lo = r.min ?? 0
    return Math.max(0.06, Math.min(1, (v - lo) / (r.max - lo)))
  }
  const ahead = (r) => (r.h === r.a ? null : (r.better === 'low' ? r.a < r.h : r.a > r.h) ? 'away' : 'home')
  const away = rows.filter((r) => ahead(r) === 'away').length
  const home = rows.filter((r) => ahead(r) === 'home').length
  const leader = away > home ? names.away : names.home
  const count = Math.max(away, home)
  let summary
  if (away === home) summary = '두 팀 지표가 비슷합니다.'
  else if (rows.length === 1) summary = `${leader}의 ${rows[0].label}가 더 높습니다 (${Math.abs(Math.round(rows[0].h - rows[0].a))}점 차).`
  else if (count === rows.length) summary = `${josa(leader, '이', '가')} ${rows.length}개 지표에서 모두 앞섭니다.`
  else summary = `${josa(leader, '이', '가')} ${rows.length}개 지표 중 ${count}개에서 앞섭니다.`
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
      <p className={styles.summary}>{summary} 홈 이점은 모델 식에 따로 들어가 있습니다.</p>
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
      setErr(e.status === 409 ? '투표가 마감된 경기입니다.' : errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  let insight = null
  if (reveal && fans && model) {
    const diffs = fans.map((v, i) => v - model[i])
    const i = diffs.map(Math.abs).indexOf(Math.max(...diffs.map(Math.abs)))
    const label = [`${names.home} 승리`, '무승부', `${names.away} 승리`][i]
    insight = diffs[i] === 0 ? '사용자들과 모델의 생각이 거의 같습니다.' : `사용자들은 ${josa(label, '을', '를')} 모델보다 ${Math.abs(diffs[i])}%p ${diffs[i] > 0 ? '더 높게' : '더 낮게'} 봅니다.`
  }

  return (
    <section className="panel" id="fans" aria-labelledby="fans-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="fans-title">{model ? `${modelName(m.prediction?.modelVersion)} vs 사용자들` : '사용자 픽'}</h2>
          <p className="panel-sub">
            팬 투표 {vote?.total?.toLocaleString() ?? 0}명의 픽 비율{model ? `과 ${modelName(m.prediction?.modelVersion)} 확률 비교` : ''}
            {!reveal && ' · 픽하면 사용자 비율이 공개됩니다'}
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
      {!open && <p className="note">킥오프 후에는 픽할 수 없습니다{fanResult(result)}</p>}
      {err && <p className={styles.err} role="alert">{err}</p>}

      <div className={styles.compare}>
        <CompareRow label={modelName(m.prediction?.modelVersion)} pct={model} />
        {reveal && fans && <CompareRow label="사용자들" pct={fans} soft />}
      </div>
      {insight && <p className={styles.insight}>{insight}</p>}
    </section>
  )
}

// 사용자 다수 픽 결과: 동률(SPLIT)이거나 투표가 없으면(null) 적중·빗나감을 말하지 않는다
function fanResult(result) {
  if (!result?.fanPick) return ''
  if (result.fanPick === 'SPLIT') return ' · 사용자 픽 동률'
  return typeof result.fanHit === 'boolean' ? ` · 사용자 다수 픽 ${result.fanHit ? '적중' : '빗나감'}` : ''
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
      <p className="panel-sub">새 경기 결과가 들어와 다시 계산될 때 확률이 바뀐 경우만 남깁니다 (확률이 같은 계산은 접습니다)</p>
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
      <p className="panel-sub">확정 결장과 출전 의심 선수입니다 · 결장은 아직 확률 계산에 넣지 않았습니다</p>
      <div className={styles.absCols}>
        {[[names.home, home, styles.homeVal], [names.away, away, styles.awayVal]].map(([name, list, cls]) => (
          <div key={name}>
            <p className={`${styles.absTeam} ${cls}`}>{name}</p>
            {list.length === 0 && <p className="note">알려진 결장이 없습니다</p>}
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
