import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { CHECKIN_BONUS, POINTS_NOTICE, SIGNUP_BONUS, WEEKLY_REFILL, fmtP, fmtProfit, fmtX, payout } from '../lib/points.js'
import { formatShortDate, formatShortDateTime } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import Icon from '../components/common/Icon.jsx'
import ProfileAvatar from '../components/profile/ProfileAvatar.jsx'
import ProfileName from '../components/profile/ProfileName.jsx'
import { CATEGORY_LABEL, bgOf } from '../lib/cosmetics.js'
import RecoveryCode from '../components/profile/RecoveryCode.jsx'
import styles from './Account.module.css'

const CAT = CATEGORY_LABEL
const CHOICE = (b) => ({ HOME: `${shortName(b.match.home)} 승`, DRAW: '무승부', AWAY: `${shortName(b.match.away)} 승` })[b.choice]

// 마이페이지 (시안 MyPage): 프로필(치장) · 보유 포인트(Deposit) · 진행 중인 예측 · 포인트 내역 · 내 치장 · 프로필 정보
function MePage() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중입니다</StateMessage></div>
  if (!user) {
    return (
      <div className={`page ${styles.narrow}`}>
        <h1 className="page-title">마이</h1>
        <LoginGate>프로필을 만들면 보유 포인트와 치장 아이템을 볼 수 있습니다</LoginGate>
        <p className="small muted">
          처음이십니까? <Link to="/signup">닉네임을 정하면</Link> {fmtP(SIGNUP_BONUS)}를 드립니다
        </p>
      </div>
    )
  }
  return <MyPage user={user} />
}

// 장착한 프로필 배경: 글씨가 읽히게 아래쪽을 살짝 어둡게 덮는다
const profileBg = (item) => {
  const bg = bgOf(item)
  return bg ? { background: `linear-gradient(rgba(14, 17, 22, 0.15), rgba(14, 17, 22, 0.45)), ${bg}` } : undefined
}

function MyPage({ user }) {
  const { walletVersion, refresh, logout, deleteProfile } = useAuth()
  const navigate = useNavigate()
  const wallet = useApi((signal) => api.wallet(signal), [user.nickname, walletVersion])
  const game = useApi((signal) => api.myGame(signal), [user.nickname, walletVersion])
  const shop = useApi((signal) => api.shop(signal), [user.nickname, walletVersion])
  const [msg, setMsg] = useState(null)

  const checkIn = async () => {
    setMsg(null)
    try {
      await api.checkIn()
      await refresh()
    } catch (e) {
      setMsg(e.status === 409 ? '오늘은 이미 출석했습니다' : errorMessage(e))
    }
  }

  // 프로필 삭제: 성공하면 홈에 한 줄 알림. 세션이 끝났으면(401: 다른 기기에서 복구 코드를 새로 받음, 만료) 이미 로그아웃 상태다
  // (client.js PROFILE_EXPIRED → AuthProvider, 서버도 쿠키를 지운다) → 로그아웃처럼 로그인 화면으로. 그 밖의 실패는 DeleteRow가 문구로
  const removeProfile = async () => {
    try {
      await deleteProfile()
    } catch (e) {
      if (e?.status === 401) {
        navigate('/login')
        return
      }
      throw e
    }
    navigate('/', { state: { notice: '프로필을 삭제했습니다' } })
  }

  const equip = async (category, itemId) => {
    setMsg(null)
    try {
      await api.equip(category, itemId)
      await refresh()
    } catch (e) {
      setMsg(errorMessage(e))
    }
  }

  const w = wallet.data
  // 조합에 든 경기는 조합이 아직 결과를 기다릴 때만 (하나가 틀려 끝난 조합의 남은 경기는 빼기)
  const pending = (game.data?.picks ?? []).filter((b) => b.status === 'pending' && (!b.combo || b.comboStatus === 'pending'))
  const seasonPick = game.data?.seasonPick?.status === 'pending' ? game.data.seasonPick : null
  const owned = (shop.data?.items ?? []).filter((i) => i.owned)
  const s = user.stats

  return (
    <div className="page">
      <section className={`panel panel-hero ${styles.profileCard} ${bgOf(user.equipped?.bg) ? styles.onBg : ''}`} aria-label="내 프로필" style={profileBg(user.equipped?.bg)}>
        <ProfileAvatar frame={user.equipped?.frame} size={96} />
        <div className={styles.profileText}>
          <h1 className="sr-only">{user.nickname} 님의 마이페이지</h1>
          <ProfileName nickname={user.nickname} equipped={user.equipped} />
          <span className="small sub">
            {formatShortDate(user.createdAt)} 시작
            {user.team ? ` · 응원 팀 ${user.team.nameKo}` : ''}
          </span>
          <span className={styles.statsLine}>
            <span>예측 <strong>{s.picks}경기</strong></span>
            <span>적중률 <strong>{s.settled ? `${Math.round((s.hits / s.settled) * 100)}%` : '—'}</strong></span>
            <span>최고 보상 배수 적중 <strong>{fmtX(s.bestMultiplier)}</strong></span>
          </span>
        </div>
        <Link to="/shop" className="btn btn-light">치장</Link>
      </section>

      <div className="split">
        <div className={styles.col}>
          <section className={`panel ${styles.deposit}`} aria-labelledby="deposit-title">
            <div className={styles.depositHead}>
              <div>
                <h2 id="deposit-title" className={styles.depositLabel}>보유 포인트 (Deposit)</h2>
                <p className={styles.depositValue}>{w ? fmtP(w.balance) : '…'}</p>
              </div>
              <div className={styles.depositBtns}>
                <button type="button" className={`btn ${styles.goldBtn}`} onClick={checkIn} disabled={!w || w.checkedInToday}>
                  {w?.checkedInToday ? '오늘 출석 완료' : `출석하고 ${CHECKIN_BONUS}P 받기`}
                </button>
                <Link to="/game" className="btn btn-primary">예측하러 가기</Link>
              </div>
            </div>
            {msg && <p className={styles.err} role="status">{msg}</p>}
            {w && (
              <div className="tiles three">
                <div className={styles.miniTile}><span>진행 중인 예측의 참여 포인트</span><strong>{fmtP(w.inPlay)}</strong></div>
                <div className={styles.miniTile}><span>모두 맞히면 받을 포인트</span><strong className={styles.accent}>{fmtP(w.potential)}</strong></div>
                <div className={styles.miniTile}>
                  <span>예측 순이익 (랭킹 기준)</span>
                  <strong className={w.profit >= 0 ? styles.plus : styles.minus}>{fmtProfit(w.profit)}</strong>
                </div>
              </div>
            )}
            <p className={styles.depositNote}>
              시작 {fmtP(SIGNUP_BONUS)} · 매일 출석 {CHECKIN_BONUS}P · 예측 적중으로 받습니다. 50P보다 적고 결과를 기다리는 경기 예측이 없으면(시즌 특별 예측은 상관없습니다) 그 주(월요일 시작)에 처음 들어올 때 {WEEKLY_REFILL}P를 다시 드립니다. {POINTS_NOTICE}.
            </p>
          </section>

          <section className="panel" aria-labelledby="open-title">
            <h2 className="panel-title" id="open-title">진행 중인 예측</h2>
            {pending.length === 0 && !seasonPick ? (
              <p className="note">
                진행 중인 예측이 없습니다 · <Link to="/game">예측 참여하러 가기</Link>
              </p>
            ) : (
              <ul className={`list-plain ${styles.open}`}>
                {pending.map((b) => (
                  <li key={b.match.id}>
                    <Link to={`/matches/${b.match.id}`} className={styles.openMatch}>{b.match.home.nameKo} vs {b.match.away.nameKo}</Link>
                    <span>내 예측 <strong>{CHOICE(b)}</strong> · {b.combo ? `조합 ${fmtX(b.comboMultiplier)}` : `보상 ${fmtX(b.multiplier)}`}</span>
                    <span>{b.combo ? '조합 ' : ''}{fmtP(b.stake)} → <strong className={styles.accent}>{fmtP(b.payout)}</strong></span>
                    <span className="small sub">{formatShortDateTime(b.match.kickoffAt)}</span>
                  </li>
                ))}
                {seasonPick && (
                  <li>
                    <Link to="/game" className={styles.openMatch}>시즌 특별 예측 · 우승팀</Link>
                    <span>내 예측 <strong>{seasonPick.name}</strong> · 보상 {fmtX(seasonPick.multiplier)}</span>
                    <span>{fmtP(seasonPick.stake)} → <strong className={styles.accent}>{fmtP(payout(seasonPick.stake, seasonPick.multiplier))}</strong></span>
                    <span className="small sub">시즌 종료 후</span>
                  </li>
                )}
              </ul>
            )}
          </section>

          <section className="panel" aria-labelledby="history-title">
            <h2 className="panel-title" id="history-title">포인트 내역</h2>
            {!w ? (
              <StateMessage kind="loading">불러오는 중입니다</StateMessage>
            ) : (
              <div className="table-wrap">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>날짜</th>
                      <th>내용</th>
                      <th className="num">변동</th>
                      <th className="num">잔액</th>
                    </tr>
                  </thead>
                  <tbody>
                    {w.history.map((h, i) => (
                      <tr key={i}>
                        <td className="sub">{formatShortDate(h.at)}</td>
                        <td className={styles.histText}>{h.text}</td>
                        <td className={`num strong ${h.delta > 0 ? styles.plus : h.delta < 0 ? styles.minus : 'muted'}`}>
                          {h.delta > 0 ? '+' : h.delta < 0 ? '−' : ''}
                          {fmtP(Math.abs(h.delta))}
                        </td>
                        <td className="num sub">{fmtP(h.balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>

        <aside>
          <section className="panel" aria-labelledby="inv-title">
            <div className="panel-head">
              <h2 className="panel-title" id="inv-title">내 치장</h2>
              <span className="small muted">눌러서 장착</span>
            </div>
            {owned.length === 0 && <p className="note">아직 산 아이템이 없습니다</p>}
            {Object.entries(CAT).map(([cat, label]) => {
              const list = owned.filter((i) => i.category === cat)
              if (!list.length) return null
              return (
                <div key={cat} className={styles.invGroup}>
                  <span className={styles.invLabel}>{label}</span>
                  <div className={styles.invItems} role="group" aria-label={label}>
                    {list.map((i) => (
                      <button key={i.id} type="button" className={styles.invItem} aria-pressed={i.equipped} onClick={() => equip(cat, i.equipped ? null : i.id)}>
                        <span className={styles.swatch} style={{ background: bgOf(i) ?? 'var(--accent-text)' }} aria-hidden="true" />
                        {i.name}
                      </button>
                    ))}
                  </div>
                </div>
              )
            })}
            <Link to="/shop" className="link-btn">더 많은 아이템 보기</Link>
          </section>

          <section className="panel" aria-labelledby="acct-title">
            <h2 className="panel-title" id="acct-title">프로필 정보</h2>
            <ul className={`list-plain ${styles.acct}`}>
              <li><span>닉네임</span><span className="sub">{user.nickname}</span></li>
              <li><span>응원 팀</span><span className="sub">{user.team?.nameKo ?? '없음'}</span></li>
              <li><Link to="/game/me">내 예측 게임 기록 <Icon name="chevron" size={16} /></Link></li>
              {/* 알림 설정은 발송 기능이 생길 때까지 숨김 (12-10 메뉴 개편) */}
              {user.storage === 'server' && (
                <li className={styles.acctBlock}>
                  <RecoveryRow />
                </li>
              )}
              <li className={styles.acctBlock}>
                <LogoutRow server={user.storage === 'server'} onLogout={async () => { await logout(); navigate('/login') }} />
              </li>
              {user.storage === 'server' && (
                <li className={styles.acctBlock}>
                  <DeleteRow nickname={user.nickname} onDelete={removeProfile} />
                </li>
              )}
            </ul>
            <p className="note">
              {user.storage === 'browser'
                ? '이 프로필과 포인트는 이 브라우저에만 저장됩니다. 서버가 연결되면 복구 코드로 다른 기기에서도 불러올 수 있습니다'
                : '복구 코드는 다른 기기에서 프로필을 불러올 때 씁니다'}
            </p>
          </section>
        </aside>
      </div>
    </div>
  )
}

/** 복구 코드 새로 받기 (서버만). 다시 볼 수는 없고, 새로 받으면 예전 코드와 다른 기기 로그인이 끊긴다 */
function RecoveryRow() {
  const [open, setOpen] = useState(false)
  const [code, setCode] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const issue = async () => {
    setBusy(true)
    setErr(null)
    try {
      setCode((await api.newRecoveryCode()).recoveryCode)
    } catch (e) {
      setErr(e.status === 429 ? '너무 자주 받았습니다. 1분쯤 뒤에 다시 받아 주세요' : errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button type="button" className={styles.linkRow} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        복구 코드 새로 받기 <Icon name="chevron" size={16} />
      </button>
      {open && (
        <div className={styles.acctPanel}>
          <p>
            복구 코드는 만들 때 한 번만 보여 드려서 다시 볼 수는 없습니다. 새로 받으면 <strong>예전 코드는 쓸 수 없고, 이 기기 말고 다른 기기의 로그인도 끊깁니다.</strong>
          </p>
          {code ? (
            <>
              <RecoveryCode code={code} compact />
              <p><strong>지금 한 번만 보입니다</strong> · 캡처하거나 메모해 두세요</p>
            </>
          ) : (
            <button type="button" className="btn btn-sm" disabled={busy} onClick={issue}>새 복구 코드 받기</button>
          )}
          {err && <p className={styles.err} role="alert">{err}</p>}
        </div>
      )}
    </>
  )
}

/** 로그아웃 (다른 프로필로 바꾸기). 서버 모드에서는 복구 코드로만 돌아올 수 있다고 한 번 묻는다 */
function LogoutRow({ server, onLogout }) {
  const [open, setOpen] = useState(false)
  if (!server) {
    return <button type="button" className={styles.linkRow} onClick={onLogout}>다른 프로필로 바꾸기</button>
  }
  return (
    <>
      <button type="button" className={styles.linkRow} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        로그아웃 (다른 프로필로 바꾸기) <Icon name="chevron" size={16} />
      </button>
      {open && (
        <div className={styles.acctPanel}>
          <p>로그아웃하면 <strong>복구 코드로만</strong> 이 프로필에 다시 들어올 수 있습니다. 코드를 저장해 두셨습니까?</p>
          <div className={styles.acctBtns}>
            <button type="button" className="btn btn-sm" onClick={onLogout}>로그아웃</button>
            <button type="button" className="btn btn-sm" onClick={() => setOpen(false)}>취소</button>
          </div>
        </div>
      )}
    </>
  )
}

// 삭제 실패 문구: 연결·주소(Origin)·요청 몰림은 공통 문구, 그 밖(서버 오류 등)은 삭제 실패로 알린다
const DELETE_COMMON = new Set([0, 403, 429, 503])
const deleteError = (e) => (DELETE_COMMON.has(e?.status) ? errorMessage(e) : '프로필을 삭제하지 못했습니다. 잠시 뒤 다시 시도해 주세요.')

/** 프로필 삭제 (서버만). 브라우저 confirm 대신 이 자리에서 닉네임과 함께 한 번 더 묻는다. 성공하면 부른 쪽이 홈으로 보낸다 */
function DeleteRow({ nickname, onDelete }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const remove = async () => {
    setBusy(true)
    setErr(null)
    try {
      await onDelete()
    } catch (e) {
      setErr(deleteError(e))
      setBusy(false)
    }
  }
  const cancel = () => {
    setOpen(false)
    setErr(null)
  }
  return (
    <>
      <button type="button" className={`${styles.linkRow} ${styles.dangerRow}`} aria-expanded={open} onClick={() => (open ? cancel() : setOpen(true))}>
        프로필 삭제 <Icon name="chevron" size={16} />
      </button>
      {open && (
        <div className={styles.acctPanel} role="group" aria-label="프로필 삭제 확인">
          <p>
            <strong>{nickname}</strong> 프로필을 삭제하면 포인트·예측 기록·치장 아이템이 모두 지워집니다.{' '}
            <span className={styles.dangerText}>삭제는 되돌릴 수 없고, 복구 코드로도 다시 불러올 수 없습니다.</span>
          </p>
          <div className={styles.acctBtns}>
            <button type="button" className={`btn btn-sm ${styles.dangerBtn}`} disabled={busy} onClick={remove}>
              {busy ? '삭제하는 중…' : '삭제하기'}
            </button>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={cancel}>취소</button>
          </div>
          {err && <p className={styles.err} role="alert">{err}</p>}
        </div>
      )}
    </>
  )
}

export default MePage
