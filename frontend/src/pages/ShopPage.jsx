import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useAuth } from '../context/auth.js'
import { fmtP } from '../lib/points.js'
import { josa } from '../lib/teams.js'
import { CATEGORIES, bgOf } from '../lib/cosmetics.js'
import StateMessage from '../components/common/StateMessage.jsx'
import LoginGate from '../components/common/LoginGate.jsx'
import Icon from '../components/common/Icon.jsx'
import Emblem from '../components/profile/Emblem.jsx'
import ProfileAvatar from '../components/profile/ProfileAvatar.jsx'
import ProfileName, { Nick, TitleChip } from '../components/profile/ProfileName.jsx'
import styles from './ShopPage.module.css'

const SORTS = [
  { value: 'base', label: '기본 순' },
  { value: 'low', label: '가격 낮은 순' },
  { value: 'high', label: '가격 높은 순' },
  { value: 'owned', label: '보유 중 먼저' },
]

/** 분류 안 정렬: 포인트로 사는 아이템을 먼저, 업적 아이템은 늘 그 뒤 (시안 12-09) */
function sortItems(list, sort) {
  const by = {
    low: (a, b) => a.price - b.price,
    high: (a, b) => b.price - a.price,
    owned: (a, b) => Number(b.owned) - Number(a.owned),
  }[sort]
  const buy = list.filter((i) => !i.achievement)
  const ach = list.filter((i) => i.achievement)
  return by ? [...buy.sort(by), ...(sort === 'owned' ? ach.sort(by) : ach)] : [...buy, ...ach]
}

// 치장 (시안 Shop 12-09): 포인트로 테두리·휘장·칭호·닉네임 색·프로필 배경을 사고 장착한다. 고른 아이템은 미리보기에 바로 적용
function ShopPage() {
  const { user, walletVersion, refresh } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.shop(signal), [user?.nickname, walletVersion])
  const [cat, setCat] = useState('all')
  const [sort, setSort] = useState('base')
  const [selId, setSelId] = useState('e-crown')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  if (loading && !data) return <div className="page"><StateMessage kind="loading">치장 아이템을 불러오는 중입니다</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  // 서버 목록에 아직 없는 분류(예: 프로필 배경)는 탭을 숨긴다
  const cats = CATEGORIES.filter((c) => data.items.some((i) => i.category === c.value))
  const tabs = [{ value: 'all', label: '전체' }, ...cats]
  const groups = cats
    .filter((c) => cat === 'all' || cat === c.value)
    .map((c) => ({ ...c, items: sortItems(data.items.filter((i) => i.category === c.value), sort) }))
  const sel = data.items.find((i) => i.id === selId) ?? null
  const equipped = Object.fromEntries(data.items.filter((i) => i.equipped).map((i) => [i.category, i]))
  const preview = sel ? { ...equipped, [sel.category]: sel } : equipped
  const balance = data.balance
  const nickname = user?.nickname ?? '닉네임'

  const act = async () => {
    setBusy(true)
    setMsg(null)
    try {
      if (sel.owned) await api.equip(sel.category, sel.id)
      else await api.purchase(sel.id)
      setMsg({ ok: true, text: `${josa(sel.name, '을', '를')} ${sel.owned ? '장착했습니다' : '사서 장착했습니다'}` })
      await refresh()
    } catch (e) {
      setMsg({ ok: false, text: e.detail?.startsWith('balance') ? '포인트가 부족합니다' : errorMessage(e) })
    } finally {
      setBusy(false)
    }
  }

  let btn = null
  if (sel) {
    if (sel.achievement) btn = { label: '업적 달성 시 받습니다', note: `조건: ${sel.achievement}`, disabled: true }
    else if (!user) btn = { label: '시작하고 구매하기', note: '닉네임을 정하면 시작 보상 포인트로 살 수 있습니다', disabled: true }
    else if (sel.equipped) btn = { label: '장착 중', note: '마이페이지에서 다른 아이템으로 바꿀 수 있습니다', disabled: true }
    else if (sel.owned) btn = { label: '장착하기', note: '이미 가지고 있는 아이템입니다', disabled: false }
    else if (balance < sel.price) btn = { label: '포인트가 부족합니다', note: '예측을 맞히거나 출석하면 포인트를 받습니다', disabled: true }
    else btn = { label: `${fmtP(sel.price)}로 구매하기`, note: '구매하면 바로 장착됩니다', disabled: false }
  }

  return (
    <div className="page">
      <h1 className="page-title">치장</h1>

      <div className={styles.bar}>
        <div className={styles.tabs} role="group" aria-label="아이템 종류">
          {tabs.map((t) => (
            <button key={t.value} type="button" className={styles.tab} aria-pressed={cat === t.value} onClick={() => setCat(t.value)}>
              {t.label}
            </button>
          ))}
        </div>
        <label className={styles.sort}>
          정렬
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            {SORTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
      </div>
      {!user && <LoginGate>닉네임을 정하면 포인트로 아이템을 살 수 있습니다</LoginGate>}

      <div className="split">
        <section className={styles.list} aria-label="아이템 목록">
          {groups.map((g) => (
            <div key={g.value} className={styles.group}>
              {cat === 'all' && <h2 className={styles.groupTitle}>{g.label} <span>{g.items.length}개</span></h2>}
              <div className={styles.grid}>
                {g.items.map((i) => (
                  <button
                    key={i.id}
                    type="button"
                    className={`${styles.item} fx-card ${i.equipped ? styles.on : ''}`}
                    aria-pressed={i.id === selId}
                    aria-label={i.equipped ? `${i.name}, 장착 중` : undefined}
                    onClick={() => { setSelId(i.id); setMsg(null) }}
                  >
                    <Thumb item={i} nickname={nickname} />
                    {i.equipped && <span className={styles.onBadge}><Icon name="check" size={12} stroke={3} />장착 중</span>}
                    <strong className={styles.itemName}>{i.name}</strong>
                    <span className={styles.itemFoot}>
                      <span className={i.achievement ? styles.ach : i.owned ? 'muted' : styles.price}>
                        {i.achievement ? '업적' : i.owned ? '보유 중' : fmtP(i.price)}
                      </span>
                      <span className="muted">{i.achievement ?? i.tag ?? ''}</span>
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>

        <aside>
          <section className="panel" aria-labelledby="preview-title">
            <h2 className="panel-title" id="preview-title">미리보기</h2>
            <div className={styles.preview} style={{ background: bgOf(preview.bg) ?? undefined }}>
              <ProfileAvatar frame={preview.frame} size={88} />
              <ProfileName nickname={nickname} equipped={preview} size="md" />
            </div>
            {sel && btn && (
              <div className={styles.buy}>
                <div><span>고른 아이템</span><strong>{sel.name}</strong></div>
                <div><span>가격</span><strong className={styles.price}>{sel.achievement ? '업적' : fmtP(sel.price)}</strong></div>
                {/* 살 수 있는 아이템만: 모자라면 음수 잔액 대신 '부족 N P' (12-09 리뷰) */}
                {user && !sel.owned && !sel.achievement && (balance >= sel.price ? (
                  <div><span>구매 후 잔액</span><strong>{fmtP(balance - sel.price)}</strong></div>
                ) : (
                  <div><span>부족한 포인트</span><strong className={styles.short}>{fmtP(sel.price - balance)}</strong></div>
                ))}
                <button type="button" className="btn btn-primary" disabled={btn.disabled || busy} onClick={act}>{btn.label}</button>
                <p className="note">{btn.note}</p>
                {msg && <p className={msg.ok ? styles.ok : styles.err} role="status">{msg.text}</p>}
              </div>
            )}
          </section>
          <section className="panel">
            <h2 className="panel-title">상점 안내</h2>
            <ul className={styles.rules}>
              <li>산 아이템은 마이페이지 ‘내 치장’에서 언제든 바꿔 낄 수 있습니다</li>
              <li>업적 아이템은 살 수 없고 조건을 달성하면 받습니다</li>
              <li>시즌 한정 아이템은 시즌이 끝나면 판매가 끝납니다</li>
            </ul>
            <p className="note">포인트는 돈으로 충전할 수 없고, 아이템은 환불·선물·현금화가 안 됩니다. 구단 로고는 쓰지 않은 자체 디자인입니다.</p>
            {user && <Link to="/me" className="link-btn">보유 포인트 {fmtP(balance)} · 마이페이지</Link>}
          </section>
        </aside>
      </div>
    </div>
  )
}

/** 카드 위 미리보기 칸: 분류마다 그 아이템 모양 */
function Thumb({ item: i, nickname }) {
  const bg = i.category === 'bg' ? bgOf(i) : undefined
  return (
    <span className={styles.thumb} style={bg ? { background: bg } : undefined} aria-hidden="true">
      {i.category === 'frame' && <ProfileAvatar frame={i} size={48} frameOnly />}
      {i.category === 'emblem' && <Emblem item={i} size={44} />}
      {i.category === 'title' && <TitleChip item={i} large />}
      {i.category === 'name' && <Nick item={i} className={styles.nameSample}>{nickname}</Nick>}
    </span>
  )
}

export default ShopPage
