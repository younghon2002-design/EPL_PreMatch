"""load-to-rds 위키데이터 경력(wikidata-careers → players.wikidata_*, player_careers, V16). Testcontainers PostgreSQL 16.

SPARQL 결과는 실제 응답 모양(head.vars, results.bindings, 값마다 {type, value})으로 테스트가 만든 가짜다(Q-id·라벨 모두 가짜).
선수는 FPL 픽스처(에버턴 62·맨시티 65)를 먼저 적재해 쓴다.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader
from load_to_rds import wikidata_careers as wc
from load_to_rds.base import ParseError

BASE = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
EVE, MCI = 62, 65
HAALAND, GREALISH, DOKU, NUNES, FODEN = 411, 238, 400, 389, 398
CLUB = {MCI: "Q50", EVE: "Q5794"}
WD = "http://www.wikidata.org/entity/"


def at(minute):
    return BASE + timedelta(minutes=minute)


def lit(value):
    return {"type": "literal", "value": value}


def when(day, precision=11):
    return {"type": "literal", "value": f"{day}T00:00:00Z"}, lit(str(precision))


def binding(club_team, qid, name, dob, st, team_qid, team_label, start=None, end=None, how=None, name_ko=None,
            team_ko=None, dob_precision=11):
    b = {"club": {"type": "uri", "value": WD + CLUB[club_team]}, "player": {"type": "uri", "value": WD + qid},
         "playerLabel": lit(name), "dob": when(dob)[0], "dobPrecision": lit(str(dob_precision)),
         "st": {"type": "uri", "value": WD + "statement/" + st}, "team": {"type": "uri", "value": WD + team_qid},
         "teamLabel": lit(team_label), "rank": {"type": "uri", "value": "http://wikiba.se/ontology#NormalRank"}}
    if start:
        b["start"], b["startPrecision"] = when(*start)
    if end:
        b["end"], b["endPrecision"] = when(*end)
    if how:
        b["how"], b["howLabel"] = {"type": "uri", "value": WD + "Q2914461"}, lit(how)
    if name_ko:
        b["playerLabelKo"] = {"type": "literal", "value": name_ko, "xml:lang": "ko"}
    if team_ko:
        b["teamLabelKo"] = {"type": "literal", "value": team_ko, "xml:lang": "ko"}
    return b


def sparql(bindings):
    return json.dumps({"head": {"vars": ["club", "player"]}, "results": {"bindings": bindings}}, ensure_ascii=False)


def haaland(club=MCI):
    return [
        binding(club, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-a", "Q901", "Bryne FK", ("2016-01-01", 9),
                ("2017-01-01", 9), name_ko="엘링 홀란"),
        binding(club, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-b", "Q902", "Borussia Dortmund",
                ("2020-01-01", 10), ("2022-07-01", 11), name_ko="엘링 홀란", team_ko="보루시아 도르트문트"),
        binding(club, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-c", CLUB[MCI], "Manchester City F.C.",
                ("2022-07-01", 11), name_ko="엘링 홀란", team_ko="맨체스터 시티 FC"),
        binding(club, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-d", "Q903",
                "Norway national association football team", ("2019-01-01", 9)),
        binding(club, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-e", "Q904",
                "Norway national under-21 association football team", ("2018-01-01", 9)),
    ]


def mci_bindings():
    return haaland() + [
        # Grealish: 맨시티 결과에 끝 날짜 없이 남아 있지만 지금은 에버턴(FPL). 이름 + 생년월일로 잡힌다
        binding(MCI, "Q1002", "Jack Grealish", "1995-09-10", "Q1002-a", "Q905", "Aston Villa F.C.",
                ("2014-01-01", 9), ("2021-08-05", 11)),
        binding(MCI, "Q1002", "Jack Grealish", "1995-09-10", "Q1002-b", "Q906", "Notts County F.C.",
                ("2013-09-01", 10), ("2014-05-01", 10), how="loan"),
        binding(MCI, "Q1002", "Jack Grealish", "1995-09-10", "Q1002-c", CLUB[MCI], "Manchester City F.C.",
                ("2021-08-05", 11)),
        binding(MCI, "Q1002", "Jack Grealish", "1995-09-10", "Q1002-d", CLUB[EVE], "Everton F.C.",
                ("2025-08-01", 11), how="loan"),
        # Doku: 생년월일 값이 둘(일 정밀도) → 짝은 되지만 wikidata_birth_date는 NULL. 2군·여자 팀 문장
        binding(MCI, "Q1003", "Jeremy Doku", "2002-05-27", "Q1003-a", "Q907", "Jong Example", ("2018-01-01", 9),
                ("2019-01-01", 9)),
        binding(MCI, "Q1003", "Jeremy Doku", "2002-05-28", "Q1003-a", "Q907", "Jong Example", ("2018-01-01", 9),
                ("2019-01-01", 9)),
        binding(MCI, "Q1003", "Jeremy Doku", "2002-05-27", "Q1003-b", "Q908", "Example W.F.C.", ("2017-01-01", 9)),
        binding(MCI, "Q1003", "Jeremy Doku", "2002-05-27", "Q1003-c", "Q909", "Stade Rennais F.C.",
                ("2020-10-05", 11), ("2019-01-01", 9)),  # 끝(2019년)이 시작보다 앞섬 → 끝을 버린다
        # 리뷰 L7: 시작은 일, 끝은 같은 해(연 정밀도) → 끝을 버리지 않고 ends_on을 시작 날짜로 올린다
        binding(MCI, "Q1003", "Jeremy Doku", "2002-05-27", "Q1003-d", "Q910", "Example Loan Club",
                ("2019-01-29", 11), ("2019-01-01", 9), how="loan"),
        # 성만 + 같은 생년월일(같은 팀) → surname
        binding(MCI, "Q1004", "Matheus Luiz Nunes", "1998-08-27", "Q1004-a", CLUB[MCI], "Manchester City F.C.",
                ("2023-09-01", 11)),
        # 생년월일이 하루 다르다 → 짝 아님
        binding(MCI, "Q1005", "Phil Foden", "2000-05-29", "Q1005-a", CLUB[MCI], "Manchester City F.C.",
                ("2016-01-01", 9)),
        # FPL에 없는 옛 선수
        binding(MCI, "Q1006", "Old Captain", "1984-04-30", "Q1006-a", CLUB[MCI], "Manchester City F.C.",
                ("2008-01-01", 9)),
    ]


def eve_bindings():
    return [binding(EVE, "Q1002", "Jack Grealish", "1995-09-10", "Q1002-d", CLUB[EVE], "Everton F.C.",
                    ("2025-08-01", 11), how="loan", team_ko="에버턴 FC")]


def bundle(clubs=None, minute=0, status="success"):
    clubs = clubs if clubs is not None else {MCI: mci_bindings(), EVE: eve_bindings()}
    return {"clubs": {str(t): sparql(b) for t, b in clubs.items()}, "fetchedAt": at(minute).isoformat(),
            "run": {"collector": "collect-player-info", "status": status, "calls": len(clubs), "failed": [],
                    "skipped": {}, "requested": list(clubs)}}


def load(store, connect, payload, minute):
    key = storage.save_raw(store, "wikidata-careers", payload, at(minute))
    return loader.handler({"source": "wikidata-careers", "key": key}, None, store=store, connect=connect)


@pytest.fixture
def players(store, connect):
    key = storage.save_raw(store, "fpl-bootstrap", fixture_json("bootstrap.json", "fpl"), at(-10))
    loader.handler({"source": "fpl-bootstrap", "key": key}, None, store=store, connect=connect)


def careers(query, player_id, *columns):
    cols = ", ".join(columns)
    return query(f"SELECT {cols} FROM player_careers WHERE player_id = :p AND removed_at IS NULL "
                 "ORDER BY statement_id", p=player_id)


# 파서·분류 (DB 없음)

def test_statement_kinds_by_label():
    assert wc.statement_kind("Norway national under-21 association football team") == "national"
    assert wc.statement_kind("Spain Olympic football team") == "national"
    assert wc.statement_kind("Example W.F.C.") == "women"
    assert wc.statement_kind("Arsenal Women F.C.") == "women"
    for youth in ("Jong Ajax", "Real Sociedad B", "FC Bayern Munich II", "Arsenal F.C. Under-21s and Academy",
                  "Manchester City F.C. Reserves", "Real Madrid Castilla", "FC Barcelona Atlètic", "Chelsea F.C. U23"):
        assert wc.statement_kind(youth) == "youth", youth
    for senior in ("Manchester City F.C.", "Borussia Dortmund", "Club Brugge KV", "Brighton & Hove Albion F.C."):
        assert wc.statement_kind(senior) == "senior", senior


def test_parse_groups_rows_by_person_and_statement():
    people = wc.parse(bundle())
    by_qid = {p.qid: p for p in people}
    assert set(by_qid) == {"Q1001", "Q1002", "Q1003", "Q1004", "Q1005", "Q1006"}
    assert by_qid["Q1002"].clubs == {MCI, EVE} and len(by_qid["Q1002"].statements) == 4
    assert by_qid["Q1003"].dobs == {datetime(2002, 5, 27).date(): 11, datetime(2002, 5, 28).date(): 11}
    dortmund = by_qid["Q1001"].statements["Q1001-b"]
    assert (dortmund.start, dortmund.end, dortmund.team_name_ko) == (
        (datetime(2020, 1, 1).date(), 10), (datetime(2022, 7, 1).date(), 11), "보루시아 도르트문트")
    assert people.club_qids == {"Q50": MCI, "Q5794": EVE} and people.clubs == [EVE, MCI]


def test_deprecated_statements_are_left_out():
    deprecated = binding(MCI, "Q1001", "Erling Haaland", "2000-07-21", "Q1001-z", "Q999", "Wrong Club F.C.",
                         ("2015-01-01", 9))
    deprecated["rank"]["value"] = "http://wikiba.se/ontology#DeprecatedRank"
    people = wc.parse(bundle({MCI: haaland() + [deprecated]}))
    assert "Q1001-z" not in people[0].statements and len(people[0].statements) == 5


def test_times_keep_only_year_month_day_precision():
    assert wc._time("2016-05-04T00:00:00Z", "9") == (datetime(2016, 1, 1).date(), 9)
    assert wc._time("2016-05-04T00:00:00Z", "10") == (datetime(2016, 5, 1).date(), 10)
    assert wc._time("2016-05-04T00:00:00Z", "11") == (datetime(2016, 5, 4).date(), 11)
    assert wc._time("2010-01-01T00:00:00Z", "8") is None and wc._time("-0100-01-01T00:00:00Z", "9") is None
    assert wc._time(None, None) is None


def test_end_before_start_counts_the_end_precision():
    # 리뷰 L7: 끝은 그 정밀도 기간의 마지막 날로 견준다. 기간이 시작을 품으면 ends_on을 시작 날짜로 올린다
    from datetime import date
    start = (date(2019, 6, 20), 11)
    assert wc.checked_end(start, (date(2019, 6, 1), 10)) == ((date(2019, 6, 20), 10), "raised")   # 같은 달
    assert wc.checked_end(start, (date(2019, 1, 1), 9)) == ((date(2019, 6, 20), 9), "raised")     # 같은 해
    assert wc.checked_end(start, (date(2019, 5, 1), 10)) == (None, "bad")                         # 5월에 끝남
    assert wc.checked_end(start, (date(2018, 1, 1), 9)) == (None, "bad")
    assert wc.checked_end(start, (date(2019, 6, 19), 11)) == (None, "bad")
    assert wc.checked_end(start, (date(2019, 6, 20), 11)) == ((date(2019, 6, 20), 11), "ok")
    assert wc.checked_end((date(2019, 1, 1), 9), (date(2019, 3, 1), 11)) == ((date(2019, 3, 1), 11), "ok")
    assert wc.checked_end(None, (date(2019, 3, 1), 11)) == ((date(2019, 3, 1), 11), "ok")
    assert wc.checked_end(start, None) == (None, "ok")
    assert wc.period_end(date(2024, 2, 1), 10) == date(2024, 2, 29) and wc.period_end(date(2023, 2, 1), 10) == date(
        2023, 2, 28)


def test_bad_club_text_fails():
    broken = bundle()
    broken["clubs"][str(MCI)] = "<html>rate limited</html>"
    with pytest.raises(ParseError, match="not a SPARQL JSON"):
        wc.parse(broken)


# 적재

def test_pairs_by_name_and_birth_date_and_writes_careers(players, store, connect, query):
    result = load(store, connect, bundle(), 1)
    assert result["status"] == "success"
    assert result["matchStages"] == {"exact": 2, "accent": 1, "surname": 1}  # Haaland·Grealish, Doku, Nunes
    rows = {r[0]: r[1:] for r in query(
        "SELECT player_id, wikidata_id, wikidata_birth_date::text, wikidata_label_ko FROM players "
        "WHERE player_id IN (:a, :b, :c, :d, :e) ORDER BY player_id", a=HAALAND, b=GREALISH, c=DOKU, d=NUNES, e=FODEN)}
    assert rows == {GREALISH: ["Q1002", "1995-09-10", None], NUNES: ["Q1004", "1998-08-27", None],
                    FODEN: [None, None, None], DOKU: ["Q1003", None, None],  # 생년월일 값이 둘이면 NULL
                    HAALAND: ["Q1001", "2000-07-21", "엘링 홀란"]}
    # 국가대표 문장은 빼고, 우리 팀이면 team_id, 다른 리그는 이름(영어·한국어)만
    assert careers(query, HAALAND, "statement_id", "team_name", "team_name_ko", "team_id", "starts_on::text",
                   "starts_precision", "ends_on::text", "ends_precision", "is_loan", "is_youth") == [
        ["Q1001-a", "Bryne FK", None, None, "2016-01-01", 9, "2017-01-01", 9, False, False],
        ["Q1001-b", "Borussia Dortmund", "보루시아 도르트문트", None, "2020-01-01", 10, "2022-07-01", 11, False, False],
        ["Q1001-c", "Manchester City F.C.", "맨체스터 시티 FC", MCI, "2022-07-01", 11, None, None, False, False]]
    # Grealish: 임대 표시, 에버턴 Q-id는 에버턴 결과에서 배운다
    assert careers(query, GREALISH, "statement_id", "team_id", "is_loan") == [
        ["Q1002-a", None, False], ["Q1002-b", None, True], ["Q1002-c", MCI, False], ["Q1002-d", EVE, True]]
    # Doku: 2군은 youth, 여자 팀은 빼고, 시작보다 앞선 끝은 버린다
    doku = {r[0]: r[1:] for r in careers(query, DOKU, "statement_id", "is_youth", "ends_on::text", "ends_precision")}
    assert doku == {"Q1003-a": [True, "2019-01-01", 9], "Q1003-c": [False, None, None],
                    "Q1003-d": [False, "2019-01-29", 9]}
    details = result["careers"]
    assert details["statements"] == {"senior": 10, "national": 2, "youth": 1, "women": 1}
    assert details["badEnd"] == 1 and details["endRaised"] == 1 and details["paired"] == 4 and details["people"] == 6
    assert FODEN in {u["playerId"] for u in result["unmatched"]}


def test_reload_is_idempotent_and_saved_links_are_kept(players, store, connect, query):
    load(store, connect, bundle(), 1)
    content = ("SELECT player_id, statement_id, team_qid, team_name, team_name_ko, team_id, starts_on, starts_precision, "
               "ends_on, ends_precision, is_loan, is_youth, removed_at FROM player_careers ORDER BY 1, 2")
    before = query(content)
    again = load(store, connect, bundle(minute=5), 6)
    assert again["matchStages"] == {"saved": 4} and query(content) == before
    # 이름 표기가 바뀌어도 저장된 Q-id로 잇는다
    renamed = mci_bindings()
    for b in renamed:
        if b["player"]["value"].endswith("Q1001"):
            b["playerLabel"] = lit("Erling Braut Haaland")
    load(store, connect, bundle({MCI: renamed, EVE: eve_bindings()}, minute=10), 11)
    assert len(careers(query, HAALAND, "statement_id")) == 3


def test_statements_missing_from_a_newer_result_are_marked_and_come_back(players, store, connect, query):
    load(store, connect, bundle(), 1)
    fewer = [b for b in mci_bindings() if b["st"]["value"].rsplit("/", 1)[-1] != "Q1001-a"]
    load(store, connect, bundle({MCI: fewer, EVE: eve_bindings()}, minute=5), 6)
    assert query("SELECT statement_id FROM player_careers WHERE removed_at IS NOT NULL") == [["Q1001-a"]]
    load(store, connect, bundle(minute=10), 11)
    assert query("SELECT count(*) FROM player_careers WHERE removed_at IS NOT NULL") == [[0]]


def test_an_older_result_does_not_overwrite_a_newer_one(players, store, connect, query):
    load(store, connect, bundle(minute=10), 11)
    stale = mci_bindings()
    for b in stale:
        if b["st"]["value"].endswith("Q1001-b"):
            b["teamLabel"] = lit("Old Name")
    result = load(store, connect, bundle({MCI: stale, EVE: eve_bindings()}, minute=5), 12)
    assert result["skippedBy"]["olderThanStored"] == 4
    assert careers(query, HAALAND, "team_name")[1] == ["Borussia Dortmund"]


def test_two_people_wanting_one_player_get_neither(players, store, connect, query):
    twin = binding(MCI, "Q1099", "Erling Haaland", "2000-07-21", "Q1099-a", CLUB[MCI], "Manchester City F.C.",
                   ("2022-07-01", 11))
    result = load(store, connect, bundle({MCI: haaland() + [twin]}), 1)
    assert query("SELECT wikidata_id FROM players WHERE player_id = :p", p=HAALAND) == [[None]]
    assert result["matchStages"] == {}


def test_surname_pair_only_inside_the_clubs_the_person_came_from(players, store, connect, query):
    # 에버턴 결과에만 나온 사람: 성·생년월일이 맨시티 Nunes와 같아도 성만으로는 짓지 않는다(이름 전체가 맞아야 다른 팀)
    elsewhere = binding(EVE, "Q1004", "Matheus Luiz Nunes", "1998-08-27", "Q1004-a", CLUB[EVE], "Everton F.C.",
                        ("2026-08-01", 11))
    load(store, connect, bundle({EVE: [elsewhere]}), 1)
    assert query("SELECT wikidata_id FROM players WHERE player_id = :p", p=NUNES) == [[None]]


def test_january_first_is_not_enough_for_a_surname_pair(players, store, connect, query):
    query("UPDATE players SET fpl_birth_date = '1998-01-01' WHERE player_id = :p", p=NUNES)
    nunes = binding(MCI, "Q1004", "Matheus Luiz Nunes", "1998-01-01", "Q1004-a", CLUB[MCI], "Manchester City F.C.",
                    ("2023-09-01", 11))
    load(store, connect, bundle({MCI: [nunes]}), 1)
    assert query("SELECT wikidata_id FROM players WHERE player_id = :p", p=NUNES) == [[None]]


def test_korean_label_differences_are_counted_not_copied(players, store, connect, query):
    query("UPDATE players SET name_ko = '엘링 홀란드' WHERE player_id = :p", p=HAALAND)
    result = load(store, connect, bundle(), 1)
    assert result["koLabelDiffers"] == 1
    assert query("SELECT name_ko FROM players WHERE player_id = :p", p=HAALAND) == [["엘링 홀란드"]]
    run = query("SELECT details FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0][0]
    run = run if isinstance(run, dict) else json.loads(run)
    assert run["koLabelDiffers"] == 1 and run["careers"]["paired"] == 4


def test_long_korean_labels_are_cut_to_the_column(players, store, connect, query):
    # 리뷰 L11: players.wikidata_label_ko varchar(100). 넘는 라벨이 적재 전체를 실패시키지 않게 자른다
    long_label = "엘" * 150
    people = [dict(b, playerLabelKo={"type": "literal", "value": long_label, "xml:lang": "ko"}) for b in haaland()]
    result = load(store, connect, bundle({MCI: people}), 1)
    assert result["status"] == "success"
    assert query("SELECT wikidata_label_ko FROM players WHERE player_id = :p", p=HAALAND) == [["엘" * 100]]
