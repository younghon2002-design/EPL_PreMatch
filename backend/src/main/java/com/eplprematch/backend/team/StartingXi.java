package com.eplprematch.backend.team;

import java.util.List;

/**
 * 팀 상세의 시즌 주요 선발.
 *
 * @param basis fpl-starts(경기별 FPL 선발 기록으로 계산) 또는 default(기록이 없어 4-3-3과 시즌 누적값 사용)
 * @param formation 항상 null. 실제 포메이션은 lineups(공식·실제) 기반으로 계산할 때만 채운다
 * @param lineConfig FPL 포지션 수로 센 줄 구성 "DEF-MID-FWD" (예: 4-5-1)
 * @param configMatches 대표 줄 구성이 나온 경기 수 (default면 0)
 * @param matchCount 줄 구성 계산에 쓴 유효 경기 수: 선발 11명, GKP 1명 (default면 0)
 */
public record StartingXi(String basis, String formation, String lineConfig, int configMatches, int matchCount,
		Lines lines) {

	public record Lines(List<Slot> gkp, List<Slot> def, List<Slot> mid, List<Slot> fwd) {

	}

	/**
	 * starts·minutes는 후보 정렬에 쓴 값: fpl-starts면 이 팀 소속 경기 기록의 합, default면 players 시즌 누적.
	 * nameKo·photoUrl·shirtNumber는 12-1 선수 정보
	 */
	public record Slot(Integer id, String webName, String position, String status, int starts, int minutes,
			String nameKo, String photoUrl, Short shirtNumber) {

	}

}
