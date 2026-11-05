package com.eplprematch.backend.vote;

import org.springframework.data.jpa.repository.JpaRepository;

/** 읽기 전용. 증가는 VoteService의 upsert로만 한다 */
public interface VoteCountRepository extends JpaRepository<VoteCount, Integer> {

}
