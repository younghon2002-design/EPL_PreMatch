import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage, IS_MOCK } from '../api/client.js'
import { useAuth } from '../context/auth.js'
import { SIGNUP_BONUS, fmtP } from '../lib/points.js'
import styles from './Account.module.css'

// 로그인 (시안 Login): 이메일 + 비밀번호
function LoginPage() {
  const { login, demoLogin } = useAuth()
  const navigate = useNavigate()
  const { search } = useLocation()
  const next = new URLSearchParams(search).get('next') || '/me'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [keep, setKeep] = useState(true)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [findNote, setFindNote] = useState(false)
  const go = () => navigate(next.startsWith('/') ? next : '/me', { replace: true })

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await login({ email: email.trim(), password, remember: keep })
      go()
    } catch (e2) {
      setErr(e2.status === 401 ? '이메일 또는 비밀번호가 맞지 않아요' : errorMessage(e2))
    } finally {
      setBusy(false)
    }
  }

  const demo = async () => {
    await demoLogin()
    go()
  }

  return (
    <div className={`page ${styles.narrow}`}>
      <div>
        <h1 className="page-title">로그인</h1>
        <p className="page-sub">예측 게임 포인트와 꾸미기 아이템은 로그인해야 저장돼요</p>
      </div>
      <form className={`panel ${styles.form}`} onSubmit={submit}>
        <label className="field">
          이메일
          <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" required autoComplete="email" />
        </label>
        <label className="field">
          비밀번호
          <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="비밀번호" required autoComplete="current-password" />
        </label>
        <div className={styles.between}>
          <label className={styles.check}>
            <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
            로그인 유지
          </label>
          <button type="button" className="link-btn" onClick={() => setFindNote(true)}>비밀번호 찾기</button>
        </div>
        {findNote && <p className="note" role="status">비밀번호 찾기(메일 인증)는 백엔드 작업 후 열려요</p>}
        {err && <p className={styles.err} role="alert">{err}</p>}
        <button type="submit" className={`btn btn-primary ${styles.submit}`} disabled={busy}>
          로그인
        </button>
      </form>

      <div className={styles.joinCard}>
        <div>
          <strong>아직 회원이 아니신가요?</strong>
          <span>가입하면 {fmtP(SIGNUP_BONUS)}를 드려요</span>
        </div>
        <Link to="/signup" className="btn btn-light">회원가입</Link>
      </div>

      {IS_MOCK && (
        <div className={`panel ${styles.mockBox}`}>
          <p className="note">mock 모드: 비밀번호는 저장·확인하지 않아요. 이메일이 admin으로 시작하는 계정은 관리자 화면을 볼 수 있어요.</p>
          <button type="button" className="btn btn-sm" onClick={demo}>체험 계정으로 둘러보기</button>
        </div>
      )}
      <p className="note">확률·일정·뉴스는 로그인 없이 볼 수 있어요. 포인트는 무료로만 받고, 충전하거나 현금·상품으로 바꿀 수 없어요.</p>
    </div>
  )
}

export default LoginPage
