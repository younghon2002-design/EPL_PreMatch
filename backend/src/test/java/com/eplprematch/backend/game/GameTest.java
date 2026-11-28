package com.eplprematch.backend.game;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;

import com.eplprematch.backend.TestcontainersConfiguration;

/**
 * C2 게임 테스트 클래스가 함께 쓰는 설정. 속성이 기존 테스트와 달라서 <b>게임 테스트끼리만 컨텍스트·컨테이너를 같이 쓴다</b>:
 * 정산 테스트가 경기 상태를 바꾸고 커밋해도 기존 경기 API 테스트에 영향이 없다. 정산 간격 제한은 0(요청마다 정산), 게임 읽기
 * 캐시도 0(경기를 바꾼 바로 다음 읽기가 그 값을 본다. 캐시 자체는 GameReadCacheTests).
 * 각 테스트는 GameDb.reset()으로 게임 테이블을 비우고 시작한다.
 */
@Target(ElementType.TYPE)
@Retention(RetentionPolicy.RUNTIME)
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused", "app.game.settle.interval=0s",
		"app.game.cache-ttl=0s" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
public @interface GameTest {
}
