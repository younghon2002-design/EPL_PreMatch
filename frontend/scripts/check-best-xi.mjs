// 베스트 11 피치 배치(src/lib/bestXi.js) 확인. 실행: npm run check:best-xi
// 실데이터 표도 보려면 라운드 응답 JSON(round-{n}.json) 폴더를 넘긴다: node scripts/check-best-xi.mjs ../data/best-xi-real
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { GK_TOP, FRONT_TOP, LONE_MID_X_MAX, LONE_MID_X_MIN, MID_SPLIT_GAP, layoutXi, splitMid } from '../src/lib/bestXi.js'

let pass = 0
const fails = []
function check(name, ok, detail = '') {
  if (ok) pass++
  else fails.push(`${name}${detail ? ` — ${detail}` : ''}`)
}
const near = (a, b) => Math.abs(a - b) < 1e-9

// FPL /dream-team/에서 나올 수 있는 포메이션 (DEF 3~5, MID 2~5, FWD 1~3, 합 10)
const FORMATIONS = ['3-4-3', '3-5-2', '4-3-3', '4-4-2', '4-5-1', '5-2-3', '5-3-2', '5-4-1']
const DEEP_Y = 0.45
const AM_Y = 0.75

/** 합성 베스트 11 (slot 순). mid: MID마다 {x, y}, 나머지 줄은 opts로 x를 정한다 */
function xi(formation, { mid, x = (line, i, n) => (i + 1) / (n + 1) } = {}) {
  const [d, m, f] = formation.split('-').map(Number)
  const out = []
  const add = (position, n, y, xs) => {
    for (let i = 0; i < n; i++) {
      out.push({ slot: out.length + 1, position, usualX: xs ? xs[i].x : x(position, i, n), usualY: xs ? xs[i].y : y })
    }
  }
  add('GKP', 1, 0)
  add('DEF', d, 0.25)
  add('MID', m, AM_Y, mid)
  add('FWD', f, 1)
  return out
}

/** 공통 확인: 11명 모두 자리, 줄마다 같은 높이·(k+1)/(n+1)·usualX 순, 줄 높이 고르게, FPL 인원 그대로 */
function checkLayout(name, players) {
  const { players: placed, formation } = layoutXi(players)
  check(`${name}: 11명`, placed.length === 11 && placed.every((p) => p.left > 0 && p.left < 1 && p.top > 0 && p.top < 1))
  const tops = [...new Set(placed.map((p) => p.top.toFixed(9)))].map(Number).sort((a, b) => b - a)
  const rows = tops.map((t) => placed.filter((p) => near(p.top, t)))
  check(`${name}: 줄 수 = 표시 포메이션 + GK`, rows.length === formation.split('-').length + 1, `${rows.length}줄 ${formation}`)
  check(`${name}: GK 줄 높이`, near(tops[0], GK_TOP) && rows[0].length === 1 && rows[0][0].position === 'GKP')
  check(`${name}: 맨 앞 줄 높이`, near(tops[tops.length - 1], FRONT_TOP))
  const step = tops.slice(1).map((t, i) => tops[i] - t)
  check(`${name}: 줄 간격 고르게`, step.every((s) => near(s, step[0])), step.map((s) => s.toFixed(3)).join(','))
  rows.forEach((row, r) => {
    const n = row.length
    const lefts = row.map((p) => p.left).sort((a, b) => a - b)
    check(`${name}: ${r}번 줄 좌우 고르게`, lefts.every((l, k) => near(l, (k + 1) / (n + 1))), lefts.map((l) => l.toFixed(3)).join(','))
    const byLeft = [...row].sort((a, b) => a.left - b.left)
    const known = byLeft.filter((p) => p.usualX != null).map((p) => p.usualX)
    check(`${name}: ${r}번 줄 usualX 순`, known.every((v, k) => k === 0 || known[k - 1] <= v), known.join(','))
    check(`${name}: ${r}번 줄 한 포지션`, new Set(row.map((p) => p.position)).size === 1)
  })
  const fpl = ['DEF', 'MID', 'FWD'].map((pos) => placed.filter((p) => p.position === pos).length).join('-')
  const shown = formation.split('-').map(Number)
  const [d, m, f] = fpl.split('-').map(Number)
  check(`${name}: FPL 인원 그대로`, shown[0] === d && shown[shown.length - 1] === f && shown.slice(1, -1).reduce((a, b) => a + b, 0) === m,
    `${fpl} → ${formation}`)
  return formation
}

const expectFormation = (name, players, want) => {
  const got = checkLayout(name, players)
  check(`${name}: 표시 포메이션 ${want}`, got === want, `실제 ${got}`)
}

// 1. 포메이션 8가지 × (MID 한 줄 / 두 줄 / 같은 쪽 몰림 / null 섞임 / 전부 null)
const jitter = [0, 0.03, -0.02, 0.01, -0.03]
for (const f of FORMATIONS) {
  const [d, m, fw] = f.split('-').map(Number)
  // 한 줄: MID usualY가 0.75 ± 0.03 (가장 큰 간격 < 0.12)
  expectFormation(`${f} 한 줄`, xi(f, { mid: jitter.slice(0, m).map((j, i) => ({ x: (i + 1) / (m + 1), y: AM_Y + j })) }), f)
  // 두 줄: 앞 절반(내림)은 수비형 0.45, 나머지는 공격형 0.75. MID 2명이면 나누지 않는다
  const deep = Math.floor(m / 2)
  const twoWant = m <= 2 ? f : `${d}-${deep}-${m - deep}-${fw}`
  expectFormation(`${f} 두 줄`, xi(f, { mid: Array.from({ length: m }, (_, i) => ({ x: (i + 1) / (m + 1), y: i < deep ? DEEP_Y : AM_Y })) }), twoWant)
  // 같은 쪽 몰림: 모든 usualX가 0.05~0.3 (평균 자리가 왼쪽) → 그래도 줄 안 고르게, 순서만 usualX
  const left = (line, i) => 0.05 + i * 0.05
  const same = xi(f, { x: left, mid: Array.from({ length: m }, (_, i) => ({ x: 0.3 - i * 0.05, y: AM_Y })) })
  const sameName = `${f} 같은 쪽 몰림`
  expectFormation(sameName, same, f)
  const placedSame = layoutXi(same).players
  ;['DEF', 'MID', 'FWD'].forEach((pos) => {
    const ls = placedSame.filter((p) => p.position === pos).map((p) => p.left)
    check(`${sameName}: ${pos} 가운데 정렬`, near(ls.reduce((a, b) => a + b, 0) / ls.length, 0.5))
  })
  // MID는 usualX가 slot 순과 반대 → 왼쪽부터 slot 큰 순
  const midOrder = placedSame.filter((p) => p.position === 'MID').sort((a, b) => a.left - b.left).map((p) => p.slot)
  check(`${sameName}: MID usualX 순(slot 역순)`, midOrder.every((s, k) => k === 0 || midOrder[k - 1] > s), midOrder.join(','))
  // null 섞임: MID usualY [0.40, null, 0.75, ...], 줄마다 둘째 선수 usualX null
  // 따로 서는 수비형(0번)은 가운데(0.5)라 측면 규칙에 걸리지 않는다
  const mixMid = Array.from({ length: m }, (_, i) => ({ x: i === 1 ? null : i === 0 ? 0.5 : (i + 1) / (m + 1), y: i === 0 ? 0.4 : i === 1 ? null : AM_Y }))
  const mixWant = { 2: f, 3: `${d}-1-2-${fw}`, 4: `${d}-1-3-${fw}`, 5: `${d}-1-4-${fw}` }[m]
  expectFormation(`${f} null 섞임`, xi(f, { x: (line, i, n) => (i === 1 ? null : (i + 1) / (n + 1)), mid: mixMid }), mixWant)
  // 전부 null: FPL 포메이션 그대로, 줄 안은 slot 순
  const allNull = xi(f, { x: () => null, mid: Array.from({ length: m }, () => ({ x: null, y: null })) }).map((p) => ({ ...p, usualY: null }))
  expectFormation(`${f} 전부 null`, allNull, f)
  const slotOrder = layoutXi(allNull).players.filter((p) => p.position === 'DEF').sort((a, b) => a.left - b.left).map((p) => p.slot)
  check(`${f} 전부 null: DEF slot 순`, slotOrder.every((s, k) => k === 0 || slotOrder[k - 1] < s), slotOrder.join(','))
}

// 2. 고정 기대값 (usualY 합성값): FPL → 표시. usualX는 같은 usualY끼리 고르게 (혼자인 선수는 가운데 0.5)
const ys = (...v) => v.map((y, i) => {
  const group = v.map((w, j) => [w, j]).filter(([w]) => w === y)
  return { x: (group.findIndex(([, j]) => j === i) + 1) / (group.length + 1), y }
})
const FIXED = [
  ['4-5-1', ys(0.4, 0.42, 0.75, 0.75, 0.78), '4-2-3-1'],
  ['4-5-1', ys(0.4, 0.75, 0.75, 0.75, 0.75), '4-1-4-1'],
  ['4-5-1', ys(0.4, 0.4, 0.42, 0.75, 0.78), '4-3-2-1'],
  ['4-4-2', ys(0.4, 0.42, 0.75, 0.75), '4-2-2-2'],
  ['4-4-2', ys(0.4, 0.42, 0.45, 0.8), '4-3-1-2'],
  ['4-3-3', ys(0.4, 0.75, 0.75), '4-1-2-3'],
  ['4-3-3', ys(0.4, 0.42, 0.75), '4-2-1-3'],
  ['3-5-2', ys(0.5, 0.5, 0.5, 0.5, 0.8), '3-4-1-2'],
  ['5-2-3', ys(0.4, 0.75), '5-2-3'],
]
FIXED.forEach(([f, mid, want], i) => expectFormation(`고정 ${i + 1} ${f}`, xi(f, { mid }), want))

// 3. 경계: 간격이 딱 MID_SPLIT_GAP이면 나누고, 조금 작으면 안 나눈다. 수비형 줄이 아래(GK 쪽)
const m = (...v) => v.map((y, i) => ({ slot: i + 1, position: 'MID', usualX: 0.5, usualY: y }))
check('경계: 간격 = MID_SPLIT_GAP → 나눔', splitMid(m(0.5, 0.5 + MID_SPLIT_GAP, 0.5 + MID_SPLIT_GAP)).length === 2)
check('경계: 간격 < MID_SPLIT_GAP → 한 줄', splitMid(m(0.5, 0.5 + MID_SPLIT_GAP - 0.001, 0.5 + MID_SPLIT_GAP)).length === 1)
check('경계: 같은 간격 둘 → 인원 고른 쪽', splitMid(m(0.2, 0.4, 0.6, 0.6, 0.8)).map((r) => r.length).join('-') === '2-3')
check('경계: 수비형이 먼저(usualY 작은 쪽)', splitMid(m(0.8, 0.8, 0.4)).map((r) => r.map((p) => p.slot).join(',')).join('|') === '3|1,2')
const split = layoutXi(xi('4-3-3', { mid: ys(0.75, 0.4, 0.75) })).players
const dmTop = split.find((p) => p.slot === 7).top
check('경계: 수비형 줄이 공격형 줄보다 아래', dmTop > split.find((p) => p.slot === 6).top)

// 4. 혼자 떨어진 측면 MID는 나누지 않는다 (LONE_MID_X_MIN·MAX, 경계값은 나눈다)
const mx = (...v) => v.map(([x, y], i) => ({ slot: i + 1, position: 'MID', usualX: x, usualY: y }))
const shape = (mids) => splitMid(mids).map((r) => r.length).join('-')
const LONE = [
  ['수비형 1명 왼쪽 0.163 (11R Lewis-Potter)', mx([0.163, 0.348], [0.25, 0.857], [0.5, 0.75], [null, null], [null, null]), '5'],
  ['수비형 1명 0.249', mx([0.249, 0.4], [0.3, 0.75], [0.7, 0.75]), '3'],
  ['수비형 1명 = LONE_MID_X_MIN', mx([LONE_MID_X_MIN, 0.4], [0.3, 0.75], [0.7, 0.75]), '1-2'],
  ['수비형 1명 = LONE_MID_X_MAX (4R Groß)', mx([LONE_MID_X_MAX, 0.5], [0.167, 0.75], [0.875, 0.667]), '1-2'],
  ['수비형 1명 0.751', mx([0.751, 0.5], [0.167, 0.75], [0.875, 0.667]), '3'],
  ['수비형 1명 가운데 0.407 (13R Enzo)', mx([0.167, 0.75], [0.407, 0.574], [0.5, 0.75], [0.542, 0.75], [0.769, 0.806]), '1-4'],
  ['수비형 1명 usualX null', mx([null, 0.4], [0.3, 0.75], [0.7, 0.75], [0.5, 0.75]), '1-3'],
  ['공격형 1명 오른쪽 0.8', mx([0.3, 0.45], [0.5, 0.45], [0.7, 0.45], [0.8, 0.8]), '4'],
  ['공격형 1명 가운데 0.5', mx([0.3, 0.45], [0.5, 0.45], [0.7, 0.45], [0.5, 0.8]), '3-1'],
  ['두 명씩이면 측면이어도 나눔', mx([0.1, 0.4], [0.9, 0.4], [0.3, 0.75], [0.7, 0.75]), '2-2'],
]
LONE.forEach(([name, mids, want]) => check(`측면 규칙: ${name} → ${want}`, shape(mids) === want, `실제 ${shape(mids)}`))
expectFormation('측면 규칙: 3-5-2 (11R 모양)', xi('3-5-2', { mid: [{ x: 0.163, y: 0.348 }, { x: 0.25, y: 0.857 }, { x: 0.5, y: 0.75 }, { x: null, y: null }, { x: null, y: null }] }), '3-5-2')

console.log(`배치 확인: 통과 ${pass}, 실패 ${fails.length}`)
fails.forEach((f) => console.log(`  실패: ${f}`))

// 5. 실데이터 표 (선택)
const dir = process.argv[2]
if (dir) {
  const files = readdirSync(dir).filter((f) => /^round-\d+\.json$/.test(f)).sort((a, b) => parseInt(a.slice(6), 10) - parseInt(b.slice(6), 10))
  console.log('\n| 라운드 | FPL 포메이션 | 표시 포메이션 | MID 가장 큰 간격 | 평점 null 수(선수 이름) |')
  console.log('| --- | --- | --- | --- | --- |')
  for (const file of files) {
    const r = JSON.parse(readFileSync(join(dir, file), 'utf8'))
    const mids = r.players.filter((p) => p.position === 'MID')
    const known = mids.filter((p) => p.usualY != null).map((p) => p.usualY)
    let gap = '—'
    if (known.length) {
      const avg = known.reduce((a, b) => a + b, 0) / known.length
      const sorted = mids.map((p) => p.usualY ?? avg).sort((a, b) => a - b)
      gap = Math.max(...sorted.slice(1).map((y, i) => y - sorted[i])).toFixed(3)
      if (known.length < mids.length) gap += ` (null ${mids.length - known.length}명 평균)`
    } else gap += ' (usualY 전부 null)'
    const nulls = r.players.filter((p) => p.rating == null).map((p) => p.webName)
    console.log(`| ${r.round}R | ${r.formation} | ${layoutXi(r.players).formation} | ${gap} | ${nulls.length}${nulls.length ? ` (${nulls.join(', ')})` : ''} |`)
  }
}

if (fails.length) process.exit(1)
