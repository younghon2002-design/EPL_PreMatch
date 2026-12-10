import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage, isNotReady } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { MODEL_NAME } from '../lib/model.js'
import { resultsPath } from '../lib/rounds.js'
import Segmented from '../components/common/Segmented.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import ModelPending from '../components/common/ModelPending.jsx'
import { CalibrationBars, ErrorChart, ScoreDemo, TestBars } from '../components/charts/ModelCharts.jsx'
import styles from './ModelPage.module.css'

/** 숫자면 소수 d자리, 아니면 '—' (모델 결과 파일에 빠진 값이 있어도 화면이 멈추지 않게) */
const fx = (v, d) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—')
const pct = (r) => (typeof r === 'number' ? `${Math.round(r * 100)}%` : '—')

const VIEWS = [{ value: 'perf', label: '성적' }, { value: 'how', label: '작동 원리' }]

/**
 * AI 예측 › 모델 (12-10 시안): 예전 '모델 성적'과 '작동 원리'를 한 화면으로.
 * 위의 '성적 | 작동 원리' 버튼으로 바꾸고, 보기는 주소(?view=how)에 남긴다.
 * 쉬운 말로 쓴다: log loss → 예측 오차, Elo → 전력 점수, 배당사 → 배당 회사
 */
function ModelPage() {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'how' ? 'how' : 'perf'
  const setView = (v) => {
    setParams(v === 'how' ? { view: 'how' } : {}, { replace: true })
    window.scrollTo({ top: 0 })
  }
  const { lastFinished } = useSeason()

  return (
    <div className="page">
      <h1 className="sr-only">{MODEL_NAME} 모델</h1>
      <div className="head-row">
        <Segmented label="보기" value={view} onChange={setView} options={VIEWS} />
        <span className="small muted">2026/27 시즌{lastFinished ? ` · ${lastFinished.matchday}라운드까지` : ''}</span>
      </div>
      {/* 오른쪽(작동 원리)은 오른쪽에서, 왼쪽(성적)은 왼쪽에서 들어온다 */}
      {view === 'how' ? (
        <div className="fx-in-r"><HowView onPerf={() => setView('perf')} /></div>
      ) : (
        <div className="fx-in-l"><PerfView onHow={() => setView('how')} lastFinished={lastFinished} /></div>
      )}
    </div>
  )
}

/** 결과 파일의 판정 문구를 쉬운 말로 */
const plain = (s) =>
  String(s ?? '')
    .replaceAll('Elo', '전력 점수')
    .replaceAll('배당사', '배당 회사')
    .replaceAll('구분 안 됨', '비슷함')
    .replaceAll('좋음', '정확함')
    .replaceAll('나쁨', '덜 정확함')

function headline(bs) {
  if (!bs) return ''
  const better = bs.diff > 0
  if (bs.significant) return better ? '전력 점수만 쓰는 방식보다 확실히 정확합니다.' : '전력 점수만 쓰는 방식보다 덜 정확합니다.'
  return better
    ? '전력 점수만 쓰는 방식보다 조금 앞서지만, 아직 경기 수가 적어 확실하다고 말하기는 이릅니다.'
    : '전력 점수만 쓰는 방식보다 조금 뒤지지만, 아직 우연과 구분할 수 없는 차이입니다.'
}

function PerfView({ onHow, lastFinished }) {
  const { data, error, loading, reload } = useApi((signal) => api.performance(signal), [])
  const live = useApi((signal) => api.accuracy(signal), [])

  if (loading) return <StateMessage kind="loading">모델 성적을 불러오는 중입니다</StateMessage>
  if (isNotReady(error)) return <ModelPending what="모델 성적" />
  if (error) return <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>

  const acc = live.data?.accuracy
  return (
    <div className={styles.stack}>
      <section className={styles.summary} aria-labelledby="sum-title">
        <h2 id="sum-title" className={styles.big}>
          이번 시즌 <span className={styles.em}>{data.matchCount}경기</span> 중 <span className={styles.em}>{fx(data.accuracy * 100, 0)}%</span>를 맞혔습니다
        </h2>
        <p className={styles.lead}>
          가장 높은 확률을 준 결과가 실제로 나온 비율입니다. 축구에서는 55% 정도가 현실적인 최고치입니다. {headline(data.bootstrap)}
        </p>
        <p className={styles.fine}>
          {data.basis === 'live' ? '킥오프 전에 저장한 예측으로 채점했습니다.' : '같은 모델로 그 경기 전 정보만 써서 다시 계산한 성적입니다.'}
          {acc?.matchCount > 0 && ` 킥오프 전에 서버에 저장해 둔 예측만 따지면 ${acc.matchCount}경기 중 ${acc.hits}경기(${pct(acc.rate)})를 맞혔습니다.`}{' '}
          <Link to={resultsPath(lastFinished)}>라운드별 결과 보기 ›</Link>
        </p>
      </section>

      <div className={styles.row}>
        {data.cumulative?.length > 0 && (
          <section className={`panel ${styles.wide}`} aria-labelledby="err-title">
            <h2 className="panel-title" id="err-title">시즌 동안의 예측 오차</h2>
            <p className="panel-sub">낮을수록 정확합니다 · 그래프를 눌러 라운드를 골라 보세요</p>
            <div className={styles.gap}><ErrorChart cumulative={data.cumulative} /></div>
          </section>
        )}
        {data.calibration?.length > 0 && (
          <section className={`panel ${styles.narrow}`} aria-labelledby="cal-title">
            <h2 className="panel-title" id="cal-title">70%라고 한 일, 정말 70% 일어났을까?</h2>
            <p className="panel-sub">막대가 검은 선에 가까울수록 확률이 정직합니다</p>
            <div className={styles.gap}><CalibrationBars bins={data.calibration} /></div>
          </section>
        )}
      </div>

      <div className={styles.row}>
        <FansCompare state={live} />
        {data.walkForward?.length > 0 && <PreTest seasons={data.walkForward} />}
      </div>

      <button type="button" className={`btn ${styles.switch}`} onClick={onHow}>어떻게 계산하나요? 작동 원리 보기 ›</button>
      <p className="note">모델 버전 {data.modelVersion}</p>
    </div>
  )
}

/** 사용자들과 비교 (accuracy.vsFans: 사용자 픽이 있던 끝난 경기, 사용자는 가장 많이 고른 결과로 채점) */
function FansCompare({ state }) {
  const v = state.data?.vsFans
  if (!v?.matchCount) return null
  const diff = v.aiHits - v.fanHits
  const rows = [
    { name: MODEL_NAME, rate: v.aiRate, color: 'var(--accent)', main: true },
    { name: '사용자들', rate: v.fanRate, color: 'var(--prob-draw)' },
  ]
  return (
    <section className={styles.fans} aria-labelledby="vs-title">
      <h2 className="panel-title" id="vs-title">사용자들과 비교</h2>
      <p className="panel-sub">예측 게임에서 가장 많이 고른 결과와 비교 · 같은 {v.matchCount}경기</p>
      <ul className={`list-plain ${styles.vs}`}>
        {rows.map((r) => (
          <li key={r.name} className={r.main ? styles.vsMain : undefined}>
            <span>{r.name}</span>
            <span className={styles.vsTrack}><span style={{ width: `${(r.rate ?? 0) * 100}%`, background: r.color }} /></span>
            <strong>{r.rate == null ? '—' : `${fx(r.rate * 100, 1)}%`}</strong>
          </li>
        ))}
      </ul>
      <p className={styles.lead}>
        {diff === 0
          ? `둘이 맞힌 경기 수가 같습니다 (${v.aiHits}경기).`
          : `${diff > 0 ? MODEL_NAME : '사용자들'}이 ${Math.abs(diff)}경기 더 맞혔습니다 (${v.aiHits}경기 대 ${v.fanHits}경기).`}
        {v.matchCount < 100 ? ' 아직은 큰 차이가 아닙니다.' : ''}
      </p>
      <Link to="/game" className="link-btn">예측 게임에서 겨뤄 보기 ›</Link>
    </section>
  )
}

/** 공개 전에 미리 시험한 결과 (walk-forward): 시즌 버튼을 누르면 막대가 바뀐다. 짧을수록 정확 */
function PreTest({ seasons }) {
  const [at, setAt] = useState(seasons.length - 1)
  const w = seasons[Math.min(at, seasons.length - 1)]
  const rows = [
    { name: MODEL_NAME, v: w.model, color: 'var(--accent)', main: true },
    { name: '전력 점수', v: w.elo, color: 'var(--prob-away)' },
    { name: '배당 회사', v: w.odds, color: 'var(--text-muted)' },
    { name: '그냥 평균으로 찍기', v: w.league, color: 'var(--border-strong)' },
  ]
  return (
    <section className={`panel ${styles.wide}`} aria-labelledby="test-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="test-title">공개 전에 미리 시험한 결과</h2>
          <p className="panel-sub">예측 오차 · 막대가 짧을수록 정확합니다</p>
        </div>
        <Segmented label="시즌" value={String(at)} onChange={(v) => setAt(Number(v))}
          options={seasons.map((s, i) => ({ value: String(i), label: s.season.replace(/^20(\d\d)\/(\d\d)$/, '$1/$2') }))} />
      </div>
      {w.model == null ? (
        <p className="note">{plain(w.verdict)} · 결과는 곧 공개합니다</p>
      ) : (
        <>
          <TestBars rows={rows} />
          <p className={styles.verdict}>{w.season} · {plain(w.verdict)}</p>
        </>
      )}
      <p className="note">항상 그 시즌보다 앞선 경기로만 배우고 다음 시즌을 채점했습니다. 설정을 고른 시즌과 최종 점수를 매긴 시즌을 나눴습니다.</p>
    </section>
  )
}

const STEPS = [
  ['경기 기록 모으기', '모든 EPL 경기의 결과와 슈팅 기록을 매일 모읍니다'],
  ['팀 실력 계산', '공격력·수비력과 전력 점수를 경기 전 기준으로 다시 계산합니다'],
  ['예상 골 수', '두 팀이 각각 몇 골을 넣을지 계산합니다'],
  ['승·무·패 확률', '나올 수 있는 모든 스코어의 확률을 더합니다'],
]

const WORDS = [
  ['xG (기대 골)', '슛 하나가 골이 될 확률입니다. 비슷한 위치·각도의 과거 슛으로 계산해서, 실제 골보다 운의 영향을 덜 받습니다.', '예: 페널티킥 ≈ 0.76골 · 박스 밖 중거리 슛 ≈ 0.03골'],
  ['상대 수준 보정', '강한 수비를 상대로 만든 기회는 더 높게 쳐 줍니다. 그래야 팀끼리 공정하게 비교할 수 있습니다.', '예: 짠물 수비 상대 0.95골 → 보정 후 1.27골'],
  ['최근 경기를 더 크게', '최근 경기일수록 크게 반영하고, 오래된 경기는 가볍게 남깁니다. 한두 경기의 운에 흔들리지 않게 하기 위해서입니다.', '시즌 초반은 지난 시즌 값에서, 승격팀은 승격팀 평균에서 시작'],
  ['전력 점수 (Elo)', '이기면 오르고 지면 내려가는 점수입니다. 강팀을 이기면 많이 오르고, 약팀에 지면 크게 내려갑니다.', '홈팀에는 60점을 더해 줍니다 · 승격팀은 1450점에서 시작'],
  ['보상 배수', '예측 게임에서 맞혔을 때 받는 배수입니다. 확률이 낮은 결과일수록 커집니다.', '예: 확률 46% → ×2.07'],
]

const UNKNOWN = [
  ['컵 대회·유럽 대회 일정', '리그 경기만 봐서 피로도를 모릅니다'],
  ['감독 교체·전술 변화', '기록에 쌓일 때까지 늦게 반영됩니다'],
  ['동기부여·날씨·심판', '시험해 보니 효과가 없어 뺐습니다'],
  ['결장 영향', '대체 선수가 절반을 메운다고 가정합니다'],
]

function HowView({ onPerf }) {
  const [open, setOpen] = useState(0)
  return (
    <div className={styles.stack}>
      <section className={styles.summary} aria-labelledby="how-title">
        <h2 id="how-title" className={styles.big}>두 팀의 예상 골 수를 구하고, 나올 수 있는 모든 스코어의 확률을 더합니다</h2>
      </section>
      <section aria-label="계산 4단계">
        <ol className={`list-plain ${styles.steps}`}>
          {STEPS.map(([t, d], i) => (
            <li key={t} className={i >= 2 ? styles.stepStrong : undefined}>
              <span className={styles.stepNum}>{i + 1}단계</span>
              <strong>{t}</strong>
              <span>{d}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="panel" aria-labelledby="demo-title">
        <h2 className="panel-title" id="demo-title">직접 눌러 보기</h2>
        <p className="panel-sub">예상 골 수를 바꾸거나 칸을 눌러 보세요</p>
        <div className={styles.gap}><ScoreDemo /></div>
      </section>

      <div className={styles.row}>
        <section className={styles.words} aria-labelledby="words-title">
          <h2 className="panel-title" id="words-title">자주 나오는 말</h2>
          <ul className="list-plain">
            {WORDS.map(([t, body, ex], i) => (
              <li key={t} className={styles.word}>
                <button type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)}>
                  {t}
                  <span aria-hidden="true">{open === i ? '−' : '+'}</span>
                </button>
                {open === i && (
                  <div className={`${styles.wordBody} fx-in-l`}>
                    <p>{body}</p>
                    <p className={styles.ex}>{ex}</p>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section className={styles.limits} aria-labelledby="limit-title">
          <h2 className="panel-title" id="limit-title">{MODEL_NAME}가 모르는 것</h2>
          <ul className="list-plain">
            {UNKNOWN.map(([t, d]) => (
              <li key={t}><strong>{t}</strong> · {d}</li>
            ))}
          </ul>
          <p className="note">
            모든 확률은 참고용이며 베팅 정보가 아닙니다. 예측 게임 포인트는 실제 돈과 연결되지 않습니다. 데이터 출처는 <Link to="/legal">고지·정책</Link>에서 볼 수 있습니다.
          </p>
        </section>
      </div>

      <button type="button" className={`btn ${styles.switch}`} onClick={onPerf}>실제로 얼마나 맞았나요? 성적 보기 ›</button>
    </div>
  )
}

export default ModelPage
