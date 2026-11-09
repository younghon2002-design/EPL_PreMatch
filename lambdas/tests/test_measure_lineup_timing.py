"""tools/measure_lineup_timing.py (가짜 API·가짜 시계, 실제 대기 없음). 응답은 11-09 실제 호출을 줄인 것."""

import copy
import json
from datetime import datetime, timedelta, timezone

from common import api_football as af
from conftest import fixture_json
from tools import measure_lineup_timing as tool

REAL = fixture_json("prekickoff_2026-11-09.json", "api-football")
PERU = 1549553  # 킥오프 01:30 UTC, Primera División Peru (281)
MINUTE = timedelta(minutes=1)


def at(hhmm, day=9):
    return datetime(2026, 11, day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=timezone.utc)


class Clock:

    def __init__(self, start):
        self.now = start
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += timedelta(seconds=seconds)


def peru(lineups, status="NS"):
    body = copy.deepcopy(REAL["prekickoffWithLineups"])
    f = af.fixture_of(body)
    f["fixture"]["status"]["short"] = status
    if not lineups:
        f["lineups"] = []
    return body


class FakeApi:
    """날짜 조회는 실제 응답 일부, 경기 ID는 lineups_from 시각부터 라인업이 있는 Peru 경기."""

    def __init__(self, clock, lineups_from, status="NS", dates=None):
        self.clock, self.lineups_from, self.status = clock, lineups_from, status
        self.dates = dates if dates is not None else {"2026-11-09": REAL["dateQuery"]}
        self.calls = []

    def __call__(self, url, headers):
        path = url.removeprefix(af.BASE_URL)
        self.calls.append((self.clock(), path))
        if path.startswith("/fixtures?date="):
            return self.dates.get(path.split("=", 1)[1], {"errors": [], "response": []})
        return peru(self.clock() >= self.lineups_from, self.status)


def measurement(clock, api, tmp_path, max_calls=8):
    lines = []
    m = tool.Measurement(fetch=api, sleep=clock.sleep, clock=clock, headers={af.KEY_HEADER: "k"}, max_calls=max_calls,
                         start_before=60 * MINUTE, interval=10 * MINUTE, out_dir=tmp_path, echo=lines.append)
    return m, lines


def test_real_prekickoff_responses_have_the_after_match_lineup_shape():
    assert af.lineup_state(af.fixture_of(REAL["prekickoffWithLineups"])) == "complete"
    assert af.lineup_state(af.fixture_of(REAL["prekickoffEmpty"])) == "empty"
    f = af.fixture_of(REAL["prekickoffWithLineups"])
    assert f["fixture"]["status"]["short"] == "NS" and all(p["player"]["grid"] for lu in f["lineups"]
                                                            for p in lu["startXI"])


def test_pick_prefers_major_leagues_then_any_league():
    response = REAL["dateQuery"]["response"]
    # 00:05 기준 킥오프까지 60분 이상: 콜롬비아 01:15, 페루 01:30, 멕시코 02:10, 몽골 05:00 → 선호 리그(Liga MX 262)
    assert tool.pick(response, at("00:05"), 60 * MINUTE, tool.PREFERRED_LEAGUES)["fixture"]["id"] == 1551037
    # 선호 리그가 없으면 리그와 상관없이 가장 이른 경기, 시작한 경기(1H)는 제외
    assert tool.pick(response, at("00:05"), 60 * MINUTE, (39,))["fixture"]["id"] == 1549853
    assert tool.pick(response, at("04:30"), 60 * MINUTE, (39,)) is None


def test_measures_first_seen_between_two_checks(tmp_path):
    clock = Clock(at("00:05"))
    api = FakeApi(clock, lineups_from=at("01:05"))
    m, lines = measurement(clock, api, tmp_path)
    record = m.run(leagues=(281,))

    # 날짜 조회 1회 → 킥오프 60분 전(00:30)까지 기다린 뒤 10분마다
    assert [(t.strftime("%H:%M"), p.split("?")[1]) for t, p in api.calls] == [
        ("00:05", "date=2026-11-09"), ("00:30", f"id={PERU}"), ("00:40", f"id={PERU}"), ("00:50", f"id={PERU}"),
        ("01:00", f"id={PERU}"), ("01:10", f"id={PERU}")]
    assert record["firstSeen"] == {"at": "2026-11-09T01:10:00+00:00", "minutesBeforeKickoff": 20,
                                   "previousCheckMinutesBefore": 30}
    assert record["ended"] == "lineupSeen" and record["calls"] == 6
    assert [p["lineup"] for p in record["polls"]] == ["empty"] * 4 + ["complete"]
    assert record["polls"][-1]["formations"] == ["3-5-2", "4-2-3-1"]
    saved = json.loads(next(tmp_path.glob(f"{PERU}_*.json")).read_text(encoding="utf-8"))
    assert saved == record and saved["fixture"]["league"]["id"] == 281
    assert any("20분 전" in line for line in lines)


def test_fixture_id_polls_first_then_waits_and_stops_at_max_calls(tmp_path):
    clock = Clock(at("23:50", day=8))  # 킥오프 100분 전
    api = FakeApi(clock, lineups_from=at("02:00"))  # 끝까지 라인업이 없다
    m, _ = measurement(clock, api, tmp_path, max_calls=3)
    record = m.run(PERU)
    # 킥오프를 모르니 바로 한 번 → 킥오프 60분 전(00:30)부터 10분마다
    assert [t.strftime("%H:%M") for t, _ in api.calls] == ["23:50", "00:30", "00:40"]
    assert (record["ended"], record["firstSeen"], record["calls"]) == ("maxCalls", None, 3)
    assert [p["minutesBeforeKickoff"] for p in record["polls"]] == [100, 60, 50]


def test_started_without_lineup_stops(tmp_path):
    clock = Clock(at("01:00"))
    api = FakeApi(clock, lineups_from=at("03:00"), status="1H")
    m, _ = measurement(clock, api, tmp_path)
    record = m.run(PERU)
    assert (record["ended"], record["calls"]) == ("started", 1)


def test_no_upcoming_fixture_today_or_tomorrow(tmp_path):
    clock = Clock(at("00:05"))
    api = FakeApi(clock, lineups_from=at("01:00"), dates={})
    m, _ = measurement(clock, api, tmp_path)
    record = m.run()
    assert record["ended"] == "noFixture"
    assert [p for _, p in api.calls] == ["/fixtures?date=2026-11-09", "/fixtures?date=2026-11-10"]
    assert list(tmp_path.iterdir()) == []
