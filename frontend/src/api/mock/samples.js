// mock 전용 '샘플' 값. 실제 데이터가 아직 없는 부분(선수 기록, 결장, 예측 게임 참여자, 운영 기록, 뉴스 제목)을
// 시안처럼 [ ] 자리 표시로 채운다. 확률·레이팅·시뮬레이션·모델 성적은 샘플이 아니라 모델로 계산한 값이다 (gen 스크립트)

// 같은 값이 매번 나오게 하는 간단한 난수
export function seeded(seed) {
  let s = seed % 2147483647
  if (s <= 0) s += 2147483646
  return () => {
    s = (s * 16807) % 2147483647
    return (s - 1) / 2147483646
  }
}

const POS = ['FW', 'MF', 'FW', 'MF', 'DF', 'DF', 'MF', 'GK']
const POS_KO = { FW: '공격수', MF: '미드필더', DF: '수비수', GK: '골키퍼' }

// 결장 샘플 (시안과 같은 경우: 아스날 선수 2 부상, 뉴캐슬 수비수 출전 의심, 리즈 공격수 결장)
export const ABSENCES = [
  { tla: 'ARS', n: 2, status: 'out', attShare: 0.18, dfnShare: 0, since: '2026-11-09', source: '[출처]' },
  { tla: 'NEW', n: 5, status: 'doubt', attShare: 0, dfnShare: 0.09, since: '2026-11-17', source: '[출처]' },
  { tla: 'LEE', n: 1, status: 'out', attShare: 0.21, dfnShare: 0, since: '2026-11-12', source: '[출처]' },
]

/** 팀별 주요 선수 8명 (이름은 자리 표시) */
export function squadFor(team, rating, matchesPlayed = 10) {
  const rnd = seeded(team.id * 7919)
  const teamXg = (rating?.att ?? 1.4) * matchesPlayed
  const raw = POS.map((p, i) => {
    const base = p === 'FW' ? 0.32 : p === 'MF' ? 0.18 : p === 'DF' ? 0.06 : 0.005
    return base * (0.7 + rnd() * 0.6) * (i < 2 ? 1.25 : 1)
  })
  const sum = raw.reduce((a, b) => a + b, 0)
  return POS.map((pos, i) => {
    const n = i + 1
    const share = raw[i] / sum
    const xg = Math.round(teamXg * share * 0.62 * 10) / 10
    const xa = Math.round(teamXg * share * 0.38 * 10) / 10
    const absence = ABSENCES.find((a) => a.tla === team.tla && a.n === n)
    const minutes = Math.round((pos === 'GK' ? 900 : 640 + rnd() * 260) * (matchesPlayed / 10))
    return {
      id: team.id * 100 + n,
      name: `[선수 ${n}]`,
      position: pos,
      positionKo: POS_KO[pos],
      number: null,
      status: absence?.status ?? 'available',
      attShare: Math.round(share * 100) / 100,
      dfnShare: absence?.dfnShare ?? 0,
      xg,
      xa,
      appearances: Math.min(matchesPlayed, Math.round(minutes / 85)),
      minutes,
      since: absence?.since ?? null,
    }
  })
}

/** 선수 경기별 기록 샘플 */
export function playerGames(player, teamMatches) {
  const rnd = seeded(player.id)
  return teamMatches.slice(-5).reverse().map((m) => {
    const min = Math.round(60 + rnd() * 30)
    const per = (player.xg / Math.max(player.appearances, 1)) * (0.5 + rnd())
    const aper = (player.xa / Math.max(player.appearances, 1)) * (0.5 + rnd())
    return { matchId: m.id, kickoffAt: m.kickoffAt, opponent: m.opponent, venue: m.venue, minutes: min,
      xg: Math.round(per * 10) / 10, xa: Math.round(aper * 10) / 10, shots: Math.round(per * 5 + rnd() * 2) }
  })
}

/** 예측 게임 참여자 샘플 */
export function leaderboardSample(modelPoints) {
  const rnd = seeded(20261119)
  const rows = []
  let pts = Math.round(modelPoints * 1.2)
  for (let i = 0; i < 40; i++) {
    rows.push({ name: `[닉네임 ${i + 1}]`, points: pts })
    pts -= Math.round(3 + rnd() * 18)
  }
  return rows
}

export const PARTICIPANTS = 1203

/** 뉴스 샘플: 시안처럼 제목·요약은 자리 표시. 모양은 docs/api 뉴스 응답과 같다 */
export function newsSample(teamsByTla, now = Date.parse('2026-11-19T04:30:00Z')) {
  const SRC = ['bbc', 'sky', 'athletic']
  const topics = [
    ['NEW', 'ARS', '이번 라운드 빅매치 뉴캐슬 vs 아스날', 25],
    ['MCI', null, '맨시티 관련', 60],
    ['CHE', null, '첼시 부상 소식 관련', 120],
    ['LIV', 'MUN', '리버풀 vs 맨유 프리뷰 관련', 180],
    ['TOT', null, '토트넘 관련', 300],
    ['ARS', null, '아스날 관련', 1060],
    ['LEE', null, '리즈 감독 인터뷰 관련', 1210],
    ['IPS', null, '입스위치 관련', 1485],
    ['BHA', null, '브라이턴 관련', 1700],
    ['AVL', 'SUN', '애스턴 빌라 vs 선덜랜드 프리뷰 관련', 1820],
    ['FUL', null, '풀럼 관련', 2300],
    ['COV', null, '코번트리 관련', 2700],
    ['EVE', null, '에버턴 관련', 2950],
    ['BOU', 'NOT', '본머스 vs 노팅엄 관련', 3200],
  ]
  return topics.map(([a, b, about, mins], i) => ({
    id: `sample-${i + 1}`,
    source: SRC[i % 3],
    teams: [teamsByTla[a], b && teamsByTla[b]].filter(Boolean),
    title: `[Original headline ${i + 1}]`,
    titleKo: `[${i === 0 ? '주요 ' : ''}기사 제목 — ${about}]`,
    summaryKo: '[AI 요약 문구 한두 줄이 들어가요. 본문은 가져오지 않아요.]',
    url: 'https://example.com/',
    publishedAt: new Date(now - mins * 60000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
  }))
}

export const ADMIN_RUNS = [
  { at: '2026-11-19T04:17:22Z', job: '피처 계산 · 예측', result: 'success', note: '29경기', seconds: 42 },
  { at: '2026-11-18T21:00:00Z', job: '경기 통계 수집', result: 'success', note: '0경기', seconds: 190 },
  { at: '2026-11-18T09:00:00Z', job: '피처 계산 · 예측', result: 'success', note: '', seconds: 40 },
  { at: '2026-11-17T09:10:00Z', job: '결장 반영 재예측', result: 'success', note: '2경기', seconds: 12 },
  { at: '2026-11-16T21:00:00Z', job: '경기 통계 수집', result: 'warning', note: '1경기 xG 누락 → 재시도 성공', seconds: 242 },
  { at: '2026-11-09T21:00:00Z', job: '시즌 시뮬레이션', result: 'success', note: '10,000회', seconds: 111 },
]

export const ADMIN_CHECKS = [
  { name: '팀 이름 매핑', result: 'pass' },
  { name: '시즌별 팀 20 · 경기 수', result: 'pass' },
  { name: '(날짜, 홈, 원정) 중복 없음', result: 'pass' },
  { name: '피처 NaN 없음', result: 'pass' },
  { name: '임시 xG 0건', result: 'pass' },
  { name: '누수 검사', result: 'pass' },
  { name: '확률 0~1, 합 1', result: 'pass' },
  { name: '결장 정보 확인', result: 'warning', note: '2팀 미확인' },
]
