package com.eplprematch.backend.team;

/**
 * 팀이 나오는 모든 응답에서 쓰는 요약 모양.
 */
public record TeamSummary(Integer id, String name, String shortName, String tla, String nameKo, String crestUrl) {

	static TeamSummary from(Team team) {
		return new TeamSummary(team.getTeamId(), team.getName(), team.getShortName(), team.getTla(), team.getNameKo(),
				team.getCrestUrl());
	}

}
