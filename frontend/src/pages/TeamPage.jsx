import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { useSeason } from '../hooks/useSeason.js'
import { isFinished, nextMatch, outcome } from '../lib/rounds.js'
import { predictionPercents } from '../lib/prob.js'
import { formatDate, formatShortDate, formatShortDateTime } from '../lib/time.js'
import { STATUS_BADGE, normalizePlayer, pitchNames, playerName, profileLine, sharePct, statusLabel, transferFee, transferKind, transferSideName, windowLabel } from '../lib/players.js'
import { rowsByLine } from '../lib/lineup.js'
import Pitch from '../components/match/Pitch.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import WikiSource from '../components/player/WikiSource.jsx'
import { teamHeroImage } from '../config/images.js'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import LineChart from '../components/charts/LineChart.jsx'
import styles from './TeamPage.module.css'

const ABSENCE_ALPHA = 0.5 // 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (모델 가정값)

const SQUAD_GROUPS = [['gkp', '골키퍼'], ['def', '수비수'], ['mid', '미드필더'], ['fwd', '공격수']]
const LINE_OF = { gkp: 'GKP', def: 'DEF', mid: 'MID', fwd: 'FWD' }

// 팀 상세 (시안 Team, 기획서 팀 페이지): 레이팅 · 지표 추이 · 시즌 주요 선발 · 주요 선수 · 스쿼드 · 이적(이번 창) · 다음·최근 경기(상대는 엠블럼) · 부상·결장
// 레이팅은 팀 상세 응답이 아니라 /api/ratings(팀원 모델 결과)에서 이 팀을 찾는다
function TeamPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, error, loading, reload } = useApi((signal) => api.team(id, signal), [id])
  const ratings = useApi((signal) => api.ratings(signal), [])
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
  const rating = ratings.data?.items?.find((r) => r.team.id === team.id) ?? null
  const trend = rating?.trend ?? []
  const first = trend[0]
  const teamCount = ratings.data?.items?.length || 20
  const players = (data.keyPlayers ?? []).map(normalizePlayer)
  const unavailable = (data.unavailable ?? []).map(normalizePlayer)
  const out = unavailable.filter((p) => p.status === 'out' && (p.attShare || p.dfnShare))
  const lostAtt = Math.min(1, out.reduce((s, p) => s + (p.attShare ?? 0), 0))
  const lostDfn = Math.min(1, out.reduce((s, p) => s + (p.dfnShare ?? 0), 0))
  const next = data.upcomingMatches?.[0] ?? nextMatch(matches, team.id)
  const recent = matches
    .filter((m) => isFinished(m) && (m.home.id === team.id || m.away.id === team.id))
    .sort((a, b) => b.kickoffAt.localeCompare(a.kickoffAt))
    .slice(0, 5)

  return (
    <div className="page">
      <Breadcrumb items={[{ label: '팀 레이팅', to: '/teams' }, { label: team.nameKo }]} />

      <section className={`panel ${styles.header}`}>
        {teamHeroImage(team.tla) && <img className={styles.hero} src={teamHeroImage(team.tla)} alt="" />}
        <div className={styles.identity}>
          <TeamBadge team={team} size={72} />
          <div>
            <h1 className={styles.name}>{team.nameKo}</h1>
          </div>
        </div>
        {rating && (
          <div className={styles.stats}>
            <Stat label="공격력" rank={rating.attRank} total={teamCount} value={rating.att.toFixed(2)} delta={first ? rating.att - first.att : null} good="up" fmt={(d) => d.toFixed(2)} />
            <Stat label="수비력" rank={rating.dfnRank} total={teamCount} value={rating.dfn.toFixed(2)} delta={first ? rating.dfn - first.dfn : null} good="down" fmt={(d) => d.toFixed(2)} />
            <Stat label="Elo" rank={rating.eloRank} total={teamCount} value={rating.elo} delta={first ? rating.elo - first.elo : null} good="up" fmt={(d) => String(Math.round(d))} />
          </div>
        )}
      </section>

      <div className="split">
        <div className={styles.col}>
          {trend.length > 1 && (
            <section className="panel" aria-labelledby="trend-title">
              <h2 className="panel-title" id="trend-title">지표 추이</h2>
              <p className="panel-sub">최근 {trend.length - 1}경기, 각 경기 직전 값 + 지금</p>
              <LineChart
                label={`${team.nameKo} 공격력·수비력 추이`}
                height={220}
                series={[
                  { name: '공격력', color: 'var(--accent)', values: trend.map((t) => t.att) },
                  { name: '수비력', color: 'var(--prob-away)', values: trend.map((t) => t.dfn) },
                ]}
                xLabels={trend.map((t, i) => (i === trend.length - 1 || t.date === 'now' ? '지금' : formatShortDate(`${t.date}T12:00:00Z`)))}
                format={(v) => String(Math.round(v * 100) / 100)}
              />
            </section>
          )}

          <StartingXI xi={data.startingXI} team={team} onPick={(pid) => navigate(`/players/${pid}`)} />

          <section className="panel" aria-labelledby="players-title">
            <h2 className="panel-title" id="players-title">주요 선수</h2>
            <p className="panel-sub">공격 기여 = 팀 xG + xA 중 이 선수 몫 · 수비 기여 = 수비 쪽 출전 시간 몫 · 선수가 빠질 때 예측 보정에 쓰는 비중입니다 (정의 확정 전)</p>
            {out.length > 0 && rating && (
              <p className={styles.alert}>
                결장 중: <strong>{out.map((p) => p.name).join(', ')}</strong> → 다음 경기 공격력 {rating.att.toFixed(2)} →{' '}
                <strong>{(rating.att * (1 - ABSENCE_ALPHA * lostAtt)).toFixed(2)}</strong>
                {lostDfn > 0 && (
                  <>
                    {' '}· 수비력(실점) {rating.dfn.toFixed(2)} → <strong>{(rating.dfn * (1 + ABSENCE_ALPHA * lostDfn)).toFixed(2)}</strong>
                  </>
                )}
              </p>
            )}
            {players.length === 0 ? (
              <StateMessage>선수 기록이 아직 없습니다</StateMessage>
            ) : (
              <div className="table-wrap">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>선수</th>
                      <th>상태</th>
                      <th className="num">xG</th>
                      <th className="num">xA</th>
                      <th>공격 기여</th>
                      <th className="num">수비 기여</th>
                    </tr>
                  </thead>
                  <tbody>
                    {players.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <div className={styles.playerCell}>
                            <PlayerAvatar player={p} size={32} />
                            <div>
                              <Link to={`/players/${p.id}`} className={styles.player}>{p.name}</Link>
                              <span className={styles.pos}>{p.position}</span>
                            </div>
                          </div>
                        </td>
                        <td><span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span></td>
                        <td className="num strong">{p.xg?.toFixed(1) ?? '—'}</td>
                        <td className="num strong">{p.xa?.toFixed(1) ?? '—'}</td>
                        <td>
                          <span className={styles.share}>
                            <span className={styles.shareTrack}><i style={{ width: `${Math.min(100, (p.attShare ?? 0) * 330)}%` }} /></span>
                            <strong>{sharePct(p.attShare)}</strong>
                          </span>
                        </td>
                        <td className="num">{p.dfnShare ? sharePct(p.dfnShare) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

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
                    <Link to={`/matches/${m.id}`} className={styles.recentItem}>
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
        </aside>
      </div>
    </div>
  )
}

// 시즌 주요 선발: 줄 구성(lineConfig)은 화면 배치용이라 포메이션 이름으로 쓰지 않는다 (conventions '시즌 주요 선발')
function StartingXI({ xi, team, onPick }) {
  if (!xi) return null
  const players = Object.entries(xi.lines ?? {}).flatMap(([k, list]) => list.map((p, i) => ({ ...p, line: LINE_OF[k], order: i + 1 })))
  if (!players.length) return null
  const names = pitchNames(players)
  const rows = rowsByLine(players).map((row) =>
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
        줄은 FPL 포지션 기준이라 실제 포메이션과 다를 수 있습니다 · 선수를 누르면 선수 페이지로 갑니다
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
            <h3 className={styles.squadTitle}>{label} <span className="muted">{squad[key]?.length ?? 0}</span></h3>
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
              <h3 className={`${styles.squadTitle} ${styles[`tr_${key}`]}`}>{label} <span className="muted">{list.length}</span></h3>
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
    <Link to={`/matches/${m.id}`} className={`panel ${styles.next}`}>
      <span className="small muted">다음 경기 · {formatShortDateTime(m.kickoffAt)}</span>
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
