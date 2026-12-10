package com.eplprematch.backend.bestxi;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.bestxi.BestXiQuery.Header;
import com.eplprematch.backend.bestxi.BestXiQuery.PickRow;
import com.eplprematch.backend.bestxi.BestXiQuery.PlayerRow;
import com.eplprematch.backend.bestxi.BestXiQuery.RoundWindow;
import com.eplprematch.backend.bestxi.BestXiQuery.SelectionRow;
import com.eplprematch.backend.bestxi.BestXiViews.Overview;
import com.eplprematch.backend.bestxi.BestXiViews.Pick;
import com.eplprematch.backend.bestxi.BestXiViews.RoundDetail;
import com.eplprematch.backend.bestxi.BestXiViews.Selection;
import com.eplprematch.backend.bestxi.BestXiViews.TopPlayer;
import com.eplprematch.backend.common.ItemsResponse;
import com.eplprematch.backend.config.AppProperties;
import com.eplprematch.backend.lineup.UsualPosition;
import com.eplprematch.backend.lineup.UsualPosition.Slot;
import com.eplprematch.backend.lineup.UsualPosition.Spot;
import com.eplprematch.backend.player.PlayerPhoto;
import com.eplprematch.backend.team.TeamDirectory;
import com.eplprematch.backend.team.TeamSummary;

/**
 * 베스트 11 (FPL 공식 라운드 베스트 11, V17). 이번 시즌(app.season)만 보인다. 저장된 라운드는 바뀌지 않는다.
 */
@RestController
class BestXiController {

	/** 선정 기준: FPL 라운드 점수 (FPL 공식 라운드 베스트 11) */
	static final String BASIS = "fpl-round-points";

	static final int MAX_ROUND = 38;

	static final int MAX_LIMIT = 50;

	static final List<String> POSITIONS = List.of("gkp", "def", "mid", "fwd");

	private static final List<String> FORMATION_LINES = List.of("DEF", "MID", "FWD");

	private final BestXiQuery query;

	private final TeamDirectory teams;

	private final AppProperties app;

	BestXiController(BestXiQuery query, TeamDirectory teams, AppProperties app) {
		this.query = query;
		this.teams = teams;
		this.app = app;
	}

	@GetMapping("/api/best-xi")
	Overview overview() {
		List<Integer> rounds = query.rounds(app.season());
		RoundDetail latest = rounds.isEmpty() ? null
				: detail(rounds.get(rounds.size() - 1)).orElse(null);
		return new Overview(app.season(), BASIS, rounds, latest);
	}

	@GetMapping("/api/best-xi/rounds/{round}")
	RoundDetail round(@PathVariable int round) {
		if (round < 1 || round > MAX_ROUND) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "round must be between 1 and " + MAX_ROUND);
		}
		return detail(round).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND,
				"Best XI for round " + round + " not found"));
	}

	@GetMapping("/api/best-xi/selections")
	ItemsResponse<Selection> selections(@RequestParam(required = false) String position,
			@RequestParam(defaultValue = "20") int limit) {
		if (position != null && !POSITIONS.contains(position)) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
					"position must be one of " + String.join(", ", POSITIONS));
		}
		if (limit < 1 || limit > MAX_LIMIT) {
			throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "limit must be between 1 and " + MAX_LIMIT);
		}
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<Selection> items = new ArrayList<>();
		String filter = (position != null) ? position.toUpperCase(Locale.ROOT) : null;
		for (SelectionRow row : query.selections(app.season(), filter, limit)) {
			// 공동 순위: 횟수가 앞 선수와 같으면 같은 rank, 아니면 지금까지의 인원 + 1 (1, 1, 3)
			int rank = (!items.isEmpty() && items.get(items.size() - 1).selections() == row.selections())
					? items.get(items.size() - 1).rank() : items.size() + 1;
			PlayerRow p = row.player();
			items.add(new Selection(rank, row.selections(), row.points(), row.lastRound(), p.id(), p.webName(),
					p.nameKo(), p.position(), teamById.get(p.teamId()), PlayerPhoto.url(p.apifootballId()),
					p.shirtNumber()));
		}
		return new ItemsResponse<>(items);
	}

	private Optional<RoundDetail> detail(int round) {
		int season = app.season();
		Optional<Header> header = query.header(season, round);
		if (header.isEmpty()) {
			return Optional.empty();
		}
		Header h = header.get();
		Map<Integer, TeamSummary> teamById = teams.byId();
		List<PickRow> rows = query.picks(season, round);
		RoundWindow window = new RoundWindow(round, h.deadlineAt(),
				query.deadline(season, round + 1).orElse(null));
		List<Integer> ids = rows.stream().map((r) -> r.player().id()).toList();
		List<Integer> apiIds = rows.stream().map((r) -> r.player().apifootballId()).filter(Objects::nonNull).toList();
		Map<Integer, List<BigDecimal>> ratings = query.ratings(season, window, apiIds);
		List<List<Slot>> lineups = query.actualLineups(season, window, ids, apiIds);
		List<Pick> picks = rows.stream().map((r) -> {
			PlayerRow p = r.player();
			BigDecimal rating = (p.apifootballId() != null) ? rating(ratings.getOrDefault(p.apifootballId(), List.of()))
					: null;
			Optional<Spot> usual = UsualPosition.usual(lineups, p.id(), p.apifootballId())
				.flatMap(UsualPosition.Usual::forApi);
			return new Pick(r.slot(), r.points(), p.id(), p.webName(), p.nameKo(), p.position(),
					teamById.get(p.teamId()), PlayerPhoto.url(p.apifootballId()), p.shirtNumber(), rating,
					usual.map(Spot::x).orElse(null), usual.map(Spot::y).orElse(null));
		}).toList();
		PlayerRow top = rows.stream()
			.map(PickRow::player)
			.filter((p) -> p.id() == h.topPlayerId())
			.findFirst()
			.orElseGet(() -> query.player(h.topPlayerId()));
		TopPlayer topPlayer = new TopPlayer(h.topPoints(), top.id(), top.webName(), top.nameKo(), top.position(),
				teamById.get(top.teamId()), PlayerPhoto.url(top.apifootballId()), top.shirtNumber());
		int total = rows.stream().mapToInt(PickRow::points).sum();
		return Optional.of(new RoundDetail(season, round, BASIS, h.deadlineAt(), formation(picks), total, topPlayer,
				picks));
	}

	/**
	 * 그 라운드 경기 평점 → 한 값. null(뛰었지만 평점 없음)은 빼고 원래 값(소수 둘째 자리)을 평균한 뒤 한 번만 소수 첫째 자리 HALF_UP으로
	 * 반올림한다(7.35 → 7.4, 7.35·8.10 → 7.725 → 7.7). 하나도 없으면 null
	 */
	static BigDecimal rating(List<BigDecimal> ratings) {
		List<BigDecimal> rated = ratings.stream().filter(Objects::nonNull).toList();
		if (rated.isEmpty()) {
			return null;
		}
		return rated.stream()
			.reduce(BigDecimal.ZERO, BigDecimal::add)
			.divide(BigDecimal.valueOf(rated.size()), 1, RoundingMode.HALF_UP);
	}

	/** 선정 당시 포지션을 센 DEF-MID-FWD (예: 4-5-1). position은 화면 자리 순서일 뿐이라 쓰지 않는다 */
	static String formation(List<Pick> picks) {
		return String.join("-", FORMATION_LINES.stream()
			.map((line) -> String.valueOf(picks.stream().filter((p) -> line.equals(p.position())).count()))
			.toList());
	}

}
