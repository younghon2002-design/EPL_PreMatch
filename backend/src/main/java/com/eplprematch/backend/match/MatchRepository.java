package com.eplprematch.backend.match;

import java.time.Instant;
import java.util.List;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;

public interface MatchRepository extends JpaRepository<Match, Integer>, JpaSpecificationExecutor<Match> {

	/** 두 팀의 그 시즌 종료된 맞대결(홈·원정 무관) 중 before 이전 킥오프, 최신순 */
	@Query("""
			select m from Match m
			where m.season = :season and m.status = 'FINISHED' and m.kickoffAt < :before
			  and ((m.homeTeamId = :teamA and m.awayTeamId = :teamB) or (m.homeTeamId = :teamB and m.awayTeamId = :teamA))
			order by m.kickoffAt desc, m.matchId desc
			""")
	List<Match> findHeadToHead(Short season, Integer teamA, Integer teamB, Instant before, Pageable pageable);

	List<Match> findBySeasonAndStatus(Short season, String status);

}
