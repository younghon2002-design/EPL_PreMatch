package com.eplprematch.backend.player;

import java.time.Instant;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface PlayerMatchStatRepository extends JpaRepository<PlayerMatchStat, PlayerMatchStat.Key> {

	/** 팀의 시즌 경기별 선발 선수 포지션 (주요 선발 줄 구성 계산용) */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$StartedRow(s.matchId, m.kickoffAt, p.position)
			from PlayerMatchStat s join Match m on m.matchId = s.matchId join Player p on p.playerId = s.playerId
			where s.teamId = :teamId and s.started = true and m.season = :season
			""")
	List<StartedRow> findStartedPositions(Integer teamId, Short season);

	/** 팀의 시즌 선수별 선발 수·출전 시간 합 (그 팀 소속으로 뛴 기록만) */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$SeasonTotal(
			    s.playerId, sum(case when s.started = true then 1 else 0 end), sum(s.minutes))
			from PlayerMatchStat s join Match m on m.matchId = s.matchId
			where s.teamId = :teamId and m.season = :season
			group by s.playerId
			""")
	List<SeasonTotal> findSeasonTotals(Integer teamId, Short season);

	record StartedRow(Integer matchId, Instant kickoffAt, String position) {

	}

	record SeasonTotal(Integer playerId, Long starts, Long minutes) {

	}

}
