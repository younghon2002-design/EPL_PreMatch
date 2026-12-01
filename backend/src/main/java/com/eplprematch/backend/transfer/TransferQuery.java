package com.eplprematch.backend.transfer;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.team.TeamSummary;
import com.eplprematch.backend.transfer.TransferViews.PlayerTransfer;
import com.eplprematch.backend.transfer.TransferViews.Side;
import com.eplprematch.backend.transfer.TransferViews.TeamTransfer;
import com.eplprematch.backend.transfer.TransferViews.TeamTransfers;
import com.eplprematch.backend.transfer.TransferViews.TransferPlayer;

/**
 * 위키백과 이적(V15 transfers)을 읽는다. 원본에서 사라진 행(removed_at)은 뺀다. 순서는 날짜 최신순 → 적재 순.
 */
@Repository
public class TransferQuery {

	private static final String COLUMNS = """
			t.transfer_date, t.window_code, t.kind, t.from_team_id, t.from_name, t.to_team_id, t.to_name, t.fee_text,
			t.fee_type, t.loan_end_date, t.source_url""";

	private static final String FOR_PLAYER = "SELECT " + COLUMNS + """
			 FROM transfers t
			WHERE t.player_id = ? AND t.removed_at IS NULL
			ORDER BY t.transfer_date DESC, t.transfer_id DESC
			""";

	private static final String LATEST_WINDOW = "SELECT max(window_code) FROM transfers WHERE removed_at IS NULL";

	private static final String FOR_TEAM = "SELECT " + COLUMNS + """
			, p.player_id, p.web_name, p.name_ko, p.apifootball_id, t.player_name
			FROM transfers t
			LEFT JOIN players p ON p.player_id = t.player_id
			WHERE t.window_code = ? AND t.removed_at IS NULL AND (t.to_team_id = ? OR t.from_team_id = ?)
			ORDER BY t.transfer_date DESC, t.transfer_id DESC
			""";

	private final JdbcTemplate jdbc;

	TransferQuery(JdbcTemplate jdbc) {
		this.jdbc = jdbc;
	}

	/** 선수 페이지 transfers (모든 적재된 창). 없으면 빈 목록 */
	public List<PlayerTransfer> forPlayer(int playerId, Map<Integer, TeamSummary> teamById) {
		return jdbc.query(FOR_PLAYER,
				(rs, i) -> new PlayerTransfer(rs.getObject("transfer_date", LocalDate.class),
						rs.getString("window_code"), rs.getString("kind"),
						side(rs, "from_team_id", "from_name", teamById), side(rs, "to_team_id", "to_name", teamById),
						rs.getString("fee_text"), rs.getString("fee_type"),
						rs.getObject("loan_end_date", LocalDate.class), rs.getString("source_url")),
				playerId);
	}

	/** 팀 상세 transfers. 적재된 이적이 하나도 없으면 null, 창은 있는데 그 팀 행이 없으면 in·out이 빈 목록 */
	public TeamTransfers forTeam(int teamId, Map<Integer, TeamSummary> teamById) {
		String window = jdbc.queryForObject(LATEST_WINDOW, String.class);
		if (window == null) {
			return null;
		}
		List<TeamTransfer> in = new ArrayList<>();
		List<TeamTransfer> out = new ArrayList<>();
		jdbc.query(FOR_TEAM, (ResultSet rs) -> {
			boolean incoming = Integer.valueOf(teamId).equals(rs.getObject("to_team_id", Integer.class));
			Side other = incoming ? side(rs, "from_team_id", "from_name", teamById)
					: side(rs, "to_team_id", "to_name", teamById);
			Integer playerId = rs.getObject("player_id", Integer.class);
			TransferPlayer player = (playerId == null) ? null
					: new TransferPlayer(playerId, rs.getString("web_name"), rs.getString("name_ko"),
							PlayerPhoto.url(rs.getObject("apifootball_id", Integer.class)));
			TeamTransfer row = new TeamTransfer(rs.getObject("transfer_date", LocalDate.class), rs.getString("kind"),
					player, rs.getString("player_name"), other, rs.getString("fee_text"), rs.getString("fee_type"),
					rs.getObject("loan_end_date", LocalDate.class), rs.getString("source_url"));
			(incoming ? in : out).add(row);
		}, window, teamId, teamId);
		return new TeamTransfers(window, in, out);
	}

	private static Side side(ResultSet rs, String teamColumn, String nameColumn, Map<Integer, TeamSummary> teamById)
			throws SQLException {
		Integer teamId = rs.getObject(teamColumn, Integer.class);
		return new Side((teamId == null) ? null : teamById.get(teamId), rs.getString(nameColumn));
	}

}
