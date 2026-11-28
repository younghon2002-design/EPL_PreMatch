package com.eplprematch.backend.game;

import java.sql.SQLException;
import java.util.Set;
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
 * 503 판정은 SQLState로 한다: spring-jdbc 7의 기본 번역기(SQLStateSQLExceptionTranslator)는 상태 분류 40·61만 잠금 실패로 보아
 * PostgreSQL lock_timeout(55P03)은 UncategorizedSQLException(→ 500)이 되기 때문이다. 55P03(잠금 대기 초과)·40P01(데드락)·
 * 40001(직렬화 실패)이면 503 Busy, 나머지는 그대로 던진다.
 * <p>
 * 잠금 순서: 포인트를 바꾸는 모든 쓰기는 프로필 행(game_profiles)을 먼저 잠근다(FOR NO KEY UPDATE: FK 검사의 KEY SHARE와 부딪히지
 * 않는다). 정산도 프로필 단위라 프로필 삭제(연쇄 삭제)와 서로 기다리는 일이 없다.
 */
@Component
class GameTx {

	static final String BUSY = "Busy; try again in a moment";

	/** 잠시 뒤 다시 하면 되는 실패: 55P03 lock_not_available, 40P01 deadlock_detected, 40001 serialization_failure */
	static final Set<String> BUSY_STATES = Set.of("55P03", "40P01", "40001");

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
		catch (RuntimeException ex) {
			if (busy(ex)) {
				throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, BUSY, ex);
			}
			throw ex;
		}
	}

	/** 원인 사슬에 BUSY_STATES의 SQLException이 있나 (또는 스프링이 이미 잠금 실패로 분류했나) */
	static boolean busy(Throwable ex) {
		if (ex instanceof PessimisticLockingFailureException) {
			return true;
		}
		for (Throwable t = ex; t != null; t = (t.getCause() == t) ? null : t.getCause()) {
			if (t instanceof SQLException sql && BUSY_STATES.contains(sql.getSQLState())) {
				return true;
			}
		}
		return false;
	}

	/** 잠금 쿼리를 부르기 전에: 트랜잭션 안인지 (밖이면 잠금이 바로 풀리므로 코드 실수) */
	static void requireTransaction() {
		if (!TransactionSynchronizationManager.isActualTransactionActive()) {
			throw new IllegalStateException("game lock outside a transaction");
		}
	}

}
