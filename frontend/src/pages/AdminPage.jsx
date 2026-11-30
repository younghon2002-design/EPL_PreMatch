import { useState } from 'react'
import { api } from '../api/endpoints.js'
import { errorMessage, IS_MOCK } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { useSeason } from '../hooks/useSeason.js'
import { formatShortDateTime } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import { isFinished } from '../lib/rounds.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import styles from './AdminPage.module.css'

const RESULT = { success: ['성공', 'badge-success'], warning: ['경고', 'badge-warning'], failed: ['실패', 'badge-danger'] }
const CHECK = { pass: ['통과', 'badge-success'], warning: ['확인 필요', 'badge-warning'], fail: ['실패', 'badge-danger'] }

// 관리자 운영 화면 (시안 Admin): 배치 상태 · 데이터 검사 · 결장 입력
function AdminPage() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중입니다</StateMessage></div>
  if (!user?.admin) {
    return (
      <div className="page">
        <StateMessage>관리자만 볼 수 있는 화면입니다</StateMessage>
        {!user && <LoginGate>{IS_MOCK ? 'mock 모드에서는 닉네임을 admin으로 시작하는 프로필을 만들면 볼 수 있습니다' : '관리자 화면은 서버 관리자 인증이 생기면 열립니다'}</LoginGate>}
      </div>
    )
  }
  return <Admin />
}

function Admin() {
  const { data, error, loading, reload } = useApi((signal) => api.adminOverview(signal), [])
  const [adding, setAdding] = useState(false)
  if (loading && !data) return <div className="page"><StateMessage kind="loading">운영 현황을 불러오는 중입니다</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const last = data.lastBatch
  const used = data.apiCalls.used / data.apiCalls.limit
  return (
    <div className="page" id="status">
      <div className="tiles">
        <div className="tile">
          <p className="tile-label">마지막 예측 배치</p>
          <p className={styles.big}>{formatShortDateTime(last.at)}</p>
          <p className={styles.good}>{RESULT[last.result][0]} · {last.seconds}초</p>
        </div>
        <div className="tile">
          <p className="tile-label">서비스 모델</p>
          <p className={styles.big}>{data.modelVersion}</p>
          <p className="tile-note">학습 ≤{data.trainedThrough}</p>
        </div>
        <div className="tile">
          <p className="tile-label">다음 예정 작업</p>
          <p className={styles.big}>{formatShortDateTime(data.nextJob.at)}</p>
          <p className="tile-note">{data.nextJob.job}</p>
        </div>
        <div className="tile">
          <p className="tile-label">오늘 API-Football 호출</p>
          <p className={styles.big}>
            {data.apiCalls.used} / {data.apiCalls.limit}
          </p>
          <span className={styles.meter} aria-hidden="true"><i style={{ width: `${used * 100}%` }} className={used > 0.8 ? styles.hot : ''} /></span>
        </div>
      </div>

      <div className="split">
        <section className="panel" aria-labelledby="runs-title">
          <h2 className="panel-title" id="runs-title">배치 실행 기록</h2>
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>시각</th>
                  <th>작업</th>
                  <th>결과</th>
                  <th className="num">소요</th>
                </tr>
              </thead>
              <tbody>
                {data.runs.map((r) => (
                  <tr key={r.at + r.job}>
                    <td className="muted">{formatShortDateTime(r.at)}</td>
                    <td className="strong">{r.job}</td>
                    <td>
                      <span className={`badge ${RESULT[r.result][1]}`}>{RESULT[r.result][0]}</span> <span className="small muted">{r.note}</span>
                    </td>
                    <td className="num">{r.seconds >= 60 ? `${Math.floor(r.seconds / 60)}분 ${r.seconds % 60}초` : `${r.seconds}초`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <aside>
          <section className="panel" aria-labelledby="checks-title">
            <h2 className="panel-title" id="checks-title">데이터 검사</h2>
            <p className="panel-sub">하나라도 실패하면 예측 배치가 멈춥니다</p>
            <ul className={`list-plain ${styles.checks}`}>
              {data.checks.map((c) => (
                <li key={c.name}>
                  <span>{c.name}</span>
                  <span className={`badge ${CHECK[c.result][1]}`}>{c.note ?? CHECK[c.result][0]}</span>
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>

      <section className="panel" id="absences" aria-labelledby="abs-title">
        <div className="panel-head">
          <div>
            <h2 className="panel-title" id="abs-title">결장 입력</h2>
            <p className="panel-sub">확정 결장만 예측에 반영됩니다 · 저장하면 해당 경기를 다시 예측합니다</p>
          </div>
          <button type="button" className="btn btn-primary" onClick={() => setAdding((v) => !v)}>
            {adding ? '닫기' : '결장 추가'}
          </button>
        </div>
        {adding && <AbsenceForm onSaved={() => { setAdding(false); reload() }} />}
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>경기</th>
                <th>팀</th>
                <th>선수</th>
                <th className="num">공격 비중</th>
                <th className="num">수비 비중</th>
                <th>상태</th>
                <th>출처</th>
              </tr>
            </thead>
            <tbody>
              {data.absences.map((a, i) => (
                <tr key={i}>
                  <td>{a.match ? `${shortName(a.match.home)} vs ${shortName(a.match.away)}` : '—'}</td>
                  <td>{shortName(a.team)}</td>
                  <td className="strong">{a.player}</td>
                  <td className="num">{Math.round(a.attShare * 100)}%</td>
                  <td className="num">{Math.round(a.dfnShare * 100)}%</td>
                  <td>
                    <span className={`badge ${a.status === 'out' ? 'badge-danger' : 'badge-warning'}`}>
                      {a.status === 'out' ? '확정 · 반영됨' : '의심 · 확정 대기'}
                    </span>
                  </td>
                  <td className="muted">{a.source || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

function AbsenceForm({ onSaved }) {
  const { items } = useSeason()
  const upcoming = items.filter((m) => !isFinished(m)).slice(0, 30)
  const [f, setF] = useState({ matchId: '', teamId: '', player: '', attShare: '', dfnShare: '', status: 'out', source: '' })
  const [err, setErr] = useState(null)
  const m = upcoming.find((x) => x.id === Number(f.matchId))
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }))

  const submit = async (e) => {
    e.preventDefault()
    setErr(null)
    try {
      await api.addAbsence({ ...f, attShare: Number(f.attShare) / 100, dfnShare: Number(f.dfnShare) / 100 })
      onSaved()
    } catch (e2) {
      setErr(errorMessage(e2))
    }
  }

  return (
    <form className={styles.form} onSubmit={submit}>
      <label className="field">
        경기
        <select className="select" value={f.matchId} onChange={set('matchId')} required>
          <option value="">고르기</option>
          {upcoming.map((x) => (
            <option key={x.id} value={x.id}>{x.matchday}R {shortName(x.home)} vs {shortName(x.away)}</option>
          ))}
        </select>
      </label>
      <label className="field">
        팀
        <select className="select" value={f.teamId} onChange={set('teamId')} required disabled={!m}>
          <option value="">고르기</option>
          {m && [m.home, m.away].map((t) => <option key={t.id} value={t.id}>{t.nameKo}</option>)}
        </select>
      </label>
      <label className="field">
        선수
        <input className="input" value={f.player} onChange={set('player')} required />
      </label>
      <label className="field">
        공격 비중 (%)
        <input className="input" type="number" min="0" max="100" value={f.attShare} onChange={set('attShare')} />
      </label>
      <label className="field">
        수비 비중 (%)
        <input className="input" type="number" min="0" max="100" value={f.dfnShare} onChange={set('dfnShare')} />
      </label>
      <label className="field">
        상태
        <select className="select" value={f.status} onChange={set('status')}>
          <option value="out">확정 결장</option>
          <option value="doubt">출전 의심</option>
        </select>
      </label>
      <label className="field">
        출처
        <input className="input" value={f.source} onChange={set('source')} />
      </label>
      <div className={styles.formEnd}>
        {err && <p className={styles.err} role="alert">{err}</p>}
        <button type="submit" className="btn btn-primary">저장하고 다시 예측</button>
      </div>
    </form>
  )
}

export default AdminPage
