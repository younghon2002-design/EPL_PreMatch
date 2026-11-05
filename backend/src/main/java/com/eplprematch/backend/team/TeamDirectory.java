package com.eplprematch.backend.team;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;

/**
 * 목록 응답에 팀 요약을 붙일 때 행마다 팀을 조회하지 않도록(N+1 방지) 20개 팀을 한 번에 읽어 id로 찾는다.
 */
@Service
public class TeamDirectory {

	private final TeamRepository teams;

	TeamDirectory(TeamRepository teams) {
		this.teams = teams;
	}

	/** 영문 이름순 */
	public List<TeamSummary> all() {
		return teams.findAll(Sort.by("name")).stream().map(TeamSummary::from).toList();
	}

	public Map<Integer, TeamSummary> byId() {
		Map<Integer, TeamSummary> map = new LinkedHashMap<>();
		all().forEach((team) -> map.put(team.id(), team));
		return map;
	}

}
