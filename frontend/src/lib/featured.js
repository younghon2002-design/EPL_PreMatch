// 홈 주요 매치 선정: 이번 라운드(아직 안 끝난 첫 라운드)의 남은 경기 중 두 팀 Elo 합이 큰 5경기
// Elo는 표시용 예측의 features.eloHome·eloAway (모델이 경기 전 기준으로 계산한 값)
import { isFinished } from './rounds.js'

export const FEATURED_COUNT = 5

export const eloSum = (m) => (m.prediction?.features?.eloHome ?? 0) + (m.prediction?.features?.eloAway ?? 0)

export function pickFeatured(round, count = FEATURED_COUNT) {
  if (!round) return []
  return round.matches
    .filter((m) => !isFinished(m) && m.prediction?.features?.eloHome)
    .sort((a, b) => eloSum(b) - eloSum(a) || a.kickoffAt.localeCompare(b.kickoffAt))
    .slice(0, count)
}

// 라이벌전 이름 (순서 무관)
const DERBIES = [
  [['LIV', 'MUN'], '노스웨스트 더비'],
  [['MCI', 'MUN'], '맨체스터 더비'],
  [['ARS', 'TOT'], '북런던 더비'],
  [['LIV', 'EVE'], '머지사이드 더비'],
  [['CHE', 'TOT'], '런던 더비'],
  [['ARS', 'CHE'], '런던 더비'],
  [['CHE', 'FUL'], '서런던 더비'],
  [['NEW', 'SUN'], '타인-위어 더비'],
  [['LEE', 'MUN'], '로즈 더비'],
  [['CRY', 'BHA'], 'M23 더비'],
]

export function derbyName(m) {
  const pair = [m.home.tla, m.away.tla].sort().join('-')
  return DERBIES.find(([teams]) => [...teams].sort().join('-') === pair)?.[1] ?? null
}
