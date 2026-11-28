package com.eplprematch.backend.game;

import java.time.Duration;
import java.time.Instant;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * C2 예측 게임 설정 (app.game.*). 기본값은 코드에 있어 EC2 환경변수를 더하지 않는다(web-bootstrap.sh의 키 목록 그대로).
 * <ul>
 * <li>season-deadline: 시즌 특별 예측 마감(UTC). 지나면 409</li>
 * <li>session-ttl: 마지막 사용 뒤 이만큼 지나면 쿠키 세션 만료(사용 시각은 하루 1번만 갱신)</li>
 * <li>lock-timeout: 게임 트랜잭션이 행 잠금을 기다리는 최대 시간. 넘으면 503</li>
 * <li>settle.*: 웹 요청 한 번이 하는 전체 정산의 상한(끝난 경기 수·시도하는 프로필 수·시간)과 서버마다의 간격. 남은 것은 다음
 * 요청이 잇는다</li>
 * <li>limits.*: 분당 상한(서버마다 메모리로 센다. 서버 N대면 N배까지 느슨)</li>
 * <li>cache-ttl: 게임 읽기의 서버별 캐시(시즌 경기 요약·모델 기준선·시즌 선택지, GameReadCache). 0이면 캐시하지 않는다</li>
 * </ul>
 */
@ConfigurationProperties("app.game")
public record GameProperties(@DefaultValue("2027-01-31T23:59:00Z") String seasonDeadline,
		@DefaultValue("90d") Duration sessionTtl, @DefaultValue("2s") Duration lockTimeout, @DefaultValue Settle settle,
		@DefaultValue Limits limits, @DefaultValue("10s") Duration cacheTtl) {

	public record Settle(@DefaultValue("5s") Duration interval, @DefaultValue("2") int maxMatches,
			@DefaultValue("200") int maxProfiles, @DefaultValue("150ms") Duration maxTime) {
	}

	public record Limits(@DefaultValue("30") int profilesPerIpPerMinute, @DefaultValue("10") int restoresPerIpPerMinute,
			@DefaultValue("30") int savesPerProfilePerMinute) {
	}

	public Instant seasonDeadlineInstant() {
		return Instant.parse(seasonDeadline);
	}

}
