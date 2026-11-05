package com.eplprematch.backend.match;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

import jakarta.persistence.criteria.Predicate;

import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;

import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.match.MatchSummary.PredictionSummary;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

@Service
public class MatchService {

	/** from·to 날짜 필터는 한국 시간 하루 경계로 해석한다 */
	static final ZoneId KST = ZoneId.of("Asia/Seoul");

	private static final Sort BY_KICKOFF = Sort.by("kickoffAt", "matchId");

	private final MatchRepository matches;

	private final PredictionRepository predictions;

	private final TeamDirectory teams;

	private final AppProperties app;

	MatchService(MatchRepository matches, PredictionRepository predictions, TeamDirectory teams, AppProperties app) {
		this.matches = matches;
		this.predictions = predictions;
		this.teams = teams;
		this.app = app;
	}

	/** 현재 시즌 경기. from·to는 KST 날짜(둘 다 포함), 나머지 조건은 null이면 걸지 않는다 */
	public List<MatchSummary> search(LocalDate from, LocalDate to, Integer teamId, Integer matchday) {
		Instant start = (from != null) ? from.atStartOfDay(KST).toInstant() : null;
		Instant end = (to != null) ? to.plusDays(1).atStartOfDay(KST).toInstant() : null;
		Specification<Match> spec = (root, query, cb) -> {
			List<Predicate> where = new ArrayList<>();
			where.add(cb.equal(root.get("season"), (short) app.season()));
			if (start != null) {
				where.add(cb.greaterThanOrEqualTo(root.get("kickoffAt"), start));
			}
			if (end != null) {
				where.add(cb.lessThan(root.get("kickoffAt"), end));
			}
			if (teamId != null) {
				where.add(cb.or(cb.equal(root.get("homeTeamId"), teamId), cb.equal(root.get("awayTeamId"), teamId)));
			}
			if (matchday != null) {
				where.add(cb.equal(root.get("matchday"), matchday.shortValue()));
			}
			return cb.and(where.toArray(Predicate[]::new));
		};
		return summarize(matches.findAll(spec, BY_KICKOFF));
	}

	/** 현재 시즌에서 지금 이후 킥오프하는 팀 경기, 킥오프 순 최대 limit개 */
	public List<MatchSummary> upcoming(Integer teamId, int limit) {
		Instant now = Instant.now();
		Specification<Match> spec = (root, query, cb) -> cb.and(cb.equal(root.get("season"), (short) app.season()),
				cb.greaterThan(root.get("kickoffAt"), now),
				cb.or(cb.equal(root.get("homeTeamId"), teamId), cb.equal(root.get("awayTeamId"), teamId)));
		return summarize(matches.findBy(spec, (q) -> q.sortBy(BY_KICKOFF).limit(limit).all()));
	}

	/** 경기 요약. 팀은 한 번, 예측(설정 모델)은 경기 id 묶음으로 한 번만 조회한다 (N+1 방지) */
	public List<MatchSummary> summarize(List<Match> rows) {
		if (rows.isEmpty()) {
			return List.of();
		}
		Map<Integer, TeamSummary> teamById = teams.byId();
		Map<Integer, Prediction> predictionByMatch = predictions
			.findByModelVersionAndMatchIdIn(app.prediction().modelVersion(), rows.stream().map(Match::getMatchId).toList())
			.stream()
			.collect(Collectors.toMap(Prediction::getMatchId, Function.identity()));
		return rows.stream().map((m) -> {
			Prediction p = predictionByMatch.get(m.getMatchId());
			PredictionSummary prediction = (p != null)
					? new PredictionSummary(p.getPHome(), p.getPDraw(), p.getPAway(), p.getPredictedAt()) : null;
			return new MatchSummary(m.getMatchId(), m.getSeason(), m.getMatchday(), m.getKickoffAt(), m.getStatus(),
					teamById.get(m.getHomeTeamId()), teamById.get(m.getAwayTeamId()), m.getHomeScore(),
					m.getAwayScore(), prediction);
		}).toList();
	}

}
