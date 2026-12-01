"""이적 시장 기간(common/transfer_windows.py)·위키 주소(common/wiki.py)·팀 문서 제목(common/teams.py). DB·외부 호출 없음."""

import csv
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from common import teams, transfer_windows, wiki
from common.transfer_windows import GRACE_DAYS, refreshing_on

SEED = Path(__file__).resolve().parents[2] / "backend/src/main/resources/seed/teams.csv"


def test_window_codes_sort_in_time_and_are_the_three_windows_plus_the_next():
    codes = [w.code for w in transfer_windows.WINDOWS]
    assert codes == ["2025-06", "2026-01", "2026-06", "2027-01"] and codes == sorted(codes)
    assert [w.opens for w in transfer_windows.WINDOWS] == sorted(w.opens for w in transfer_windows.WINDOWS)
    for w in transfer_windows.WINDOWS:
        assert w.code == f"{w.opens.year}-{w.opens.month:02d}" and w.opens < w.closes
    # 겨울 페이지 제목은 en dash(–)
    assert transfer_windows.BY_CODE["2026-01"].title == "List of English football transfers winter 2025–26"
    assert transfer_windows.BY_CODE["2026-06"].title == "List of English football transfers summer 2026"


@pytest.mark.parametrize(("day", "code"), [
    (date(2026, 12, 31), None),            # 겨울 창 전날
    (date(2027, 1, 1), "2027-01"),         # 여는 날
    (date(2027, 2, 1), "2027-01"),         # 마감일
    (date(2027, 2, 1 + GRACE_DAYS), "2027-01"),  # 마감 + 7일까지 위키 편집을 따라간다
    (date(2027, 2, 2 + GRACE_DAYS), None),
    (date(2026, 9, 8), "2026-06"),
    (date(2026, 9, 9), None),
    (date(2026, 6, 14), None),             # 2026 여름은 6-15에 열렸다(원본 첫 문단)
    (date(2026, 6, 15), "2026-06"),
    (date(2026, 12, 2), None),
])
def test_refreshing_window_by_day(day, code):
    window = refreshing_on(day)
    assert (window.code if window else None) == code


def test_grace_is_seven_days():
    assert GRACE_DAYS == 7


def test_wiki_urls_and_user_agent_without_email():
    assert "@" not in wiki.USER_AGENT and "github.com" in wiki.USER_AGENT
    query = parse_qs(urlsplit(wiki.parse_url("List of English football transfers winter 2025–26")).query)
    assert query == {"action": ["parse"], "page": ["List of English football transfers winter 2025–26"],
                     "prop": ["wikitext|revid"], "redirects": ["1"], "format": ["json"], "formatversion": ["2"]}
    assert wiki.page_url("List of English football transfers summer 2026", 1300000000) == (
        "https://en.wikipedia.org/w/index.php?title=List+of+English+football+transfers+summer+2026&oldid=1300000000")
    assert wiki.page_url("List of English football transfers winter 2025–26") == (
        "https://en.wikipedia.org/wiki/List_of_English_football_transfers_winter_2025%E2%80%9326")


def test_every_team_has_one_wikipedia_title():
    seed_ids = {int(r["team_id"]) for r in csv.DictReader(SEED.open(encoding="utf-8"))}
    assert set(teams.WIKIPEDIA_TITLES) == set(teams.FOOTBALL_DATA_TO_API_FOOTBALL) == seed_ids
    assert len(set(teams.WIKIPEDIA_TITLES.values())) == 20
