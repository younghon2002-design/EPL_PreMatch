package com.eplprematch.backend.game;

import java.util.ArrayList;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import com.eplprematch.backend.team.TeamDirectory;

/**
 * 알림 설정 저장 (/api/me/alerts). 설정만 저장하고 알림은 보내지 않는다(stage-4: 알림은 '준비 중'). 모양은 C1과 같다:
 * {teamIds[], lineup, bigChange, result, gameDeadline}. 저장한 적이 없으면 C1 기본값(응원 팀, true, true, false, true).
 */
@Component
class AlertSettings {

	static final int MAX_TEAMS = 20;

	private static final JsonMapper JSON = JsonMapper.builder().build();

	record Alerts(List<Integer> teamIds, boolean lineup, boolean bigChange, boolean result, boolean gameDeadline) {
	}

	private final JdbcTemplate jdbc;

	private final TeamDirectory teams;

	AlertSettings(JdbcTemplate jdbc, TeamDirectory teams) {
		this.jdbc = jdbc;
		this.teams = teams;
	}

	Alerts get(long profileId) {
		return jdbc.queryForObject("SELECT alerts::text, team_id FROM game_profiles WHERE profile_id = ?", (rs, n) -> {
			String stored = rs.getString(1);
			if (stored != null) {
				return parse(JSON.readTree(stored));
			}
			Integer teamId = (Integer) rs.getObject(2);
			return new Alerts((teamId == null) ? List.of() : List.of(teamId), true, true, false, true);
		}, profileId);
	}

	/** 형식이 틀리면 400 alerts: invalid. 알려진 키만 저장한다 */
	Alerts put(long profileId, JsonNode body) {
		Alerts alerts = parse(body);
		if (alerts == null) {
			throw ProfileService.bad("alerts: teamIds (known teams, at most " + MAX_TEAMS
					+ ") and lineup, bigChange, result, gameDeadline (true or false)");
		}
		jdbc.update("UPDATE game_profiles SET alerts = ?::jsonb WHERE profile_id = ?", JSON.writeValueAsString(alerts),
				profileId);
		return alerts;
	}

	private Alerts parse(JsonNode body) {
		if (body == null || !body.isObject()) {
			return null;
		}
		JsonNode ids = body.get("teamIds");
		if (ids == null || !ids.isArray() || ids.size() > MAX_TEAMS) {
			return null;
		}
		List<Integer> teamIds = new ArrayList<>();
		for (JsonNode id : ids) {
			if (!id.isIntegralNumber() || !id.canConvertToInt() || !teams.byId().containsKey(id.intValue())) {
				return null;
			}
			if (!teamIds.contains(id.intValue())) {
				teamIds.add(id.intValue());
			}
		}
		Boolean lineup = bool(body, "lineup");
		Boolean bigChange = bool(body, "bigChange");
		Boolean result = bool(body, "result");
		Boolean gameDeadline = bool(body, "gameDeadline");
		if (lineup == null || bigChange == null || result == null || gameDeadline == null) {
			return null;
		}
		return new Alerts(List.copyOf(teamIds), lineup, bigChange, result, gameDeadline);
	}

	private static Boolean bool(JsonNode body, String field) {
		JsonNode n = body.get(field);
		return (n != null && n.isBoolean()) ? n.booleanValue() : null;
	}

}
