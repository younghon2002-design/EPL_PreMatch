"""common/names_ko.json (12-1 선수 한글 이름·국적 사전)의 모양. DB 없이 파일만 본다."""

import json

import pytest

from common import names_ko

# football-data 팀 명단(12-1 조사 원본, 550명)에 나온 국적 원문 67종. 사전이 모두 덮어야 한다
FOOTBALL_DATA_NATIONALITIES = (
    "Albania", "Algeria", "Argentina", "Australia", "Austria", "Belgium", "Bosnia-Herzegovina", "Brazil", "Bulgaria",
    "Burkina Faso", "Cameroon", "Canada", "Chile", "Colombia", "Congo DR", "Croatia", "Czech Republic", "DR Congo",
    "Denmark", "Ecuador", "Egypt", "England", "France", "Gambia", "Georgia", "Germany", "Ghana", "Greece", "Guinea",
    "Guinea-Bissau", "Haiti", "Hungary", "Iceland", "Ireland", "Israel", "Italy", "Ivory Coast", "Jamaica", "Japan",
    "Luxembourg", "Mali", "Morocco", "Mozambique", "Netherlands", "New Zealand", "Nigeria", "Northern Ireland",
    "Norway", "Paraguay", "Poland", "Portugal", "Scotland", "Senegal", "Serbia", "Slovakia", "Slovenia",
    "South Korea", "Spain", "Sweden", "Switzerland", "Turkey", "USA", "Ukraine", "United States", "Uruguay",
    "Uzbekistan", "Wales",
)


def test_the_dictionary_loads_with_566_players_and_every_football_data_nationality():
    names = names_ko.load()
    assert len(FOOTBALL_DATA_NATIONALITIES) == 67
    assert len(names.players) == 566
    assert set(FOOTBALL_DATA_NATIONALITIES) <= set(names.nationalities)
    # 같은 나라의 다른 표기는 같은 한글
    assert names.nationalities["USA"] == names.nationalities["United States"] == "미국"
    assert names.nationalities["Congo DR"] == names.nationalities["DR Congo"]
    assert names.nationalities["Congo"] != names.nationalities["Congo DR"]  # 콩고공화국 ≠ 콩고민주공화국 (12-08 검수)
    assert names.players[223340] == "부카요 사카"


def test_the_file_is_sorted_one_player_per_line_for_review():
    text = names_ko.PATH.read_text(encoding="utf-8")
    data = json.loads(text)
    keys = [(p["team"], p["name"].lower(), p["fplCode"]) for p in data["players"]]
    assert keys == sorted(keys)
    assert sum(1 for line in text.splitlines() if line.strip().startswith('{"fplCode"')) == len(data["players"])
    assert set(data["players"][0]) == {"fplCode", "team", "name", "ko", "reviewed"}


def write(tmp_path, players, nationalities=None):
    path = tmp_path / "names_ko.json"
    path.write_text(json.dumps({"players": players, "nationalities": nationalities or {"England": "잉글랜드"}},
                               ensure_ascii=False), encoding="utf-8")
    return path


def entry(code, ko="부카요 사카", reviewed=False):
    return {"fplCode": code, "team": "ARS", "name": "x", "ko": ko, "reviewed": reviewed}


def test_reviewed_codes_are_kept_apart(tmp_path):
    names = names_ko.load(write(tmp_path, [entry(1, reviewed=True), entry(2)]))
    assert names.players == {1: "부카요 사카", 2: "부카요 사카"} and names.reviewed == {1}


@pytest.mark.parametrize("players", [[entry(1), entry(1)], [entry("1")], [entry(True)], [entry(1, "Bukayo Saka")],
                                     [entry(1, " 사카")], [entry(1, "")], [dict(entry(1), reviewed="yes")]])
def test_bad_entries_stop_the_load(tmp_path, players):
    with pytest.raises((ValueError, KeyError)):
        names_ko.load(write(tmp_path, players))


# 12-08 검수: 한글 낱말을 한 칸으로 이은 값만 (예전 검사는 한글이 한 글자라도 있으면 통과시켰다)
NOT_KOREAN_WORDS = {
    "middle dot": "손·흥민", "hyphen": "루이스-스켈리", "two spaces": "부카요  사카", "latin mixed in": "부카요 Saka",
    "parentheses": "사카(임대)", "digit": "사카 2", "tab": "부카요\t사카", "newline": "부카요\n사카",
    "nbsp": "부카요 사카", "ideographic space": "부카요　사카", "zero width inside": "부카요​사카",
    "zero width at the end": "사카​", "hanja": "孫흥민", "jamo mixed in": "ㅋ사카", "period": "제이 사카.",
    "apostrophe": "오'라일리", "newline at the end": "사카\n", "nbsp at the end": "사카 ",
}


@pytest.mark.parametrize("ko", NOT_KOREAN_WORDS.values(), ids=NOT_KOREAN_WORDS.keys())
def test_a_player_name_that_is_not_korean_words_joined_by_single_spaces_stops_the_load(tmp_path, ko):
    with pytest.raises(ValueError, match=r"players\[0\]\.ko"):
        names_ko.load(write(tmp_path, [entry(1, ko)]))


@pytest.mark.parametrize("ko", [" 가나", "가나 ", "가나 Ghana", "남아프리카  공화국", "기니-비사우", "가나\n", "코트디부아르(아이보리코스트)"])
def test_a_nationality_that_is_not_korean_words_joined_by_single_spaces_stops_the_load(tmp_path, ko):
    with pytest.raises(ValueError, match="nationalities"):
        names_ko.load(write(tmp_path, [entry(1)], {"Ghana": ko}))


def test_one_word_and_several_words_load_as_they_are(tmp_path):
    names = names_ko.load(write(tmp_path, [entry(1, "케빈"), entry(2, "버질 반 다이크")], {"X": "트리니다드 토바고"}))
    assert names.players == {1: "케빈", 2: "버질 반 다이크"} and names.nationalities == {"X": "트리니다드 토바고"}


def test_a_nationality_without_korean_stops_the_load(tmp_path):
    with pytest.raises(ValueError, match="nationalities"):
        names_ko.load(write(tmp_path, [entry(1)], {"England": "England"}))


def test_values_longer_than_the_db_columns_stop_the_load(tmp_path):
    # 리뷰 L11: players.name_ko varchar(50), nationality_ko varchar(30). 딱 그 길이까지는 된다
    assert names_ko.load(write(tmp_path, [entry(1, "가" * 50)], {"X": "나" * 30})).players == {1: "가" * 50}
    with pytest.raises(ValueError, match="longer than 50"):
        names_ko.load(write(tmp_path, [entry(1, "가" * 51)]))
    with pytest.raises(ValueError, match="longer than 30"):
        names_ko.load(write(tmp_path, [entry(1)], {"X": "나" * 31}))
