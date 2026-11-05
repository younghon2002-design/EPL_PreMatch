package com.eplprematch.backend.vote;

/**
 * 투표 집계. 경기 상세의 vote는 여기에 open(투표 가능 여부)을 더한 모양이다.
 */
public record VoteTotals(int home, int draw, int away, int total) {

	public static VoteTotals of(int home, int draw, int away) {
		return new VoteTotals(home, draw, away, home + draw + away);
	}

	public static VoteTotals of(VoteCount v) {
		return (v != null) ? of(v.getHome(), v.getDraw(), v.getAway()) : of(0, 0, 0);
	}

}
