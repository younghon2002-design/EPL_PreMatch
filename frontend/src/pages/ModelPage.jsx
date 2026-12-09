import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage, isNotReady } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { useWidth } from '../hooks/useWidth.js'
import { MODEL_NAME } from '../lib/model.js'
import { resultsPath } from '../lib/rounds.js'
import StateMessage from '../components/common/StateMessage.jsx'
import ModelPending from '../components/common/ModelPending.jsx'
import LineChart from '../components/charts/LineChart.jsx'
import styles from './ModelPage.module.css'

/** 숫자면 소수 d자리, 아니면 '—' (모델 결과 파일에 빠진 값이 있어도 화면이 멈추지 않게) */
const fx = (v, d) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—')

// 모델 › 성적: 26/27 경기 전 예측의 적중률·log loss·보정, 공개 전 walk-forward 검증 기록
// 두 가지 성적을 나눠 보여 준다
//  - 재현(basis: replay, /api/predictions/performance): 같은 모델로 경기 전 정보만 써서 다시 계산한 값. 1라운드부터 있음
//  - 실전(basis: live, /api/predictions/accuracy): 킥오프 전에 서버에 저장된 예측만 채점한 값. 서버 저장을 시작한 뒤부터
const BASIS = {
  replay: { label: '재현 성적', note: '같은 모델로 그 경기 전 정보만 써서 다시 계산한 값입니다' },
  live: { label: '실전 기록', note: '킥오프 전에 서버에 저장된 예측만 채점한 값입니다' },
}

function ModelPage() {
  const { data, error, loading, reload } = useApi((signal) => api.performance(signal), [])
  const live = useApi((signal) => api.accuracy(signal), [])
  const { lastFinished } = useSeason() // '라운드별 결과 보기' → 마지막으로 끝난 라운드의 홈 일정 (경기 목록은 client 캐시를 같이 쓴다)

  if (loading) return <div className="page"><StateMessage kind="loading">모델 성적을 불러오는 중입니다</StateMessage></div>
  if (isNotReady(error)) return <div className="page"><ModelPending what="모델 성적" /></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const ll = data.logLoss
  const bs = data.bootstrap
  const better = bs && bs.diff > 0

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">{MODEL_NAME} 성적</h1>
          <p className="page-sub">모든 예측은 킥오프 전에 공개되고, 결과와 함께 그대로 남깁니다 · 모델 버전 {data.modelVersion}</p>
        </div>
        <Link to={resultsPath(lastFinished)} className="btn">라운드별 결과 보기</Link>
      </div>

      <p className={styles.basis}>
        <span className="badge">{BASIS[data.basis ?? 'replay'].label}</span> {BASIS[data.basis ?? 'replay'].note}. 아래 실전 기록과 나란히 보세요.
      </p>

      <div className="tiles">
        <div className="tile">
          <p className="tile-label">2026/27 예측한 경기</p>
          <p className="tile-value">{data.matchCount}경기</p>
          <p className="tile-note">{data.throughRound}라운드까지</p>
        </div>
        <div className="tile">
          <p className="tile-label">가장 높게 본 결과가 맞은 비율</p>
          <p className="tile-value">{fx(data.accuracy * 100, 1)}%</p>
          <p className="tile-note">축구는 55% 안팎이 현실적인 상한</p>
        </div>
        <div className="tile">
          <p className="tile-label">log loss (낮을수록 좋음)</p>
          <p className="tile-value">{fx(ll.model, 3)}</p>
          <p className="tile-note">
            Elo {fx(ll.elo, 3)}
            {ll.odds !== null && ll.odds !== undefined ? ` · 배당사 ${ll.odds.toFixed(3)}` : ' · 배당사 자료는 26/27 없음'}
          </p>
        </div>
        <div className="tile">
          <p className="tile-label">판정 (쌍 부트스트랩)</p>
          <p className={styles.verdict}>{bs?.significant ? (better ? 'Elo보다 확실히 좋음' : 'Elo보다 확실히 나쁨') : '우연과 구분 안 됨'}</p>
          <p className="tile-note">
            {better ? 'Elo보다 숫자는 좋지만' : 'Elo보다 숫자는 나쁘지만'} {bs?.significant ? '' : '아직 확정 아님'}
          </p>
        </div>
      </div>

      <LiveRecord state={live} />

      <div className={styles.charts}>
        <section className="panel" aria-labelledby="cum-title">
          <h2 className="panel-title" id="cum-title">라운드별 누적 log loss</h2>
          <p className="panel-sub">같은 경기들로 두 방식을 비교 · 아래로 갈수록 좋습니다</p>
          <LineChart
            label="라운드별 누적 log loss"
            height={260}
            series={[
              { name: MODEL_NAME, color: 'var(--accent)', values: data.cumulative.map((c) => c.model) },
              { name: 'Elo', color: 'var(--text-muted)', values: data.cumulative.map((c) => c.elo) },
            ]}
            xLabels={data.cumulative.map((c) => `${c.round}R`)}
            format={(v) => v.toFixed(2)}
          />
        </section>
        <section className="panel" aria-labelledby="cal-title">
          <h2 className="panel-title" id="cal-title">확률을 믿어도 될까</h2>
          <p className="panel-sub">예측 확률별로 실제로 일어난 비율 · 점선에 가까울수록 정직한 확률</p>
          <Calibration bins={data.calibration} />
          <p className="note">원 크기는 해당 구간의 결과 수입니다 (경기마다 홈승·무·원정승 3개).</p>
        </section>
      </div>

      <FansRecord state={live} />

      <section className="panel" aria-labelledby="wf-title">
        <h2 className="panel-title" id="wf-title">공개 전 검증 기록</h2>
        <p className="panel-sub">지난 시즌까지로만 학습하고 다음 시즌을 채점 · log loss (괄호는 RPS)</p>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>채점 시즌</th>
                <th className="num">{MODEL_NAME}</th>
                <th className="num">Elo 기준선</th>
                <th className="num">배당사 확률 (마진 제거)</th>
                <th className="num">리그 평균 비율</th>
                <th>판정</th>
              </tr>
            </thead>
            <tbody>
              {data.walkForward.map((w) =>
                w.model === null ? (
                  <tr key={w.season}>
                    <td className="strong">{w.season}</td>
                    <td colSpan={5} className="muted">{w.verdict} [결과 공개 예정]</td>
                  </tr>
                ) : (
                  <tr key={w.season}>
                    <td className="strong">{w.season}</td>
                    <td className="num">
                      <strong className={styles.ours}>{fx(w.model, 4)}</strong> <span className="muted">({fx(w.modelRps, 4)})</span>
                    </td>
                    <td className="num">{fx(w.elo, 4)}</td>
                    <td className="num">{fx(w.odds, 4)}</td>
                    <td className="num">
                      {fx(w.league, 4)} <span className="muted">({fx(w.leagueRps, 4)})</span>
                    </td>
                    <td>{w.verdict}</td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
        <p className="note">2024/25는 설정을 고른 시즌이라 점수가 조금 낙관적일 수 있습니다 · "구분 안 됨" = 1만 번 재표본 95% 구간이 0을 포함 · Dixon-Coles 등 다른 모델 비교는 docs/progress 문서에</p>
      </section>
    </div>
  )
}

/** PLUS xG vs 사용자들 (accuracy.vsFans: 팬 투표가 있던 끝난 경기, 팬은 가장 많이 고른 결과로 채점, 12-09 시안) */
function FansRecord({ state }) {
  const v = state.data?.vsFans
  if (!v?.matchCount) return null
  const pct = (r) => (r == null ? '—' : `${fx(r * 100, 1)}%`)
  const diff = v.aiHits - v.fanHits
  const cards = [
    { key: 'model', label: MODEL_NAME, rate: v.aiRate, hits: v.aiHits, lead: diff > 0 },
    { key: 'fans', label: '사용자들 (다수 픽)', rate: v.fanRate, hits: v.fanHits, lead: diff < 0 },
  ]
  return (
    <section className="panel" aria-labelledby="fans-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="fans-title">{MODEL_NAME} vs 사용자들</h2>
          <p className="panel-sub">이번 시즌 팬 투표가 있던 끝난 경기 {v.matchCount}개 · 사용자는 가장 많이 고른 결과로 채점합니다</p>
        </div>
        <Link to="/game" className="link-btn">예측 게임 참여하기</Link>
      </div>
      <div className={styles.fans}>
        {cards.map((c) => (
          <div key={c.key} className={`${styles.fanCard} ${c.lead ? styles.fanLead : ''}`}>
            <span className={styles.fanHead}>
              <strong>{c.label}</strong>
              {c.lead && <span className="badge badge-accent">앞섬</span>}
            </span>
            <span className={`${styles.fanRate} ${styles[`fan_${c.key}`]}`}>{pct(c.rate)}</span>
            <span className={styles.fanTrack} aria-hidden="true"><span className={styles[`fanFill_${c.key}`]} style={{ width: `${(c.rate ?? 0) * 100}%` }} /></span>
            <span className="small muted">{v.matchCount}경기 중 {c.hits}경기 적중</span>
          </div>
        ))}
      </div>
      <p className={styles.fanNote}>
        {diff === 0 ? `같은 ${v.matchCount}경기에서 둘이 맞힌 경기 수가 같습니다.` : `같은 ${v.matchCount}경기에서 ${diff > 0 ? MODEL_NAME : '사용자들'}이 ${Math.abs(diff)}경기 더 맞혔습니다.`}
        {v.matchCount < 100 ? ' 경기 수가 적어서 아직은 차이를 크게 볼 수 없습니다.' : ''}
      </p>
    </section>
  )
}

/** 실전 기록 (basis: live): 서버에 킥오프 전 저장된 예측의 채점 */
function LiveRecord({ state }) {
  const d = state.data
  const acc = d?.accuracy
  return (
    <section className="panel" aria-labelledby="live-title">
      <h2 className="panel-title" id="live-title">
        <span className="badge badge-accent">{BASIS.live.label}</span> 서버에 저장된 예측 채점
      </h2>
      <p className="panel-sub">{BASIS.live.note}. 재현 성적과 숫자가 다를 수 있습니다 (저장을 시작한 뒤 경기만 들어갑니다)</p>
      {state.loading && <p className="note">불러오는 중입니다</p>}
      {(state.error || (d && !acc?.matchCount)) && <p className="note">아직 채점된 실전 경기가 없습니다</p>}
      {acc?.matchCount > 0 && (
        <div className="tiles">
          <div className="tile">
            <p className="tile-label">채점한 경기</p>
            <p className="tile-value">{acc.matchCount}경기</p>
            <p className="tile-note">모델 버전 {d.modelVersion}</p>
          </div>
          <div className="tile">
            <p className="tile-label">가장 높게 본 결과가 맞은 비율</p>
            <p className="tile-value">{fx(acc.rate * 100, 1)}%</p>
            <p className="tile-note">{acc.hits}경기 적중</p>
          </div>
          {d.logLoss?.model !== null && d.logLoss?.model !== undefined && (
            <div className="tile">
              <p className="tile-label">log loss (낮을수록 좋음)</p>
              <p className="tile-value">{d.logLoss.model.toFixed(3)}</p>
              <p className="tile-note">
                {d.logLoss.baseline !== null && d.logLoss.baseline !== undefined ? `기준선 ${d.logLoss.baseline.toFixed(3)}` : '기준선 없음'}
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function Calibration({ bins }) {
  const [ref, W0] = useWidth(320)
  const W = Math.min(W0, 360)
  const pad = 40
  const S = W - pad - 24
  const x = (v) => pad + v * S
  const y = (v) => 14 + (1 - v) * S
  const maxN = Math.max(...bins.map((b) => b.n))
  return (
    <figure className={styles.cal} ref={ref}>
      <svg width={W} height={S + 44} role="img" aria-label="예측 확률과 실제 비율 비교">
        <rect x={pad} y={14} width={S} height={S} rx="8" fill="var(--surface-2)" />
        <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="var(--border-strong)" strokeDasharray="5 5" strokeWidth="1.5" />
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <text x={x(t)} y={S + 34} textAnchor="middle" fill="var(--text-muted)" fontSize="11">{t * 100}%</text>
            <text x={pad - 6} y={y(t) + 4} textAnchor="end" fill="var(--text-muted)" fontSize="11">{t * 100}%</text>
          </g>
        ))}
        {bins.map((b) => (
          <circle key={b.from} cx={x(b.predicted)} cy={y(b.actual)} r={4 + 10 * Math.sqrt(b.n / maxN)} fill="var(--accent)" fillOpacity="0.85" />
        ))}
      </svg>
      <figcaption className="sr-only">
        {bins.map((b) => `${Math.round(b.from * 100)}~${Math.round(b.to * 100)}%로 본 결과 ${b.n}개 중 실제 ${Math.round(b.actual * 100)}%`).join(', ')}
      </figcaption>
    </figure>
  )
}

export default ModelPage
