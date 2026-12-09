package com.eplprematch.backend.bestxi;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 베스트 11 응답 (V17, docs/intent/stage-best-xi-ratings.md). 선정 기준은 basis "fpl-round-points"(FPL 라운드 점수, FPL 공식
 * 라운드 베스트 11)다. round는 FPL 라운드(게임위크) 번호라 연기 경기가 옮겨지면 경기 목록의 matchday와 다를 수 있다.
 * 선수 칸(id·webName·nameKo·position·team·photoUrl·shirtNumber)은 기존 선수 요약과 같은 평평한 모양이다.
 */
public final class BestXiViews {

	private BestXiViews() {
	}

	/** GET /api/best-xi. rounds는 저장된 라운드 오름차순, latest는 그 마지막 라운드(없으면 rounds []·latest null) */
	public record Overview(int season, String basis, List<Integer> rounds, RoundDetail latest) {

	}

	/**
	 * GET /api/best-xi/rounds/{round}. deadlineAt은 FPL 라운드 마감 시각, formation은 11명의 선정 당시 포지션을 센 DEF-MID-FWD,
	 * totalPoints는 11명 점수 합. players는 slot(FPL 화면 자리 순서) 순 11명
	 */
	public record RoundDetail(int season, int round, String basis, Instant deadlineAt, String formation,
			int totalPoints, TopPlayer topPlayer, List<Pick> players) {

	}

	/**
	 * 베스트 11 한 자리. points·position·team은 선정 당시 값(스냅숏), 이름·사진·등번호는 지금 players 값. 12-09부터 끝에 셋:
	 * rating은 그 라운드에 뛴 경기의 API-Football 평점(두 경기면 평균, 소수 첫째 자리 HALF_UP, 평점이 없거나 짝이 없으면 null),
	 * usualX·usualY는 그 라운드까지 이번 시즌 실제 선발 grid로 구한 평소 자리(0~1, x 0 = 그 팀 왼쪽, y 0 = 골키퍼, 소수 셋째 자리,
	 * 선발 3경기 미만이면 null. 정의는 UsualPosition)
	 */
	public record Pick(int slot, int points, Integer id, String webName, String nameKo, String position,
			TeamSummary team, String photoUrl, Short shirtNumber, BigDecimal rating, Double usualX, Double usualY) {

	}

	/** 라운드 최고 선수(MVP). 11명 안이면 그 자리의 선정 당시 position·team, 아니면 지금 값 */
	public record TopPlayer(int points, Integer id, String webName, String nameKo, String position, TeamSummary team,
			String photoUrl, Short shirtNumber) {

	}

	/**
	 * 선정 횟수 순위 한 행. selections는 이번 시즌 베스트 11에 든 횟수, points는 그 라운드들 점수 합, lastRound는 마지막으로 든
	 * 라운드. rank는 selections만 보는 공동 순위(1, 1, 3). position은 마지막 선정 당시 포지션(필터가 있으면 그 포지션),
	 * team은 지금 소속
	 */
	public record Selection(int rank, int selections, int points, int lastRound, Integer id, String webName,
			String nameKo, String position, TeamSummary team, String photoUrl, Short shirtNumber) {

	}

}
