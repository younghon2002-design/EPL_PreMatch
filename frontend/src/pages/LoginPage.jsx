import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage, IS_MOCK } from '../api/client.js'
import { GAME_SERVER } from '../api/local/index.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { SIGNUP_BONUS, fmtP } from '../lib/points.js'
import { formatShortDate } from '../lib/time.js'
import styles from './Account.module.css'

// 시작하기 (시안 Login 자리): 비밀번호 없이 닉네임 프로필로 이용한다
// C1: 프로필은 이 브라우저에 저장 → 여기서 저장된 프로필을 고른다. C2: 서버 + 복구 코드로 다른 기기에서 불러오기
function LoginPage() {
  const { user, switchProfile, demoLogin, restoreProfile } = useAuth()
  const navigate = useNavigate()
  const { search } = useLocation()
  const next = new URLSearchParams(search).get('next') || '/me'
  // 서버(C2)에는 '이 브라우저에 저장된 프로필' 목록이 없다(/api/profile/list → 404) → 부르지도 보이지도 않는다
  const saved = useApi((signal) => (GAME_SERVER ? Promise.resolve(null) : api.profiles(signal)), [user?.nickname])
  const [code, setCode] = useState('')
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const go = () => navigate(next.startsWith('/') ? next : '/me', { replace: true })

  const pick = async (nickname) => {
    setBusy(true)
    setErr(null)
    try {
      await switchProfile(nickname)
      go()
    } catch (e) {
      setErr(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  // 복구 코드로 불러오기 (서버는 대소문자·하이픈·공백을 가리지 않는다)
  const restore = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      await restoreProfile(code.trim())
      go()
    } catch (e2) {
      setErr(
        e2.status === 400
          ? '복구 코드 형식이 맞지 않습니다. 16자리(XXXX-XXXX-XXXX-XXXX)를 확인해 주세요'
          : e2.status === 404
            ? '이 복구 코드로 찾은 프로필이 없습니다. 새로 받은 코드가 있다면 그 코드를 넣어 주세요'
            : errorMessage(e2),
      )
    } finally {
      setBusy(false)
    }
  }

  const demo = async () => {
    await demoLogin()
    go()
  }

  const list = saved.data?.items ?? []

  return (
    <div className={`page ${styles.narrow}`}>
      <div>
        <h1 className="page-title">시작하기</h1>
        <p className="page-sub">비밀번호 없이 닉네임만 정하면 됩니다. 예측 게임 포인트와 꾸미기 아이템이 프로필에 저장됩니다</p>
      </div>

      {list.length > 0 && (
        <section className={`panel ${styles.form}`} aria-labelledby="saved-title">
          <h2 className="panel-title" id="saved-title">이 브라우저에 저장된 프로필</h2>
          <ul className={`list-plain ${styles.profileList}`}>
            {list.map((p) => (
              <li key={p.nickname}>
                <span>
                  <strong>{p.nickname}</strong>
                  <span className="small muted"> · {formatShortDate(p.createdAt)} 시작</span>
                </span>
                {user?.nickname === p.nickname ? (
                  <span className="badge badge-accent">사용 중</span>
                ) : (
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => pick(p.nickname)}>
                    이 프로필로 계속
                  </button>
                )}
              </li>
            ))}
          </ul>
          {err && <p className={styles.err} role="alert">{err}</p>}
        </section>
      )}

      {GAME_SERVER && (
        <form className={`panel ${styles.form} ${styles.restore}`} onSubmit={restore} noValidate>
          <label className="field">
            복구 코드로 프로필 불러오기
            <input
              className="input"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="복구 코드 16자리 (XXXX-XXXX-XXXX-XXXX)"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              maxLength={40}
            />
          </label>
          <button type="submit" className={`btn btn-primary ${styles.fullBtn}`} disabled={busy || code.trim().length < 16}>
            불러오기
          </button>
          {err && <p className={styles.err} role="alert">{err}</p>}
          <p className="note">
            복구 코드는 프로필을 만들 때 한 번만 보여 드립니다. 잃어버렸다면 그 프로필이 열린 기기의 마이페이지에서 새 코드를 받을 수 있습니다.
            대소문자·하이픈은 상관없습니다.
          </p>
        </form>
      )}

      <div className={styles.joinCard}>
        <div>
          <strong>{list.length ? '새 프로필 만들기' : '처음이십니까?'}</strong>
          <span>닉네임을 정하면 {fmtP(SIGNUP_BONUS)}를 드립니다</span>
        </div>
        <Link to="/signup" className="btn btn-primary">닉네임 정하기</Link>
      </div>

      {IS_MOCK && (
        <div className={`panel ${styles.mockBox}`}>
          <p className="note">mock 모드: 닉네임이 admin으로 시작하는 프로필은 관리자 화면을 볼 수 있습니다.</p>
          <button type="button" className="btn btn-sm" onClick={demo}>체험 계정으로 둘러보기</button>
        </div>
      )}
      {!GAME_SERVER && (
        <p className="note">
          지금은 기록이 이 브라우저에만 저장됩니다. 브라우저 데이터를 지우거나 다른 기기에서 열면 이어지지 않습니다. 서버가 연결되면
          복구 코드로 다른 기기에서도 불러올 수 있게 바뀝니다.
        </p>
      )}
      <p className="note">확률·일정·뉴스는 프로필 없이 볼 수 있습니다. 포인트는 무료로만 받고, 충전하거나 현금·상품으로 바꿀 수 없습니다.</p>
    </div>
  )
}

export default LoginPage
