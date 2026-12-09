// mock 선수 검색 (GET /api/players/search, 12-09). 서버(PlayerSearch)와 같은 규칙을 lib/search.js로 흉내 낸다.
// mock 명단(players.js)은 '[선수 n]' 같은 가짜 이름이라 검색을 확인하려고 실제 이름 선수를 따로 둔다
// (FPL 원본 이름·한글 사전 값, 출전 시간은 mock용). id는 mock 명단 id(팀 id × 100 + n)에 붙여 선수 페이지로 이동은 되지만,
// 그 페이지에는 mock 명단 이름('[선수 n]')이 나온다
import { matchTier, normalizeSearch } from '../../lib/search.js'

const MAX_RESULTS = 8
const MAX_QUERY = 50
const NOT_IN_SQUAD = new Set(['u', 'n'])

// [팀 tla, n, webName, firstName, secondName, nameKo, position, minutes, status]
const PLAYERS = [
  ['ARS', 1, 'Raya', 'David', 'Raya Martín', '다비드 라야', 'GKP', 1239, 'a'],
  ['ARS', 2, 'Saliba', 'William', 'Saliba', '윌리엄 살리바', 'DEF', 90, 'a'],
  ['ARS', 7, 'Rice', 'Declan', 'Rice', '데클란 라이스', 'MID', 1031, 'a'],
  ['ARS', 8, 'Ødegaard', 'Martin', 'Ødegaard', '마르틴 외데고르', 'MID', 1121, 'a'],
  ['ARS', 9, 'Saka', 'Bukayo', 'Saka', '부카요 사카', 'MID', 596, 'i'],
  ['ARS', 10, 'Gyökeres', 'Viktor', 'Gyökeres', '빅토르 요케레스', 'FWD', 326, 'a'],
  ['ARS', 11, 'Bruno G.', 'Bruno', 'Guimarães Rodriguez Moura', '브루노 기마랑이스', 'MID', 685, 'a'],
  ['LIV', 4, 'Virgil', 'Virgil', 'van Dijk', '버질 반 다이크', 'DEF', 1260, 'a'],
  ['LIV', 8, 'Wirtz', 'Florian', 'Wirtz', '플로리안 비르츠', 'MID', 1141, 'a'],
  ['LIV', 9, 'Isak', 'Alexander', 'Isak', '알렉산더 이삭', 'FWD', 1074, 'a'],
  ['LIV', 11, 'Gakpo', 'Cody', 'Gakpo', '코디 학포', 'MID', 601, 'd'],
  ['MCI', 9, 'Haaland', 'Erling', 'Haaland', '엘링 홀란', 'FWD', 1249, 'a'],
  ['MCI', 10, 'Foden', 'Phil', 'Foden', '필 포든', 'MID', 488, 'a'],
  ['MCI', 11, 'Semenyo', 'Antoine', 'Semenyo', '앙투안 세메뇨', 'MID', 646, 'a'],
  ['MUN', 8, 'B.Fernandes', 'Bruno', 'Borges Fernandes', '브루노 페르난데스', 'MID', 1170, 'a'],
  ['MUN', 11, 'Mbeumo', 'Bryan', 'Mbeumo', '브라이언 음뵈모', 'MID', 1078, 'a'],
  ['CHE', 10, 'Palmer', 'Cole', 'Palmer', '콜 파머', 'MID', 1230, 'a'],
  ['CHE', 8, 'Caicedo', 'Moisés', 'Caicedo Corozo', '모이세스 카이세도', 'MID', 731, 'a'],
  ['BHA', 11, 'Mitoma', 'Mitoma', 'Kaoru', '미토마 가오루', 'MID', 0, 'i'],
  ['COV', 10, 'Sakamoto', 'Tatsuhiro', 'Sakamoto', '사카모토 다쓰히로', 'MID', 731, 'a'],
  ['NOT', 10, 'Gibbs-White', 'Morgan', 'Gibbs-White', '모건 깁스화이트', 'MID', 1170, 'a'],
  ['CRY', 9, 'Mateta', 'Jean-Philippe', 'Mateta', '장필리프 마테타', 'FWD', 309, 'a'],
  ['TOT', 10, 'Kudus', 'Mohammed', 'Kudus', '모하메드 쿠두스', 'MID', 832, 'a'],
  ['TOT', 8, 'Tonali', 'Sandro', 'Tonali', '산드로 토날리', 'MID', 1147, 'a'],
  // 리그를 떠난 선수(status u)는 결과에서 빠진다. n 16은 mock 명단에서도 떠난 선수 자리
  ['AVL', 16, 'Watkins', 'Ollie', 'Watkins', null, 'FWD', 0, 'u'],
]

/** {items} 또는 {error}(400 문구, 서버와 같다) */
export function searchPlayers(raw, teamList) {
  if (raw == null) return { error: "Required parameter 'q' is not present." }
  const stripped = raw.trim()
  const length = [...stripped].length
  if (length > MAX_QUERY) return { error: `q must be 1 to ${MAX_QUERY} characters (got ${length})` }
  const query = normalizeSearch(stripped)
  if (!query) return { error: 'q must contain a letter or digit' }
  const byTla = Object.fromEntries(teamList.map((t) => [t.tla, t]))
  const items = PLAYERS.filter(([, , , , , , , , status]) => !NOT_IN_SQUAD.has(status))
    .map(([tla, n, webName, firstName, secondName, nameKo, position, minutes]) => {
      const team = byTla[tla]
      const fullName = [firstName, secondName].filter(Boolean).join(' ')
      return { id: team.id * 100 + n, webName, nameKo, position, team, photoUrl: null, minutes,
        tier: matchTier(query, [nameKo, webName, fullName]) }
    })
    .filter((p) => p.tier >= 0)
    .sort((a, b) => a.tier - b.tier || b.minutes - a.minutes || (a.webName < b.webName ? -1 : a.webName > b.webName ? 1 : 0) || a.id - b.id)
    .slice(0, MAX_RESULTS)
    .map(({ id, webName, nameKo, position, team, photoUrl }) => ({ id, webName, nameKo, position, team, photoUrl }))
  return { items }
}
