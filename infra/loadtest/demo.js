// 8-b 시연 부하: '킥오프 35분 전 공식 라인업 공개 → 접속 폭주' (infra/runbook.md '시연')
//
//   k6 run -e BASE_URL=http://<ALB 주소> -e PROFILE=demo infra/loadtest/demo.js
//   k6 run -e BASE_URL=http://<ALB 주소> -e PROFILE=demo --summary-export data/loadtest/<이름>.json infra/loadtest/demo.js
//   k6 run -e BASE_URL=http://localhost:8080 -e PROFILE=smoke infra/loadtest/demo.js      (사용자 1명, 생각 시간 0)
//   k6 run -e BASE_URL=http://localhost:8080 -e PROFILE=smoke -e C2_RATE=1 infra/loadtest/demo.js   (C2 예측 제출까지)
//
// 환경변수: BASE_URL(필수) · PROFILE demo|smoke · PEAK 폭주 때 초당 새 사용자(기본 4) · HOLD 폭주 유지 분(기본 14)
//           MATCH_ID 볼 경기(기본: 가장 가까운 예정 경기, 없으면 가장 최근 경기) · C2_RATE 예측 제출 비율(기본 0, c2.js)
//           C2_PROFILES C2 부하 테스트 프로필 수(기본 demo 20, smoke 3. setup이 만들고 teardown이 지운다)
//
// 사용자 한 명 = 요청 약 7번, 약 75초 머문다(flows.js). 동시 사용자 = 도착률 × 75초 → PEAK 4면 약 300명, 약 28 RPS.
// 확장 기준은 대상당 요청 600/분(alb.yaml)이라 평소(0.5명/초 ≈ 3.5 RPS)는 1대, 폭주 때 3대가 된다.
// 실행기 ramping-arrival-rate: 서버가 느려져도 도착률이 그대로라 확장 시점이 예측된다.
// 읽기만 부른다(8-b). 투표 POST는 넣지 않는다. 쓰기(C2 예측 제출)는 C2_RATE로 켠다(c2.js, 예: 시연 -e C2_RATE=0.2).
import { fail } from 'k6';
import http from 'k6/http';
import { lineupRush } from './flows.js';
import { c2Ready, setupC2, teardownC2 } from './c2.js';

const BASE_URL = (__ENV.BASE_URL || '').replace(/\/+$/, '');
const PROFILE = __ENV.PROFILE || 'demo';
const PEAK = Number(__ENV.PEAK || 4);
const HOLD = Number(__ENV.HOLD || 14);
const C2_RATE = Number(__ENV.C2_RATE || 0);
const C2_PROFILES = Number(__ENV.C2_PROFILES || (PROFILE === 'smoke' ? 3 : 20));

const scenarios = {
  demo: {
    executor: 'ramping-arrival-rate',
    timeUnit: '1m',          // 분당 새 사용자 (0.5명/초 = 30명/분)
    startRate: 30,
    preAllocatedVUs: 350,
    maxVUs: 450,
    stages: [
      { duration: '2m', target: 30 },                 // 평소
      { duration: '1m', target: PEAK * 60 },          // 라인업 공개 → 폭주
      { duration: `${HOLD}m`, target: PEAK * 60 },    // 유지 (scale-out, 강제 종료, self-healing)
      { duration: '1m', target: 0 },                  // 부하 끝 → scale-in은 그 뒤 약 15분
    ],
  },
  smoke: { executor: 'per-vu-iterations', vus: 1, iterations: 1 },
};
if (!scenarios[PROFILE]) {
  throw new Error(`PROFILE must be demo or smoke, not ${PROFILE}`);
}

export const options = {
  scenarios: { lineup_rush: scenarios[PROFILE] },
  // 표시용 기준 (넘어도 멈추지 않는다)
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'max'],
};

function kstDate(offsetDays) {
  return new Date(Date.now() + 9 * 3600 * 1000 + offsetDays * 86400 * 1000).toISOString().slice(0, 10);
}

export function setup() {
  if (!BASE_URL) fail('BASE_URL is required (session-start.ps1 -Web asg prints the ALB address)');
  if (C2_RATE > 0 && !c2Ready) fail('C2_RATE > 0 but infra/loadtest/c2.js is not filled in yet');
  const from = kstDate(-7);
  const to = kstDate(7);
  const c2 = C2_RATE > 0 ? setupC2(BASE_URL, C2_PROFILES) : null;
  if (__ENV.MATCH_ID) return { matchId: Number(__ENV.MATCH_ID), from, to, c2 };

  const res = http.get(`${BASE_URL}/api/matches?from=${from}&to=${to}`, { tags: { name: 'setup matches' } });
  if (res.status !== 200) fail(`GET /api/matches returned ${res.status}`);
  const items = res.json('items') || [];
  if (items.length === 0) fail(`no matches between ${from} and ${to} (KST); pass -e MATCH_ID=<id>`);
  const now = Date.now();
  const next = items.find((m) => Date.parse(m.kickoffAt) >= now);   // 목록은 킥오프 오름차순
  const match = next || items[items.length - 1];
  console.log(`match ${match.id} kickoff ${match.kickoffAt} (${match.status}); ${PROFILE}, peak ${PEAK}/s for ${HOLD} min`);
  return { matchId: match.id, from, to, c2 };
}

export default function (data) {
  lineupRush(BASE_URL, data, { think: PROFILE !== 'smoke', c2Rate: C2_RATE });
}

// C2 프로필 풀: 포인트가 맞는지 확인하고 지운다 (부하 데이터를 남기지 않는다)
export function teardown(data) {
  if (data && data.c2) teardownC2(BASE_URL, data.c2);
}
