package com.eplprematch.backend.transfer;

import java.time.LocalDate;
import java.util.List;

import com.eplprematch.backend.team.TeamSummary;

/**
 * 위키백과 이적 표(V15 transfers, 12-1 선수 정보)의 응답 모양. 출처 표시는 화면이 "출처: 위키백과 (CC BY-SA 4.0)"와
 * sourceUrl(적재한 판의 원문 주소)로 한다(결정 ④).
 */
public final class TransferViews {

	private TransferViews() {
	}

	/** 보낸·받은 팀 한쪽. team은 우리 팀이면 팀 요약, 아니면 null. name은 위키 표기 원문(예: "Unattached") */
	public record Side(TeamSummary team, String name) {

	}

	/**
	 * 선수 페이지 transfers 한 줄. type은 transfer·loan. fee는 이적료 원문(각주 뺌, 예: "£52m"), feeType은
	 * amount·undisclosed·free·unknown이고 임대는 둘 다 null. loanEndDate는 임대 끝 날짜(읽을 수 있을 때만)
	 */
	public record PlayerTransfer(LocalDate date, String window, String type, Side from, Side to, String fee,
			String feeType, LocalDate loanEndDate, String sourceUrl) {

	}

	/** 팀 상세 transfers: 적재된 창 중 가장 최근 창(window)에 그 팀으로 들어온(in)·나간(out) 선수 */
	public record TeamTransfers(String window, List<TeamTransfer> in, List<TeamTransfer> out) {

	}

	/**
	 * 팀 상세 이적 한 줄. player는 FPL 선수와 짝지어졌으면 {id, webName, nameKo, photoUrl}, 아니면 null(playerName 원문으로
	 * 보인다). team은 상대 팀(들어온 선수면 보낸 팀, 나간 선수면 받은 팀)
	 */
	public record TeamTransfer(LocalDate date, String type, TransferPlayer player, String playerName, Side team,
			String fee, String feeType, LocalDate loanEndDate, String sourceUrl) {

	}

	public record TransferPlayer(Integer id, String webName, String nameKo, String photoUrl) {

	}

}
