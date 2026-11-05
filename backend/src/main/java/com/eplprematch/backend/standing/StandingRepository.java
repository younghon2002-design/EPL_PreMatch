package com.eplprematch.backend.standing;

import java.util.Collection;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

public interface StandingRepository extends JpaRepository<Standing, Standing.Key> {

	List<Standing> findBySeasonOrderByPositionAsc(Short season);

	List<Standing> findBySeasonAndTeamIdIn(Short season, Collection<Integer> teamIds);

}
