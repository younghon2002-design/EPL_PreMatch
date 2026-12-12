import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { isFinished, nextMatch, outcome } from '../lib/rounds.js'
import { predictionPercents } from '../lib/prob.js'
import { formatDate, formatShortDate, formatShortDateTime } from '../lib/time.js'
import { STATUS_BADGE, normalizePlayer, pitchNames, playerName, profileLine, statusLabel, transferFee, transferKind, transferSideName, windowLabel } from '../lib/players.js'
import { startingXiRows } from '../lib/startingXi.js'
import Pitch from '../components/match/Pitch.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import WikiSource from '../components/player/WikiSource.jsx'
import { teamBanner, teamHeroImage } from '../config/images.js'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import SeasonTiles from '../components/team/SeasonTiles.jsx'
import KeyPlayers from '../components/team/KeyPlayers.jsx'
import styles from './TeamPage.module.css'

const SQUAD_GROUPS = [['gkp', '골키퍼'], ['def', '수비수'], ['mid', '미드필더'], ['fwd', '공격수']]
const LINE_OF = { gkp: 'GKP', def: 'DEF', mid: 'MID', fwd: 'FWD' }

// 팀 상세 (시안 Team, 기획서 팀 페이지): 레이팅 · 시즌 지표(→ 상세 지표) · 시즌 주요 선발 · 스쿼드 · 이적(이번 창) · 다음·최근 경기(상대는 엠블럼) · 부상·결장 · 키플레이어 (12-10)
// 레이팅은 팀 상세 응답이 아니라 /api/ratings(팀원 모델 결과)에서 이 팀을 찾는다
function TeamPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, error, loading, reload } = useApi((signal) => api.team(id, signal), [id])
  const ratings = useApi((signal) => api.ratings(signal), [])
  const season = useApi((signal) => api.teamSeasonStats(id, signal), [id])
  const { items: matches } = useSeason()

  if (loading && !data) return <div className="page"><StateMessage kind="loading">팀 정보를 불러오는 중입니다</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 팀이 없습니다.' : errorMessage(error)}
        </StateMessage>
      </div>
    )
  }

  const { team } = data
  const banner = teamBanner(team.tla)
  const rating = ratings.data?.items?.find((r) => r.team.id === team.id) ?? null
  const trend = rating?.trend ?? []
  const first = trend[0]
  const teamCount = ratings.data?.items?.length || 20
  const players = (data.keyPlayers ?? []).map(normalizePlayer)
  const unavailable = (data.unavailable ?? []).map(normalizePlayer)
  const next = data.upcomingMatches?.[0] ?? nextMatch(matches, team.id)
  const recent = matches
    .filter((m) => isFinished(m) && (m.home.id === team.id || m.away.id === team.id))
    .sort((a, b) => b.kickoffAt.localeCompare(a.kickoffAt))
    .slice(0, 5)

  return (
    <div className="page">
      <Breadcrumb items={[{ label: '팀·선수', to: '/teams' }, { label: team.nameKo }]} />

      {banner && (
        <div className={styles.banner}>
          <img src={banner} alt="" />
          <div className={styles.bannerText}>
            <h1 className={styles.bannerName}>{team.nameKo}</h1>
            <p className={styles.bannerSub}>{team.name ? `${team.name} · ` : ''}2026/27 시즌</p>
          </div>
        </div>
      )}

      {(!banner || rating) && (
        <section className={`panel panel-hero ${styles.header} ${banner ? styles.withBanner : ''}`}>
          {!banner && teamHeroImage(team.tla) && <img className={styles.hero} src={teamHeroImage(team.tla)} alt="" />}
          {!banner && (
            <div className={styles.identity}>
              <TeamBadge team={team} size={72} />
              <div>
                <h1 className={styles.name}>{team.nameKo}</h1>
              </div>
            </div>
          )}
          {rating && (
            <div className={styles.stats}>
              <Stat label="공격력" rank={rating.attRank} total={teamCount} value={rating.att.toFixed(2)} delta={first ? rating.att - first.att : null} good="up" fmt={(d) => d.toFixed(2)} />
              <Stat label="수비력" rank={rating.dfnRank} total={teamCount} value={rating.dfn.toFixed(2)} delta={first ? rating.dfn - first.dfn : null} good="down" fmt={(d) => d.toFixed(2)} />
              <Stat label="Elo" rank={rating.eloRank} total={teamCount} value={rating.elo} delta={first ? rating.elo - first.elo : null} good="up" fmt={(d) => String(Math.round(d))} />
              {trend.length > 1 && <p className={styles.deltaNote}>▲▼ 최근 {trend.length - 1}경기 동안의 변화</p>}
            </div>
          )}
        </section>
      )}

      <div className="split">
        <div className={styles.col}>
          <SeasonTiles stats={season.data} teamId={team.id} />

          <StartingXI xi={data.startingXI} team={team} onPick={(pid) => navigate(`/players/${pid}`)} />

          <Squad squad={data.squad} />
          <Transfers transfers={data.transfers} />
        </div>

        <aside>
          {next && <NextMatch match={next} team={team} />}
          <section className="panel">
            <h2 className="panel-title">최근 경기</h2>
            {recent.length === 0 && <p className="note">아직 끝난 경기가 없습니다</p>}
            <ul className={`list-plain ${styles.recent}`}>
              {recent.map((m) => {
                const home = m.home.id === team.id
                const o = outcome(m)
                const res = o === 'DRAW' ? 'D' : (o === 'HOME') === home ? 'W' : 'L'
                return (
                  <li key={m.id}>
                    <Link to={`/matches/${m.id}`} className={`${styles.recentItem} fx-row`}>
                      <span className={`form ${styles.res}`}><span className={res}>{{ W: '승', D: '무', L: '패' }[res]}</span></span>
                      <span className={styles.recentOpp} title={`vs ${(home ? m.away : m.home).nameKo} (${home ? '홈' : '원정'})`}>
                        <TeamBadge team={home ? m.away : m.home} size={24} />
                        <span className="sr-only">{(home ? m.away : m.home).nameKo}</span>
                      </span>
                      <span className={styles.recentText}>
                        {formatShortDate(m.kickoffAt)} · {home ? '홈' : '원정'}
                      </span>
                      <strong>{home ? `${m.homeScore}-${m.awayScore}` : `${m.awayScore}-${m.homeScore}`}</strong>
                    </Link>
                  </li>
                )
              })}
            </ul>
          </section>
          <Unavailable list={unavailable} />
          <KeyPlayers next={data.upcomingMatches?.[0] ?? null} team={team} model={ratings.data?.model} candidates={[...players, ...unavailable]} />
        </aside>
      </div>
    </div>
  )
}

// 시즌 주요 선발: 줄 구성(lineConfig)은 화면 배치용이라 포메이션 이름으로 쓰지 않는다 (conventions '시즌 주요 선발')
// 줄 모양은 FPL 포지션 그대로, 누가 어느 줄·좌우에 서는지만 usualX·usualY(이번 시즌 실제 선발 위치 평균)로 정한다 (lib/startingXi.js)
function StartingXI({ xi, team, onPick }) {
  if (!xi) return null
  const players = Object.entries(xi.lines ?? {}).flatMap(([k, list]) => list.map((p, i) => ({ ...p, line: LINE_OF[k], order: i + 1 })))
  if (!players.length) return null
  const names = pitchNames(players)
  const rows = startingXiRows(players).map((row) =>
    row.map((p) => ({
      key: p.id, id: p.id, name: names.get(p) ?? playerName(p), fullName: playerName(p), photoUrl: p.photoUrl ?? null, shirtNumber: p.shirtNumber ?? null,
      badge: p.status === 'd' ? 'doubtful' : null, changed: false, unknown: false,
    })))
  const out = players.filter((p) => p.status === 'i' || p.status === 's')
  return (
    <section className="panel" aria-labelledby="xi-title">
      <h2 className="panel-title" id="xi-title">시즌 주요 선발</h2>
      <p className="panel-sub">
        {xi.basis === 'fpl-starts'
          ? `이번 시즌 ${xi.matchCount}경기 선발 기록에서 가장 많이 나온 줄 구성(${xi.configMatches}경기)과 선발 수로 골랐습니다`
          : '아직 경기별 선발 기록이 없어 시즌 누적 출전으로 고른 기본 배치입니다'}
      </p>
      <div className={styles.xi}>
        <Pitch rows={rows} onPick={onPick} label={`${team.nameKo} 시즌 주요 선발`} />
      </div>
      <p className="note">
        줄은 FPL 포지션, 앞뒤·좌우 자리는 이번 시즌 실제 선발 위치 평균입니다 · 선수를 누르면 선수 페이지로 갑니다
        {out.length > 0 && ` · 지금 결장: ${out.map(playerName).join(', ')}`}
      </p>
    </section>
  )
}

function Squad({ squad }) {
  if (!squad) return null
  return (
    <section className="panel" aria-labelledby="squad-title">
      <h2 className="panel-title" id="squad-title">스쿼드</h2>
      <div className={styles.squad}>
        {SQUAD_GROUPS.map(([key, label]) => (
          <div key={key}>
            <h3 className={styles.squadTitle}>{label} <span className="sub">{squad[key]?.length ?? 0}</span></h3>
            <ul className="list-plain">
              {(squad[key] ?? []).map(normalizePlayer).map((p) => (
                <li key={p.id} className={styles.squadItem}>
                  <PlayerAvatar player={p} size={34} />
                  <span className={styles.squadWho}>
                    <span className={styles.squadNameRow}>
                      <Link to={`/players/${p.id}`} className={styles.squadName}>{p.name}</Link>
                      {p.status !== 'available' && <span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span>}
                    </span>
                    {profileLine(p) && <span className={styles.squadInfo}>{profileLine(p)}</span>}
                  </span>
                  <span className={styles.squadMeta}>{p.starts}선발 · {p.minutes?.toLocaleString()}분</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  )
}

// 이적 (위키백과, 적재된 가장 최근 창): 들어온 선수 · 나간 선수. team은 상대 팀 (conventions '이적')
function Transfers({ transfers }) {
  if (!transfers) return null
  const groups = [['in', '들어온 선수', '←'], ['out', '나간 선수', '→']]
  const all = [...(transfers.in ?? []), ...(transfers.out ?? [])]
  return (
    <section className="panel" aria-labelledby="transfers-title">
      <h2 className="panel-title" id="transfers-title">이적 · {windowLabel(transfers.window)}</h2>
      <div className={styles.squad}>
        {groups.map(([key, label, arrow]) => {
          const list = transfers[key] ?? []
          return (
            <div key={key}>
              <h3 className={`${styles.squadTitle} ${styles[`tr_${key}`]}`}>{label} <span className="sub">{list.length}</span></h3>
              {list.length === 0 ? (
                <p className="note">없습니다</p>
              ) : (
                <ul className="list-plain">
                  {list.map((t, i) => (
                    <li key={`${t.date}-${t.playerName}-${i}`} className={styles.squadItem}>
                      <PlayerAvatar player={t.player ? normalizePlayer(t.player) : { name: t.playerName }} size={32} />
                      <span className={styles.squadWho}>
                        {t.player ? (
                          <Link to={`/players/${t.player.id}`} className={styles.squadName}>{playerName(t.player)}</Link>
                        ) : (
                          <span className={styles.squadName}>{t.playerName}</span>
                        )}
                        <span className={styles.squadInfo}>
                          <span aria-hidden="true">{arrow}</span>
                          <span className="sr-only">{key === 'in' ? '보낸 팀' : '받은 팀'}</span> {transferSideName(t.team)} · {formatDate(t.date)}
                        </span>
                      </span>
                      <span className={`${styles.fee} ${styles[`fee_${transferKind(t)}`]}`}>{transferFee(t)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )
        })}
      </div>
      <WikiSource urls={all.map((t) => t.sourceUrl)} />
    </section>
  )
}

function Unavailable({ list }) {
  return (
    <section className="panel" aria-labelledby="out-title">
      <h2 className="panel-title" id="out-title">부상·결장</h2>
      {list.length === 0 ? (
        <p className="note">알려진 부상·결장이 없습니다</p>
      ) : (
        <ul className={`list-plain ${styles.outList}`}>
          {list.map((p) => (
            <li key={p.id}>
              <PlayerAvatar player={p} size={32} />
              <div className={styles.outBody}>
                <div className={styles.outHead}>
                  <span className={styles.outName}>
                    <Link to={`/players/${p.id}`} className={styles.squadName}>{p.name}</Link>
                    {p.position && <span className={styles.outPos}>{p.position}</span>}
                  </span>
                  <span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span>
                </div>
                {p.note && <p className={styles.outNews}>{p.note}</p>}
                {p.newsAddedAt && <p className={styles.outMeta}>{formatShortDate(p.newsAddedAt)} 소식</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="note">부상 정보: FPL</p>
    </section>
  )
}

// 상단 칸 (12-09 시안): 큰 글씨는 순위(N팀 중), 아래 줄에 값과 추이 처음 대비 변화
function Stat({ label, rank, total, value, delta, good, fmt }) {
  const better = delta === null ? null : good === 'up' ? delta > 0 : delta < 0
  return (
    <div className={styles.stat}>
      <span className="tile-label">{label}</span>
      <span className={styles.statRank}>
        <strong className={styles.statValue}>{rank != null ? `${rank}위` : '—'}</strong>
        {rank != null && <span className={styles.statOf}>{total}팀 중</span>}
      </span>
      <span className={styles.statLine}>
        <span className={styles.statNum}>{value}</span>
        {delta !== null && Math.abs(delta) > 0.004 && (
          <span className={better ? styles.good : styles.bad}>
            {delta > 0 ? '▲' : '▼'}
            {fmt(Math.abs(delta))}
          </span>
        )}
      </span>
    </div>
  )
}

function NextMatch({ match: m, team }) {
  const home = m.home.id === team.id
  const opp = home ? m.away : m.home
  const pct = predictionPercents(m.prediction)
  const mine = pct ? (home ? pct[0] : pct[2]) : null
  const theirs = pct ? (home ? pct[2] : pct[0]) : null
  return (
    <Link to={`/matches/${m.id}`} className={`panel fx-card ${styles.next}`}>
      <span className="small sub">다음 경기 · {formatShortDateTime(m.kickoffAt)}</span>
      <strong className={styles.nextTitle}>
        <span className={styles.vs}>vs</span>
        <TeamBadge team={opp} size={40} />
        <span className="sr-only">{opp.nameKo} ({home ? '홈' : '원정'})</span>
      </strong>
      {pct ? (
        <>
          <span className={styles.nextBar} aria-hidden="true">
            <i style={{ width: `${mine}%`, background: home ? 'var(--prob-home)' : 'var(--prob-away)' }} />
            <i style={{ width: `${pct[1]}%`, background: 'var(--prob-draw)' }} />
            <i style={{ width: `${theirs}%`, background: home ? 'var(--prob-away)' : 'var(--prob-home)' }} />
          </span>
          <span className={styles.nextNums}>
            <span><em className={styles.who}><TeamBadge team={team} size={18} /><span className="sr-only">{team.nameKo}</span>승</em><b>{mine}%</b></span>
            <span>무<b>{pct[1]}%</b></span>
            <span><em className={styles.who}><TeamBadge team={opp} size={18} /><span className="sr-only">{opp.nameKo}</span>승</em><b>{theirs}%</b></span>
          </span>
        </>
      ) : (
        <span className="note">예측은 킥오프 14일 전에 공개됩니다</span>
      )}
    </Link>
  )
}

export default TeamPage
