import { Link } from 'react-router-dom'
import { formatKstDate, formatKstTime } from '../../lib/time.js'
import { isFinished, isOpen, isVoid, outcome } from '../../lib/rounds.js'
import { predictionPercents } from '../../lib/prob.js'
import TeamBadge from './TeamBadge.jsx'
import styles from './MatchCard.module.css'

const LIVE = ['IN_PLAY', 'PAUSED']
const teamName = (team) => team.nameKo ?? team.shortName

// 경기 카드 (홈 일정 · 결과, 시안 E): 위 홈 팀 · 아래 원정 팀, 오른쪽 세로선 뒤 시간 칸. 날짜는 카드 위 날짜 제목에 있다
// 끝난 경기는 스코어와 이긴 팀 굵게(진 팀은 흐리게, 무승부는 둘 다 보통), 경기 중은 스코어 + '경기 중', 연기·취소는 배지. 누르면 경기 상세
// 예정 경기는 팀 줄 끝에 그 팀의 AI 승리 확률 %(높은 쪽 굵게), 시간 칸 시각 아래 무승부 %
function MatchCard({ match }) {
  const { home, away, status, kickoffAt } = match
  const done = isFinished(match)
  const live = LIVE.includes(status)
  const off = isVoid(match)
  const scored = done || live
  const result = done ? outcome(match) : null
  const state = off ? (status === 'POSTPONED' ? '연기' : '취소') : live ? '경기 중' : done ? '종료' : null
  // 예정 경기의 AI 확률 [홈, 무, 원정] 정수 % (다른 화면과 같은 반올림). 예측이 없으면 null → 시각만
  const pct = isOpen(match) ? predictionPercents(match.prediction) : null

  // 화면 읽기: 카드 글자 대신 한 문장 (예: '첼시 3 대 0 리버풀, 종료' · '풀럼 대 브렌트퍼드, 12월 13일 (일) 00:00')
  const versus = scored ? `${teamName(home)} ${match.homeScore ?? ''} 대 ${match.awayScore ?? ''} ${teamName(away)}` : `${teamName(home)} 대 ${teamName(away)}`
  const label = `${versus}, ${state ?? `${formatKstDate(kickoffAt)} ${formatKstTime(kickoffAt)}`}${pct ? `, AI 예측 홈 승 ${pct[0]}% 무승부 ${pct[1]}% 원정 승 ${pct[2]}%` : ''}`

  return (
    <Link to={`/matches/${match.id}`} className={styles.card} aria-label={label}>
      <div className={styles.teams}>
        <TeamRow team={home} isHome score={scored ? match.homeScore : null} lost={result === 'AWAY'}
          pct={pct?.[0]} side="home" strong={Boolean(pct) && pct[0] > pct[2]} />
        <TeamRow team={away} score={scored ? match.awayScore : null} lost={result === 'HOME'}
          pct={pct?.[2]} side="away" strong={Boolean(pct) && pct[2] > pct[0]} />
      </div>
      <div className={styles.when}>
        {off ? (
          <span className={styles.badge}>{state}</span>
        ) : live ? (
          <span className={styles.live}>{state}</span>
        ) : done ? (
          <span className={styles.ended}>{state}</span>
        ) : null}
        <span className={state ? styles.timeSmall : styles.time}>{formatKstTime(kickoffAt)}</span>
        {pct && <span className={styles.draw}>무 {pct[1]}%</span>}
      </div>
    </Link>
  )
}

function TeamRow({ team, isHome = false, score, lost, pct, side, strong }) {
  return (
    <span className={lost ? `${styles.row} ${styles.lost}` : styles.row}>
      <TeamBadge team={team} size={24} />
      <span className={styles.name}>{teamName(team)}</span>
      {isHome && <span className={styles.home}>홈</span>}
      {score !== null && score !== undefined && <span className={styles.score}>{score}</span>}
      {pct !== undefined && (
        <span className={[styles.pct, side === 'home' ? styles.pctHome : styles.pctAway, strong && styles.pctStrong].filter(Boolean).join(' ')}>
          {pct}%
        </span>
      )}
    </span>
  )
}

export default MatchCard
