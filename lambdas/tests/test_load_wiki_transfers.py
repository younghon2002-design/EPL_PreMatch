"""load-to-rds 위키백과 이적(wiki-transfers → transfers, V15). 파서는 DB 없이, 적재는 Testcontainers PostgreSQL 16.

위키텍스트 픽스처(fixtures/wikipedia/transfers_page.txt)는 실제 페이지와 같은 마크업 모양으로 직접 쓴 가짜 행이다
(위키백과 본문은 CC BY-SA라 실제 행을 옮기지 않는다). 선수는 FPL 픽스처(에버턴 62·맨시티 65)를 먼저 적재해 쓴다.
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader
from load_to_rds import wiki_transfers as wt
from load_to_rds.base import ParseError, SkipCounter

PAGE = (Path(__file__).resolve().parent / "fixtures" / "wikipedia" / "transfers_page.txt").read_text(encoding="utf-8")
TITLE = "List of English football transfers summer 2026"
BASE = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
EVE, MCI = 62, 65
HAALAND, GREALISH, ROHL, KOVACIC, BRAITHWAITE, DIBLING = 411, 238, 246, 406, 622, 245


def at(minute):
    return BASE + timedelta(minutes=minute)


def bundle(text=PAGE, window="2026-06", title=TITLE, revid=1300000001, minute=0, status="success"):
    return {"pages": [{"window": window, "title": title,
                       "response": {"parse": {"title": title, "pageid": 1, "revid": revid, "wikitext": text}}}],
            "fetchedAt": at(minute).isoformat(),
            "run": {"collector": "collect-player-info", "status": status, "calls": 1, "failed": [], "skipped": {},
                    "requested": [window]}}


def load(store, connect, payload, minute):
    key = storage.save_raw(store, "wiki-transfers", payload, at(minute))
    return loader.handler({"source": "wiki-transfers", "key": key}, None, store=store, connect=connect)


@pytest.fixture
def players(store, connect):
    key = storage.save_raw(store, "fpl-bootstrap", fixture_json("bootstrap.json", "fpl"), at(-10))
    loader.handler({"source": "fpl-bootstrap", "key": key}, None, store=store, connect=connect)


# 파서 (DB 없음)

def parsed():
    skipped = SkipCounter()
    return wt.parse_page("2026-06", TITLE, PAGE, skipped), skipped.counts


def test_parser_reads_both_tables_with_rowspan_templates_and_refs():
    rows, skipped = parsed()
    assert skipped == {"notOurTeams": 1, "badRow": 1}
    by_name = {r.player_name: r for r in rows}
    assert list(by_name) == ["Erling Haaland", "Jack Grealish", "M. Rohl", "J. Garner", "Mateo Kovacic",
                             "Nobody Known", "Kaden Braithwaite", "Tyler Dibling"]
    haaland, grealish = by_name["Erling Haaland"], by_name["Jack Grealish"]
    # rowspan="2": 둘째 행도 같은 날짜. 숨은 정렬 숫자(ntsh)·국기·각주는 지운다
    assert (haaland.day, grealish.day) == (date(2026, 7, 1), date(2026, 7, 1))
    assert (haaland.fee_text, haaland.fee_type) == ("£52m", "amount")
    assert (haaland.from_team, haaland.from_name, haaland.to_team, haaland.to_name) == (
        None, "Example Town", MCI, "Manchester City")
    assert (grealish.from_team, grealish.to_team, grealish.fee_type) == (MCI, EVE, "undisclosed")
    assert by_name["Mateo Kovacic"].fee_type == "unknown" and by_name["Mateo Kovacic"].fee_text == "Swap"
    assert by_name["Nobody Known"].fee_type == "free" and by_name["Nobody Known"].to_name == "Unattached"
    loan = by_name["Kaden Braithwaite"]
    assert (loan.kind, loan.day, loan.loan_end, loan.fee_text, loan.fee_type) == (
        "loan", date(2026, 8, 3), date(2027, 6, 30), None, None)
    assert by_name["Tyler Dibling"].loan_end is None  # 'End of season'은 날짜가 아니다
    assert len({r.row_key for r in rows}) == len(rows)


def test_parser_dates_and_fee_types():
    assert wt.parse_date("6 February 2026") == date(2026, 2, 6)
    assert wt.parse_date("February 6, 2026") == date(2026, 2, 6)
    assert wt.parse_date("2026-02-06") == date(2026, 2, 6)
    assert wt.parse_date("31 February 2026") is None and wt.parse_date("soon") is None
    assert [wt.fee_type(x) for x in ("£52m", "€30M", "$5m", "Undisclosed", "Free", "Released", "End of contract",
                                     "Swap", "", None)] == [
        "amount", "amount", "amount", "undisclosed", "free", "free", "free", "unknown", "unknown", "unknown"]


def test_same_row_twice_gets_its_own_key():
    twice = PAGE.replace("|20 June 2026\n|{{sortname|J.|Garner}}", "|20 June 2026\n|{{sortname|J.|Garner}}", 1)
    row = ("|-\n|20 June 2026\n|{{sortname|J.|Garner}}\n|[[Example Rovers F.C.|Example Rovers]]\n"
           "|[[Everton F.C.|Everton]]\n|Free\n")
    twice = twice.replace("|-\n|2 July 2026\n", row + "|-\n|2 July 2026\n", 1)
    rows = wt.parse_page("2026-06", TITLE, twice, SkipCounter())
    keys = [r.row_key for r in rows if r.player_name == "J. Garner"]
    assert len(keys) == 2 and keys[1] == keys[0] + "#2"


@pytest.mark.parametrize("colspan", ["21", "99999", "9" * 5000])
def test_too_wide_colspan_drops_only_that_row(colspan):
    # 리뷰 L4: 큰 colspan 하나가 칸을 그만큼 만들지 않게 상한 20. 그 행만 badRow이고, 그 행의 rowspan 칸 배치와 아래 행은 그대로
    wide = PAGE.replace("|{{ntsh|1}}Undisclosed<ref name=\"b\"/>", f'| colspan="{colspan}" |Undisclosed', 1)
    skipped = SkipCounter()
    rows = wt.parse_page("2026-06", TITLE, wide, skipped)
    assert skipped.counts == {"notOurTeams": 1, "badRow": 2}
    names = [r.player_name for r in rows]
    assert "Jack Grealish" not in names and names[:2] == ["Erling Haaland", "M. Rohl"]
    assert next(r for r in rows if r.player_name == "M. Rohl").fee_text == "£8.6m"  # 다음 행 칸이 밀리지 않았다


def test_colspan_up_to_the_limit_is_spread():
    rows = wt._expand([[("d", 'colspan="20"', "x"), ("d", "", "y")], [("d", 'rowspan="200"', "z")]])
    assert rows == [["x"] * 20 + ["y"], ["z"]]


@pytest.mark.parametrize("change", [
    ("!Fee\n", "!Fee\n!Ref\n"),                     # 이적 표에 열이 늘었다
    ("!Moving to\n!Fee", "!To\n!Fee"),              # 열 이름이 바뀌었다
    ("!End date\n", ""),                            # 임대 표 열이 빠졌다
    ("!End date\n!Player\n", "!End date\n!Name\n"),  # 리뷰 M1: 임대 표 Player → Name (전에는 조용히 건너뛰었다)
])
def test_changed_table_format_fails_loudly(change):
    with pytest.raises(ParseError, match="header"):
        wt.parse_page("2026-06", TITLE, PAGE.replace(*change, 1), SkipCounter())


TEAM_LINKS = {"[[Manchester City F.C.|Manchester City]]": "Manchester City", "[[Everton F.C.|Everton]]": "Everton"}


def with_team_cells(replace):
    """우리 팀 칸(맨시티·에버턴 링크)을 replace(링크, 팀 이름)로 바꾼 페이지."""
    text = PAGE
    for link, name in TEAM_LINKS.items():
        text = text.replace(link, replace(link, name))
    return text


def test_team_cells_without_links_still_find_our_teams():
    # 리뷰 M1 재현 셋째: 팀 칸이 링크 없이 글자만이어도 글자로 우리 팀을 찾는다(안전한 경우)
    plain = wt.parse_page("2026-06", TITLE, with_team_cells(lambda link, name: name), SkipCounter())
    original, _ = parsed()
    assert [(r.player_name, r.from_team, r.to_team) for r in plain] == [
        (r.player_name, r.from_team, r.to_team) for r in original]


def test_unknown_templates_in_cells_are_warned():
    # 리뷰 M1: 칸의 모르는 틀은 글자가 버려지므로 warnings.unknownTemplate(→ partial)과 이름별 수
    text = PAGE.replace("{{sortname|Erling|Haaland}}", "{{sortname|Erling|Haaland}}{{newtpl|x}}", 1)
    rows = wt.parse(bundle(text))
    assert rows.warnings == {"unknownTemplate": 1} and rows[0].unknown_templates == {"newtpl": 1}
    assert wt.parse(bundle()).warnings == {} and wt.parse(bundle())[0].unknown_templates == {}
    # 이적·임대 표가 아닌 표의 머리글 틀은 세지 않는다
    other_table = PAGE.replace("==References==", "==Other==\n{| class=\"wikitable\"\n!{{newhead|Club}}\n!Points\n|-\n"
                                                 "|A\n|1\n|}\n\n==References==", 1)
    assert wt.parse(bundle(other_table)).warnings == {}


def transfer_row(name, from_team, to_team):
    return wt.TransferRow("2026-06", "transfer", date(2026, 7, 1), None, name, from_team, "From", to_team, "To",
                          "Free", "free", row_key="k")


def test_outgoing_transfer_looks_in_the_selling_team_first():
    # 리뷰 L9: 다른 팀에 같은 이름이 있어도 보낸 우리 팀 선수와 짓는다. 거기 없으면 지금처럼 전체에서
    players = {1: {"team_id": 10, "first_name": "Ben", "second_name": "Davies", "web_name": "Davies"},
               2: {"team_id": 20, "first_name": "Ben", "second_name": "Davies", "web_name": "B.Davies"},
               3: {"team_id": 30, "first_name": "Mateo", "second_name": "Kovačić", "web_name": "Kovačić"}}
    by_team = {10: [1], 20: [2], 30: [3]}
    assert wt.match_player(transfer_row("Ben Davies", 10, None), players, by_team) == (1, "exact")
    assert wt.match_player(transfer_row("Ben Davies", 20, None), players, by_team) == (2, "exact")
    assert wt.match_player(transfer_row("Ben Davies", None, None), players, by_team) == (None, "ambiguous")
    # 보낸 팀에 없으면(그 사이 다른 팀으로 옮김) 전체에서 악센트로
    assert wt.match_player(transfer_row("Mateo Kovacic", 10, None), players, by_team) == (3, "accent")
    # 받은 팀이 우리 팀이면 그 팀이 먼저다(들어온 선수)
    assert wt.match_player(transfer_row("Ben Davies", 10, 20), players, by_team) == (2, "exact")
    # 보낸 팀 안에서 둘이면 거기서 멈춘다
    players[4] = {"team_id": 10, "first_name": "Ben", "second_name": "Davies", "web_name": "Davies"}
    by_team[10].append(4)
    assert wt.match_player(transfer_row("Ben Davies", 10, None), players, by_team) == (None, "ambiguous")


def test_page_without_a_transfer_table_fails():
    only_loans = PAGE[PAGE.index("==Loans=="):]
    with pytest.raises(ParseError, match="no transfer table"):
        wt.parse_page("2026-06", TITLE, only_loans, SkipCounter())


# 적재

def transfers(query, *columns):
    cols = ", ".join(columns)
    return query(f"SELECT {cols} FROM transfers ORDER BY transfer_date, player_name, kind")


def test_load_matches_players_and_keeps_unmatched_rows(players, store, connect, query):
    result = load(store, connect, bundle(), 1)
    # 날짜 없는 행(badRow)·모르는 이적료(Swap)는 예상 밖 → partial. 우리 팀이 안 낀 행은 예상된 건너뛰기
    assert result["status"] == "partial" and result["upserted"] == 8
    assert result["skippedBy"] == {"notOurTeams": 1, "badRow": 1}
    assert result["warnings"] == {"unknownFee": 1, "unmatchedPlayers": 2}
    assert result["matchStages"] == {"exact": 4, "surname": 1, "accent": 1, "unmatched": 2}
    rows = {r[0]: r[1:] for r in transfers(query, "player_name", "player_id", "player_match", "kind", "fee_type")}
    assert rows == {
        "M. Rohl": [ROHL, "surname", "transfer", "amount"],         # 성만: 이적 날짜 = FPL 합류일 6-15
        "J. Garner": [None, None, "transfer", "free"],               # 성만인데 합류일이 달라 짝 없음
        "Erling Haaland": [HAALAND, "exact", "transfer", "amount"],
        "Jack Grealish": [GREALISH, "exact", "transfer", "undisclosed"],
        "Mateo Kovacic": [KOVACIC, "accent", "transfer", "unknown"],  # 나간 이적: 보낸 팀(맨시티) 선수에서 악센트
        "Nobody Known": [None, None, "transfer", "free"],
        "Kaden Braithwaite": [BRAITHWAITE, "exact", "loan", None],
        "Tyler Dibling": [DIBLING, "exact", "loan", None]}
    url = query("SELECT DISTINCT source_url FROM transfers")
    assert url == [["https://en.wikipedia.org/w/index.php?title=List+of+English+football+transfers+summer+2026"
                    "&oldid=1300000001"]]
    run = query("SELECT status, details FROM collection_runs ORDER BY run_id DESC LIMIT 1")[0]
    details = run[1] if isinstance(run[1], dict) else json.loads(run[1])
    assert details["windows"]["2026-06"]["feeTypes"] == {"amount": 2, "undisclosed": 1, "free": 2, "unknown": 1}
    assert {u["name"] for u in details["unmatched"]} == {"J. Garner", "Nobody Known"}


def test_reload_is_idempotent_and_missing_rows_are_marked_not_deleted(players, store, connect, query):
    load(store, connect, bundle(), 1)
    before = transfers(query, "transfer_id", "row_key", "player_id", "removed_at")
    load(store, connect, bundle(minute=5), 6)
    assert transfers(query, "transfer_id", "row_key", "player_id", "removed_at") == before
    # 위키에서 Grealish 행이 지워졌다 → removed_at만 찍힌다(행은 남는다)
    gone = PAGE.replace("|{{flagg|cxx|ENG}} {{sortname|Jack|Grealish}}\n|[[Manchester City F.C.|Manchester City]]\n"
                        "|[[Everton F.C.|Everton]]\n|{{ntsh|1}}Undisclosed<ref name=\"b\"/>\n|-\n", "", 1)
    gone = gone.replace('| rowspan="2" |1 July 2026', "|1 July 2026", 1)
    result = load(store, connect, bundle(gone, minute=10), 11)
    assert result["windows"]["2026-06"]["removed"] == 1
    removed = query("SELECT player_name FROM transfers WHERE removed_at IS NOT NULL")
    assert removed == [["Jack Grealish"]] and query("SELECT count(*) FROM transfers") == [[8]]
    # 다시 나타나면 되살린다
    load(store, connect, bundle(minute=15), 16)
    assert query("SELECT count(*) FROM transfers WHERE removed_at IS NOT NULL") == [[0]]


def test_team_cells_turned_into_templates_do_not_mark_the_window_removed(players, store, connect, query):
    # 리뷰 M1 재현 둘째: 팀 칸이 모르는 틀로 바뀌면 우리 팀 행이 0개가 된다. 저장된 행을 사라진 것으로 찍지 않고 partial
    load(store, connect, bundle(), 1)
    templated = with_team_cells(lambda link, name: "{{fb|" + name[:3].upper() + "}}")
    result = load(store, connect, bundle(templated, minute=5), 6)
    assert result["status"] == "partial" and result["upserted"] == 0
    assert result["warnings"]["emptyPage"] == 1 and result["warnings"]["unknownTemplate"] > 0
    summary = result["windows"]["2026-06"]
    assert (summary["rows"], summary["removed"], summary["keptBecauseEmpty"]) == (0, 0, 8)
    assert summary["unknownTemplates"]["fb"] == result["warnings"]["unknownTemplate"]
    assert query("SELECT count(*) FROM transfers WHERE removed_at IS NULL") == [[8]]


def test_an_empty_page_marks_nothing_and_warns_only_when_rows_are_stored(players, store, connect, query):
    # 우리 팀 행이 없는 문서(모르는 틀도 없음): 저장된 행이 없으면 할 일이 없고, 있으면 그대로 두고 emptyPage
    empty = ("==Transfers==\n{| class=\"wikitable\"\n!Date\n!Player\n!Moving from\n!Moving to\n!Fee\n|-\n"
             "|2 July 2026\n|{{sortname|Somebody|Elsewhere}}\n|[[Example Town F.C.|Example Town]]\n"
             "|[[Example Rovers F.C.|Example Rovers]]\n|Free\n|}\n")
    first = load(store, connect, bundle(empty, window="2026-01", title="List of English football transfers winter "
                                        "2025–26"), 1)
    assert first["status"] == "success" and "emptyPage" not in first["warnings"]
    load(store, connect, bundle(minute=5), 6)
    again = load(store, connect, bundle(empty, minute=10), 11)
    assert again["status"] == "partial" and again["warnings"] == {"emptyPage": 1}
    assert again["windows"]["2026-06"]["keptBecauseEmpty"] == 8
    assert query("SELECT count(*) FROM transfers WHERE removed_at IS NOT NULL") == [[0]]


def test_an_older_page_does_not_overwrite_a_newer_one(players, store, connect, query):
    load(store, connect, bundle(minute=10), 11)
    stale = PAGE.replace("£52m", "£99m", 1)
    result = load(store, connect, bundle(stale, minute=5), 12)
    assert result["skippedBy"]["olderThanStored"] == 8 and result["upserted"] == 0
    assert query("SELECT fee_text FROM transfers WHERE player_name = 'Erling Haaland'") == [["£52m"]]


def test_windows_are_marked_separately(players, store, connect, query):
    load(store, connect, bundle(), 1)
    other = ("==Transfers==\n{| class=\"wikitable\"\n!Date\n!Player\n!Moving from\n!Moving to\n!Fee\n|-\n"
             "|2 January 2026\n|{{sortname|Phil|Foden}}\n|[[Example Town F.C.|Example Town]]\n"
             "|[[Manchester City F.C.|Manchester City]]\n|Undisclosed\n|}\n")
    load(store, connect, bundle(other, window="2026-01", title="List of English football transfers winter 2025–26",
                                minute=5), 6)
    assert query("SELECT window_code, count(*) FROM transfers WHERE removed_at IS NULL GROUP BY window_code "
                 "ORDER BY window_code") == [["2026-01", 1], ["2026-06", 8]]


def test_failed_collector_run_without_pages_is_a_failed_load(players, store, connect, query):
    empty = bundle()
    empty["pages"] = []
    empty["run"]["status"] = "failed"
    empty["run"]["failed"] = [{"window": "2026-06", "error": "HTTP 403"}]
    result = load(store, connect, empty, 1)
    assert result["status"] == "failed" and result["upserted"] == 0
