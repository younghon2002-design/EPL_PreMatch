// 검색창(SearchDialog) 맞추기 규칙

/** 팀 목록에서 검색어에 맞는 팀 (한글·영문·약칭, 대소문자 무시). 검색어가 비면 모두 */
export function matchTeams(teams, q) {
  const term = q.trim().toLowerCase()
  return teams.filter(
    (t) => !term || [t.nameKo, t.name, t.shortName, t.tla].some((s) => s?.toLowerCase().includes(term)),
  )
}
