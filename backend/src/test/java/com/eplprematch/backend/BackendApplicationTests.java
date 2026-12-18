package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;
import java.util.stream.IntStream;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import com.eplprematch.backend.team.TeamRepository;

// DB 접속 정보는 Testcontainers가 넣으므로 .env 없이도 돈다
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@Import(TestcontainersConfiguration.class)
class BackendApplicationTests {

	@Autowired
	private JdbcTemplate jdbc;

	@Autowired
	private TeamRepository teams;

	@Test
	void contextLoads() {
	}

	@Test
	void flywayCreatesTwelveTables() {
		List<String> tables = jdbc.queryForList("""
				SELECT table_name FROM information_schema.tables
				WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
				  AND table_name <> 'flyway_schema_history'
				""", String.class);
		assertThat(tables).containsExactlyInAnyOrder("teams", "players", "matches", "standings", "team_elo",
				"player_match_stats", "lineups", "predictions", "vote_counts", "match_stats", "collection_runs",
				"news_articles", "fduk_results", "prediction_history", "model_results",
				// V11 C2 예측 게임
				"game_profiles", "game_sessions", "game_ledger", "game_picks", "game_season_picks", "game_owned_items",
				// V15 선수 이적, V16 선수 경력 (12-1)
				"transfers", "player_careers",
				// V17 베스트 11·선수 평점 (12-5). 뷰 current_match_player_ratings는 BASE TABLE이 아니라 여기 없다
				"best_xi_rounds", "best_xi_players", "match_player_ratings",
				// V21 조합(폴더) 예측 (12-19)
				"game_combos");
	}

	@Test
	void teamsSeedHasTwentyRows() {
		assertThat(teams.count()).isEqualTo(20);
	}

	@Test
	void brightonKoreanName() {
		assertThat(teams.findById(397)).hasValueSatisfying((team) -> assertThat(team.getNameKo()).isEqualTo("브라이턴"));
	}

	@Test
	void flywayAppliedAllMigrations() throws Exception {
		// V1~V(마지막) 모두 (classpath 파일 수로 센다: V10 뉴스 열, V11 C2가 더해져도 그대로)
		int count = new PathMatchingResourcePatternResolver().getResources("classpath:db/migration/V*__*.sql").length;
		assertThat(count).isGreaterThanOrEqualTo(10);
		assertThat(jdbc.queryForList("SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank",
				String.class))
			.containsExactlyElementsOf(IntStream.rangeClosed(1, count).mapToObj(String::valueOf).toList());
	}

	// V3: 출처 없는 기사와 상태 없는 수집 기록은 넣을 수 없다
	@Test
	@Transactional
	void v3RejectsNullNewsSource() {
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO news_articles (article_id, source, title, url, published_at)
				VALUES (repeat('a', 64), NULL, 't', 'https://example.com/null-source', now())
				""")).isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("source");
	}

	@Test
	@Transactional
	void v3RejectsNullRunStatus() {
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO collection_runs (source, started_at, status) VALUES ('collect-x', now(), NULL)
				""")).isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("status");
	}

	@Test
	@Transactional
	void predictionsRejectProbabilitiesNotSummingToOne() {
		jdbc.update("""
				INSERT INTO matches (match_id, season, matchday, kickoff_at, home_team_id, away_team_id, status)
				VALUES (1, 2026, 1, now(), 57, 61, 'TIMED')
				""");
		jdbc.update("""
				INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at)
				VALUES (1, 'ok', 0.5, 0.3, 0.2, now())
				""");
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO predictions (match_id, model_version, p_home, p_draw, p_away, predicted_at)
				VALUES (1, 'bad', 0.5, 0.3, 0.3, now())
				""")).isInstanceOf(DataIntegrityViolationException.class).hasMessageContaining("predictions_sum_check");
	}

}
