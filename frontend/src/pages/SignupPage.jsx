import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { GAME_SERVER } from '../api/local/index.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { POINTS_NOTICE, SIGNUP_BONUS, fmtP } from '../lib/points.js'
import RecoveryCode from '../components/profile/RecoveryCode.jsx'
import styles from './Account.module.css'

const TERMS = [
  { id: 'age', label: '만 14세 이상입니다', required: true },
  { id: 'terms', label: '이용약관·포인트 규칙 동의', required: true, link: '/legal#terms' },
  { id: 'alerts', label: '경기·이벤트 알림 받기 (알림 보내기는 준비 중)', required: false },
]

// 프로필 만들기 (시안 Signup 자리): 이메일·비밀번호 없이 닉네임 + 응원 팀
// C1: 이 브라우저에만 저장. C2: 서버에 닉네임 등록 후 브라우저 토큰과 복구 코드를 받는다
// 서버(C2)와 같은 닉네임 규칙 중 화면에서 미리 막을 것: 빈칸처럼 보이는 글자 (서버는 400)
// 한글 채움 문자(U+115F·U+1160·U+3164·U+FFA0), 일반 띄어쓰기(U+0020)가 아닌 공백(NBSP·전각 공백 등), 꺾쇠·따옴표·백틱
const BLANKISH = /[\u115F\u1160\u3164\uFFA0]|[^\S ]/u
const QUOTES = /[<>"'`]/
function nicknameProblem(raw) {
  const v = raw.trim().normalize('NFC')
  if (v.length < 2 || v.length > 12) return '닉네임은 2~12자로 정해 주세요'
  if (BLANKISH.test(v)) return '빈칸처럼 보이는 글자는 닉네임에 쓸 수 없습니다'
  if (QUOTES.test(v)) return '꺾쇠·따옴표·백틱(< > " \' `)은 닉네임에 쓸 수 없습니다'
  return null
}

function SignupPage() {
  const { createProfile } = useAuth()
  const navigate = useNavigate()
  const teams = useApi((signal) => api.teams(signal), [])
  const [f, setF] = useState({ nickname: '', teamId: '' })
  const [agreed, setAgreed] = useState({})
  const [nick, setNick] = useState(null) // {nickname, available}
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [code, setCode] = useState(null) // 서버(C2)가 만들 때 한 번 주는 복구 코드
  const set = (k) => (e) => {
    setF((x) => ({ ...x, [k]: e.target.value }))
    if (k === 'nickname') setNick(null)
  }

  const all = TERMS.every((t) => agreed[t.id])
  const requiredOk = TERMS.filter((t) => t.required).every((t) => agreed[t.id])
  const ready = f.nickname.trim().length >= 2 && requiredOk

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
    const bad = nicknameProblem(f.nickname)
    if (bad) {
      setErr(bad)
      return
    }
    setBusy(true)
    setErr(null)
    try {
      const { recoveryCode } = await createProfile({ nickname: f.nickname.trim(), teamId: f.teamId || null, agreements: agreed })
      if (recoveryCode) setCode(recoveryCode)
      else navigate('/me', { replace: true })
    } catch (e2) {
      const d = e2.detail ?? ''
      setErr(d.startsWith('nickname: taken') ? '이미 쓰거나 쓸 수 없는 닉네임입니다' : d.startsWith('nickname') ? '닉네임은 2~12자로 정해 주세요' : errorMessage(e2))
    } finally {
      setBusy(false)
    }
  }

  // 만든 직후(서버): 복구 코드를 한 번만 보여 준다 (시안 Signup 완료 단계)
  if (code) {
    return (
      <div className={`page ${styles.narrow}`}>
        <section className={`panel ${styles.form}`} aria-labelledby="rc-title">
          <p className={styles.hintOk}>프로필을 만들었습니다 · 시작 보상 {fmtP(SIGNUP_BONUS)}를 받았습니다</p>
          <h1 className="page-title" id="rc-title">복구 코드를 저장해 주세요</h1>
          <p className="page-sub">다른 기기에서 이어 하거나 이 브라우저 기록이 지워졌을 때, 이 코드로만 프로필을 되찾을 수 있습니다.</p>
          <RecoveryCode code={code} />
          <div className={styles.warnBox} role="note">
            <strong>지금 한 번만 보여 드립니다</strong>
            <span>캡처하거나 메모해 두세요. 잃어버리면 이 프로필이 열린 기기의 마이페이지에서 새 코드를 받을 수 있습니다.</span>
          </div>
          <button type="button" className={`btn btn-primary ${styles.fullBtn}`} onClick={() => navigate('/me', { replace: true })}>
            저장했습니다, 시작하기
          </button>
        </section>
      </div>
    )
  }

  return (
    <div className={`page ${styles.narrow}`}>
      <div>
        <h1 className="page-title">닉네임 정하기</h1>
        <p className="page-sub">
          비밀번호 없이 시작합니다. 예측 게임용 포인트 <strong className={styles.gold}>{fmtP(SIGNUP_BONUS)}</strong>를 바로 드립니다
        </p>
      </div>
      <form className={`panel ${styles.form}`} onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="nick">닉네임</label>
          <div className={styles.inline}>
            <input id="nick" className="input" value={f.nickname} onChange={set('nickname')} placeholder="2~12자, 랭킹에 보입니다" maxLength={12} autoComplete="nickname" required />
            <button type="button" className="btn" onClick={checkNick} disabled={f.nickname.trim().length < 2}>중복 확인</button>
          </div>
          {nick && (
            <span className={nick.available ? styles.hintOk : styles.hintBad} role="status">
              {nick.available ? '사용할 수 있는 닉네임입니다' : '쓸 수 없는 닉네임입니다'}
            </span>
          )}
        </div>
        <label className="field">
          응원 팀 (선택)
          <select className="select" value={f.teamId} onChange={set('teamId')}>
            <option value="">나중에 고르겠습니다</option>
            {(teams.data?.items ?? []).map((t) => (
              <option key={t.id} value={t.id}>{t.nameKo}</option>
            ))}
          </select>
        </label>

        <fieldset className={styles.terms}>
          <legend>동의</legend>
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
          {requiredOk ? `시작하고 ${fmtP(SIGNUP_BONUS)} 받기` : '필수 항목에 동의해 주세요'}
        </button>
      </form>
      <p className="note">{POINTS_NOTICE}. 꾸미기 상점에서만 씁니다.</p>
      <p className="note">
        {GAME_SERVER
          ? '닉네임·약관 동의·응원 팀·알림 설정은 서버에 저장됩니다. 가입하면 받는 복구 코드로 다른 기기에서도 다시 불러올 수 있습니다.'
          : '지금은 프로필이 이 브라우저에만 저장됩니다.'}{' '}
        이메일·비밀번호 같은 개인정보는 받지 않습니다.
      </p>
      <p className="small muted">
        {GAME_SERVER ? (
          <>전에 만든 프로필이 있습니까? <Link to="/login">복구 코드로 불러오기</Link></>
        ) : (
          <>이 브라우저에 만든 프로필이 있습니까? <Link to="/login">저장된 프로필 고르기</Link></>
        )}
      </p>
    </div>
  )
}

export default SignupPage
