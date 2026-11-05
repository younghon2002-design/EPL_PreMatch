package com.eplprematch.backend.lineup;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

public interface LineupRepository extends JpaRepository<Lineup, Lineup.Key> {

	List<Lineup> findByMatchId(Integer matchId);

}
