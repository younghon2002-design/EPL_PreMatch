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
