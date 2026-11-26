import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { fmtP } from '../lib/points.js'
import { josa } from '../lib/teams.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import Segmented from '../components/common/Segmented.jsx'
import Emblem from '../components/profile/Emblem.jsx'
import ProfileAvatar from '../components/profile/ProfileAvatar.jsx'
import ProfileName from '../components/profile/ProfileName.jsx'
import styles from './ShopPage.module.css'

const CATS = [
  { value: 'all', label: '전체' },
  { value: 'frame', label: '프로필 테두리' },
  { value: 'emblem', label: '휘장' },
  { value: 'title', label: '칭호' },
  { value: 'name', label: '닉네임 색' },
]

// 꾸미기 상점 (시안 Shop): 포인트로 테두리·휘장·칭호·닉네임 색을 사고 장착한다. 고른 아이템은 미리보기에 바로 적용
function ShopPage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.shop(signal), [user?.nickname, walletVersion])
  const [cat, setCat] = useState('all')
  const [selId, setSelId] = useState('e-crown')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  if (loading && !data) return <div className="page"><StateMessage kind="loading">상점을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const items = data.items.filter((i) => cat === 'all' || i.category === cat)
  const sel = data.items.find((i) => i.id === selId) ?? null
  const equipped = Object.fromEntries(data.items.filter((i) => i.equipped).map((i) => [i.category, i]))
  const preview = sel ? { ...equipped, [sel.category]: sel } : equipped
  const balance = data.balance

  const act = async () => {
    setBusy(true)
    setMsg(null)
    try {
      if (sel.owned) await api.equip(sel.category, sel.id)
      else await api.purchase(sel.id)
      setMsg({ ok: true, text: `${josa(sel.name, '을', '를')} ${sel.owned ? '장착했어요' : '사서 장착했어요'}` })
      await refresh()
    } catch (e) {
      setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '포인트가 부족해요' : errorMessage(e) })
    } finally {
      setBusy(false)
    }
  }

  let btn = null
  if (sel) {
    if (sel.achievement) btn = { label: '업적 달성 시 받아요', note: `조건: ${sel.achievement}`, disabled: true }
    else if (!user) btn = { label: '시작하고 구매하기', note: '닉네임을 정하면 시작 보상 포인트로 살 수 있어요', disabled: true }
    else if (sel.equipped) btn = { label: '장착 중', note: '마이페이지에서 다른 아이템으로 바꿀 수 있어요', disabled: true }
    else if (sel.owned) btn = { label: '장착하기', note: '이미 가지고 있는 아이템이에요', disabled: false }
    else if (balance < sel.price) btn = { label: '포인트가 부족해요', note: '예측을 맞히거나 출석하면 포인트를 받아요', disabled: true }
    else btn = { label: `${fmtP(sel.price)}로 구매하기`, note: '구매하면 바로 장착돼요', disabled: false }
  }

  return (
    <div className="page">
      <div className="head-row">
        <div>
          <h1 className="page-title">꾸미기 상점</h1>
          <p className="page-sub">예측으로 모은 포인트로 프로필 테두리·휘장·칭호·닉네임 색을 바꿔 보세요. 랭킹에도 보여요</p>
        </div>
        <Segmented label="아이템 종류" value={cat} onChange={setCat} options={CATS} />
      </div>
      {!user && <LoginGate>닉네임을 정하면 포인트로 아이템을 살 수 있어요</LoginGate>}

      <div className="split">
        <section className={styles.grid} aria-label="아이템 목록">
          {items.map((i) => (
            <button key={i.id} type="button" className={styles.item} aria-pressed={i.id === selId} onClick={() => { setSelId(i.id); setMsg(null) }}>
              <span className={styles.thumb} aria-hidden="true">
                {i.category === 'frame' && <span className={styles.ring} style={{ borderColor: i.color }} />}
                {i.category === 'emblem' && <Emblem item={i} size={44} />}
                {i.category === 'title' && <span className={styles.titleChip}>{i.name}</span>}
                {i.category === 'name' && <span className={styles.nameSample} style={{ color: i.color }}>{user?.nickname ?? '닉네임'}</span>}
              </span>
              <strong className={styles.itemName}>{i.name}</strong>
              <span className={styles.itemFoot}>
                <span className={i.achievement ? styles.ach : i.owned ? 'muted' : styles.price}>
                  {i.achievement ? '업적' : i.owned ? '보유 중' : fmtP(i.price)}
                </span>
                <span className="muted">{i.equipped ? '장착 중' : (i.achievement ?? i.tag ?? '')}</span>
              </span>
            </button>
          ))}
        </section>

        <aside>
          <section className="panel" aria-labelledby="preview-title">
            <h2 className="panel-title" id="preview-title">미리보기</h2>
            <div className={styles.preview}>
              <ProfileAvatar frame={preview.frame} size={88} />
              <ProfileName nickname={user?.nickname ?? '닉네임'} equipped={preview} size="md" />
            </div>
            {sel && btn && (
              <div className={styles.buy}>
                <div><span>고른 아이템</span><strong>{sel.name}</strong></div>
                <div><span>가격</span><strong className={styles.price}>{sel.achievement ? '업적' : fmtP(sel.price)}</strong></div>
                {user && <div><span>구매 후 잔액</span><strong>{fmtP(sel.owned || sel.achievement ? balance : balance - sel.price)}</strong></div>}
                <button type="button" className="btn btn-primary" disabled={btn.disabled || busy} onClick={act}>{btn.label}</button>
                <p className="note">{btn.note}</p>
                {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
              </div>
            )}
          </section>
          <section className="panel">
            <h2 className="panel-title">상점 안내</h2>
            <ul className={styles.rules}>
              <li>산 아이템은 마이페이지 ‘내 꾸미기’에서 언제든 바꿔 낄 수 있어요</li>
              <li>업적 아이템은 살 수 없고 조건을 달성하면 받아요</li>
              <li>시즌 한정 아이템은 시즌이 끝나면 판매가 끝나요</li>
            </ul>
            <p className="note">포인트는 돈으로 충전할 수 없고, 아이템은 환불·선물·현금화가 안 돼요. 구단 로고는 쓰지 않은 자체 디자인이에요.</p>
            {user && <Link to="/me" className="link-btn">보유 포인트 {fmtP(balance)} · 마이페이지</Link>}
          </section>
        </aside>
      </div>
    </div>
  )
}

export default ShopPage
