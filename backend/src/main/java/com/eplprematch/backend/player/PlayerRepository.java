package com.eplprematch.backend.player;

import java.util.Collection;
import java.util.List;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface PlayerRepository extends JpaRepository<Player, Integer> {

	List<Player> findByTeamIdOrderByMinutesDescWebNameAsc(Integer teamId);

	List<Player> findByTeamIdInAndStatusInOrderByMinutesDescWebNameAsc(Collection<Integer> teamIds,
			Collection<String> statuses);

	// 동률은 출전 시간이 적은 선수가 앞(같은 기록을 더 짧은 시간에 냄), 그다음 이름순
	@Query("select p from Player p order by p.goals desc, p.minutes asc, p.webName asc")
	List<Player> topByGoals(Pageable pageable);

	@Query("select p from Player p order by p.assists desc, p.minutes asc, p.webName asc")
	List<Player> topByAssists(Pageable pageable);

	@Query("select p from Player p order by (p.goals + p.assists) desc, p.minutes asc, p.webName asc")
	List<Player> topByPoints(Pageable pageable);

}
