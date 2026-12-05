import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { POS_KO, STATUS_BADGE, normalizePlayer, profileLine, statusLabel } from '../../lib/players.js'
import { formatShortDate } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import PlayerAvatar from '../common/PlayerAvatar.jsx'
import StateMessage from '../common/StateMessage.jsx'
import Icon from '../common/Icon.jsx'
import styles from './PlayerDrawer.module.css'

const num = (v, d = 2) => (v == null ? '—' : Number(v).toFixed(d))

// 라인업 선수 서랍 (기획서 6-1): 경기 전 = 상태 + 최근 5경기, 경기 후 = 그 경기 스탯. 뉴스(FPL)는 글자로만 그린다
function PlayerDrawer({ matchId, playerId, onClose }) {
  const { data, error, loading, reload } = useApi((signal) => api.matchPlayer(matchId, playerId, signal), [matchId, playerId])
  const closeBtn = useRef(null)

  useEffect(() => {
    closeBtn.current?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const p = data && normalizePlayer(data.player)
  return (
    <div className={styles.backdrop} onClick={onClose}>
      <aside className={styles.drawer} role="dialog" aria-modal="true" aria-label={p ? `${p.name} 경기 기록` : '선수 기록'}
        onClick={(e) => e.stopPropagation()}>
        <div className={styles.bar}>
          <span className="small muted">선수 기록</span>
          <button ref={closeBtn} type="button" className={styles.close} onClick={onClose} aria-label="닫기">
            <Icon name="close" size={18} />
          </button>
        </div>
        <div className={styles.body}>
          {loading && !data && <StateMessage kind="loading">불러오는 중입니다</StateMessage>}
          {error && (
            <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
              {error.status === 404 ? '이 경기의 선수 기록을 찾지 못했습니다.' : errorMessage(error)}
            </StateMessage>
          )}
          {p && (
            <>
              <div className={styles.who}>
                <PlayerAvatar player={p} size={52} />
                <div>
                  <h2 className={styles.name}>
                    {p.name}
                    {p.nameEn && <span className={styles.nameEn} lang="en">{p.nameEn}</span>}
                  </h2>
                  <p className="small muted">{p.team?.nameKo} · {POS_KO[p.position] ?? p.position ?? '포지션 정보 없음'}</p>
                  {profileLine(p) && <p className="small muted">{profileLine(p)}</p>}
                </div>
              </div>
              <div className={styles.status}>
                <span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span>
                {p.note && <span className={styles.news}>{p.note}</span>}
              </div>
              {data.thisMatch ? <ThisMatch s={data.thisMatch} gk={p.position === 'GK'} /> : <Recent rows={data.recent} />}
              <Link to={`/players/${p.id}`} className="link-btn">
                선수 페이지 보기 <Icon name="external" size={14} />
              </Link>
            </>
          )}
        </div>
      </aside>
    </div>
  )
}

function ThisMatch({ s, gk }) {
  const items = [
    ['출전', `${s.minutes}분`, s.started ? '선발' : '교체 출전'],
    ['골', s.goals],
    ['도움', s.assists],
    ['xG', num(s.xg)],
    ['xA', num(s.xa)],
    gk ? ['선방', s.saves] : ['카드', s.redCards ? '퇴장' : s.yellowCards ? `경고 ${s.yellowCards}` : '없음'],
  ]
  return (
    <section aria-labelledby="this-match-title">
      <h3 className={styles.sub} id="this-match-title">이 경기 기록</h3>
      <div className={styles.grid}>
        {items.map(([label, value, note]) => (
          <div key={label} className={styles.cell}>
            <span className={styles.cellLabel}>{label}</span>
            <strong className={styles.cellValue}>{value}</strong>
            {note && <span className={styles.cellNote}>{note}</span>}
          </div>
        ))}
      </div>
    </section>
  )
}

function Recent({ rows }) {
  return (
    <section aria-labelledby="recent-title">
      <h3 className={styles.sub} id="recent-title">최근 {rows.length}경기</h3>
      {rows.length === 0 ? (
        <p className="note">이 경기 전에 뛴 기록이 없습니다</p>
      ) : (
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>상대</th>
                <th className="num">출전</th>
                <th className="num">골·도움</th>
                <th className="num">xG</th>
                <th className="num">xA</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((g) => (
                <tr key={g.matchId}>
                  <td>
                    <strong>{shortName(g.opponent)}</strong> <span className="muted">{g.homeAway === 'HOME' ? '홈' : '원정'}</span>
                    <span className={styles.date}>{formatShortDate(g.kickoffAt)}</span>
                  </td>
                  <td className="num">{g.stats.minutes}분</td>
                  <td className="num">{g.stats.goals}·{g.stats.assists}</td>
                  <td className="num strong">{num(g.stats.xg)}</td>
                  <td className="num strong">{num(g.stats.xa)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default PlayerDrawer
