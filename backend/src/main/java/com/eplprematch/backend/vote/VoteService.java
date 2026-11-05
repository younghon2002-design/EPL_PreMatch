package com.eplprematch.backend.vote;

import java.time.Instant;
import java.util.Map;
import java.util.Set;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.match.Match;
import com.eplprematch.backend.match.MatchRepository;
import com.eplprematch.backend.match.Outcome;

/**
 * 팬 투표 (기획서 6절). 예정 경기(SCHEDULED·TIMED)이고 킥오프 전일 때만 받는다.
 */
@Service
public class VoteService {

	static final Set<String> OPEN_STATUSES = Set.of("SCHEDULED", "TIMED");

	// 선택지별로 고정된 SQL만 쓴다(사용자 입력을 SQL에 넣지 않음). 행이 없으면 만들고, 있으면 DB에서 한 문장으로 1을 더한다
	private static final Map<Outcome, String> UPSERT = Map.of(Outcome.HOME, upsert("home"), Outcome.DRAW,
			upsert("draw"), Outcome.AWAY, upsert("away"));

	private final MatchRepository matches;

	private final JdbcTemplate jdbc;

	VoteService(MatchRepository matches, JdbcTemplate jdbc) {
		this.matches = matches;
		this.jdbc = jdbc;
	}

	public static boolean isOpen(Match match, Instant now) {
		return OPEN_STATUSES.contains(match.getStatus()) && match.getKickoffAt().isAfter(now);
	}

	public VoteTotals vote(int matchId, String choice) {
		Match match = matches.findById(matchId)
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Match " + matchId + " not found"));
		Outcome outcome = parse(choice);
		if (!OPEN_STATUSES.contains(match.getStatus())) {
			throw new ResponseStatusException(HttpStatus.CONFLICT,
					"Voting is closed: match status is " + match.getStatus());
		}
		if (!match.getKickoffAt().isAfter(Instant.now())) {
			throw new ResponseStatusException(HttpStatus.CONFLICT, "Voting is closed: kickoff has passed");
		}
		return jdbc.queryForObject(UPSERT.get(outcome),
				(rs, n) -> VoteTotals.of(rs.getInt("home"), rs.getInt("draw"), rs.getInt("away")), matchId);
	}

	private static Outcome parse(String choice) {
		if (choice != null) {
			for (Outcome o : Outcome.values()) {
				if (o.name().equals(choice)) {
					return o;
				}
			}
		}
		throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "choice must be one of HOME, DRAW, AWAY");
	}

	private static String upsert(String column) {
		return "INSERT INTO vote_counts (match_id, " + column + ") VALUES (?, 1) "
				+ "ON CONFLICT (match_id) DO UPDATE SET " + column + " = vote_counts." + column + " + 1, "
				+ "updated_at = now() RETURNING home, draw, away";
	}

}
