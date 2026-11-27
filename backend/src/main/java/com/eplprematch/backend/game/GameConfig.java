package com.eplprematch.backend.game;

import java.time.Clock;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 게임의 시각(킥오프 마감, KST 날짜·주, 세션 만료). 테스트가 바꿀 수 있게 빈으로 둔다 */
@Configuration
class GameConfig {

	@Bean
	Clock gameClock() {
		return Clock.systemUTC();
	}

}
