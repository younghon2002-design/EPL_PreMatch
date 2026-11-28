package com.eplprematch.backend.game;

import java.time.Clock;

import jakarta.servlet.http.HttpServletRequest;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import com.eplprematch.backend.common.ClientAddress;
import com.eplprematch.backend.common.PerMinuteLimiter;
import com.eplprematch.backend.common.SameOrigin;

/**
 * 게임 쓰기 요청의 앞단 검사 (뉴스 클릭과 같은 규칙·순서). 순서: 403(Origin) → 429(IP: 프로필 만들기·복구) → 401 → 429(프로필) →
 * 400 → 404 → 409.
 * <ul>
 * <li>Origin이 있으면 이 사이트여야 한다(SameOrigin). 쿠키는 SameSite=Lax라 다른 사이트의 POST에 안 붙지만 한 겹 더 막는다</li>
 * <li>제한은 메모리(PerMinuteLimiter)로 서버마다 센다. IP는 ClientAddress(X-Forwarded-For 마지막 값). IP·누가 했는지는 DB·로그에
 * 남기지 않는다</li>
 * </ul>
 */
@Component
class GameGuard {

	static final String LOAD_TEST_HEADER = "X-Load-Test";

	private final GameProperties.Limits limits;

	private final PerMinuteLimiter profilesPerIp;

	private final PerMinuteLimiter restoresPerIp;

	private final PerMinuteLimiter recoveryCodesPerIp;

	private final PerMinuteLimiter savesPerProfile;

	GameGuard(GameProperties props, Clock gameClock) {
		this.limits = props.limits();
		this.profilesPerIp = new PerMinuteLimiter(limits.profilesPerIpPerMinute(), gameClock);
		this.restoresPerIp = new PerMinuteLimiter(limits.restoresPerIpPerMinute(), gameClock);
		this.recoveryCodesPerIp = new PerMinuteLimiter(limits.restoresPerIpPerMinute(), gameClock);
		this.savesPerProfile = new PerMinuteLimiter(limits.savesPerProfilePerMinute(), gameClock);
	}

	void sameOrigin(HttpServletRequest request) {
		if (!SameOrigin.matches(request)) {
			throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Origin is not this site");
		}
	}

	void profileCreate(HttpServletRequest request) {
		if (!profilesPerIp.tryAcquire(ClientAddress.of(request))) {
			throw tooMany("More than " + limits.profilesPerIpPerMinute()
					+ " new profiles a minute from this address; try again later");
		}
	}

	void restore(HttpServletRequest request) {
		if (!restoresPerIp.tryAcquire(ClientAddress.of(request))) {
			throw tooMany("More than " + limits.restoresPerIpPerMinute()
					+ " recovery attempts a minute from this address; try again later");
		}
	}

	/**
	 * 복구 코드 새로 받기: 복구와 같은 IP당 분당 상한(따로 센다). 새 코드는 다른 세션을 모두 끊으므로 훔친 쿠키로 되풀이하지 못하게(리뷰 ⑨).
	 * 지금 복구 코드를 요구하지는 않는다(코드를 잃어버린 사람이 새로 받지 못하게 된다)
	 */
	void newRecoveryCode(HttpServletRequest request) {
		if (!recoveryCodesPerIp.tryAcquire(ClientAddress.of(request))) {
			throw tooMany("More than " + limits.restoresPerIpPerMinute()
					+ " new recovery codes a minute from this address; try again later");
		}
	}

	void save(GameUser user) {
		if (!savesPerProfile.tryAcquire(Long.toString(user.profileId()))) {
			throw tooMany("More than " + limits.savesPerProfilePerMinute()
					+ " prediction saves a minute for this profile; try again later");
		}
	}

	/** 부하 테스트(k6) 표시: k6- 닉네임을 허용하고 load_test로 저장한다. 비밀이 아니다(표시일 뿐, 실제 사용자 보호용) */
	static boolean loadTest(HttpServletRequest request) {
		return "k6".equals(request.getHeader(LOAD_TEST_HEADER));
	}

	private static ResponseStatusException tooMany(String detail) {
		return new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, detail);
	}

}
