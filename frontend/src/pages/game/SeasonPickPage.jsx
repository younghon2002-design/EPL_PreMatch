import { useEffect, useState } from 'react'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { formatShortDate } from '../../lib/time.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'
import { Rules, SeasonOptions, SimLink } from './GameParts.jsx'
import styles from './Game.module.css'

// 예측 게임 › 시즌 특별 예측: 우승팀 맞히기
function SeasonPickPage() {
  const { user } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.game(signal), [user?.nickname])
  const [pick, setPick] = useState(null)
  const [msg, setMsg] = useState(null)
  useEffect(() => setPick(data?.seasonPick ?? null), [data])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const save = async () => {
    try {
      await api.saveSeasonPick(pick)
      setMsg({ ok: true, text: '우승팀 예측을 저장했어요' })
    } catch (e) {
      setMsg({ ok: false, text: errorMessage(e) })
    }
  }

  return (
    <div className="page">
      <div>
        <h1 className="page-title">시즌 특별 예측 · 26/27 우승팀은?</h1>
        <p className="page-sub">
          {formatShortDate(data.seasonDeadline)}까지 바꿀 수 있어요 · 맞히면 (1 − 모델 확률) × 500점
        </p>
      </div>
      {!user && <LoginGate>로그인하면 우승팀 예측을 저장할 수 있어요</LoginGate>}
      <div className="split">
        <section className={`panel ${styles.seasonBox}`}>
          <SeasonOptions options={data.seasonOptions} value={pick} onPick={setPick} disabled={!user} />
          <div className={styles.saveRow}>
            <SimLink />
            {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
            <button type="button" className="btn btn-primary" disabled={!user || pick === null} onClick={save}>
              저장하기
            </button>
          </div>
        </section>
        <aside>
          <Rules />
        </aside>
      </div>
    </div>
  )
}

export default SeasonPickPage
