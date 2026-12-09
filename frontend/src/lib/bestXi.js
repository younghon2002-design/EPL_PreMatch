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

// ── 피치 배치 (12-09 개편): 어디에 그리느냐만 정한다. 선수·인원·점수는 FPL /dream-team/ 그대로 ──
// - 줄(앞뒤): GKP·DEF·FWD는 FPL 포지션 인원 그대로 한 줄. MID만 usualY로 두 줄(수비형·공격형)로 나눌 수 있다(splitMid)
// - 줄 안 좌우: usualX는 같은 줄 안의 순서를 정하는 데만 쓰고, 자리는 (i+1)/(n+1)로 고르게 나눈다
// - 같은 줄은 모두 같은 높이(지그재그 없음). usualX·usualY를 좌표로 그대로 쓰면 평균 자리라 한쪽으로 쏠린다(13R 4-5-1 등)

/** MID를 두 줄로 나누는 최소 usualY 간격. 이보다 작으면 MID 한 줄 */
export const MID_SPLIT_GAP = 0.12

/** 나눈 결과 한쪽이 1명이고 그 선수의 usualX가 이 범위 밖(측면)이면 나누지 않는다. 윙백 성향 MID가 가운데 수비형 자리로 가지 않게
 *  (11R Lewis-Potter 0.163). 경계값(0.25·0.75)은 나눈다: 두 명이 서는 중원의 한쪽(4R Groß 0.75)은 수비형 MF */
export const LONE_MID_X_MIN = 0.25
export const LONE_MID_X_MAX = 0.75

/** 맨 앞 줄과 GK 줄의 사진 가운데 세로 위치 (피치 높이 대비, 위가 공격). 그 사이에 줄을 고르게 둔다.
 *  0.13: 맨 앞 줄 이름이 위 페널티박스 선(15.6%) 아래, 390px에서도 사진이 포메이션 표시와 겹치지 않게.
 *  0.805: GK 이름·점수가 아래 페널티박스 선(84.4%)과 골 에어리어 선(93.3%) 사이(1280·390, 다섯 줄 포함), 점수 라벨은 아래 선에서 8px 넘게 위 */
export const FRONT_TOP = 0.13
export const GK_TOP = 0.805

const mean = (xs) => xs.reduce((a, x) => a + x, 0) / xs.length

/**
 * MID(slot 순) → [수비형 줄, 공격형 줄] 또는 [한 줄]. usualY(0 = GK, 1 = 가장 앞 줄)로 정렬해 가장 크게 벌어진 곳에서 나눈다.
 * 나누지 않는 경우: 2명 이하, usualY가 전부 null, 가장 큰 간격이 MID_SPLIT_GAP 미만, 한쪽이 0명,
 * 한쪽이 1명인데 그 선수가 측면(usualX < LONE_MID_X_MIN 또는 > LONE_MID_X_MAX. usualX가 null이면 막지 않는다).
 * usualY가 null인 MID는 나머지 MID의 평균값으로 정렬한다. 가장 큰 간격이 둘 이상이면 인원이 고른 쪽, 그다음 뒤쪽 간격
 */
export function splitMid(mids, gap = MID_SPLIT_GAP) {
  const known = mids.filter((p) => p.usualY != null)
  if (mids.length <= 2 || !known.length) return [mids]
  const fill = mean(known.map((p) => p.usualY))
  const sorted = mids.map((p, i) => ({ p, i, y: p.usualY ?? fill })).sort((a, b) => a.y - b.y || a.i - b.i)
  let cut = -1
  let best = -Infinity
  for (let k = 1; k < sorted.length; k++) {
    const g = sorted[k].y - sorted[k - 1].y
    const balance = Math.abs(sorted.length - 2 * k)
    if (g > best + 1e-9 || (Math.abs(g - best) <= 1e-9 && balance < Math.abs(sorted.length - 2 * cut))) {
      best = g
      cut = k
    }
  }
  if (best < gap - 1e-9 || cut <= 0 || cut >= sorted.length) return [mids]
  const wide = (w) => w.p.usualX != null && (w.p.usualX < LONE_MID_X_MIN || w.p.usualX > LONE_MID_X_MAX)
  if ((cut === 1 && wide(sorted[0])) || (cut === sorted.length - 1 && wide(sorted[cut]))) return [mids]
  const inSlotOrder = (xs) => xs.sort((a, b) => a.i - b.i).map((w) => w.p)
  return [inSlotOrder(sorted.slice(0, cut)), inSlotOrder(sorted.slice(cut))]
}

/** 베스트 11 → 뒤(GK)부터 앞까지 줄 목록 [[선수...], ...]. 빈 줄은 뺀다 */
export function xiRows(players) {
  const of = (pos) => players.filter((p) => p.position === pos)
  return [[...of('GKP')], [...of('DEF')], ...splitMid(of('MID')), [...of('FWD')]].filter((r) => r.length)
}

/** 줄 목록 → 표시 포메이션 (GK 줄 빼고 줄별 인원, 예: 4-2-3-1) */
export const rowsFormation = (rows) => rows.slice(1).map((r) => r.length).join('-')

/** 줄 수 → 줄마다 사진 가운데 세로 위치 (GK 줄부터). GK_TOP과 FRONT_TOP 사이를 고르게 나눈다 */
export function rowTops(count) {
  if (count <= 1) return [GK_TOP]
  return Array.from({ length: count }, (_, k) => GK_TOP - ((GK_TOP - FRONT_TOP) * k) / (count - 1))
}

/**
 * 한 줄 안 좌우 자리. usualX(0 = 그 팀 왼쪽)는 순서만 정한다. usualX가 null이면 slot 순 고른 자리((i+1)/(n+1))를 순서 값으로 써서
 * 끼워 넣는다(같으면 slot 순). 정한 순서대로 (k+1)/(n+1)에 놓는다 → [{p, left}] (왼쪽부터)
 */
export function orderRow(row) {
  const n = row.length
  return row
    .map((p, i) => ({ p, i, x: p.usualX ?? (i + 1) / (n + 1) }))
    .sort((a, b) => a.x - b.x || a.i - b.i)
    .map((w, k) => ({ p: w.p, left: (k + 1) / (n + 1) }))
}

/**
 * 베스트 11 → 피치 자리. players는 slot 순 [{position: 'GKP'|'DEF'|'MID'|'FWD', usualX, usualY, ...}].
 * 돌려주는 값: {players: 같은 순서의 [{...선수, left, top, cols}] (left·top은 피치 너비·높이 대비 0~1, 사진 가운데. cols는 그 줄 인원),
 * formation: 표시 포메이션(예: 4-2-3-1),
 * rows: 줄 수(GK 포함, 보통 4, MID를 나누면 5)}
 */
export function layoutXi(players) {
  const rows = xiRows(players)
  const tops = rowTops(rows.length)
  const placed = new Map()
  rows.forEach((row, r) => orderRow(row).forEach(({ p, left }) => placed.set(p, { left, top: tops[r], cols: row.length })))
  return {
    players: players.map((p) => ({ ...p, ...(placed.get(p) ?? { left: 0.5, top: 0.5 }) })),
    formation: rowsFormation(rows),
    rows: rows.length,
  }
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
