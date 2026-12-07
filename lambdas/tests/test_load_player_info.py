"""load-to-rds 12-1 선수 정보: football-data-teams·api-football-squads → players V14 열. Testcontainers PostgreSQL 16.

선수는 FPL 픽스처(에버턴 FPL 9 = 62, 맨시티 FPL 15 = 65)를 먼저 적재해 쓴다. 팀 명단은 그 선수들로 만든 가짜다
(이름 표기만 실제 출처에서 본 모양: known_name, 악센트, 이니셜, 다른 철자).
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader

BASE = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
EVE, MCI = 62, 65
BARRY, GREALISH = 249, 238
NDIAYE, DIAS, GVARDIOL, KHUSANOV, DOKU, HAALAND, ALLAN, FODEN = 237, 390, 391, 393, 400, 411, 628, 398


def at(minute):
    return BASE + timedelta(minutes=minute)


def load(store, connect, source, payload, minute):
    key = storage.save_raw(store, source, payload, at(minute))
    return loader.handler({"source": source, "key": key}, None, store=store, connect=connect)


@pytest.fixture
def players(store, connect):
    load(store, connect, "fpl-bootstrap", fixture_json("bootstrap.json", "fpl"), 0)


def fd_player(fd_id, name, born, nationality="England"):
    return {"id": fd_id, "name": name, "position": "Midfield", "dateOfBirth": born, "nationality": nationality}


def fd_payload(*teams):
    return {"count": len(teams), "teams": [{"id": team_id, "tla": "X", "squad": list(squad)} for team_id, squad in teams]}


MCI_SQUAD = (
    fd_player(1, "Rúben Dias", "1997-05-14", "Portugal"),           # known_name 정확 일치
    fd_player(2, "Erling Haaland", "2000-07-21", "Norway"),         # 이름 정확 일치
    fd_player(3, "Josko Gvardiol", "2002-01-23", "Croatia"),        # 악센트
    fd_player(4, "J. Doku", "2002-05-27", "Belgium"),               # 성만 + 같은 생년월일
    fd_player(5, "Abduqodir Husanov", "2004-02-29", "Uzbekistan"),  # 이름이 안 맞고 생년월일만 (dob 단계)
    fd_player(6, "P. Foden", "2000-05-29"),                         # 성만인데 생년월일이 다름 → 못 찾음
    fd_player(7, "Youth Keeper", "2008-01-01"),                     # FPL에 없음
)
EVE_SQUAD = (
    fd_player(20, "Thierno Barry", "2000-01-12", "France"),          # 정확 일치, 생년월일이 FPL과 다름
)


def players_info(query, *ids):
    return {r[0]: r[1:] for r in query(
        "SELECT player_id, footballdata_id, fd_birth_date::text, nationality FROM players "
        "WHERE player_id = ANY(CAST(:ids AS integer[])) ORDER BY player_id", ids=list(ids))}


def last_details(query):
    status, details = query("SELECT status, details FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0]
    return status, details if isinstance(details, dict) else json.loads(details)


# football-data-teams

def test_fd_teams_pairs_by_stage_and_stores_nationality_and_birth_date(players, store, connect, query):
    result = load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD), (EVE, EVE_SQUAD)), 1)
    assert result["status"] == "success" and result["collector"] == "collect-player-info"
    assert result["matchStages"] == {"saved": 0, "exact": 3, "accent": 1, "surname": 1, "dob": 1}
    assert players_info(query, DIAS, HAALAND, GVARDIOL, DOKU, KHUSANOV, BARRY, FODEN) == {
        DIAS: [1, "1997-05-14", "Portugal"], HAALAND: [2, "2000-07-21", "Norway"],
        GVARDIOL: [3, "2002-01-23", "Croatia"], DOKU: [4, "2002-05-27", "Belgium"],
        KHUSANOV: [5, "2004-02-29", "Uzbekistan"], BARRY: [20, "2000-01-12", "France"],
        FODEN: [None, None, None]}
    assert {u["name"]: u["reason"] for u in result["unmatched"]} == {"P. Foden": "noMatch", "Youth Keeper": "noMatch"}
    assert result["birthDateConflicts"] == [{"playerId": BARRY, "name": "Thierno Barry", "fpl": "2002-10-21",
                                             "footballData": "2000-01-12", "stage": "exact"}]
    assert result["warnings"] == {"unmatchedPlayers": 2, "birthDateConflicts": 1}
    # 매칭 품질 경고는 status를 바꾸지 않고, 목록·단계별 수는 collection_runs에도 남는다
    status, details = last_details(query)
    assert status == "success" and details["matchStages"] == result["matchStages"]
    assert len(details["unmatched"]) == 2 and details["birthDateConflicts"][0]["playerId"] == BARRY


def test_fd_teams_reload_gives_the_same_rows_and_uses_saved_links(players, store, connect, query):
    payload = fd_payload((MCI, MCI_SQUAD), (EVE, EVE_SQUAD))
    load(store, connect, "football-data-teams", payload, 1)
    before = query("SELECT * FROM players ORDER BY player_id")
    again = load(store, connect, "football-data-teams", payload, 2)
    assert query("SELECT * FROM players ORDER BY player_id") == before
    assert again["matchStages"] == {"saved": 6, "exact": 0, "accent": 0, "surname": 0, "dob": 0}
    # 저장된 짝은 이름 표기가 바뀌어도 그대로, 값은 새 원본으로 고친다
    renamed = fd_payload((MCI, [fd_player(2, "Erling Braut Haaland", "2000-07-21", "Norway (NOR)")]))
    load(store, connect, "football-data-teams", renamed, 3)
    assert players_info(query, HAALAND) == {HAALAND: [2, "2000-07-21", "Norway (NOR)"]}


def test_fd_teams_does_not_pair_a_player_already_linked_to_another_id(players, store, connect, query):
    query("UPDATE players SET footballdata_id = 99 WHERE player_id = :p", p=HAALAND)
    result = load(store, connect, "football-data-teams", fd_payload((MCI, [fd_player(2, "Erling Haaland", "2000-07-21")])),
                  1)
    assert result["unmatched"][0]["name"] == "Erling Haaland" and players_info(query, HAALAND)[HAALAND][0] == 99


def test_fd_teams_unknown_team_is_an_unexpected_skip(players, store, connect, query):
    result = load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD[:1]), (9999, MCI_SQUAD[1:2])), 1)
    assert result["status"] == "partial" and result["skippedBy"] == {"unknownTeam": 1}


@pytest.mark.parametrize("payload", [{"teams": None}, {"teams": [{"id": 65, "squad": [{"id": 1}]}]},
                                     {"teams": [{"id": 65, "squad": [{"id": 1, "name": "A", "dateOfBirth": "1/2/2000"}]}]}])
def test_fd_teams_bad_payload_fails_without_touching_players(players, store, connect, query, payload):
    before = query("SELECT * FROM players ORDER BY player_id")
    with pytest.raises(Exception):
        load(store, connect, "football-data-teams", payload, 1)
    assert query("SELECT * FROM players ORDER BY player_id") == before
    assert last_details(query)[0] == "failed"


# 한글 사전 (common/names_ko.json → name_ko·nationality_ko)

def names_of(query, *ids):
    return {r[0]: r[1:] for r in query(
        "SELECT player_id, name_ko, nationality_ko FROM players WHERE player_id = ANY(CAST(:ids AS integer[])) "
        "ORDER BY player_id", ids=list(ids))}


def test_fd_teams_applies_the_korean_dictionary_to_every_player(players, store, connect, query):
    rodri = 402  # status u라 사전(566명)에 없다
    result = load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD), (EVE, EVE_SQUAD)), 1)
    assert names_of(query, HAALAND, BARRY, FODEN, rodri) == {
        HAALAND: ["엘링 홀란", "노르웨이"], BARRY: ["티에르노 바리", "프랑스"], FODEN: ["필 포든", None],
        rodri: [None, None]}
    applied = result["namesKo"]
    assert applied["dictionaryPlayers"] == 566 and applied["changed"]["nationalityKo"] == 6
    assert applied["nationalitiesNotInDictionary"] == []
    # 다시 적재하면 바뀌는 것이 없다
    again = load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD), (EVE, EVE_SQUAD)), 2)
    assert again["namesKo"]["changed"] == {"nameKo": 0, "nationalityKo": 0}


def test_names_leave_the_db_when_they_leave_the_dictionary(players, store, connect, query, monkeypatch):
    from common import names_ko
    from load_to_rds import player_info

    haaland_code = query("SELECT fpl_code FROM players WHERE player_id = :p", p=HAALAND)[0][0]
    small = names_ko.NamesKo({haaland_code: "얼링 홀란드"}, frozenset(), {"Norway": "노르웨이"})
    monkeypatch.setattr(player_info.names_ko, "load", lambda: small)
    result = load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD)), 1)
    assert names_of(query, HAALAND, DIAS) == {HAALAND: ["얼링 홀란드", "노르웨이"], DIAS: [None, None]}
    assert result["namesKo"]["nationalitiesNotInDictionary"] == ["Belgium", "Croatia", "Portugal", "Uzbekistan"]
    query("UPDATE players SET name_ko = '옛 이름', nationality_ko = '옛 국적' WHERE player_id = :p", p=DIAS)
    load(store, connect, "football-data-teams", fd_payload((MCI, MCI_SQUAD)), 2)
    assert names_of(query, DIAS) == {DIAS: [None, None]}


def test_reloading_the_latest_file_without_a_key_applies_a_changed_dictionary(players, store, connect, query, monkeypatch):
    # runbook 1-l (사전만 고쳐 배포한 날): pending은 이미 적재한 명단 원본을 다시 넣지 않으므로 {"source": ...}로 가장 최근
    # 원본을 다시 적재한다. 새 원본이 없어도 바뀐 사전이 name_ko에 들어가고, 바뀐 행 수가 namesKo.changed에 나온다
    from dataclasses import replace

    from common import names_ko
    from load_to_rds import player_info

    pickford = 226
    real = names_ko.load()
    code = query("SELECT fpl_code FROM players WHERE player_id = :p", p=pickford)[0][0]
    assert real.players[code] == "조던 픽포드"
    before = replace(real, players={**real.players, code: "조던 픽퍼드"})  # 12-08 검수 전 값
    key = storage.save_raw(store, "football-data-teams", fd_payload((EVE, EVE_SQUAD)), at(1))
    event = {"source": "football-data-teams"}

    monkeypatch.setattr(player_info.names_ko, "load", lambda: before)
    first = loader.handler(event, None, store=store, connect=connect)
    assert first["key"] == key and names_of(query, pickford)[pickford][0] == "조던 픽퍼드"

    monkeypatch.setattr(player_info.names_ko, "load", lambda: real)
    again = loader.handler(event, None, store=store, connect=connect)
    assert again["key"] == key and again["namesKo"]["changed"] == {"nameKo": 1, "nationalityKo": 0}
    assert names_of(query, pickford)[pickford][0] == "조던 픽포드"
    third = loader.handler(event, None, store=store, connect=connect)
    assert third["key"] == key and third["namesKo"]["changed"] == {"nameKo": 0, "nationalityKo": 0}


# api-football-squads

def af_player(api_id, name, position, age, number):
    return {"id": api_id, "name": name, "age": age, "number": number, "position": position, "photo": "x"}


def squads_bundle(teams, status="success", problem=None):
    run = {"collector": "collect-player-info", "status": status, "calls": len(teams), "quota": {}, "failed": [],
           "stoppedBy": None, "skipped": {}, "requested": [int(t) for t in teams]}
    if problem:
        run["problem"] = problem
    return {"teams": {str(team_id): {"errors": [], "response": [{"team": {"id": api_team}, "players": players}]}
                      for team_id, (api_team, players) in teams.items()},
            "fetchedAt": at(5).isoformat(), "run": run}


MCI_API = (50, [
    af_player(1100, "E. Haaland", "Attacker", 26, 9),          # strong (성 + 첫 글자 + 포지션)
    af_player(1101, "R. Gvardiol", "Defender", 25, 24),        # weak (첫 글자 다름), 나이 24 ↔ 25·포지션 맞음 → 저장
    af_player(1102, "K. Khusanov", "Defender", 24, 45),        # weak, 나이 22 ↔ 24 (±1 밖) → 저장 안 함
    af_player(1103, "Allan", "Defender", 22, 50),              # weak (한 단어, FPL MID) → 포지션이 달라 저장 안 함
    af_player(1104, "Youth Player", "Midfielder", 17, 88),     # 짝 없음
])


def links(query, *ids):
    return {r[0]: r[1:] for r in query(
        "SELECT player_id, apifootball_id, apifootball_match, shirt_number FROM players "
        "WHERE player_id = ANY(CAST(:ids AS integer[])) ORDER BY player_id", ids=list(ids))}


def test_af_squads_saves_strong_and_safe_weak_links_with_shirt_numbers(players, store, connect, query):
    result = load(store, connect, "api-football-squads", squads_bundle({MCI: MCI_API}), 1)
    assert result["status"] == "success"
    assert result["matchStages"] == {"saved": 0, "strong": 1, "weak": 1, "weakRejected": 2}
    assert links(query, HAALAND, GVARDIOL, KHUSANOV, ALLAN) == {
        HAALAND: [1100, "squad-strong", 9], GVARDIOL: [1101, "squad-weak", 24],
        KHUSANOV: [None, None, None], ALLAN: [None, None, None]}
    reasons = {u["name"]: u["reason"] for u in result["unmatched"]}
    assert reasons == {"K. Khusanov": "weakRejected", "Allan": "weakRejected", "Youth Player": "noMatch"}
    assert result["warnings"] == {"unmatchedPlayers": 3, "weakRejected": 2}
    assert result["upserted"] == 2 and result["newPhotoLinks"] == 2
    assert last_details(query)[1]["matchStages"] == result["matchStages"]


def test_af_squads_unknown_position_is_left_out_and_makes_the_run_partial(players, store, connect, query):
    api_team, squad = MCI_API
    bundle = squads_bundle({MCI: (api_team, squad + [af_player(1105, "Coach", "Manager", 50, None)])})
    result = load(store, connect, "api-football-squads", bundle, 1)
    assert result["status"] == "partial" and result["warnings"]["unknownPosition"] == 1
    assert "Coach" not in {u["name"] for u in result["unmatched"]}


def test_af_squads_reload_is_idempotent_and_keeps_existing_links(players, store, connect, query):
    query("UPDATE players SET apifootball_id = 777 WHERE player_id = :p", p=GVARDIOL)  # 라인업에서 찾은 짝
    bundle = squads_bundle({MCI: MCI_API})
    first = load(store, connect, "api-football-squads", bundle, 1)
    before = query("SELECT * FROM players ORDER BY player_id")
    second = load(store, connect, "api-football-squads", bundle, 2)
    assert query("SELECT * FROM players ORDER BY player_id") == before
    assert first["matchStages"]["weak"] == 0 and links(query, GVARDIOL)[GVARDIOL] == [777, None, None]
    assert second["matchStages"] == {"saved": 1, "strong": 0, "weak": 0, "weakRejected": 2}
    assert second["upserted"] == 1


def test_af_squads_shirt_number_only_for_the_players_current_team(players, store, connect, query):
    query("UPDATE players SET apifootball_id = 1200 WHERE player_id = :p", p=GREALISH)   # 에버턴 선수
    stale = squads_bundle({MCI: (50, [af_player(1200, "J. Grealish", "Midfielder", 31, 10)])})
    load(store, connect, "api-football-squads", stale, 1)
    assert links(query, GREALISH)[GREALISH] == [1200, None, None]
    fresh = squads_bundle({EVE: (45, [af_player(1200, "J. Grealish", "Midfielder", 31, 18)])})
    load(store, connect, "api-football-squads", fresh, 2)
    assert links(query, GREALISH)[GREALISH] == [1200, None, 18]


def test_af_squads_api_id_used_by_another_player_is_not_reused(players, store, connect, query):
    query("UPDATE players SET apifootball_id = 1100 WHERE player_id = :p", p=FODEN)
    result = load(store, connect, "api-football-squads", squads_bundle({MCI: MCI_API}), 1)
    assert links(query, HAALAND)[HAALAND][0] is None and result["matchStages"]["saved"] == 1


def test_af_squads_skips_players_who_left_or_are_not_in_the_squad(players, store, connect, query):
    rodri = 402  # FPL status u (이적·임대): 명단에 이름이 같아도 사진 짝 후보가 아니다 (공식 선발 매핑과 같다)
    result = load(store, connect, "api-football-squads",
                  squads_bundle({MCI: (50, [af_player(1300, "Rodri", "Midfielder", 30, 16)])}), 1)
    assert links(query, rodri)[rodri] == [None, None, None]
    assert result["unmatched"] == [{"apiFootballId": 1300, "name": "Rodri", "team": "MCI", "reason": "noMatch"}]


def test_af_squads_collector_partial_shows_in_the_run(players, store, connect, query):
    bundle = squads_bundle({MCI: MCI_API}, status="partial", problem="kept 30 daily calls; run again with teams [57]")
    result = load(store, connect, "api-football-squads", bundle, 1)
    assert result["status"] == "partial"
    error = query("SELECT error FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0][0]
    assert "run again with teams [57]" in error


def test_af_squads_bundle_without_fetched_at_fails(players, store, connect, query):
    bundle = squads_bundle({MCI: MCI_API})
    del bundle["fetchedAt"]
    with pytest.raises(Exception, match="fetchedAt"):
        load(store, connect, "api-football-squads", bundle, 1)
