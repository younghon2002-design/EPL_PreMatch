import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import TeamBadge from '../common/TeamBadge.jsx'
import Icon from '../common/Icon.jsx'
import styles from './SearchDialog.module.css'

// 팀 검색 (한글·영문·약칭). Esc로 닫는다
function SearchDialog({ onClose }) {
  const [q, setQ] = useState('')
  const input = useRef(null)
  const navigate = useNavigate()
  const { data } = useApi((signal) => api.teams(signal), [])

  useEffect(() => {
    input.current?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const term = q.trim().toLowerCase()
  const hits = (data?.items ?? []).filter(
    (t) => !term || [t.nameKo, t.name, t.shortName, t.tla].some((s) => s?.toLowerCase().includes(term)),
  )

  const go = (id) => {
    onClose()
    navigate(`/teams/${id}`)
  }

  return (
    <div className={styles.backdrop} onClick={onClose}>
      <div className={styles.dialog} role="dialog" aria-modal="true" aria-label="팀 검색" onClick={(e) => e.stopPropagation()}>
        <div className={styles.bar}>
          <Icon name="search" size={20} />
          <input ref={input} className={styles.input} placeholder="팀 이름으로 찾기 (예: 아스날, MCI)" value={q}
            onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && hits[0] && go(hits[0].id)} aria-label="팀 이름" />
          <button type="button" className={styles.close} onClick={onClose} aria-label="닫기">
            <Icon name="close" size={18} />
          </button>
        </div>
        <ul className={styles.list}>
          {hits.map((t) => (
            <li key={t.id}>
              <button type="button" className={styles.item} onClick={() => go(t.id)}>
                <TeamBadge team={t} size={26} />
                <span>{t.nameKo}</span>
                <span className={styles.en}>{t.shortName}</span>
              </button>
            </li>
          ))}
          {data && hits.length === 0 && <li className={styles.empty}>맞는 팀이 없습니다</li>}
        </ul>
      </div>
    </div>
  )
}

export default SearchDialog
