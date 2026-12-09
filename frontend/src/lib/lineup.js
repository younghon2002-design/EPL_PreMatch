// 라인업·시즌 주요 선발을 피치 줄로 나누기 (components/match/Pitch.jsx가 그린다)
import { pitchNames } from './players.js'

export const LINES = ['GKP', 'DEF', 'MID', 'FWD']

/** 줄(GKP·DEF·MID·FWD)로 나누기: 예상 선발·시즌 주요 선발. 같은 줄은 균등 분할, 미드필더 5명 이상이면 두 줄(예: 2 + 3) */
export function rowsByLine(players, lineOf = (p) => p.line) {
  return LINES.flatMap((line) => {
    const list = players.filter((p) => lineOf(p) === line).sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
    if (!list.length) return []
    if (line === 'MID' && list.length >= 5) {
      const deep = Math.floor(list.length / 2)
      return [list.slice(0, deep), list.slice(deep)]
    }
    return [list]
  })
}

/** API-Football grid("행:열")로 나누기: 공식·실제 선발. 행 1 = 골키퍼, 열 1 = 왼쪽. grid가 하나라도 없으면 줄 기준으로 */
export function rowsByGrid(players) {
  const parsed = players.map((p) => ({ p, g: /^(\d+):(\d+)$/.exec(p.grid ?? '') }))
  if (parsed.some((x) => !x.g)) return rowsByLine(players)
  const rows = new Map()
  parsed.forEach(({ p, g }) => {
    const r = Number(g[1])
    if (!rows.has(r)) rows.set(r, [])
    rows.get(r).push({ p, c: Number(g[2]) })
  })
  return [...rows.keys()].sort((a, b) => a - b).map((r) => rows.get(r).sort((a, b) => a.c - b.c).map((x) => x.p))
}

/**
 * 라인업 응답 선수 → 피치 자리 (바뀐 선수 = inPredicted === false, 매핑 실패 = id null).
 * name = 피치에 보일 이름(names: pitchNames 결과, 없으면 전체 이름), fullName = 전체 이름(title·aria-label)
 */
export const lineupSlot = (p, i, names) => ({
  key: p.id ?? `x${i}`, id: p.id, name: names?.get(p) ?? p.nameKo ?? p.webName, fullName: p.nameKo ?? p.webName,
  photoUrl: p.photoUrl ?? null, shirtNumber: p.shirtNumber ?? null, badge: p.badge,
  changed: p.inPredicted === false, unknown: p.id == null, rating: p.rating ?? null,
})

/**
 * 라인업 응답 한 팀 → 피치 줄 [[자리, ...], ...]: 모든 단계를 grid 기준으로(예상 선발은 12-06부터 기준 경기 실제 자리를 물려받으면
 * grid가 있다). grid가 하나라도 없으면 rowsByGrid가 줄 기준으로 돌아간다. 이름은 그 팀 안에서 짧은 이름(pitchNames)
 */
export function lineupRows(l) {
  const names = pitchNames(l.players)
  return rowsByGrid(l.players).map((row) => row.map((p, i) => lineupSlot(p, i, names)))
}

const KIND_LABEL = { predicted: '예상 선발', official: '공식 선발', actual: '실제 선발' }
export const kindLabel = (kind) => KIND_LABEL[kind] ?? kind
export const STAGES = [['predicted', '예상'], ['official', '공식'], ['actual', '실제']]
