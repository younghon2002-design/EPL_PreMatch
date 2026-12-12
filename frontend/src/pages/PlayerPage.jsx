import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints.js'
import { errorMessage } from '../api/client.js'
import { useApi } from '../hooks/useApi.js'
import { expectedGoals, summarize } from '../lib/poisson.js'
import { formatDate, formatShortDate } from '../lib/time.js'
import { shortName } from '../lib/teams.js'
import { teamStadium } from '../config/images.js'
import {
  POS_KO, STATUS_BADGE, careerTeamName, careerYears, normalizePlayer, sharePct, statusLabel, transferFee, transferKind, transferSideName,
} from '../lib/players.js'
import Breadcrumb from '../components/common/Breadcrumb.jsx'
import StateMessage from '../components/common/StateMessage.jsx'
import PlayerAvatar from '../components/common/PlayerAvatar.jsx'
import TeamBadge from '../components/common/TeamBadge.jsx'
import RatingChip from '../components/common/RatingChip.jsx'
import { fmtRating, ratingTone } from '../lib/ratings.js'
import WikiSource from '../components/player/WikiSource.jsx'
import styles from './PlayerPage.module.css'

const ABSENCE_ALPHA = 0.5 // 결장 선수 몫 중 대체 선수가 메우지 못하는 비율 (모델 가정값, 검증 전)
const num = (v, d = 1) => (v == null ? '—' : Number(v).toFixed(d))

// 선수 상세 (시안 Player): 선수 정보 · 시즌 기록 · 결장이 예측에 미치는 영향 · 경기별 기록 · 경력(위키데이터) · 이적(위키백과)
// 응답 {player, seasonStats, upcoming, matchLog, transfers, career} → 화면 값: 출전·xG·xA ← seasonStats, 경기별 ← matchLog(최신순으로 뒤집기),
// 다음 경기 ← upcoming[0], 상태 소식 날짜 ← player.newsAddedAt
function PlayerPage() {
  const { id } = useParams()
  const { data, error, loading, reload } = useApi((signal) => api.player(id, signal), [id])
  const ratings = useApi((signal) => api.ratings(signal), [])

  if (loading && !data) return <div className="page"><StateMessage kind="loading">선수 정보를 불러오는 중입니다</StateMessage></div>
  if (error) {
    return (
      <div className="page">
        <StateMessage kind="error" onRetry={error.status === 404 ? undefined : reload}>
          {error.status === 404 ? '찾는 선수가 없습니다.' : errorMessage(error)}
        </StateMessage>
      </div>
    )
  }

  const p = normalizePlayer(data.player)
  const team = p.team
  const st = data.seasonStats ?? {}
  const games = [...(data.matchLog ?? [])].reverse()
  const next = data.upcoming?.[0] ?? null
  const per90 = (v) => (st.minutes && v != null ? ((v / st.minutes) * 90).toFixed(2) : '—')
  const gk = p.position === 'GK'
  const banner = teamStadium(team?.tla)

  return (
    <div className="page">
      <Breadcrumb items={[{ label: '팀·선수', to: '/teams' }, { label: team.nameKo, to: `/teams/${team.id}` }, { label: p.name }]} />

      <section className={`panel panel-hero ${styles.header} ${banner ? styles.onBanner : ''}`}>
        {banner && (
          <div className={styles.bannerBg} aria-hidden="true">
            <img src={banner} alt="" />
          </div>
        )}
        <PlayerAvatar player={p} size={80} />
        <div className={styles.who}>
          <h1 className={styles.name}>
            {p.name}
            {p.nameEn && <span className={styles.nameEn} lang="en">{p.nameEn}</span>}
          </h1>
          <p className="sub">
            <Link to={`/teams/${team.id}`}>{team.nameKo}</Link> · {POS_KO[p.position] ?? p.position}
          </p>
          <Facts player={p} />
        </div>
        <div className={styles.status}>
          <span className={`badge ${STATUS_BADGE[p.status]}`}>{statusLabel(p)}</span>
          {p.status !== 'available' && p.newsAddedAt && <span className="small sub">{formatShortDate(p.newsAddedAt)} 소식</span>}
        </div>
        {p.note && <p className={styles.news}>{p.note}</p>}
      </section>

      <div className={`tiles ${styles.tiles5}`}>
        <div className="tile">
          <p className="tile-label">출전</p>
          <p className="tile-value">{st.appearances ?? 0}경기</p>
          <p className="tile-note">{(st.minutes ?? 0).toLocaleString()}분 · 선발 {st.starts ?? 0}</p>
        </div>
        <div className="tile">
          <p className="tile-label">xG (기대 득점)</p>
          <p className="tile-value">{num(st.xg)}</p>
          <p className="tile-note">90분당 {per90(st.xg)}</p>
        </div>
        <div className="tile">
          <p className="tile-label">xA (기대 도움)</p>
          <p className="tile-value">{num(st.xa)}</p>
          <p className="tile-note">90분당 {per90(st.xa)}</p>
        </div>
        <div className="tile">
          <p className="tile-label">팀 공격 기여 비중</p>
          <p className={`tile-value ${styles.accent}`}>{sharePct(p.attShare)}</p>
          <p className="tile-note">
            {p.shareRank ? `팀 내 ${p.shareRank}위` : '순위 없음'}
            {p.dfnShare ? ` · 수비 기여 ${sharePct(p.dfnShare)}` : ''}
          </p>
        </div>
        <RatingTile avg={st.averageRating} count={st.ratedMatches} />
      </div>

      <ul className={`list-plain ${styles.season}`} aria-label="시즌 기록">
        <li><span>골</span><strong>{st.goals ?? 0}</strong></li>
        <li><span>도움</span><strong>{st.assists ?? 0}</strong></li>
        {gk ? <li><span>선방</span><strong>{st.saves ?? 0}</strong></li> : null}
        {(gk || p.position === 'DF') && <li><span>클린시트</span><strong>{st.cleanSheets ?? 0}</strong></li>}
        <li><span>경고</span><strong>{st.yellowCards ?? 0}</strong></li>
        <li><span>퇴장</span><strong>{st.redCards ?? 0}</strong></li>
      </ul>

      <div className={styles.cols}>
        <Impact player={p} team={team} next={next} ratings={ratings.data} />
        <section className="panel" aria-labelledby="games-title">
          <h2 className="panel-title" id="games-title">경기별 기록</h2>
          <p className="panel-sub">이번 시즌 출전 {games.length}경기 · 최신순</p>
          {games.length === 0 ? (
            <p className="note">이번 시즌 출전 기록이 없습니다</p>
          ) : (
            <div className="table-wrap">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>날짜</th>
                    <th>상대</th>
                    <th className="num">출전</th>
                    <th className="num">골·도움</th>
                    <th className="num">xG</th>
                    <th className="num">xA</th>
                    <th className="num">평점</th>
                  </tr>
                </thead>
                <tbody>
                  {games.map((g) => (
                    <tr key={g.matchId}>
                      <td className="sub">{formatShortDate(g.kickoffAt).replace(/\(.\)/, '')}</td>
                      <td>
                        <strong>{shortName(g.opponent)}</strong> <span className="sub">{g.homeAway === 'HOME' ? '홈' : '원정'}</span>
                      </td>
                      <td className="num">{g.stats?.minutes ?? 0}분{g.stats?.started === false ? ' (교체)' : ''}</td>
                      <td className="num">{g.stats?.goals ?? 0}·{g.stats?.assists ?? 0}</td>
                      <td className="num strong">{num(g.stats?.xg)}</td>
                      <td className="num strong">{num(g.stats?.xa)}</td>
                      <td className="num"><RatingChip rating={g.rating} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="note">선수 기록·부상 정보: FPL · 평점: API-Football (짧게 뛰어 평점이 없는 경기는 —)</p>
        </section>
      </div>

      <div className={styles.cols2}>
        <Career career={data.career ?? []} team={p.fplStatus === 'u' ? null : team} />
        <Transfers transfers={data.transfers ?? []} />
      </div>
    </div>
  )
}

// 등번호 · 나이 · 생년월일 · 국적 (없는 값은 칸째 뺀다)
function Facts({ player: p }) {
  const nat = p.nationalityKo ?? p.nationality
  const facts = [
    p.shirtNumber != null && ['등번호', p.shirtNumber],
    p.age != null && ['나이', `${p.age}세`],
    p.birthDate && ['생년월일', formatDate(p.birthDate)],
    nat && ['국적', nat],
  ].filter(Boolean)
  if (!facts.length) return null
  return (
    <ul className={`list-plain ${styles.facts}`} aria-label="선수 정보">
      {facts.map(([label, value]) => (
        <li key={label}><span>{label}</span><strong>{value}</strong></li>
      ))}
    </ul>
  )
}

// 경력 (위키데이터 P54): 오래된 순. 같은 해면 한 해만, 우리 20팀은 엠블럼, 임대·유스·지금 소속 표시.
// 위키데이터 짝이 없는 선수(career [])는 지금 소속(FPL 팀) 한 줄만 (결정 ⑩). 팀을 떠난 선수(status u)는 team = null이라 안내만
function Career({ career, team }) {
  const nowOnly = career.length === 0 && Boolean(team)
  const rows = nowOnly ? [{ team, teamName: team.name, teamNameKo: team.nameKo, current: true }] : career
  return (
    <section className="panel" aria-labelledby="career-title">
      <h2 className="panel-title" id="career-title">경력</h2>
      {rows.length === 0 ? (
        <p className="note">경력 정보가 아직 없습니다</p>
      ) : (
        <ol className={`list-plain ${styles.career}`}>
          {rows.map((c, i) => (
            <li key={`${c.fromYear}-${c.teamName}-${i}`} className={c.current ? styles.current : undefined}>
              <span className={styles.years}>{nowOnly ? '' : careerYears(c)}</span>
              <span className={styles.crest}>{c.team && <TeamBadge team={c.team} size={22} />}</span>
              <span className={styles.club}>
                {c.team ? <Link to={`/teams/${c.team.id}`}>{careerTeamName(c)}</Link> : careerTeamName(c)}
              </span>
              <span className={styles.tags}>
                {c.loan && <span className={`${styles.tag} ${styles.tagLoan}`}>임대</span>}
                {c.youth && <span className={styles.tag}>유스</span>}
                {c.current && <span className={`${styles.tag} ${styles.tagNow}`}>지금 소속</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
      <p className="note">{nowOnly ? '지금 소속: FPL · 이전 경력 정보는 아직 없습니다' : '경력: 위키데이터'}</p>
    </section>
  )
}

// 이적 (위키백과): 날짜 최신순. 출처·라이선스를 함께 보인다 (CC BY-SA 4.0)
function Transfers({ transfers }) {
  return (
    <section className="panel" aria-labelledby="transfers-title">
      <h2 className="panel-title" id="transfers-title">이적</h2>
      {transfers.length === 0 ? (
        <p className="note">찾은 이적 기록이 없습니다</p>
      ) : (
        <ol className={`list-plain ${styles.transfers}`}>
          {transfers.map((t, i) => (
            <li key={`${t.date}-${i}`}>
              <span className={styles.trDate}>{formatDate(t.date)}</span>
              <span className={styles.trMove}>
                <span className="sub">{transferSideName(t.from)}</span>
                <span aria-hidden="true"> → </span>
                <span className="sr-only"> 에서 </span>
                <strong>{transferSideName(t.to)}</strong>
              </span>
              <span className={`${styles.fee} ${styles[`fee_${transferKind(t)}`]}`}>{transferFee(t)}</span>
            </li>
          ))}
        </ol>
      )}
      <WikiSource urls={transfers.map((t) => t.sourceUrl)} />
    </section>
  )
}

// 이 선수가 빠지면 (모델 가정, 12-10 영훈: 운영 예측엔 결장 보정이 없다): 공격력 × (1 − 0.5 × 공격 기여), 실점(수비력) × (1 + 0.5 × 수비 기여)
// → 같은 모델 식으로 예상 득점·승리 확률을 다시 계산 (step3_model.apply_absences와 같은 식)
function Impact({ player: p, team, next, ratings }) {
  const share = p.attShare ?? 0
  const dshare = p.dfnShare ?? 0
  if (!next || !ratings?.model || (share === 0 && dshare === 0)) {
    return (
      <section className="panel">
        <h2 className="panel-title">이 선수가 빠지면 (모델 가정)</h2>
        <p className="note">{share === 0 && dshare === 0 ? '공격·수비 기여 비중이 없어 계산하지 않습니다' : '다음 경기와 팀 레이팅이 나오면 계산합니다'}</p>
      </section>
    )
  }
  const home = next.home.id === team.id
  const mine = ratings.items.find((r) => r.team.id === team.id)
  const opp = ratings.items.find((r) => r.team.id === (home ? next.away.id : next.home.id))
  if (!mine || !opp) return null
  const after = { ...mine, att: mine.att * (1 - ABSENCE_ALPHA * share), dfn: mine.dfn * (1 + ABSENCE_ALPHA * dshare) }
  const calc = (me) => {
    const [lh, la] = home ? expectedGoals(ratings.model, me, opp) : expectedGoals(ratings.model, opp, me)
    const s = summarize(lh, la)
    return { xg: home ? lh : la, xga: home ? la : lh, win: home ? s.pHome : s.pAway }
  }
  const b = calc(mine)
  const a = calc(after)
  const rows = [
    share > 0 && [`${team.nameKo} 공격력`, mine.att.toFixed(2), after.att.toFixed(2)],
    dshare > 0 && [`${team.nameKo} 수비력 (실점, 낮을수록 좋음)`, mine.dfn.toFixed(2), after.dfn.toFixed(2)],
    [`${team.nameKo} 예상 득점`, b.xg.toFixed(2), a.xg.toFixed(2)],
    dshare > 0 && [`${team.nameKo} 예상 실점`, b.xga.toFixed(2), a.xga.toFixed(2)],
    [`${team.nameKo} 승리 확률`, `${Math.round(b.win * 100)}%`, `${Math.round(a.win * 100)}%`],
  ].filter(Boolean)
  const oppTeam = home ? next.away : next.home
  return (
    <section className="panel" aria-labelledby="impact-title">
      <h2 className="panel-title" id="impact-title">이 선수가 빠지면 (모델 가정)</h2>
      <p className="panel-sub">
        다음 경기 vs {oppTeam.nameKo} ({home ? '홈' : '원정'}) 기준 · 결장 선수 몫을 빼고 다시 계산한 값입니다
      </p>
      <ul className={`list-plain ${styles.impact}`}>
        {rows.map(([label, before, aft]) => (
          <li key={label}>
            <span>{label}</span>
            <span className={styles.change}>
              <span className="sub">{before}</span> → <strong>{aft}</strong>
            </span>
          </li>
        ))}
      </ul>
      <p className={styles.formula}>
        {share > 0 && <>공격력 × (1 − {ABSENCE_ALPHA} × {sharePct(share)})</>}
        {share > 0 && dshare > 0 && ' · '}
        {dshare > 0 && <>실점 × (1 + {ABSENCE_ALPHA} × {sharePct(dshare)})</>}
        {' '}— 빠진 몫의 절반은 대체 선수가 메운다고 가정했습니다. 이 비율은 아직 검증 전인 가정값이고, 사이트의 실제 예측 확률에는 결장을 반영하지 않습니다.
      </p>
      <Link to={`/matches/${next.id}`} className="link-btn">
        {next.home.nameKo} vs {next.away.nameKo} 예측 보기
      </Link>
    </section>
  )
}


/** 평균 평점 (seasonStats.averageRating·ratedMatches, 12-05). 평점 있는 경기가 없으면 — (12-09 시안) */
function RatingTile({ avg, count }) {
  const tone = ratingTone(avg)
  return (
    <div className="tile">
      <p className="tile-label">평균 평점</p>
      <p className={`tile-value ${styles.rating}`}>
        <span className={tone ? styles[`r_${tone.key}`] : ''}>{avg == null ? fmtRating(avg) : Number(avg).toFixed(2)}</span>
        {tone && <span className={`${styles.ratingTag} ${styles[`t_${tone.key}`]}`}>{tone.label}</span>}
      </p>
      <p className="tile-note">{count ? `평점 있는 ${count}경기 평균 · API-Football` : '아직 평점이 없습니다'}</p>
    </div>
  )
}

export default PlayerPage
