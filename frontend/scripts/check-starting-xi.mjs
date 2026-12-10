// 팀 상세 시즌 주요 선발 피치 줄(src/lib/startingXi.js) 확인. 실행: npm run check:starting-xi
// 실데이터 표도 보려면 팀 상세·경기 라인업 응답 폴더를 넘긴다(teams/{id}.json, lineups/{matchId}.json):
//   node scripts/check-starting-xi.mjs ../data/starting-xi-real [--write]
// 운영 응답에 아직 usualX·usualY가 없으면 저장한 실제 라인업으로 같은 정의(UsualPosition)를 다시 계산해 넣는다.
// --write: 평소 자리를 채운 팀 상세 사본을 그 폴더의 teams-usual/{id}.json에 쓴다(화면 확인용)
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { rowsByLine } from '../src/lib/lineup.js'
import { startingXiRows } from '../src/lib/startingXi.js'

let pass = 0
const fails = []
function check(name, ok, detail = '') {
  if (ok) pass++
  else fails.push(`${name}${detail ? ` — ${detail}` : ''}`)
}

const LINES = ['GKP', 'DEF', 'MID', 'FWD']
const LINE_OF = { gkp: 'GKP', def: 'DEF', mid: 'MID', fwd: 'FWD' }
const ids = (row) => row.map((p) => p.id)
const lineOfRow = (row) => row[0]?.line
const shape = (rows) => rows.map((r) => r.length).join('/')

/** 줄 모양(줄 수·줄별 인원)과 포지션별 선수 집합이 rowsByLine과 같은지, 한 줄에 한 포지션만 있는지 */
function sameShape(name, players) {
  const base = rowsByLine(players)
  const rows = startingXiRows(players)
  check(`${name}: 줄 모양`, shape(rows) === shape(base), `${shape(base)} → ${shape(rows)}`)
  check(`${name}: 한 줄 한 포지션`, rows.every((r) => r.every((p) => p.line === r[0].line)))
  for (const line of LINES) {
    const a = base.filter((r) => lineOfRow(r) === line).flat().map((p) => p.id).sort((x, y) => x - y)
    const b = rows.filter((r) => lineOfRow(r) === line).flat().map((p) => p.id).sort((x, y) => x - y)
    check(`${name}: ${line} 선수 집합`, a.join(',') === b.join(','))
  }
  return { base, rows }
}

/** 시즌 주요 선발 선수 목록(TeamPage와 같은 모양: line, order = API 순서) */
function xi(spec) {
  const out = []
  for (const line of LINES) {
    (spec[line] ?? []).forEach((u, i) => out.push({ id: out.length + 1, line, order: i + 1, usualX: u?.[0] ?? null, usualY: u?.[1] ?? null, name: u?.[2] }))
  }
  return out
}

function rand(seed) {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return (s - 1) / 2147483646
  }
}

// 1. 합성 조합: 줄 모양이 항상 rowsByLine과 같다 (GKP 0~1 · DEF 0·3~5 · MID 0~6 · FWD 0~3 × usual 5가지)
const MODES = ['all', 'someNull', 'allNull', 'xNull', 'yNull']
let combos = 0
for (const g of [0, 1]) {
  for (const d of [0, 3, 4, 5]) {
    for (let m = 0; m <= 6; m++) {
      for (let f = 0; f <= 3; f++) {
        MODES.forEach((mode, mi) => {
          const r = rand(1 + g * 1000 + d * 100 + m * 10 + f + mi * 7919)
          const u = () => {
            const x = mode === 'allNull' || mode === 'xNull' || (mode === 'someNull' && r() < 0.3) ? null : Math.round(r() * 1000) / 1000
            const y = mode === 'allNull' || mode === 'yNull' || (mode === 'someNull' && r() < 0.3) ? null : Math.round(r() * 1000) / 1000
            return [x, y]
          }
          const players = xi({ GKP: Array.from({ length: g }, u), DEF: Array.from({ length: d }, u), MID: Array.from({ length: m }, u), FWD: Array.from({ length: f }, u) })
          if (!players.length) return
          const name = `${g}-${d}-${m}-${f} ${mode}`
          const { base, rows } = sameShape(name, players)
          combos++
          if (mode === 'allNull') {
            check(`${name}: 전부 null이면 rowsByLine 그대로`, JSON.stringify(rows.map(ids)) === JSON.stringify(base.map(ids)))
          }
          // 좌우: usualX가 모두 있는 줄은 usualX 오름차순
          rows.filter((row) => row.every((p) => p.usualX != null)).forEach((row) => {
            check(`${name}: 줄 안 usualX 순`, row.every((p, i) => i === 0 || row[i - 1].usualX <= p.usualX))
          })
          // MID 두 줄: 아래 줄 usualY(null은 나머지 평균) ≤ 위 줄
          const midRows = rows.filter((row) => lineOfRow(row) === 'MID')
          const mids = midRows.flat()
          const known = mids.filter((p) => p.usualY != null)
          if (midRows.length === 2 && known.length) {
            const fill = known.reduce((a, p) => a + p.usualY, 0) / known.length
            const y = (p) => p.usualY ?? fill
            check(`${name}: MID 아래 줄이 뒤쪽`, Math.max(...midRows[0].map(y)) <= Math.min(...midRows[1].map(y)) + 1e-12)
          }
        })
      }
    }
  }
}

// 2. 사례
const names = (row) => row.map((p) => p.name).join(' ')
const rowsOf = (spec) => startingXiRows(xi(spec))
{
  // usualY 순: 선발 수 순서(A B C D E)와 달리 뒤쪽 두 명(B·D)이 아래 줄
  const rows = rowsOf({ MID: [[0.5, 0.75, 'A'], [0.3, 0.5, 'B'], [0.8, 0.78, 'C'], [0.7, 0.52, 'D'], [0.2, 0.8, 'E']] })
  check('usualY 순: 아래 줄', names(rows[0]) === 'B D', names(rows[0]))
  check('usualY 순: 위 줄은 usualX 순', names(rows[1]) === 'E A C', names(rows[1]))
}
{
  // usualX 순 (DEF 한 줄)
  const rows = rowsOf({ DEF: [[0.6, 0.25, 'A'], [0.1, 0.25, 'B'], [0.9, 0.25, 'C'], [0.35, 0.25, 'D']] })
  check('usualX 순', names(rows[0]) === 'B D A C', names(rows[0]))
}
{
  // usualX null 끼워 넣기: 4명 중 3번째(i=2) null → (2+1)/5 = 0.6 자리. A .1, B .5, D .9 → A B C D
  const rows = rowsOf({ DEF: [[0.1, 0.25, 'A'], [0.5, 0.25, 'B'], [null, null, 'C'], [0.9, 0.25, 'D']] })
  check('usualX null 끼워 넣기', names(rows[0]) === 'A B C D', names(rows[0]))
  // 첫 번째(i=0) null → 0.2: B .5·C .7·D .9보다 왼쪽
  const rows2 = rowsOf({ DEF: [[null, null, 'A'], [0.5, 0.25, 'B'], [0.7, 0.25, 'C'], [0.9, 0.25, 'D']] })
  check('usualX null 끼워 넣기(맨 앞)', names(rows2[0]) === 'A B C D', names(rows2[0]))
}
{
  // usualY null: 나머지 MID 평균(.6)으로 본다. A .5, B null(.6), C .55, D .7, E .65 → 아래 줄 A C
  const rows = rowsOf({ MID: [[0.2, 0.5, 'A'], [0.4, null, 'B'], [0.6, 0.55, 'C'], [0.8, 0.7, 'D'], [0.5, 0.65, 'E']] })
  check('usualY null = 나머지 평균', names(rows[0]) === 'A C', names(rows[0]))
  // 동률이면 원래 순서: 평균 .6 → B(null)·C·E가 .6으로 같고 D(.5) 다음 한 자리는 앞 순서인 B. 줄 안은 usualX 순(B .4, D .8)
  const rows2 = rowsOf({ MID: [[0.2, 0.7, 'A'], [0.4, null, 'B'], [0.6, 0.6, 'C'], [0.8, 0.5, 'D'], [0.5, 0.6, 'E']] })
  check('usualY 동률은 원래 순서', names(rows2[0]) === 'B D', names(rows2[0]))
}
{
  // 전부 null: 지금 순서 그대로(앞 floor(n/2)명이 아래 줄)
  const rows = rowsOf({ MID: [[null, null, 'A'], [null, null, 'B'], [null, null, 'C'], [null, null, 'D'], [null, null, 'E'], [null, null, 'F']] })
  check('전부 null: 아래 줄', names(rows[0]) === 'A B C', names(rows[0]))
  check('전부 null: 위 줄', names(rows[1]) === 'D E F', names(rows[1]))
}
{
  // 아스널 회귀(12-11): 선발 수 순서 Gabriel·Calafiori·Konsa·White / Ødegaard·Rice·Guimarães·Saka·Trossard
  const rows = rowsOf({
    GKP: [[0.5, 0, 'Raya']],
    DEF: [[0.375, 0.25, 'Gabriel'], [0.125, 0.25, 'Calafiori'], [0.625, 0.25, 'Konsa'], [0.875, 0.25, 'White']],
    MID: [[0.5, 0.75, 'Ødegaard'], [0.25, 0.5, 'Rice'], [0.75, 0.5, 'Guimarães'], [0.833, 0.75, 'Saka'], [0.167, 0.75, 'Trossard']],
    FWD: [[0.5, 1, 'Gyökeres']],
  })
  check('아스널: 칼라피오리가 마갈량이스 왼쪽', names(rows[1]) === 'Calafiori Gabriel Konsa White', names(rows[1]))
  check('아스널: 기마랑이스 아래 줄', names(rows[2]) === 'Rice Guimarães', names(rows[2]))
  check('아스널: 외데고르 위 줄 가운데', names(rows[3]) === 'Trossard Ødegaard Saka', names(rows[3]))
}

console.log(`시즌 주요 선발 줄 확인: 합성 ${combos}조합, 통과 ${pass}, 실패 ${fails.length}`)
fails.slice(0, 30).forEach((f) => console.log(`  실패: ${f}`))

// 3. 실데이터 표 (선택)
const dir = process.argv[2]
const write = process.argv.includes('--write')
const round3 = (v) => Math.round(v * 1000) / 1000
const parseGrid = (g) => {
  const m = /^(\d+):(\d+)$/.exec(g ?? '')
  return m ? [Number(m[1]), Number(m[2])] : null
}

/** UsualPosition.spot과 같은 정의. 응답에는 apifootball_id가 없어 선수 id로만 찾는다 */
function spot(slots, playerId) {
  const mine = slots.filter((s) => s.id === playerId)
  if (mine.length !== 1) return null
  const at = parseGrid(mine[0].grid)
  if (!at) return null
  const layout = slots.map((s) => parseGrid(s.grid)).filter(Boolean)
  const last = Math.max(...layout.map((g) => g[0]))
  const width = layout.filter((g) => g[0] === at[0]).length
  return { x: (at[1] - 0.5) / Math.max(width, 1), y: last > 1 ? (at[0] - 1) / (last - 1) : 0 }
}

function usual(lineups, playerId) {
  const spots = lineups.map((slots) => spot(slots, playerId)).filter(Boolean)
  if (spots.length < 3) return { usualX: null, usualY: null, starts: spots.length }
  const avg = (k) => spots.reduce((a, s) => a + s[k], 0) / spots.length
  return { usualX: round3(avg('x')), usualY: round3(avg('y')), starts: spots.length }
}

if (dir) {
  const teamFiles = readdirSync(join(dir, 'teams')).filter((f) => /^\d+\.json$/.test(f))
  const lineupFiles = readdirSync(join(dir, 'lineups')).filter((f) => /^\d+\.json$/.test(f))
  const byTeam = new Map()
  let skipped = 0
  for (const f of lineupFiles) {
    const res = JSON.parse(readFileSync(join(dir, 'lineups', f), 'utf8'))
    for (const side of [res.home, res.away]) {
      if (!side?.team || side.kind !== 'actual') {
        skipped++
        continue
      }
      if (!byTeam.has(side.team.id)) byTeam.set(side.team.id, [])
      byTeam.get(side.team.id).push(side.players.map((p) => ({ id: p.id, grid: p.grid })))
    }
  }
  const nm = (p) => p.nameKo ?? p.webName
  const midRows = (rows) => rows.filter((r) => lineOfRow(r) === 'MID')
  const defRow = (rows) => rows.find((r) => lineOfRow(r) === 'DEF') ?? []
  const withY = (p) => `${nm(p)}${p.usualY == null ? '' : `(${p.usualY.toFixed(2)})`}`
  const out = []
  let changedShape = 0
  for (const f of teamFiles) {
    const res = JSON.parse(readFileSync(join(dir, 'teams', f), 'utf8'))
    const team = res.team
    const lineups = byTeam.get(team.id) ?? []
    const lines = Object.fromEntries(Object.entries(res.startingXI.lines).map(([k, list]) => [k, list.map((p) => {
      const { usualX, usualY } = p.usualX !== undefined ? p : usual(lineups, p.id)
      return { ...p, usualX, usualY }
    })]))
    const players = Object.entries(lines).flatMap(([k, list]) => list.map((p, i) => ({ ...p, line: LINE_OF[k], order: i + 1 })))
    const before = rowsByLine(players)
    const after = startingXiRows(players)
    const same = shape(before) === shape(after)
    if (!same) changedShape++
    const midText = (rows) => midRows(rows).map((r) => r.map(withY).join(' ')).join(' / ')
    // 표시: FPL MID인데 usualY < 0.3(DEF 줄 수준)이라 MID 아래 줄(한 줄이면 그 줄) 가장자리로 간 선수
    const deep = midRows(after)[0] ?? []
    const edge = deep.length ? [deep[0], deep[deep.length - 1]] : []
    const flagged = [...new Set(edge)].filter((p) => p.usualY != null && p.usualY < 0.3)
    out.push({ team, lineConfig: res.startingXI.lineConfig, matches: lineups.length, same, before, after, midText, flagged, lines })
    if (write) {
      mkdirSync(join(dir, 'teams-usual'), { recursive: true })
      writeFileSync(join(dir, 'teams-usual', f), JSON.stringify({ ...res, startingXI: { ...res.startingXI, lines } }))
    }
  }
  out.sort((a, b) => a.team.shortName.localeCompare(b.team.shortName))
  console.log(`\n실데이터: 팀 ${out.length}, 실제 라인업 ${lineupFiles.length}경기(팀 라인업 ${[...byTeam.values()].reduce((a, l) => a + l.length, 0)}개, actual 아님 ${skipped}), 줄 모양 바뀐 팀 ${changedShape}`)
  console.log('\n| 팀 | FPL 줄 구성 | MID 아래 줄 / 위 줄 (전 → 후) | DEF 왼→오 (전 → 후) | 표시 |')
  console.log('| --- | --- | --- | --- | --- |')
  for (const t of out) {
    const def = (rows) => defRow(rows).map(nm).join(' ')
    const flag = t.flagged.length ? `MID인데 수비 줄 높이: ${t.flagged.map(withY).join(', ')}` : ''
    console.log(`| ${t.team.nameKo} | ${t.lineConfig}${t.same ? '' : ' (줄 모양 바뀜!)'} | ${t.midText(t.before)} → ${t.midText(t.after)} | ${def(t.before)} → ${def(t.after)} | ${flag} |`)
  }
  const ars = out.find((t) => t.team.tla === 'ARS')
  if (ars) {
    console.log('\n아스널 평소 자리 (x 왼쪽 0, y 골키퍼 0):')
    Object.values(ars.lines).flat().forEach((p) => console.log(`  ${p.position} ${nm(p)} [${p.webName}] x=${p.usualX} y=${p.usualY}`))
  }
  if (changedShape) fails.push(`실데이터: 줄 모양 바뀐 팀 ${changedShape}`)
  if (!existsSync(join(dir, 'teams'))) fails.push('실데이터: teams 폴더 없음')
}

if (fails.length) process.exit(1)
