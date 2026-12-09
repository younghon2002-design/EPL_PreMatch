import { formatDate } from './time.js'

// 결장·선수 정보 모양 맞추기. 백엔드(FPL: webName, position GKP·DEF·MID·FWD, status a·d·i·s·u·n)와
// 예전 제안 모양(name, position GK·DF·MF·FW, status available·doubt·out) 둘 다 받는다
const POS = { GKP: 'GK', DEF: 'DF', MID: 'MF', FWD: 'FW' }
// status는 화면 로직용 3가지로 묶고(out = 확정 결장), 왜 빠졌는지는 reason으로 따로 둔다
const STATUS = { a: 'available', d: 'doubt', i: 'out', s: 'out', u: 'out', n: 'out' }
const REASON = { i: 'injury', s: 'suspension', u: 'unavailable', n: 'unavailable' }

export const POS_KO = { GK: '골키퍼', DF: '수비수', MF: '미드필더', FW: '공격수' }
export const STATUS_LABEL = { available: '출전 가능', doubt: '출전 의심', out: '부상 결장' }
export const STATUS_BADGE = { available: 'badge-success', doubt: 'badge-warning', out: 'badge-danger' }
const REASON_LABEL = { injury: '부상 결장', suspension: '징계 결장', unavailable: '스쿼드 제외' }

/** 화면 이름: 한글 이름(nameKo) → 없으면 FPL 이름(webName) (12-01 선수 정보, conventions '선수 정보') */
export const playerName = (p) => p?.nameKo ?? p?.name ?? p?.webName ?? '[선수]'

// 피치 짧은 이름 (12-05): 마지막 단어 앞에 붙여 읽는 연결어(반 다이크, 판 더 펜), 앞 단어와 함께 읽는 접미어(비니시우스 주니오르)
const NAME_LINKS = new Set(['반', '판', '폰', '더', '데', '덴', '다', '두', '도스', '다스', '드', '디', '델', '텐', '르', '라', '엘'])
const NAME_SUFFIXES = new Set(['주니어', '주니오르'])

/**
 * 한글 이름 → 짧은 이름(성): 마지막 단어(네이버 스포츠 방식). 바로 앞 연결어는 연속이면 모두 붙이고('판 더 펜'),
 * 마지막 단어가 접미어면 앞 단어도 붙인다. 마지막 단어가 한글이 아니면(샘플 '[선수 3]' 등) 줄이지 않는다
 */
export function shortNameKo(nameKo) {
  const words = (nameKo ?? '').trim().split(/\s+/).filter(Boolean)
  if (!words.length) return ''
  let start = words.length - 1
  if (!/^[가-힣]/.test(words[start])) return words.join(' ')
  if (start > 0 && NAME_SUFFIXES.has(words[start])) start -= 1
  while (start > 0 && NAME_LINKS.has(words[start - 1])) start -= 1
  return words.slice(start).join(' ')
}

/**
 * 피치(경기 라인업, 팀 시즌 주요 선발, 베스트 11)에 쓰는 이름: 한 팀 선수 목록 → Map(선수 객체 → 보일 이름).
 * 한글 이름이 있으면 짧은 이름, 없으면 webName. 같은 팀 안에서 짧은 이름이 겹치면 그 선수들은 전체 이름.
 * 이름이 없는 자리(매핑 실패)는 null. 스쿼드·서랍·선수 페이지는 전체 이름(playerName) 그대로 쓴다
 */
export function pitchNames(players) {
  const short = (p) => (p.nameKo ? shortNameKo(p.nameKo) : p.webName ?? null)
  const count = new Map()
  players.forEach((p) => {
    const s = short(p)
    if (s) count.set(s, (count.get(s) ?? 0) + 1)
  })
  return new Map(players.map((p) => {
    const s = short(p)
    return [p, s && count.get(s) > 1 ? p.nameKo ?? p.webName : s]
  }))
}

export function normalizePlayer(p) {
  return {
    ...p,
    name: playerName(p),
    nameEn: p.nameKo && p.webName && p.webName !== p.nameKo ? p.webName : null, // 한글 + 원어로 보일 때 원어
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

/** 결장 목록 아이콘 종류 (12-09 시안): injury 적십자 · doubt 노란 ? · suspension 레드카드 · unavailable 회색 줄 */
export const absenceIcon = (p) => (p.status === 'doubt' ? 'doubt' : p.reason === 'suspension' ? 'suspension' : p.reason === 'unavailable' ? 'unavailable' : 'injury')

/** 결장 아이콘에 마우스를 올렸을 때 짧은 설명: "치료 중 · 햄스트링 부상" · "출전 불투명 · 출전 가능성 75%" */
export function absenceWhy(p) {
  const kind = absenceIcon(p)
  const head = { injury: '치료 중', doubt: '출전 불투명', suspension: '출장 정지', unavailable: '스쿼드 제외' }[kind]
  const parts = [head]
  if (kind === 'doubt' && p.chanceOfPlayingNext != null) parts.push(`출전 가능성 ${p.chanceOfPlayingNext}%`)
  if (p.note) parts.push(p.note)
  return parts.join(' · ')
}

/** 비중(0~1, null 가능) → "18%" / "—" */
export const sharePct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** 등번호·나이·국적 한 줄 ("#9 · 25세 · 잉글랜드"). 없는 값은 빼고, 다 없으면 '' */
export function profileLine(p) {
  const parts = []
  if (p.shirtNumber != null) parts.push(`#${p.shirtNumber}`)
  if (p.age != null) parts.push(`${p.age}세`)
  const nat = p.nationalityKo ?? p.nationality
  if (nat) parts.push(nat)
  return parts.join(' · ')
}

/** 경력 연도: 같은 해면 "2019", 끝 없으면 "2019–", 시작 없으면 "–2024" (conventions '경력') */
export function careerYears(c) {
  const { fromYear: a, toYear: b } = c
  if (a != null && b != null) return a === b ? String(a) : `${a}–${b}`
  if (a != null) return `${a}–`
  if (b != null) return `–${b}`
  return '연도 미상'
}

/** 경력 구단 이름: 우리 팀이면 한글 팀 이름, 다른 구단은 위키데이터 한국어 라벨 → 없으면 영어 이름 */
export const careerTeamName = (c) => c.team?.nameKo ?? c.teamNameKo ?? c.teamName ?? '—'

/** 이적의 한쪽 {team, name}: 우리 팀이면 한글 팀 이름, 아니면 위키 표기 원문 */
export const transferSideName = (side) => side?.team?.nameKo ?? side?.name ?? '—'

const FEE_LABEL = { undisclosed: '비공개', free: '자유 이적' }
/** 이적료 배지: 임대는 '임대'(끝 날짜가 있으면 붙인다), 금액은 원문, 비공개·자유 이적, 그 밖은 원문 또는 '정보 없음' */
export function transferFee(t) {
  if (t.type === 'loan') return t.loanEndDate ? `임대 · ${formatDate(t.loanEndDate)}까지` : '임대'
  if (t.feeType === 'amount') return t.fee || '금액' // 빈 문자열("")도 빈 배지가 되지 않게
  return FEE_LABEL[t.feeType] ?? (t.fee || '정보 없음')
}
/** 이적료 배지 색 종류: loan · amount · free · other */
export const transferKind = (t) => (t.type === 'loan' ? 'loan' : t.feeType === 'amount' ? 'amount' : t.feeType === 'free' ? 'free' : 'other')

/** 이적 시장 창 "2026-06" → "2026 여름", "2026-01" → "2025–26 겨울" */
export function windowLabel(w) {
  const m = /^(\d{4})-(\d{2})$/.exec(w ?? '')
  if (!m) return w ?? ''
  const y = Number(m[1])
  return m[2] === '01' ? `${y - 1}–${String(y).slice(2)} 겨울` : `${y} 여름`
}

export const WIKI_LICENSE_URL = 'https://creativecommons.org/licenses/by-sa/4.0/deed.ko'
