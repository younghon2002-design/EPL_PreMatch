// 치장 아이템 모양 (시안 Shop·MyPage 12-09). 서버 아이템은 id·category·color·shape만 오므로 반짝이는 모양은 id로 여기서 찾는다.
// 여기에 없는 id(서버에 먼저 생긴 아이템)는 color 단색으로 그린다. 구단 로고를 쓰지 않은 자체 디자인

/** 프로필 테두리: 빛이 도는 링 (회전 그라데이션). sparkle이면 반짝이 점 */
const RING = {
  'f-silver': { g: 'conic-gradient(#7D8696, #F4F6F9, #A3ACB9, #FFFFFF, #8E98A7, #E8ECF1, #7D8696)', spd: '6s' },
  'f-grass': { g: 'conic-gradient(#1E7A3E, #6FD38C, #2E9C55, #B8F0C8, #1E7A3E, #4CBF6E, #1E7A3E)', spd: '5s' },
  'f-blue': { g: 'conic-gradient(#2453C9, #A9C2F8, #3B6FE0, #E3ECFF, #1F4FB8, #6E9BF2, #2453C9)', spd: '4s' },
  'f-mint': { g: 'conic-gradient(#1E7A62, #B8F0DC, #2E9C7E, #E6FBF3, #5DCAA5, #1E7A62)', spd: '4s' },
  'f-gold': { g: 'conic-gradient(#A8741F, #FFF1C2, #E0A83E, #FFE08A, #B8862E, #FFFBEA, #A8741F)', spd: '3s', sparkle: true },
  'f-season': { g: 'conic-gradient(#E8772E, #FFD27A, #F04E4E, #FFE6B0, #FF8A3D, #C9302C, #E8772E)', spd: '2.4s', sparkle: true },
  'f-holo': { g: 'conic-gradient(#FF6B6B, #FFD93D, #6BCB77, #4D96FF, #B983FF, #FF6B6B)', spd: '2s', sparkle: true },
  'f-roundwin': { g: 'conic-gradient(#5DCAA5, #E6FBF3, #F2C46D, #FFF6D6, #5DCAA5)', spd: '3s', sparkle: true },
}
const RING_NONE = { g: 'conic-gradient(#CBD8D2, #CBD8D2)', spd: '0s' }

export function ringOf(frame) {
  if (!frame) return RING_NONE
  return RING[frame.id] ?? (frame.color ? { g: `conic-gradient(${frame.color}, ${frame.color})`, spd: '0s' } : RING_NONE)
}

/** 휘장 모양 (viewBox 0 0 24 24). evenodd로 구멍을 낸다 */
export const EMBLEM_PATHS = {
  shield: 'M12 2 L20 5 V11 C20 16.5 16.5 20.5 12 22 C7.5 20.5 4 16.5 4 11 V5 Z',
  star: 'M12 2.5 L14.9 8.6 L21.5 9.3 L16.5 13.8 L17.9 20.4 L12 17 L6.1 20.4 L7.5 13.8 L2.5 9.3 L9.1 8.6 Z',
  hex: 'M12 2 L20.7 7 V17 L12 22 L3.3 17 V7 Z',
  bolt: 'M13.5 2 L5 13.5 H11 L10 22 L19 10 H13 Z',
  crown: 'M3 8 L7.5 12 L12 5 L16.5 12 L21 8 L19 18 H5 Z',
  trophy: 'M7 3 H17 V8 A5 5 0 0 1 12 13 A5 5 0 0 1 7 8 Z M11 13 H13 V17 H16 V20 H8 V17 H11 Z',
  ball: 'M12 2 A10 10 0 1 0 12.001 2 Z M12 7.2 L15.6 9.8 L14.2 14 H9.8 L8.4 9.8 Z',
  whistle: 'M8 7.5 H20.5 A1.5 1.5 0 0 1 22 9 V11.5 A1.5 1.5 0 0 1 20.5 13 H12.6 A4.5 4.5 0 1 1 8 7.5 Z M7.5 10 A2 2 0 1 0 7.501 10 Z M15 4.5 H18.5 V7.5 H15 Z',
  flame: 'M12 2 C13.2 6 17.5 7.8 17.5 13.5 A5.5 5.5 0 0 1 6.5 13.5 C6.5 10.5 8 8.8 9.3 7.6 C9.3 10.2 10.4 11.4 11.6 11.4 C11 8.2 10.5 5 12 2 Z',
  first: 'M12 2 A10 10 0 1 0 12.001 2 Z M12 5.5 A6.5 6.5 0 1 1 11.999 5.5 Z M12 9 A3 3 0 1 0 12.001 9 Z',
  modelwin: 'M12 2 L20 5 V11 C20 16.5 16.5 20.5 12 22 C7.5 20.5 4 16.5 4 11 V5 Z M10.6 15.8 L7 12.2 L8.5 10.8 L10.6 12.9 L15.5 8 L17 9.4 Z',
}

/** 휘장 색: 그라데이션(stops: [위치, 색]) + 빛 번짐(glow, 비쌀수록 강하게) + 반짝이 */
const D = [[0, 0], [1, 1]]
const EMB = {
  hex: { dir: D, stops: [[0, '#FFFFFF'], [0.45, '#C3CAD5'], [1, '#6B7484']], glow: 'rgba(195, 202, 213, 0.35)' },
  shield: { dir: D, stops: [[0, '#E3ECFF'], [0.45, '#6E9BF2'], [1, '#1F4FB8']], glow: 'rgba(110, 155, 242, 0.55)' },
  ball: { dir: D, stops: [[0, '#FFFFFF'], [0.6, '#D7DCE3'], [1, '#8E98A7']], glow: 'rgba(232, 236, 241, 0.45)' },
  whistle: { dir: D, stops: [[0, '#FFFFFF'], [0.5, '#B9C2CF'], [1, '#5E6878']], glow: 'rgba(185, 194, 207, 0.5)' },
  star: { dir: D, stops: [[0, '#FFF6D6'], [0.45, '#F2C46D'], [1, '#B8862E']], glow: '#F2C46D', pulse: true },
  bolt: { dir: D, stops: [[0, '#FFE6B0'], [0.45, '#FF8A3D'], [1, '#C9302C']], glow: '#FF8A3D', pulse: true },
  flame: { dir: [[0, 1], [0, 0]], stops: [[0, '#C9302C'], [0.5, '#FF8A3D'], [1, '#FFE6B0']], glow: '#FF8A3D', pulse: true, sparkle: true },
  crown: { dir: D, stops: [[0, '#FFFBEA'], [0.35, '#FFE08A'], [0.7, '#E0A83E'], [1, '#A8741F']], glow: '#FFE08A', pulse: true, sparkle: true },
  trophy: { dir: D, stops: [[0, '#E6FBF3'], [0.45, '#5DCAA5'], [1, '#1E7A62']], glow: '#5DCAA5', pulse: true, sparkle: true },
  first: { dir: D, stops: [[0, '#E6FBF3'], [0.5, '#5DCAA5'], [1, '#1E7A62']], glow: '#5DCAA5', pulse: true },
  modelwin: { dir: D, stops: [[0, '#E3ECFF'], [0.5, '#6E9BF2'], [1, '#E0A83E']], glow: '#6E9BF2', pulse: true, sparkle: true },
}

export function emblemOf(item) {
  if (!item?.shape || !EMBLEM_PATHS[item.shape]) return null
  const e = EMB[item.shape]
  if (!e) return { path: EMBLEM_PATHS[item.shape], dir: D, stops: [[0, item.color ?? '#C3CAD5'], [1, item.color ?? '#C3CAD5']], glow: 'transparent' }
  return { path: EMBLEM_PATHS[item.shape], ...e }
}

/** 칭호: 그라데이션 칩 + 빛이 지나간다 */
const TTL = {
  't-analyst': { g: 'linear-gradient(135deg, #0F1B3A, #1F3A7A 60%, #2E5AA8)', c: '#DCE7FF', spd: '3.4s' },
  't-upset': { g: 'linear-gradient(135deg, #2A2260, #5B3FB5 55%, #2453C9)', c: '#EDE6FF', spd: '3.2s' },
  't-heart': { g: 'linear-gradient(135deg, #3A0D12, #B3202A 55%, #E5484D)', c: '#FFE3E5', spd: '2.8s' },
  't-killer': { g: 'linear-gradient(135deg, #4A1414, #C9302C 50%, #E0A83E)', c: '#FFF4E0', spd: '2.2s', sparkle: true },
  't-star': { g: 'linear-gradient(135deg, #8A5A12, #E0A83E 45%, #FFF1C2 62%, #B8862E)', c: '#2B1D05', spd: '2s', sparkle: true },
  't-attend': { g: 'linear-gradient(135deg, #0F2E29, #1E7A62 60%, #2E9C7E)', c: '#D6FAEC', spd: '3.6s' },
  't-multi': { g: 'linear-gradient(135deg, #102A2E, #1E7A62 55%, #E0A83E)', c: '#F0FFF8', spd: '3s', sparkle: true },
}
const TTL_PLAIN = { g: '#ECFDF5', c: '#047857', spd: '0s' }
export const titleOf = (item) => (item ? TTL[item.id] ?? TTL_PLAIN : null)

/** 닉네임 색: 글자 그라데이션이 흐른다. 라이트 테마(12-10)라 흰 바탕에서 읽히는 진한 쪽 색으로 */
const NICK = {
  'n-blue': 'linear-gradient(90deg, #2453C9, #6E9BF2, #1F4FB8, #2453C9)',
  'n-mint': 'linear-gradient(90deg, #047857, #10B981, #059669, #047857)',
  'n-orange': 'linear-gradient(90deg, #C2561A, #E8772E, #A8460F, #C2561A)',
  'n-lavender': 'linear-gradient(90deg, #5B3FB5, #B983FF, #7058CC, #5B3FB5)',
  'n-red': 'linear-gradient(90deg, #C9302C, #F0524A, #B3202A, #C9302C)',
  'n-gold': 'linear-gradient(90deg, #A8741F, #E0A83E, #8A5A12, #A8741F)',
  'n-rainbow': 'linear-gradient(90deg, #E5484D, #E0A83E, #2E9C55, #2F5FD0, #7058CC, #E5484D)',
}
/** 장착한 닉네임 색 → 그라데이션 (없으면 null = 기본 글자색) */
export const nickOf = (item) => (item ? NICK[item.id] ?? (item.color ? `linear-gradient(90deg, ${item.color}, ${item.color})` : null) : null)

/** 프로필 배경 */
const BG = {
  'b-grass': 'repeating-linear-gradient(90deg, #2A7444 0 18px, #318350 18px 36px)',
  'b-night': 'radial-gradient(circle at 18% 0%, rgba(255, 255, 255, 0.42), transparent 45%), radial-gradient(circle at 82% 0%, rgba(255, 255, 255, 0.36), transparent 45%), linear-gradient(#18305E, #26457E)',
  'b-aurora': 'radial-gradient(ellipse at 20% 30%, rgba(93, 202, 165, 0.65), transparent 58%), radial-gradient(ellipse at 80% 20%, rgba(185, 131, 255, 0.6), transparent 58%), radial-gradient(ellipse at 50% 95%, rgba(77, 150, 255, 0.5), transparent 62%), #18213D',
  'b-golden': 'linear-gradient(160deg, #FFC066, #F5768C 55%, #7058CC)',
  'b-galaxy': 'linear-gradient(125deg, transparent 28%, rgba(185, 131, 255, 0.5) 48%, rgba(110, 155, 242, 0.45) 56%, transparent 74%), #141C38',
}
export const bgOf = (item) => (item ? BG[item.id] ?? item.color ?? null : null)

/** 분류 (상점 탭 순서). bg는 서버 목록에 아직 없을 수 있어 아이템이 있을 때만 탭을 보인다 */
export const CATEGORIES = [
  { value: 'frame', label: '프로필 테두리' },
  { value: 'emblem', label: '휘장' },
  { value: 'title', label: '칭호' },
  { value: 'name', label: '닉네임 색' },
  { value: 'bg', label: '프로필 배경' },
]
export const CATEGORY_LABEL = Object.fromEntries(CATEGORIES.map((c) => [c.value, c.label]))

/** 포인트 내역 문구용: 휘장·배경은 이름만으로 뜻이 안 보여 꼬리를 붙인다 (별 → 별 휘장) */
export const itemLabel = (item) => (item.category === 'emblem' ? `${item.name} 휘장` : item.category === 'bg' ? `${item.name} 배경` : item.name)
