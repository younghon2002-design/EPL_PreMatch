import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import Icon from '../components/common/Icon.jsx'
import styles from './Account.module.css'

const OPTIONS = [
  ['lineup', '라인업 반영', '킥오프 1시간 전 확률이 갱신되면'],
  ['bigChange', '확률 큰 변화', '5%p 이상 바뀌었을 때 (부상·결장 등)'],
  ['result', '경기 결과', '결과와 모델 적중 여부'],
  ['gameDeadline', '예측 게임 마감', '예측 마감 1시간 전'],
]

// 알림 설정 (시안 MobileAlerts). 실제 푸시 발송은 백엔드 작업이 필요하고, 지금은 설정만 저장한다
function AlertsPage() {
  const { user, ready } = useAuth()
  const navigate = useNavigate()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중입니다</StateMessage></div>
  return (
    <div className={`page ${styles.narrow}`}>
      <div className={styles.titleRow}>
        <button type="button" className={styles.back} aria-label="뒤로" onClick={() => navigate(-1)}>
          <Icon name="back" size={22} />
        </button>
        <h1 className="page-title">알림 설정</h1>
      </div>
      <p className={styles.label}>이런 알림이 옵니다</p>
      <div className={`panel ${styles.sample}`}>
        <span className={styles.sampleIcon} aria-hidden="true"><Icon name="logo" size={22} /></span>
        <div>
          <p className="small muted">EPLPLUS · 킥오프 1시간 전</p>
          <strong>응원 팀 라인업이 나왔습니다</strong>
          <p className="small">다음 경기 승리 확률 46% → [반영 후 확률]</p>
        </div>
      </div>
      <p className="note" role="status">
        <span className="badge">준비 중</span> 알림 보내기는 아직 준비 중입니다. 지금은 받을 알림만 골라 저장해 둘 수 있습니다
      </p>
      {user ? <AlertsForm /> : <LoginGate>프로필을 만들면 응원 팀 알림을 설정할 수 있습니다</LoginGate>}
    </div>
  )
}

function AlertsForm() {
  const { search } = useLocation()
  const matchId = new URLSearchParams(search).get('match')
  const { data, error, loading, reload } = useApi((signal) => api.alerts(signal), [])
  const teams = useApi((signal) => api.teams(signal), [])
  const match = useApi((signal) => (matchId ? api.match(matchId, signal) : Promise.resolve(null)), [matchId])
  const [form, setForm] = useState(null)
  const [msg, setMsg] = useState(null)
  useEffect(() => {
    if (data) setForm(data)
  }, [data])

  if (loading || !form) return <StateMessage kind="loading">설정을 불러오는 중입니다</StateMessage>
  if (error) return <StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage>

  const toggleTeam = (id) =>
    setForm((f) => ({ ...f, teamIds: f.teamIds.includes(id) ? f.teamIds.filter((x) => x !== id) : [...f.teamIds, id] }))

  const save = async () => {
    try {
      await api.saveAlerts(form)
      setMsg({ ok: true, text: '알림 설정을 저장했습니다' })
    } catch (e) {
      setMsg({ ok: false, text: errorMessage(e) })
    }
  }

  const m = match.data?.match
  return (
    <>
      {m && (
        <p className={styles.notice}>
          {m.home.nameKo} vs {m.away.nameKo} 알림을 받으려면 두 팀 중 하나를 응원 팀으로 고르세요
        </p>
      )}
      <p className={styles.label}>응원 팀</p>
      <div className="chips" role="group" aria-label="응원 팀">
        {(teams.data?.items ?? []).map((t) => (
          <button key={t.id} type="button" className="chip" aria-pressed={form.teamIds.includes(t.id)} onClick={() => toggleTeam(t.id)}>
            {shortName(t)}
          </button>
        ))}
      </div>
      <ul className={`panel list-plain ${styles.toggles}`}>
        {OPTIONS.map(([key, title, desc]) => (
          <li key={key}>
            <label>
              <span>
                <strong>{title}</strong>
                <span className="small muted">{desc}</span>
              </span>
              <input type="checkbox" checked={Boolean(form[key])} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.checked }))} />
            </label>
          </li>
        ))}
      </ul>
      <p className="note">알림은 응원 팀 경기에만 옵니다. 언제든 끌 수 있습니다.</p>
      {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
      <button type="button" className="btn btn-primary" onClick={save}>
        저장하기
      </button>
    </>
  )
}

export default AlertsPage
