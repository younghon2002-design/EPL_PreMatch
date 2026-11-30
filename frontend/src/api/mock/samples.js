// mock 전용 '샘플' 값. 실제 데이터가 아직 없는 부분(결장, 예측 게임 참여자, 운영 기록, 뉴스 제목)을
// (선수·라인업 샘플은 players.js)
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

// 결장 샘플 (관리자 화면). 같은 선수가 mock/players.js의 FPL 상태(i·s·d)로도 들어 있다
export const ABSENCES = [
  { tla: 'ARS', n: 2, status: 'out', attShare: 0.18, dfnShare: 0, since: '2026-11-09', source: '[출처]' },
  { tla: 'NEW', n: 5, status: 'doubt', attShare: 0, dfnShare: 0.09, since: '2026-11-17', source: '[출처]' },
  { tla: 'LEE', n: 1, status: 'out', attShare: 0.21, dfnShare: 0, since: '2026-11-12', source: '[출처]' },
  { tla: 'CHE', n: 4, status: 'out', attShare: 0.12, dfnShare: 0, since: '2026-11-16', source: '[출처] 징계' },
]

/** 뉴스 샘플: 시안처럼 제목·요약은 자리 표시. 모양은 docs/api 뉴스 응답과 같다 */
export function newsSample(teamsByTla, now = Date.parse('2026-11-19T04:30:00Z')) {
  const SRC = ['bbc', 'sky', 'athletic']
  const ORIGIN = typeof location === 'undefined' ? 'http://localhost:5173' : location.origin
  const topics = [
    ['NEW', 'ARS', '이번 라운드 빅매치 뉴캐슬 vs 아스날', 25],
    ['MCI', null, '맨시티 관련', 60],
    ['CHE', null, '첼시 부상 소식 관련', 120],
    ['LIV', 'MUN', '리버풀 vs 맨유 프리뷰 관련', 180],
    ['TOT', null, '토트넘 관련', 300],
    ['NEW', null, '뉴캐슬 수비진 점검 관련', 340],
    [null, null, '프리미어리그 심판 판정 논란 관련(리그 전체 기사)', 480],
    ['ARS', null, '아스널 훈련 복귀 소식 관련', 420],
    ['ARS', null, '아스날 관련', 1060],
    ['LEE', null, '리즈 감독 인터뷰 관련', 1210],
    ['IPS', null, '입스위치 관련', 1485],
    ['BHA', null, '브라이턴 관련', 1700],
    ['AVL', 'SUN', '애스턴 빌라 vs 선덜랜드 프리뷰 관련', 1820],
    ['FUL', null, '풀럼 관련', 2300],
    ['COV', null, '코번트리 관련', 2700],
    ['EVE', null, '에버턴 관련', 2950],
    ['BOU', 'NOT', '본머스 vs 노팅엄 관련', 3200],
    ['ARS', null, '아스널 지난 경기 돌아보기 관련', 3400],
    ['ARS', null, '아스널 유스 출신 선수 인터뷰 관련', 3700],
  ]
  return topics.map(([a, b, about, mins], i) => ({
    id: `sample-${i + 1}`,
    source: SRC[i % 3],
    teams: [a && teamsByTla[a], b && teamsByTla[b]].filter(Boolean),
    title: `[Original headline ${i + 1}]`,
    titleKo: `[${i === 0 ? '주요 ' : ''}기사 제목 — ${about}]`,
    summaryKo: '[AI 요약 문구 한두 줄이 들어갑니다. 본문은 가져오지 않습니다.]',
    url: 'https://example.com/',
    // 11-27 V10: BBC는 폭 240px 작은 사진, Sky는 큰 사진, Athletic은 RSS에 사진이 없어 null (mock 사진은 public/img/mock의 가짜 그림)
    thumbnailUrl: SRC[i % 3] === 'athletic' ? null : `${ORIGIN}/img/mock/thumb-${SRC[i % 3] === 'bbc' ? 'small' : 'wide'}.svg`,
    clickCount: ((i * 37) % 23) * 11 + 5,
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
