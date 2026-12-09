// 베스트 11 화면 계산 (pages/BestXiPage.jsx). 순수 함수만 둔다

/** 주소의 ?round → 보여 줄 라운드. 1..최신 라운드 안의 정수가 아니면(없음·'99'·'abc') 최신 라운드 (그 뒤로는 못 간다) */
export function pickXiRound(param, latest) {
  if (latest == null) return null
  if (typeof param === 'string' && /^\d+$/.test(param)) {
    const n = Number(param)
    if (n >= 1 && n <= latest) return n
  }
  return latest
}

// ── 피치 배치 (12-09): 줄(앞뒤)은 FPL 포지션, 줄 안 좌우는 평소 자리 usualX, 줄 안에서 usualY로 살짝 위아래 ──

/** 줄마다 선수 사진 가운데의 세로 위치 (피치 높이 대비, 위가 공격. 시안 560×740의 줄 간격) */
export const ROW_TOP = { FWD: 0.16, MID: 0.4, DEF: 0.64, GKP: 0.85 }
const LINE_ORDER = ['GKP', 'DEF', 'MID', 'FWD']

/**
 * 정렬된 x를 최소 간격 gap 이상으로 벌린다. 원래 자리에서 덜 움직이게(제곱합 최소) 하고, 모두 [lo, hi] 안에 둔다.
 * y_i = x_i - i·gap로 바꾸면 '간격 ≥ gap'이 'y가 줄지 않음'이 되므로, y를 이웃끼리 평균해 묶는 방법(pool adjacent violators)으로 푼다
 */
export function spread(xs, gap, lo, hi) {
  const n = xs.length
  if (!n) return []
  const blocks = [] // {sum, count}
  xs.forEach((x, i) => {
    blocks.push({ sum: x - i * gap, count: 1 })
    while (blocks.length > 1) {
      const b = blocks[blocks.length - 1]
      const a = blocks[blocks.length - 2]
      if (a.sum / a.count <= b.sum / b.count) break
      blocks.splice(-2, 2, { sum: a.sum + b.sum, count: a.count + b.count })
    }
  })
  const yMax = Math.max(lo, hi - (n - 1) * gap)
  const out = []
  blocks.forEach((b) => {
    const y = Math.min(Math.max(b.sum / b.count, lo), yMax)
    for (let k = 0; k < b.count; k++) out.push(y + out.length * gap)
  })
  return out
}

/**
 * 베스트 11 → 피치 자리. players는 slot 순 [{position: 'GKP'|'DEF'|'MID'|'FWD', usualX, usualY, ...}], 돌려주는 값은 같은 순서의
 * [{...선수, left, top}] (피치 너비·높이 대비 0~1, 사진 가운데).
 * - 줄 안 좌우: usualX(0 = 그 팀 왼쪽)가 있으면 margin..1-margin으로 옮긴 자리, 없으면 지금처럼 고르게((i+1)/(n+1), slot 순). 둘을 섞어
 *   좌우 순서대로 놓고 minGap보다 가까우면 벌린다(spread)
 * - 줄 안 위아래: usualY가 그 줄 평균보다 앞이면 위로, 뒤면 아래로 (차이 × lift, ±maxLift까지. 모바일에서 이웃 줄과 겹치지 않는 정도). 없으면 줄 높이 그대로
 */
export function layoutXi(players, { margin = 0.09, minGap = 0.18, lift = 0.25, maxLift = 0.03 } = {}) {
  const placed = new Map()
  LINE_ORDER.forEach((line) => {
    const row = players.filter((p) => p.position === line)
    const n = row.length
    if (!n) return
    const known = row.filter((p) => p.usualY != null)
    const meanY = known.length ? known.reduce((a, p) => a + p.usualY, 0) / known.length : 0
    const wanted = row
      .map((p, i) => ({ p, i, x: p.usualX != null ? margin + p.usualX * (1 - 2 * margin) : (i + 1) / (n + 1) }))
      .sort((a, b) => a.x - b.x || a.i - b.i)
    const gap = n > 1 ? Math.min(minGap, (1 - 2 * margin) / (n - 1)) : 0
    const xs = spread(wanted.map((w) => w.x), gap, margin, 1 - margin)
    wanted.forEach((w, k) => {
      const dy = w.p.usualY != null ? Math.max(-maxLift, Math.min(maxLift, (w.p.usualY - meanY) * lift)) : 0
      placed.set(w.p, { left: xs[k], top: ROW_TOP[line] - dy })
    })
  })
  return players.map((p) => ({ ...p, ...(placed.get(p) ?? { left: 0.5, top: 0.5 }) }))
}

/** 경기 평점 비교용 숫자 (null은 가장 낮게) */
const ratingValue = (p) => (p.rating == null ? -Infinity : Number(p.rating))

/** 평점 높은 순 (없으면 끝), 같으면 FPL 점수 큰 순, 그다음 slot 순 */
export const byRating = (players) =>
  [...players].sort((a, b) => ratingValue(b) - ratingValue(a) || b.points - a.points || a.slot - b.slot)

/** 라운드 최고 평점 선수 (★). 평점이 모두 없으면 null */
export function bestRated(players) {
  const top = byRating(players)[0]
  return top && top.rating != null ? top : null
}
