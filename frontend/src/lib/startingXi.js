// 팀 상세 '시즌 주요 선발' 피치 줄 (pages/TeamPage.jsx). 순수 함수만 둔다 (12-11)
// - 줄 모양(줄 수·줄별 인원)은 rowsByLine 그대로: 포메이션을 추측하거나 바꾸지 않는다
// - 바꾸는 것은 누가 어느 줄·어느 좌우에 서는지만: usualX·usualY(이번 시즌 그 팀 실제 선발 grid 평균, 0~1, null 가능)
import { rowsByLine } from './lineup.js'
import { orderRow } from './bestXi.js'

const mean = (xs) => xs.reduce((a, x) => a + x, 0) / xs.length

/**
 * MID(원래 순서) → [아래 줄, 위 줄]. 아래 줄 인원(deep)은 rowsByLine이 정한 값 그대로이고, usualY가 낮은(뒤쪽) 선수부터 채운다.
 * usualY null은 나머지 MID의 평균으로 보고, 같으면 원래 순서. 전부 null이면 원래 순서대로 자른다. 두 줄 안은 원래 순서를 유지한다
 */
export function splitMidByUsualY(mids, deep) {
  const known = mids.filter((p) => p.usualY != null)
  if (!known.length) return [mids.slice(0, deep), mids.slice(deep)]
  const fill = mean(known.map((p) => p.usualY))
  const back = new Set(mids.map((p, i) => ({ p, i, y: p.usualY ?? fill }))
    .sort((a, b) => a.y - b.y || a.i - b.i)
    .slice(0, deep)
    .map((w) => w.p))
  return [mids.filter((p) => back.has(p)), mids.filter((p) => !back.has(p))]
}

/** 한 줄 → 왼쪽부터. usualX 순, null은 orderRow(lib/bestXi.js)의 끼워 넣기 규칙 */
const leftToRight = (row) => orderRow(row).map((w) => w.p)

/**
 * 시즌 주요 선발 선수(줄 line·순서 order) → 피치 줄 [[선수, ...], ...] (GK 줄부터, 줄 안은 왼쪽부터).
 * 줄 수와 줄별 인원은 rowsByLine(players, lineOf)과 항상 같다(MID 5명 이상이면 아래 줄 floor(n/2)명)
 */
export function startingXiRows(players, lineOf = (p) => p.line) {
  const base = rowsByLine(players, lineOf)
  const rows = []
  for (let r = 0; r < base.length; r++) {
    const row = base[r]
    const next = base[r + 1]
    if (next && lineOf(row[0]) === 'MID' && lineOf(next[0]) === 'MID') {
      splitMidByUsualY([...row, ...next], row.length).forEach((part) => rows.push(leftToRight(part)))
      r++
      continue
    }
    rows.push(leftToRight(row))
  }
  return rows
}
