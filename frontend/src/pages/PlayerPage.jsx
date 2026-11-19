import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { expectedGoals, summarize } from '../lib/poisson.js'
import { formatShortDate } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import { STATUS_BADGE, STATUS_LABEL, normalizePlayer } from '../lib/players.js'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import Icon from '../components/common/Icon.jsx'
import styles from './PlayerPage.module.css'

const ABSENCE_ALPHA = 0.5 // 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (모델 가정값, 검증 전)
const POS_KO = { FW: '공격수', MF: '미드필더', DF: '수비수', GK: '골키퍼' }

// 선수 상세 (시안 Player): 기록 · 결장이 예측에 미치는 영향 · 경기별 기록. 선수 사진은 쓰지 않는다
function PlayerPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.player(id, signal), [id])
  const ratings = useApi((signal) => api.ratings(signal), [])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">선수 정보를 불러오는 중이에요</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 선수가 없어요.' : errorMessage(error)}
        </StateMessage>
      </div>
    )
  }

  const p = normalizePlayer(data.player)
  const team = p.team
  const per90 = (v) => (p.minutes ? ((v / p.minutes) * 90).toFixed(2) : '—')

  return (
    <div className="page">
      <Breadcrumb items={[{ label: '팀 레이팅', to: '/teams' }, { label: team.nameKo, to: `/teams/${team.id}` }, { label: p.name }]} />

      <section className={`panel ${styles.header}`}>
        <span className={styles.avatar} aria-hidden="true">
          <Icon name="user" size={34} stroke={1.6} />
        </span>
        <div className={styles.who}>
          <h1 className={styles.name}>{p.name}</h1>
          <p className="muted">
            <Link to={`/teams/${team.id}`}>{team.nameKo}</Link> · {POS_KO[p.position] ?? p.position}
            {p.number ? ` · 등번호 ${p.number}` : ''}
          </p>
        </div>
        <div className={styles.status}>
          <span className={`badge ${STATUS_BADGE[p.status]}`}>{STATUS_LABEL[p.status]}</span>
          {p.since && p.status !== 'available' && <span className="small muted">{formatShortDate(`${p.since}T12:00:00Z`)}부터</span>}
        </div>
      </section>

      <div className="tiles">
        <div className="tile">
          <p className="tile-label">출전</p>
          <p className="tile-value">{p.appearances}경기</p>
          <p className="tile-note">{p.minutes?.toLocaleString()}분</p>
        </div>
        <div className="tile">
          <p className="tile-label">xG (기대 득점)</p>
          <p className="tile-value">{p.xg?.toFixed(1)}</p>
          <p className="tile-note">90분당 {per90(p.xg)}</p>
        </div>
        <div className="tile">
          <p className="tile-label">xA (기대 도움)</p>
          <p className="tile-value">{p.xa?.toFixed(1)}</p>
          <p className="tile-note">90분당 {per90(p.xa)}</p>
        </div>
        <div className="tile">
          <p className="tile-label">팀 공격 기여 비중</p>
          <p className={`tile-value ${styles.accent}`}>{Math.round((p.attShare ?? 0) * 100)}%</p>
          {data.player.shareRank && <p className="tile-note">팀 내 {data.player.shareRank}위</p>}
        </div>
      </div>

      <div className={styles.cols}>
        <Impact player={p} team={team} next={data.nextMatch} ratings={ratings.data} />
        <section className="panel" aria-labelledby="games-title">
          <h2 className="panel-title" id="games-title">경기별 기록</h2>
          <p className="panel-sub">최근 출전 {data.games.length}경기</p>
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>날짜</th>
                  <th>상대</th>
                  <th className="num">출전</th>
                  <th className="num">xG</th>
                  <th className="num">xA</th>
                  <th className="num">슈팅</th>
                </tr>
              </thead>
              <tbody>
                {data.games.map((g) => (
                  <tr key={g.matchId}>
                    <td className="muted">{formatShortDate(g.kickoffAt).replace(/\(.\)/, '')}</td>
                    <td>
                      <strong>{shortName(g.opponent)}</strong> <span className="muted">{g.venue === 'HOME' ? '홈' : '원정'}</span>
                    </td>
                    <td className="num">{g.minutes}분</td>
                    <td className="num strong">{g.xg.toFixed(1)}</td>
                    <td className="num strong">{g.xa.toFixed(1)}</td>
                    <td className="num">{g.shots}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">선수 기록: API-Football · 부상 정보: FPL</p>
        </section>
      </div>
    </div>
  )
}

// 이 선수가 빠지면: 공격력 × (1 − 0.5 × 기여 비중) → 같은 모델 식으로 예상 득점·승리 확률을 다시 계산
function Impact({ player: p, team, next, ratings }) {
  const share = p.attShare ?? 0
  if (!next || !ratings?.model || share === 0) {
    return (
      <section className="panel">
        <h2 className="panel-title">결장이 예측에 미치는 영향</h2>
        <p className="note">{share === 0 ? '공격 기여 비중이 없어 공격력 보정에는 영향이 없어요' : '다음 경기 예측이 나오면 계산해요'}</p>
      </section>
    )
  }
  const home = next.home.id === team.id
  const mine = ratings.items.find((r) => r.team.id === team.id)
  const opp = ratings.items.find((r) => r.team.id === (home ? next.away.id : next.home.id))
  if (!mine || !opp) return null
  const after = { ...mine, att: mine.att * (1 - ABSENCE_ALPHA * share) }
  const calc = (me) => {
    const [lh, la] = home ? expectedGoals(ratings.model, me, opp) : expectedGoals(ratings.model, opp, me)
    const s = summarize(lh, la)
    return { xg: home ? lh : la, win: home ? s.pHome : s.pAway }
  }
  const b = calc(mine)
  const a = calc(after)
  const rows = [
    [`${team.nameKo} 공격력`, mine.att.toFixed(2), after.att.toFixed(2)],
    [`${team.nameKo} 예상 득점`, b.xg.toFixed(2), a.xg.toFixed(2)],
    [`${team.nameKo} 승리 확률`, `${Math.round(b.win * 100)}%`, `${Math.round(a.win * 100)}%`],
  ]
  const oppTeam = home ? next.away : next.home
  return (
    <section className="panel" aria-labelledby="impact-title">
      <h2 className="panel-title" id="impact-title">결장이 예측에 미치는 영향</h2>
      <p className="panel-sub">
        다음 경기 vs {oppTeam.nameKo} ({home ? '홈' : '원정'}) 기준
      </p>
      <ul className={`list-plain ${styles.impact}`}>
        {rows.map(([label, before, aft]) => (
          <li key={label}>
            <span>{label}</span>
            <span className={styles.change}>
              <span className="muted">{before}</span> → <strong>{aft}</strong>
            </span>
          </li>
        ))}
      </ul>
      <p className={styles.formula}>
        공격력 × (1 − {ABSENCE_ALPHA} × {Math.round(share * 100)}%) — 빠진 몫의 절반은 대체 선수가 메운다고 가정했어요. 이 비율은 아직 검증 전인 가정값이에요.
      </p>
      <Link to={`/matches/${next.id}`} className="link-btn">
        {next.home.nameKo} vs {next.away.nameKo} 예측 보기
      </Link>
    </section>
  )
}

export default PlayerPage
