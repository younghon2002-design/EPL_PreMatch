// 결장·선수 정보 모양 맞추기. 백엔드(FPL: webName, position GKP·DEF·MID·FWD, status a·d·i·s·u·n)와
// 예전 제안 모양(name, position GK·DF·MF·FW, status available·doubt·out) 둘 다 받는다
const POS = { GKP: 'GK', DEF: 'DF', MID: 'MF', FWD: 'FW' }
// status는 화면 로직용 3가지로 묶고(out = 예측에 반영되는 결장), 왜 빠졌는지는 reason으로 따로 둔다
const STATUS = { a: 'available', d: 'doubt', i: 'out', s: 'out', u: 'out', n: 'out' }
const REASON = { i: 'injury', s: 'suspension', u: 'unavailable', n: 'unavailable' }

export const POS_KO = { GK: '골키퍼', DF: '수비수', MF: '미드필더', FW: '공격수' }
export const STATUS_LABEL = { available: '출전 가능', doubt: '출전 의심', out: '부상 결장' }
export const STATUS_BADGE = { available: 'badge-success', doubt: 'badge-warning', out: 'badge-danger' }
const REASON_LABEL = { injury: '부상 결장', suspension: '징계 결장', unavailable: '스쿼드 제외' }

export function normalizePlayer(p) {
  return {
    ...p,
    name: p.name ?? p.webName ?? '[선수]',
    position: POS[p.position] ?? p.position,
    fplStatus: p.status in STATUS ? p.status : null,
    status: STATUS[p.status] ?? p.status ?? 'available',
    reason: REASON[p.status] ?? p.reason ?? (p.status === 'out' ? 'injury' : null),
    note: p.news || null,
    photoUrl: p.photoUrl ?? p.photo ?? null, // API-Football 얼굴 사진 (없으면 이니셜)
  }
}

/** 상태 배지 글자: 징계(s)는 '징계 결장', 이적·미등록(u·n)은 '스쿼드 제외', 출전 의심은 가능성(%)을 붙인다 */
export function statusLabel(p) {
  if (p.status === 'out') return REASON_LABEL[p.reason] ?? STATUS_LABEL.out
  if (p.status === 'doubt' && p.chanceOfPlayingNext != null) return `출전 의심 ${p.chanceOfPlayingNext}%`
  return STATUS_LABEL[p.status] ?? STATUS_LABEL.available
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

/** 비중(0~1, null 가능) → "18%" / "—" */
export const sharePct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)
