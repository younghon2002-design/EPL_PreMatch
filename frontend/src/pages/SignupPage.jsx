import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { POINTS_NOTICE, SIGNUP_BONUS, fmtP } from '../lib/points.js'
import styles from './Account.module.css'

const TERMS = [
  { id: 'age', label: '만 14세 이상이에요', required: true },
  { id: 'terms', label: '이용약관 동의', required: true, link: '/legal#terms' },
  { id: 'privacy', label: '개인정보 수집·이용 동의', required: true, link: '/legal#privacy' },
  { id: 'alerts', label: '경기·이벤트 알림 받기', required: false },
]
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const PASSWORD_RE = /^(?=.*[A-Za-z])(?=.*\d).{8,}$/

// 회원가입 (시안 Signup)
function SignupPage() {
  const { signup } = useAuth()
  const navigate = useNavigate()
  const teams = useApi((signal) => api.teams(signal), [])
  const [f, setF] = useState({ email: '', password: '', password2: '', nickname: '', teamId: '' })
  const [agreed, setAgreed] = useState({})
  const [nick, setNick] = useState(null) // {nickname, available}
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => {
    setF((x) => ({ ...x, [k]: e.target.value }))
    if (k === 'nickname') setNick(null)
  }

  const all = TERMS.every((t) => agreed[t.id])
  const requiredOk = TERMS.filter((t) => t.required).every((t) => agreed[t.id])
  const pwBad = f.password && !PASSWORD_RE.test(f.password)
  const pwMismatch = f.password2 && f.password !== f.password2
  const ready = EMAIL_RE.test(f.email) && PASSWORD_RE.test(f.password) && !pwMismatch && f.password2 && f.nickname.trim().length >= 2 && requiredOk

  const checkNick = async () => {
    setNick(null)
    try {
      setNick(await api.nicknameAvailable(f.nickname.trim()))
    } catch (e) {
      setErr(errorMessage(e))
    }
  }

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await signup({ email: f.email.trim(), password: f.password, nickname: f.nickname.trim(), teamId: f.teamId || null, agreements: agreed })
      navigate('/me', { replace: true })
    } catch (e2) {
      const d = e2.detail ?? ''
      setErr(d.startsWith('email: already') ? '이미 가입한 이메일이에요' : d.startsWith('nickname: taken') ? '이미 쓰는 닉네임이에요' : errorMessage(e2))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={`page ${styles.narrow}`}>
      <div>
        <h1 className="page-title">회원가입</h1>
        <p className="page-sub">
          가입하면 예측 게임용 포인트 <strong className={styles.gold}>{fmtP(SIGNUP_BONUS)}</strong>를 바로 드려요
        </p>
      </div>
      <form className={`panel ${styles.form}`} onSubmit={submit} noValidate>
        <label className="field">
          이메일
          <input className="input" type="email" value={f.email} onChange={set('email')} placeholder="name@example.com" autoComplete="email" required />
        </label>
        <label className="field">
          비밀번호
          <input className="input" type="password" value={f.password} onChange={set('password')} placeholder="8자 이상, 영문과 숫자 포함" autoComplete="new-password" required aria-invalid={Boolean(pwBad)} />
          {pwBad && <span className={styles.hintBad}>8자 이상으로, 영문과 숫자를 함께 써 주세요</span>}
        </label>
        <label className="field">
          비밀번호 확인
          <input className="input" type="password" value={f.password2} onChange={set('password2')} placeholder="한 번 더 입력" autoComplete="new-password" required aria-invalid={Boolean(pwMismatch)} />
          {pwMismatch && <span className={styles.hintBad}>비밀번호가 서로 달라요</span>}
        </label>
        <div className="field">
          <label htmlFor="nick">닉네임</label>
          <div className={styles.inline}>
            <input id="nick" className="input" value={f.nickname} onChange={set('nickname')} placeholder="2~12자, 랭킹에 보여요" maxLength={12} autoComplete="nickname" required />
            <button type="button" className="btn" onClick={checkNick} disabled={f.nickname.trim().length < 2}>중복 확인</button>
          </div>
          {nick && (
            <span className={nick.available ? styles.hintOk : styles.hintBad} role="status">
              {nick.available ? '사용할 수 있는 닉네임이에요' : '쓸 수 없는 닉네임이에요'}
            </span>
          )}
        </div>
        <label className="field">
          응원 팀 (선택)
          <select className="select" value={f.teamId} onChange={set('teamId')}>
            <option value="">나중에 고를게요</option>
            {(teams.data?.items ?? []).map((t) => (
              <option key={t.id} value={t.id}>{t.nameKo}</option>
            ))}
          </select>
        </label>

        <fieldset className={styles.terms}>
          <legend>약관 동의</legend>
          <label className={`${styles.check} ${styles.all}`}>
            <input type="checkbox" checked={all} onChange={() => setAgreed(Object.fromEntries(TERMS.map((t) => [t.id, !all])))} />
            전체 동의
          </label>
          {TERMS.map((t) => (
            <div key={t.id} className={styles.between}>
              <label className={styles.check}>
                <input type="checkbox" checked={Boolean(agreed[t.id])} onChange={(e) => setAgreed((a) => ({ ...a, [t.id]: e.target.checked }))} />
                <span>
                  <strong className={t.required ? '' : 'muted'}>{t.required ? '[필수]' : '[선택]'}</strong> {t.label}
                </span>
              </label>
              {t.link && <Link to={t.link} className="small">보기</Link>}
            </div>
          ))}
        </fieldset>

        {err && <p className={styles.err} role="alert">{err}</p>}
        <button type="submit" className={`btn btn-primary ${styles.submit}`} disabled={!ready || busy}>
          {requiredOk ? `가입하고 ${fmtP(SIGNUP_BONUS)} 받기` : '필수 약관에 동의해 주세요'}
        </button>
      </form>
      <p className="note">{POINTS_NOTICE}. 꾸미기 상점에서만 써요.</p>
      <p className="small muted">
        이미 회원이신가요? <Link to="/login">로그인</Link>
      </p>
    </div>
  )
}

export default SignupPage
