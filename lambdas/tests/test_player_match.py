"""player_match: 다른 출처 이름 ↔ FPL 선수 (결정 ⑦, 계획 4절). DB 없이 단계 규칙만 본다.

선수 모양은 실제 FPL 원본에서 본 표기(known_name, 순서가 바뀐 이름, 성 두 단어)를 본떴다.
"""

from datetime import date

from load_to_rds.player_match import (AMBIGUOUS, Named, is_jan_first, lookup, match_one_to_one, name_stage,
                                      same_birth_date)


def player(first, second, web, known="", born=None, joined=None):
    return {"first_name": first, "second_name": second, "web_name": web, "known_name": known,
            "fpl_birth_date": born, "team_join_date": joined}


PLAYERS = {
    1: player("Bukayo", "Saka", "Saka", born=date(2001, 9, 5)),
    2: player("Gabriel", "dos Santos Magalhães", "Gabriel", known="Gabriel Magalhães", born=date(1997, 12, 19)),
    3: player("Heung-Min", "Son", "Son", born=date(1992, 7, 8)),
    4: player("Martin", "Ødegaard", "Ødegaard", born=date(1998, 12, 17)),
    5: player("Juanlu", "Sánchez", "Sanchez", born=date(2003, 8, 15)),
    6: player("Kaine", "Kesler-Hayden", "Kesler-Hayden", born=date(2002, 10, 23)),
    7: player("Mathias", "Jensen", "Jensen", born=date(1996, 1, 1)),
    8: player("Ben", "White", "White", born=date(1997, 10, 8)),
}


def birth(item, p):
    return same_birth_date(item.birth_date, p["fpl_birth_date"])


# 단계 하나

def test_exact_uses_full_name_web_name_and_known_name():
    assert name_stage("Bukayo Saka", PLAYERS[1]) == "exact"
    assert name_stage("Saka", PLAYERS[1]) == "exact"
    assert name_stage("Gabriel Magalhães", PLAYERS[2]) == "exact"


def test_accent_ignores_accents_case_symbols_and_reversed_order():
    assert name_stage("Gabriel Magalhaes", PLAYERS[2]) == "accent"
    assert name_stage("Martin Odegaard", PLAYERS[4]) == "accent"  # ø는 NFKD로 안 나뉘어 TRANSLIT
    assert name_stage("SON Heung-min", PLAYERS[3]) == "accent"
    assert name_stage("Juanlu Sanchez", PLAYERS[5]) == "accent"


def test_surname_by_last_word_or_rest_after_first_word():
    assert name_stage("B. Saka", PLAYERS[1]) == "surname"
    assert name_stage("Kaine Kesler-Hayden", PLAYERS[6]) == "exact"
    assert name_stage("Benjamin White", PLAYERS[8]) == "surname"
    assert name_stage("Juanlu", PLAYERS[5]) is None  # 한 단어이고 성도 아님
    assert name_stage("", PLAYERS[1]) is None


def test_birth_date_evidence_ignores_january_first():
    assert same_birth_date(date(2001, 9, 5), date(2001, 9, 5))
    assert not same_birth_date(date(1996, 1, 1), date(1996, 1, 1))
    assert not same_birth_date(None, None)
    assert is_jan_first(date(2002, 1, 1)) and not is_jan_first(date(2002, 1, 2)) and not is_jan_first(None)


# 1:1 짝 (football-data 팀 명단)

def test_one_to_one_pairs_by_earliest_stage():
    items = [Named(10, "Bukayo Saka"), Named(11, "Martin Odegaard"), Named(12, "Gabriel Magalhães")]
    pairs, unmatched = match_one_to_one(items, PLAYERS, PLAYERS)
    assert pairs == {10: (1, "exact"), 11: (4, "accent"), 12: (2, "exact")}
    assert unmatched == {}


def test_surname_needs_evidence():
    item = Named(20, "Benjamin White", date(1997, 10, 8))
    assert match_one_to_one([item], PLAYERS, PLAYERS) == ({}, {20: None})
    assert match_one_to_one([item], PLAYERS, PLAYERS, evidence=birth) == ({20: (8, "surname")}, {})
    other_day = Named(20, "Benjamin White", date(1997, 10, 9))
    assert match_one_to_one([other_day], PLAYERS, PLAYERS, evidence=birth)[0] == {}


def test_january_first_is_not_evidence_for_surname():
    jensen = {7: PLAYERS[7]}
    item = Named(21, "M. Jensen", date(1996, 1, 1))
    assert match_one_to_one([item], jensen, PLAYERS, evidence=birth)[0] == {}


def test_two_names_wanting_one_player_get_neither():
    items = [Named(30, "Saka"), Named(31, "Bukayo Saka")]
    pairs, unmatched = match_one_to_one(items, {1: PLAYERS[1]}, PLAYERS)
    assert pairs == {} and unmatched == {30: None, 31: None}


def test_one_player_is_used_once():
    items = [Named(32, "Bukayo Saka"), Named(33, "B. Saka", date(2001, 9, 5))]
    pairs, _ = match_one_to_one(items, PLAYERS, PLAYERS, evidence=birth)
    assert pairs == {32: (1, "exact")}


def test_ambiguous_name_stops_and_does_not_fall_to_later_stages():
    twins = {
        40: player("Danny", "Ward", "Ward", born=date(1993, 6, 22)),
        41: player("Danny", "Ward", "D.Ward", born=date(1991, 6, 9)),
        42: player("Joe", "Ward", "J.Ward", born=date(1995, 3, 1)),
    }
    item = Named(43, "Danny Ward", date(1995, 3, 1))  # 이름은 둘에 맞고, 생년월일은 셋째와 같다
    pairs, unmatched = match_one_to_one([item], twins, twins, evidence=birth, by_birth_date=True)
    assert pairs == {} and unmatched == {43: AMBIGUOUS}


def test_birth_date_stage_only_when_asked_and_unique_on_both_sides():
    squad = {5: PLAYERS[5], 6: PLAYERS[6], 1: PLAYERS[1]}
    juanlu = Named(50, "Juanlu", date(2003, 8, 15))
    assert match_one_to_one([juanlu], squad, PLAYERS)[0] == {}
    assert match_one_to_one([juanlu], squad, PLAYERS, by_birth_date=True)[0] == {50: (5, "dob")}
    # 같은 생년월일 선수가 둘이면 짓지 않는다
    twin = dict(PLAYERS[1], fpl_birth_date=date(2003, 8, 15))
    assert match_one_to_one([juanlu], {5: PLAYERS[5], 9: twin}, {**PLAYERS, 9: twin}, by_birth_date=True)[0] == {}
    # 명단 쪽에 같은 생년월일이 둘이어도 짓지 않는다
    both = [juanlu, Named(51, "Someone Else", date(2003, 8, 15))]
    assert match_one_to_one(both, squad, PLAYERS, by_birth_date=True)[0] == {}


def test_birth_date_stage_skips_january_first():
    jensen = {7: PLAYERS[7]}
    assert match_one_to_one([Named(60, "Matthias Jenssen", date(1996, 1, 1))], jensen, PLAYERS,
                            by_birth_date=True)[0] == {}


def test_birth_date_stage_does_not_reuse_a_player_paired_by_name():
    squad = {5: PLAYERS[5]}
    items = [Named(70, "Juanlu Sanchez", date(2003, 8, 15)), Named(71, "Juanlu", date(2003, 8, 15))]
    pairs, unmatched = match_one_to_one(items, squad, PLAYERS, by_birth_date=True)
    assert pairs == {70: (5, "accent")} and unmatched == {71: None}


# 한 이름 찾기 (위키 이적 행·위키데이터)

def test_lookup_returns_earliest_unique_stage():
    assert lookup(Named(1, "Martin Odegaard"), PLAYERS, PLAYERS) == (4, "accent")
    assert lookup(Named(1, "Nobody Here"), PLAYERS, PLAYERS) == (None, None)


def test_lookup_ambiguous_and_evidence_narrows_surname():
    whites = {8: PLAYERS[8], 80: player("Harvey", "White", "H.White", joined=date(2026, 8, 1))}
    item = Named(1, "Benjamin White")
    assert lookup(item, whites, whites) == (None, None)  # 근거가 없으면 surname으로 찾지 않는다
    assert lookup(item, whites, whites, evidence=lambda i, p: True) == (None, AMBIGUOUS)
    joined = lambda i, p: p.get("team_join_date") == date(2026, 8, 1)  # noqa: E731
    assert lookup(Named(1, "Harry White"), whites, whites, evidence=joined) == (80, "surname")
