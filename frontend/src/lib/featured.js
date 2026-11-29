// 홈 주요 매치 선정: 이번 라운드(아직 안 끝난 첫 라운드)의 남은 경기 중 두 팀 Elo 합이 큰 5경기
// Elo는 표시용 예측의 features.eloHome·eloAway (모델이 경기 전 기준으로 계산한 값)
// 모델마다 Elo 척도가 달라서(서비스 모델 K=20, 기준선 Elo K=30) 같은 modelVersion끼리만 비교한다
import { isFinished, isVoid } from './rounds.js'

export const FEATURED_COUNT = 5
/** 비교 기준으로 먼저 고르는 모델. 이 모델 예측이 없으면 라운드에서 가장 많은 모델 */
export const PREFERRED_MODEL = 'xg-poisson-v1'

export const eloSum = (m) => (m.prediction?.features?.eloHome ?? 0) + (m.prediction?.features?.eloAway ?? 0)

/** 고른 경기 중 Elo 합으로 고른 수 (나머지는 킥오프 순) */
export const rankedByElo = (matches) => matches.filter((m) => m.prediction?.features?.eloHome && m.prediction?.features?.eloAway).length

export function pickFeatured(round, count = FEATURED_COUNT) {
  if (!round) return []
  const open = round.matches.filter((m) => !isFinished(m) && !isVoid(m))
  const rated = open.filter((m) => m.prediction?.features?.eloHome && m.prediction?.features?.eloAway)
  const counts = {}
  for (const m of rated) counts[m.prediction.modelVersion] = (counts[m.prediction.modelVersion] ?? 0) + 1
  const version = counts[PREFERRED_MODEL] ? PREFERRED_MODEL : Object.keys(counts).sort((a, b) => counts[b] - counts[a])[0]
  const byKickoff = (a, b) => a.kickoffAt.localeCompare(b.kickoffAt)
  const ranked = rated.filter((m) => m.prediction.modelVersion === version).sort((a, b) => eloSum(b) - eloSum(a) || byKickoff(a, b))
  // 같은 모델 경기가 모자라거나 Elo 값이 없으면 남은 경기를 킥오프 순으로 채운다 (다른 모델 Elo와 섞어 순위를 매기지 않음)
  const rest = open.filter((m) => !ranked.includes(m)).sort(byKickoff)
  return [...ranked, ...rest].slice(0, count)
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
