import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage, IS_MOCK } from '../api/client.js'
import { useAuth } from '../context/auth.js'
import styles from './Account.module.css'

// 로그인 (시안에는 버튼만 있어 화면은 새로 만듦). 로그인 방식(이메일·소셜)은 백엔드와 정해야 해서
// 지금은 닉네임만 받는 mock 로그인이다
function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const { search } = useLocation()
  const next = new URLSearchParams(search).get('next') || '/game'
  const [nickname, setNickname] = useState('')
  const [email, setEmail] = useState('')
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await login({ nickname: nickname.trim(), email: email.trim() || null })
      navigate(next.startsWith('/') ? next : '/', { replace: true })
    } catch (e2) {
      setErr(e2.status === 400 ? '닉네임은 2~12자로 정해 주세요' : errorMessage(e2))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={`page ${styles.narrow}`}>
      <form className={`panel ${styles.form}`} onSubmit={submit}>
        <h1 className="page-title">로그인</h1>
        <p className="page-sub">예측 게임 점수와 알림 설정을 저장하려면 로그인해 주세요. 확률·일정·뉴스는 로그인 없이 볼 수 있어요.</p>
        <label className="field">
          닉네임
          <input className="input" value={nickname} onChange={(e) => setNickname(e.target.value)} minLength={2} maxLength={12} required autoComplete="nickname" />
        </label>
        <label className="field">
          이메일 (선택)
          <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        {err && <p className={styles.err} role="alert">{err}</p>}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          로그인
        </button>
        {IS_MOCK && <p className="note">mock 모드: 비밀번호 없이 닉네임만으로 로그인돼요. 닉네임을 admin으로 하면 관리자 화면을 볼 수 있어요.</p>}
        <p className="note">
          가입하면 <Link to="/legal#terms">이용약관</Link>과 <Link to="/legal#privacy">개인정보처리방침</Link>에 동의한 것으로 봐요.
        </p>
      </form>
    </div>
  )
}

export default LoginPage
