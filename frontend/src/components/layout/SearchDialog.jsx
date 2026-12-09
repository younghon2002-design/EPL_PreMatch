import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { useApi } from '../../hooks/useApi.js'
import { useDebounced } from '../../hooks/useDebounced.js'
import { matchTeams, normalizeSearch } from '../../lib/search.js'
import { POS_KO, normalizePlayer, playerName } from '../../lib/players.js'
import TeamBadge from '../common/TeamBadge.jsx'
import PlayerAvatar from '../common/PlayerAvatar.jsx'
import Icon from '../common/Icon.jsx'
import styles from './SearchDialog.module.css'

const MAX_QUERY = 50 // 서버 선수 검색 q 최대 글자 수 (conventions '선수 검색')
const EMPTY = { query: '', players: [], error: null }

// 팀·선수 검색 (한글·영문·약칭, 띄어쓰기·악센트 무시). 팀은 브라우저에서 거르고 선수는 서버(GET /api/players/search)에 묻는다.
// 팀·선수 결과는 선수 응답이 왔을 때 함께 바꾼다: 응답을 기다리는 동안과 한글 조합 중 결과가 비는 순간에는 이전 결과를 둔다(깜빡임 방지).
// ↑↓로 고르고 Enter로 이동, Esc로 닫는다
function SearchDialog({ onClose }) {
  const [q, setQ] = useState('')
  const [result, setResult] = useState(EMPTY)
  const [cursor, setCursor] = useState({ key: '', index: 0 })
  const composing = useRef(false)
  const heldEmpty = useRef(null) // 조합 중이라 미뤄 둔 빈 결과
  const input = useRef(null)
  const navigate = useNavigate()
  const { data: teamData } = useApi((signal) => api.teams(signal), [])

  const query = useDebounced(q, 200).trim()
  const hasQuery = normalizeSearch(query) !== ''

  useEffect(() => {
    input.current?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    if (!hasQuery) return undefined
    const ctrl = new AbortController()
    api.searchPlayers(query, ctrl.signal).then(
      (data) => {
        const next = { query, players: data?.items ?? [], error: null }
        const teamsEmpty = matchTeams(teamData?.items ?? [], query).length === 0
        if (composing.current && teamsEmpty && next.players.length === 0) heldEmpty.current = next
        else {
          heldEmpty.current = null
          setResult(next)
        }
      },
      (error) => {
        if (error.name !== 'AbortError') setResult({ query, players: [], error })
      },
    )
    return () => ctrl.abort()
  }, [query, hasQuery, teamData])

  const onCompositionEnd = () => {
    composing.current = false
    if (heldEmpty.current?.query === query) setResult(heldEmpty.current)
    heldEmpty.current = null
  }

  const shownQuery = hasQuery ? result.query : ''
  const teams = matchTeams(teamData?.items ?? [], shownQuery)
  const players = shownQuery ? result.players : []
  const rows = [...teams.map((t) => ({ kind: 'team', item: t })), ...players.map((p) => ({ kind: 'player', item: p }))]
  const active = cursor.key === shownQuery ? Math.min(cursor.index, rows.length - 1) : 0
  const showPlayers = shownQuery !== '' && (players.length > 0 || result.error)
  const nothing = Boolean(teamData) && shownQuery !== '' && rows.length === 0 && !result.error

  useEffect(() => {
    if (rows.length) document.getElementById(`search-option-${active}`)?.scrollIntoView({ block: 'nearest' })
  }, [active, rows.length])

  const go = (row) => {
    if (!row) return
    onClose()
    navigate(row.kind === 'team' ? `/teams/${row.item.id}` : `/players/${row.item.id}`)
  }

  const onKeyDown = (e) => {
    // 한글 조합 중 키(Enter·화살표)는 조합을 끝내는 데 쓰이므로 이동하지 않는다
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!rows.length) return
      const step = e.key === 'ArrowDown' ? 1 : -1
      setCursor({ key: shownQuery, index: Math.max(0, Math.min(rows.length - 1, active + step)) })
    } else if (e.key === 'Enter') {
      go(rows[active])
    }
  }

  const option = (row, i, children) => (
    <li key={`${row.kind}-${row.item.id}`} id={`search-option-${i}`} role="option" aria-selected={i === active}
      className={`${styles.item} ${i === active ? styles.active : ''}`}
      onClick={() => go(row)} onMouseMove={() => i !== active && setCursor({ key: shownQuery, index: i })}>
      {children}
    </li>
  )

  return (
    <div className={styles.backdrop} onClick={onClose}>
      <div className={styles.dialog} role="dialog" aria-modal="true" aria-label="팀·선수 검색" onClick={(e) => e.stopPropagation()}>
        <div className={styles.bar}>
          <Icon name="search" size={20} />
          <input ref={input} className={styles.input} placeholder="팀·선수 이름으로 찾기 (예: 아스날, 사카)" value={q}
            maxLength={MAX_QUERY} onChange={(e) => setQ(e.target.value)} onKeyDown={onKeyDown}
            onCompositionStart={() => { composing.current = true }} onCompositionEnd={onCompositionEnd}
            role="combobox" aria-expanded={rows.length > 0} aria-controls="search-results" aria-autocomplete="list"
            aria-activedescendant={rows.length ? `search-option-${active}` : undefined} aria-label="팀·선수 이름" />
          <button type="button" className={styles.close} onClick={onClose} aria-label="닫기">
            <Icon name="close" size={18} />
          </button>
        </div>
        <div id="search-results" className={styles.list} role="listbox" aria-label="검색 결과">
          {teams.length > 0 && (
            <ul className={styles.group} role="group" aria-labelledby="search-group-team">
              <li id="search-group-team" className={styles.groupLabel} role="presentation">팀</li>
              {teams.map((t, i) => option({ kind: 'team', item: t }, i, (
                <>
                  <TeamBadge team={t} size={26} />
                  <span className={styles.name}>{t.nameKo}</span>
                  <span className={styles.en}>{t.shortName}</span>
                </>
              )))}
            </ul>
          )}
          {showPlayers && (
            <ul className={styles.group} role="group" aria-labelledby="search-group-player">
              <li id="search-group-player" className={styles.groupLabel} role="presentation">선수</li>
              {players.map((p, i) => option({ kind: 'player', item: p }, teams.length + i, (
                <>
                  <PlayerAvatar player={p} size={26} />
                  <span className={styles.name}>{playerName(p)}</span>
                  <span className={styles.en}>{[p.team?.nameKo, POS_KO[normalizePlayer(p).position]].filter(Boolean).join(' · ')}</span>
                </>
              )))}
              {result.error && <li className={styles.empty} role="presentation">선수를 불러오지 못했습니다</li>}
            </ul>
          )}
          {nothing && <p className={styles.empty}>맞는 팀·선수가 없습니다</p>}
        </div>
      </div>
    </div>
  )
}

export default SearchDialog
