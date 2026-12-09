// 검색창(SearchDialog) 맞추기 규칙. 선수 검색 서버(backend player/SearchText·PlayerSearch, conventions '선수 검색')와 같은 규칙이다

// NFKD로 나뉘지 않는 글자 (운영 FPL 선수 이름에 Ø·Đ·ı·ß가 있다)
const UNDECOMPOSED = { ø: 'o', đ: 'd', ð: 'd', ı: 'i', ł: 'l', ß: 'ss', æ: 'ae', œ: 'oe', þ: 'th' }
const SEPARATORS = /[\s\p{Z}.\-'’·]+/gu

/**
 * 검색어·이름을 같은 모양으로: 소문자 → NFKD 뒤 결합 문자 삭제(é→e) → 나뉘지 않는 글자 바꾸기(ø→o, ß→ss)
 * → 공백·점·하이픈·작은따옴표·가운뎃점 삭제 → NFC(한글 음절 복원). '반 다이크' = '반다이크', 'Ødegaard' = 'odegaard'
 */
export function normalizeSearch(text) {
  if (text == null) return ''
  return String(text)
    .toLowerCase()
    .normalize('NFKD')
    .replace(/\p{M}+/gu, '')
    .replace(/[øđðıłßæœþ]/g, (c) => UNDECOMPOSED[c])
    .replace(SEPARATORS, '')
    .normalize('NFC')
}

/** 이름 하나의 키: 단어가 시작하는 자리마다 끝까지 이어 붙인 값. '버질 반 다이크' → 버질반다이크, 반다이크, 다이크 */
export function searchKeys(name) {
  const words = String(name ?? '').split(SEPARATORS).map(normalizeSearch).filter(Boolean)
  return words.map((_, i) => words.slice(i).join(''))
}

/** 등급: 0 정확히 일치 → 1 앞부분 일치 → 2 중간 일치, 맞지 않으면 -1. query는 normalizeSearch를 거친 값 */
export function matchTier(query, names) {
  let best = -1
  for (const name of names) {
    for (const key of searchKeys(name)) {
      const tier = key === query ? 0 : key.startsWith(query) ? 1 : key.includes(query) ? 2 : -1
      if (tier >= 0 && (best < 0 || tier < best)) best = tier
    }
  }
  return best
}

/**
 * 팀 별칭 (tla별): 우리 nameKo는 외래어 표기법식(아스널·브라이턴·에버턴·브렌트퍼드·크리스털·포리스트·선덜랜드·코번트리·애스턴)이고,
 * 언론·팬은 관용 표기(아스날·브라이튼·에버튼·브렌트포드·크리스탈·포레스트·선더랜드·코벤트리·아스톤)를 많이 쓴다.
 * 검색창 예시도 '아스날'이다(UX 조사 REPORT.md 11번). 맨유·맨시티는 흔한 줄임말. 목록에 없는 tla는 그냥 쓰이지 않는다
 */
export const TEAM_ALIASES = {
  ARS: ['아스날'],
  AVL: ['아스톤 빌라'],
  BHA: ['브라이튼'],
  BRE: ['브렌트포드'],
  COV: ['코벤트리 시티'],
  CRY: ['크리스탈 팰리스'],
  EVE: ['에버튼'],
  MCI: ['맨시티'],
  MUN: ['맨유'],
  NOT: ['노팅엄 포레스트', '노팅험 포레스트'],
  SUN: ['선더랜드'],
}

/** 팀 목록에서 검색어에 맞는 팀 (한글·영문·약칭·별칭). 정확 → 앞부분 → 중간 일치, 같으면 받은 순서. 검색어가 비면 모두 */
export function matchTeams(teams, q) {
  const query = normalizeSearch(q)
  if (!query) return teams
  return teams
    .map((t, i) => ({ t, i, tier: matchTier(query, [t.nameKo, t.name, t.shortName, t.tla, ...(TEAM_ALIASES[t.tla] ?? [])]) }))
    .filter((x) => x.tier >= 0)
    .sort((a, b) => a.tier - b.tier || a.i - b.i)
    .map((x) => x.t)
}
