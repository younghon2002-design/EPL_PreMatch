package com.eplprematch.backend.player;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

/** 선수 검색(12-09)의 글자 맞추기와 등급. DB 없이 규칙만 본다 */
class SearchTextTests {

	@Test
	void ignoresCaseSpacesAndSeparators() {
		assertThat(SearchText.normalize("  SAKA ")).isEqualTo("saka");
		assertThat(SearchText.normalize("van Dijk")).isEqualTo("vandijk");
		assertThat(SearchText.normalize("B.Fernandes")).isEqualTo("bfernandes");
		assertThat(SearchText.normalize("Alexander-Arnold")).isEqualTo("alexanderarnold");
		assertThat(SearchText.normalize("O'Brien")).isEqualTo("obrien");
		assertThat(SearchText.normalize("반 다이크")).isEqualTo("반다이크");
		// 줄 바꿈 없는 공백·전각 공백·전각 글자
		assertThat(SearchText.normalize("반 다이크　")).isEqualTo("반다이크");
		assertThat(SearchText.normalize("ＳＡＫＡ")).isEqualTo("saka");
	}

	@Test
	void stripsAccentsIncludingLettersNfkdKeeps() {
		assertThat(SearchText.normalize("Gyökeres")).isEqualTo("gyokeres");
		assertThat(SearchText.normalize("Guimarães")).isEqualTo("guimaraes");
		assertThat(SearchText.normalize("Ødegaard")).isEqualTo("odegaard");
		assertThat(SearchText.normalize("Đorđević")).isEqualTo("dordevic");
		assertThat(SearchText.normalize("Kılıçdaroğlu")).isEqualTo("kilicdaroglu");
		assertThat(SearchText.normalize("Weißmann")).isEqualTo("weissmann");
		assertThat(SearchText.normalize("Łukasz")).isEqualTo("lukasz");
		assertThat(SearchText.normalize("İlkay")).isEqualTo("ilkay");
	}

	@Test
	void keepsHangulSyllables() {
		// NFKD에서 자모로 나뉜 한글이 NFC로 다시 음절이 된다
		String normalized = SearchText.normalize("마르틴 외데고르");
		assertThat(normalized).isEqualTo("마르틴외데고르");
		assertThat(normalized.length()).isEqualTo(7);
		assertThat(SearchText.normalize("요케레스")).isEqualTo("요케레스");
	}

	@Test
	void keysStartAtEachWord() {
		assertThat(SearchText.keys("버질 반 다이크")).containsExactly("버질반다이크", "반다이크", "다이크");
		assertThat(SearchText.keys("B.Fernandes")).containsExactly("bfernandes", "fernandes");
		assertThat(SearchText.keys(" . ")).isEmpty();
		assertThat(SearchText.keys(null)).isEmpty();
	}

	@Test
	void tierIsExactThenPrefixThenMiddle() {
		assertThat(PlayerSearch.tier("사카", "부카요 사카")).isZero();
		assertThat(PlayerSearch.tier("사카", "사카모토 다쓰히로")).isEqualTo(1);
		assertThat(PlayerSearch.tier("사카", "이사카 모모")).isEqualTo(2);
		assertThat(PlayerSearch.tier("사카", "마르틴 외데고르")).isEqualTo(-1);
		// 이름 여러 개 중 가장 좋은 등급
		assertThat(PlayerSearch.tier("saka", "부카요 사카", null, "Saka", "Bukayo Saka")).isZero();
		assertThat(PlayerSearch.tier("bukayo", null, null, "Saka", "Bukayo Saka")).isEqualTo(1);
	}

}
