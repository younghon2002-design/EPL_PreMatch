package com.eplprematch.backend.game;

import java.util.function.Supplier;

import org.springframework.dao.PessimisticLockingFailureException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

/**
 * 게임 쓰기 트랜잭션. main 코드에 @Transactional이 없어서 TransactionTemplate으로 명시한다(트랜잭션 밖의 SELECT … FOR UPDATE는
 * 자동 커밋으로 잠금이 바로 풀린다). 첫 문장에서 lock_timeout을 걸고, 잠금을 그 안에 못 얻으면 503.
 * <p>
 * 잠금 순서: 포인트를 바꾸는 모든 쓰기는 프로필 행(game_profiles)을 먼저 잠근다(FOR NO KEY UPDATE: FK 검사의 KEY SHARE와 부딪히지
 * 않는다). 정산도 프로필 단위라 프로필 삭제(연쇄 삭제)와 서로 기다리는 일이 없다.
 */
@Component
class GameTx {

	private final TransactionTemplate tx;

	private final JdbcTemplate jdbc;

	private final long lockTimeoutMillis;

	GameTx(TransactionTemplate tx, JdbcTemplate jdbc, GameProperties props) {
		this.tx = tx;
		this.jdbc = jdbc;
		this.lockTimeoutMillis = props.lockTimeout().toMillis();
	}

	<T> T run(Supplier<T> work) {
		try {
			return tx.execute((status) -> {
				jdbc.execute("SET LOCAL lock_timeout = '" + lockTimeoutMillis + "ms'");
				return work.get();
			});
		}
		catch (PessimisticLockingFailureException ex) {
			throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Busy; try again in a moment", ex);
		}
	}

	/** 잠금 쿼리를 부르기 전에: 트랜잭션 안인지 (밖이면 잠금이 바로 풀리므로 코드 실수) */
	static void requireTransaction() {
		if (!TransactionSynchronizationManager.isActualTransactionActive()) {
			throw new IllegalStateException("game lock outside a transaction");
		}
	}

}
