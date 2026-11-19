import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import StateMessage from '../components/common/StateMessage.jsx'
import styles from './ModelPage.module.css'

const pct = (v) => (v === null || v === undefined ? '–' : `${Math.round(v * 100)}%`)
const num = (v) => (v === null || v === undefined ? '–' : v.toFixed(4))

// 모델 · 성적 (1차). 숫자는 /api/predictions/accuracy를 그대로 쓴다 (반올림은 프론트)
function ModelPage() {
  const { data, error, loading, reload } = useApi((signal) => api.accuracy(signal), [])

  return (
    <div className="page">
      <h1 className="page-title">모델 성적</h1>
      {loading && <StateMessage kind="loading">모델 성적을 불러오는 중이에요</StateMessage>}
      {error && <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>}
      {data && (
        <div className={styles.grid}>
          <Stat label="시즌 적중률" value={pct(data.accuracy.rate)} sub={`${data.accuracy.hits} / ${data.accuracy.matchCount}경기`} />
          <Stat label="Log Loss (낮을수록 좋음)" value={num(data.logLoss.model)} sub={`기준선 ${num(data.logLoss.baseline)}`} />
          <Stat label="AI vs 팬" value={`${pct(data.vsFans.aiRate)} : ${pct(data.vsFans.fanRate)}`} sub={`${data.vsFans.matchCount}경기`} />
          <Stat label="화면 모델" value={data.modelVersion} sub={`기준선 ${data.baselineVersion}`} />
        </div>
      )}
    </div>
  )
}

function Stat({ label, value, sub }) {
  return (
    <div className={styles.stat}>
      <span className={styles.label}>{label}</span>
      <span className={styles.value}>{value}</span>
      <span className={styles.sub}>{sub}</span>
    </div>
  )
}

export default ModelPage
