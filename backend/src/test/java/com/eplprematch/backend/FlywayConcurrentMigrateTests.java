package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;

import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.output.MigrateResult;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

// 8-b: ASG 인스턴스 여러 대가 같은 jar로 동시에 뜨면 각자 시작할 때 Flyway migrate를 돈다.
// PostgreSQL에서 Flyway는 advisory 잠금으로 한 번에 하나만 적용하게 한다. 빈 DB에 두 개를 동시에 돌려
// 둘 다 성공하고 V1~V(마지막)가 한 번씩만 적용되는지 본다(Spring 컨텍스트 없이, 앱과 같은 classpath:db/migration).
// 마이그레이션 수는 classpath 파일 수로 센다(V10 뉴스 열, V11 C2가 더해져도 그대로).
class FlywayConcurrentMigrateTests {

	@Test
	void twoInstancesMigratingAtOnceApplyEachVersionOnce() throws Exception {
		try (PostgreSQLContainer pg = new PostgreSQLContainer(DockerImageName.parse("postgres:16"))) {
			int count = new PathMatchingResourcePatternResolver().getResources("classpath:db/migration/V*__*.sql").length;
			assertThat(count).isGreaterThanOrEqualTo(10);
			pg.start();
			CyclicBarrier together = new CyclicBarrier(2);
			ExecutorService pool = Executors.newFixedThreadPool(2);
			try {
				List<Future<MigrateResult>> runs = new ArrayList<>();
				for (int i = 0; i < 2; i++) {
					runs.add(pool.submit(() -> {
						Flyway flyway = Flyway.configure()
							.dataSource(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword())
							.locations("classpath:db/migration")
							.load();
						together.await(30, TimeUnit.SECONDS);
						return flyway.migrate();
					}));
				}
				int applied = 0;
				for (Future<MigrateResult> run : runs) {
					MigrateResult result = run.get(120, TimeUnit.SECONDS);
					assertThat(result.success).isTrue();
					applied += result.migrationsExecuted;
				}
				// 한쪽이 전부 적용하고 다른 쪽은 잠금을 기다린 뒤 할 일이 없다 (나눠 적용해도 합은 파일 수)
				assertThat(applied).isEqualTo(count);
			} finally {
				pool.shutdownNow();
			}

			List<String> versions = new ArrayList<>();
			try (Connection c = DriverManager.getConnection(pg.getJdbcUrl(), pg.getUsername(), pg.getPassword());
					ResultSet rs = c.createStatement().executeQuery(
							"SELECT version FROM flyway_schema_history WHERE success ORDER BY installed_rank")) {
				while (rs.next()) {
					versions.add(rs.getString(1));
				}
			}
			assertThat(versions).containsExactlyElementsOf(IntStream.rangeClosed(1, count).mapToObj(String::valueOf).toList());
		}
	}

}
