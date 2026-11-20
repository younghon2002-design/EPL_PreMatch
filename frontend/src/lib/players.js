// 결장·선수 정보 모양 맞추기. 기존 API(FPL: webName, position GKP·DEF·MID·FWD, status a·d·i·s·u)와
// 제안 API(name, position GK·DF·MF·FW, status available·doubt·out) 둘 다 받는다
const POS = { GKP: 'GK', DEF: 'DF', MID: 'MF', FWD: 'FW' }
const STATUS = { a: 'available', d: 'doubt', i: 'out', s: 'out', u: 'out', n: 'out' }

export const STATUS_LABEL = { available: '출전 가능', doubt: '출전 의심', out: '부상 결장' }
export const STATUS_BADGE = { available: 'badge-success', doubt: 'badge-warning', out: 'badge-danger' }

export function normalizePlayer(p) {
  return {
    ...p,
    name: p.name ?? p.webName ?? '[선수]',
    position: POS[p.position] ?? p.position,
    status: STATUS[p.status] ?? p.status ?? 'available',
    note: p.news ?? null,
    photoUrl: p.photoUrl ?? p.photo ?? null, // API-Football 얼굴 사진 (없으면 이니셜)
  }
}

/** "MF · 공격 기여 18% · 반영됨" */
export function absenceLine(p) {
  const parts = [p.position]
  if (p.attShare) parts.push(`공격 기여 ${Math.round(p.attShare * 100)}%`)
  if (p.dfnShare) parts.push(`수비 기여 ${Math.round(p.dfnShare * 100)}%`)
  if (p.status === 'out' && (p.attShare || p.dfnShare)) parts.push('반영됨')
  if (p.note) parts.push(p.note)
  return parts.join(' · ')
}
