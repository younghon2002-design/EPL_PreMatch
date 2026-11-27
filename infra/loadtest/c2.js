// C2(예측 게임) 쓰기: 라인업을 보고 들어온 사용자 일부가 이번 라운드 주요 매치를 예측한다 (C2_RATE, 기본 0)
//
// C2는 쿠키 토큰(epl_game) 방식이라 어느 서버로 가도 이어진다(무상태, 세션은 DB). ALB 고정 세션(sticky)이 필요 없다.
//
// 프로필 풀: setup()이 'k6-<실행 3자>-<번호>' 프로필을 C2_PROFILES개(시연 20, smoke 3) 만든다. 요청 헤더 X-Load-Test: k6이 있을
//   때만 서버가 k6- 닉네임을 받고 load_test로 표시한다 → 랭킹·참여자 수에서 빠지고, 실제 사용자는 k6- 닉네임을 못 만들어 정리 때
//   지워질 일이 없다. 프로필 만들기는 IP당 분당 30번(서버마다)이라 풀을 작게 두고 VU들이 나눠 쓴다(같은 토큰 동시 저장 = 동시성 장면).
// 예측: GET /api/game → 킥오프가 10분 넘게 남은 열린 주요 매치 하나에 50P(5경기 모두 해도 250P라 포인트 부족이 없다). 결과는 무작위.
//   409(마감 직전 등)는 예상 응답으로 센다. 열린 경기가 없으면 제출하지 않는다(c2_no_open_match).
// teardown(): 풀마다 잔액 ≥ 0, 잔액 + 진행 중 = 1000(시작 보상만 있고 정산·출석이 없었다면)인지 확인하고(어긋나면 실패 대신 출력)
//   DELETE /api/profile로 지운다. 끊겨서 남으면 runbook 11절의 psql 정리.
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { Counter } from 'k6/metrics';

export const c2Ready = true;

const COOKIE = 'epl_game';
const START_POINTS = 1000;
const STAKE = 50;
const MIN_LEAD_MS = 10 * 60 * 1000;
const OPEN = ['SCHEDULED', 'TIMED'];
const KEY = { HOME: 'home', DRAW: 'draw', AWAY: 'away' };
const JSON_HEADERS = { 'Content-Type': 'application/json' };

const noOpenMatch = new Counter('c2_no_open_match');

// 요청마다 빈 쿠키 저장소: VU 저장소에 남은 다른 프로필의 쿠키가 같이 가지 않게 한다(서버는 프로필을 새로 만들면 그 브라우저의
// 이전 세션을 끝낸다)
function withToken(token, name, extra = {}) {
  return { cookies: { [COOKIE]: token }, jar: new http.CookieJar(), tags: { name }, ...extra };
}

/** setup에서: 부하 테스트 프로필 풀 → {tokens, nicknames} */
export function setupC2(base, count) {
  const run = (Date.now() % 46656).toString(36).padStart(3, '0'); // 실행마다 다른 3자 (36^3)
  const tokens = [];
  const nicknames = [];
  for (let i = 1; i <= count; i++) {
    const nickname = `k6-${run}-${i}`;
    const body = JSON.stringify({ nickname, teamId: null, agreements: { age: true, terms: true, alerts: false } });
    let res;
    for (let attempt = 0; attempt < 40; attempt++) {
      res = http.post(`${base}/api/profile`, body, {
        jar: new http.CookieJar(),
        headers: { ...JSON_HEADERS, 'X-Load-Test': 'k6' },
        tags: { name: 'c2 setup profile' },
        responseCallback: http.expectedStatuses(200, 429),
      });
      if (res.status !== 429) break;
      sleep(2); // IP당 분당 30번: 다음 창까지 기다린다
    }
    const cookie = res.cookies[COOKIE] && res.cookies[COOKIE][0];
    if (res.status !== 200 || !cookie) fail(`POST /api/profile ${nickname} returned ${res.status}`);
    tokens.push(cookie.value);
    nicknames.push(nickname);
  }
  console.log(`c2: ${count} load-test profiles k6-${run}-1..${count}`);
  return { tokens, nicknames };
}

/** 이 VU가 쓸 토큰 (풀을 VU 번호로 나눠 쓴다) */
export function joinGame(base, data) {
  if (!data.c2 || data.c2.tokens.length === 0) fail(`no C2 profile pool for ${base}`);
  return data.c2.tokens[(__VU - 1) % data.c2.tokens.length];
}

/** 열린 주요 매치 하나에 50P 예측. 화면의 경기(matchId)가 열려 있으면 그 경기 */
export function submitPrediction(base, token, matchId) {
  const game = http.get(`${base}/api/game`, withToken(token, 'c2 game'));
  check(game, { 'c2 game 200': (r) => r.status === 200 });
  if (game.status !== 200) return;
  const now = Date.now();
  const open = (game.json('round.matches') || []).filter(
    (m) => OPEN.includes(m.status) && Date.parse(m.kickoffAt) - now > MIN_LEAD_MS && m.multiplier,
  );
  if (open.length === 0) {
    noOpenMatch.add(1);
    return;
  }
  const match = open.find((m) => m.id === matchId) || open[Math.floor(Math.random() * open.length)];
  const choices = Object.keys(KEY).filter((c) => match.multiplier[KEY[c]]);
  const choice = choices[Math.floor(Math.random() * choices.length)];
  const res = http.put(
    `${base}/api/game/picks`,
    JSON.stringify({ picks: { [match.id]: { choice, stake: STAKE } } }),
    withToken(token, 'c2 picks', { headers: JSON_HEADERS, responseCallback: http.expectedStatuses(200, 409) }),
  );
  check(res, { 'c2 picks 200 or 409': (r) => r.status === 200 || r.status === 409 });
}

/** teardown에서: 풀마다 포인트가 맞는지 보고 지운다 */
export function teardownC2(base, pool) {
  let consistent = 0;
  let deleted = 0;
  pool.tokens.forEach((token, i) => {
    const wallet = http.get(`${base}/api/me/wallet`, withToken(token, 'c2 teardown wallet'));
    if (wallet.status === 200) {
      const balance = wallet.json('balance');
      const inPlay = wallet.json('inPlay');
      const ok = balance >= 0 && balance + inPlay === START_POINTS;
      check(wallet, { 'c2 wallet consistent': () => ok });
      if (ok) consistent += 1;
      else console.warn(`c2: ${pool.nicknames[i]} balance ${balance} + inPlay ${inPlay} != ${START_POINTS} (settled or refilled?)`);
    }
    const del = http.del(`${base}/api/profile`, null, withToken(token, 'c2 teardown delete'));
    check(del, { 'c2 profile deleted': (r) => r.status === 200 });
    if (del.status === 200) deleted += 1;
  });
  console.log(`c2: wallets consistent ${consistent}/${pool.tokens.length}, profiles deleted ${deleted}/${pool.tokens.length}`);
}
