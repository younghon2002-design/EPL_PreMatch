package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.stereotype.Repository;

/**
 * API-Football 선수 평점(V17 match_player_ratings)을 읽는다. 경기·팀마다 가장 새 원본의 행만 보이는 뷰
 * current_match_player_ratings를 쓰고(적재 계정에 DELETE가 없어 새 원본에서 빠진 선수 행이 표에 남는다), 선수 짝은
 * players.apifootball_id(사진과 같은 키)다. 뛰었지만 평점이 없는 행은 키가 있고 값이 null이다.
 */
@Repository
public class RatingQuery {

	private static final String FOR_MATCH = """
			SELECT apifootball_player_id, rating FROM current_match_player_ratings WHERE match_id = ?
			""";

	private static final String FOR_PLAYER = """
			SELECT match_id, rating FROM current_match_player_ratings WHERE apifootball_player_id = ?
			""";

	private final JdbcTemplate jdbc;

	RatingQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 그 경기의 {API-Football 선수 id: 평점 또는 null} */
	public Map<Integer, BigDecimal> forMatch(int matchId) {
		Map<Integer, BigDecimal> out = new HashMap<>();
		jdbc.query(FOR_MATCH, (RowCallbackHandler) (rs) -> out.put(rs.getInt(1), rs.getBigDecimal(2)), matchId);
		return out;
	}

	/** 그 선수의 {match_id: 평점 또는 null}. 짝이 없으면(apifootballId null) 빈 맵 */
	public Map<Integer, BigDecimal> forPlayer(Integer apifootballId) {
		Map<Integer, BigDecimal> out = new HashMap<>();
		if (apifootballId != null) {
			jdbc.query(FOR_PLAYER, (RowCallbackHandler) (rs) -> out.put(rs.getInt(1), rs.getBigDecimal(2)),
					apifootballId);
		}
		return out;
	}

	/** null이 아닌 평점의 단순 평균(소수 둘째 자리, HALF_UP). 하나도 없으면 null */
	public static BigDecimal average(List<BigDecimal> ratings) {
		List<BigDecimal> rated = ratings.stream().filter(Objects::nonNull).toList();
		if (rated.isEmpty()) {
			return null;
		}
		return rated.stream()
			.reduce(BigDecimal.ZERO, BigDecimal::add)
			.divide(BigDecimal.valueOf(rated.size()), 2, RoundingMode.HALF_UP);
	}

}
