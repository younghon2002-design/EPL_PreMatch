package com.eplprematch.backend.player;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Optional;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

import com.eplprematch.backend.match.Match;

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

	/** 팀의 이번 시즌 끝난 경기 id, 킥오프가 늦은 것부터 (PlayerShareService의 age 0, 1, 2 …) */
	@Query("""
			select m.matchId from Match m
			where m.season = :season and m.status = 'FINISHED' and (m.homeTeamId = :teamId or m.awayTeamId = :teamId)
			order by m.kickoffAt desc, m.matchId desc
			""")
	List<Integer> findFinishedMatchIds(Integer teamId, Short season);

	/** 팀의 시즌 경기별 선수 xg·xa·출전 시간과 지금 포지션 (그 팀 소속으로 뛴 기록만, PlayerShareService) */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$ShareMatchRow(
			    s.playerId, p.position, s.matchId, s.xg, s.xa, s.minutes)
			from PlayerMatchStat s join Match m on m.matchId = s.matchId join Player p on p.playerId = s.playerId
			where s.teamId = :teamId and m.season = :season
			""")
	List<ShareMatchRow> findShareRows(Integer teamId, Short season);

	Optional<PlayerMatchStat> findByPlayerIdAndMatchId(Integer playerId, Integer matchId);

	/** 경기의 득점 선수 (goals > 0), 득점 많은 순 → 이름순. 선수 행이 없으면 webName은 null */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$ScorerRow(s.playerId, p.webName, s.teamId,
				s.goals, p.nameKo, p.apifootballId)
			from PlayerMatchStat s left join Player p on p.playerId = s.playerId
			where s.matchId = :matchId and s.goals > 0
			order by s.goals desc, p.webName asc
			""")
	List<ScorerRow> findScorers(Integer matchId);

	/** 선수의 before 이전 킥오프 종료 경기 기록, 최신순 (라인업 서랍 최근 경기) */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$StatWithMatch(s, m)
			from PlayerMatchStat s join Match m on m.matchId = s.matchId
			where s.playerId = :playerId and m.status = 'FINISHED' and m.kickoffAt < :before
			order by m.kickoffAt desc, m.matchId desc
			""")
	List<StatWithMatch> findFinishedBefore(Integer playerId, Instant before, Pageable pageable);

	/** 선수의 시즌 경기 기록, 킥오프 오름차순 (선수 페이지) */
	@Query("""
			select new com.eplprematch.backend.player.PlayerMatchStatRepository$StatWithMatch(s, m)
			from PlayerMatchStat s join Match m on m.matchId = s.matchId
			where s.playerId = :playerId and m.season = :season
			order by m.kickoffAt asc, m.matchId asc
			""")
	List<StatWithMatch> findSeasonLog(Integer playerId, Short season);

	record ScorerRow(Integer playerId, String webName, Integer teamId, Short goals, String nameKo,
			Integer apifootballId) {

	}

	record StatWithMatch(PlayerMatchStat stat, Match match) {

	}

	record StartedRow(Integer matchId, Instant kickoffAt, String position) {

	}

	record SeasonTotal(Integer playerId, Long starts, Long minutes) {

	}

	record ShareMatchRow(Integer playerId, String position, Integer matchId, BigDecimal xg, BigDecimal xa, Short minutes) {

	}

}
