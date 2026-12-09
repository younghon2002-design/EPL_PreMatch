package com.eplprematch.backend.player;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * 선수 검색 (12-09, GET /api/players/search). 리그에 남은 선수(약 570명)를 한 번에 읽어 Java에서 맞춘다.
 * 악센트를 DB 확장(unaccent) 없이 무시하려는 것이고, 행 수가 적어 인덱스는 두지 않는다.
 * <ul>
 * <li>대상 이름: name_ko, known_name, web_name, first_name + second_name. 이름마다 {@link SearchText#keys}로 키를 만든다</li>
 * <li>등급: 0 키와 정확히 같음 → 1 키가 검색어로 시작 → 2 키가 검색어를 포함. 어느 것도 아니면 뺀다</li>
 * <li>순서: 등급 → 이번 시즌 출전 시간(players.minutes) 많은 순 → web_name → player_id. 최대 {@link #MAX_RESULTS}명</li>
 * <li>제외: 스쿼드 화면과 같은 기준 {@link PlayerStatus#NOT_IN_SQUAD}(u·n). status가 NULL이면 {@link PlayerStatus#inSquad}처럼 남긴다</li>
 * </ul>
 * 검색어는 로그에 남기지 않는다.
 */
@Component
class PlayerSearch {

	static final int MAX_RESULTS = 8;

	private static final String SQL = """
			SELECT player_id, team_id, web_name, first_name, second_name, known_name, name_ko, position, minutes,
			       apifootball_id
			FROM players
			WHERE status IS NULL OR status NOT IN (:excluded)
			""";

	private static final Comparator<Hit> ORDER = Comparator.comparingInt(Hit::tier)
		.thenComparing(Comparator.comparingInt(Hit::minutes).reversed())
		.thenComparing(Hit::webName)
		.thenComparingInt(Hit::id);

	private final NamedParameterJdbcTemplate jdbc;

	PlayerSearch(NamedParameterJdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	record Hit(int id, int teamId, String webName, String nameKo, String position, int minutes,
			Integer apifootballId, int tier) {
	}

	/** query는 {@link SearchText#normalize}를 거친 빈 문자열이 아닌 값 */
	List<Hit> find(String query) {
		MapSqlParameterSource params = new MapSqlParameterSource("excluded", PlayerStatus.NOT_IN_SQUAD);
		List<Hit> hits = new ArrayList<>();
		jdbc.query(SQL, params, (ResultSet rs) -> {
			int tier = tier(query, rs);
			if (tier >= 0) {
				hits.add(new Hit(rs.getInt("player_id"), rs.getInt("team_id"), rs.getString("web_name"),
						rs.getString("name_ko"), rs.getString("position"), rs.getInt("minutes"),
						rs.getObject("apifootball_id", Integer.class), tier));
			}
		});
		return hits.stream().sorted(ORDER).limit(MAX_RESULTS).toList();
	}

	private static int tier(String query, ResultSet rs) throws SQLException {
		String fullName = join(rs.getString("first_name"), rs.getString("second_name"));
		return tier(query, rs.getString("name_ko"), rs.getString("known_name"), rs.getString("web_name"), fullName);
	}

	/** 맞지 않으면 -1 */
	static int tier(String query, String... names) {
		int best = -1;
		for (String name : names) {
			for (String key : SearchText.keys(name)) {
				int tier = key.equals(query) ? 0 : key.startsWith(query) ? 1 : key.contains(query) ? 2 : -1;
				if (tier >= 0 && (best < 0 || tier < best)) {
					best = tier;
				}
			}
		}
		return best;
	}

	private static String join(String first, String second) {
		if (first == null) {
			return second;
		}
		return (second == null) ? first : first + " " + second;
	}

}
