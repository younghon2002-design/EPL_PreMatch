"""load_to_rds mode ratings (load_to_rds/ratings_backfill.py): 저장된 api-football-fixtures 원본으로 선수 평점만 쓴다."""

from datetime import timedelta
from decimal import Decimal

import pytest

from common import api_football as af
from common import storage
from load_to_rds import api_football, ratings_backfill
from load_to_rds import handler as loader
from test_load_api_football import BASE, FX_ARS_COV, seeded  # noqa: F401
from test_load_player_ratings import fixture, rated, starter


class SteppedContext:
    """get_remaining_time_in_millis가 부를 때마다 다음 값(초)을 준다. 다 쓰면 마지막 값."""

    def __init__(self, *seconds):
        self.seconds = list(seconds)

    def get_remaining_time_in_millis(self):
        value = self.seconds.pop(0) if len(self.seconds) > 1 else self.seconds[0]
        return int(value * 1000)


def save(store, payload, minute):
    return storage.save_raw(store, af.SOURCE, payload, BASE + timedelta(minutes=minute))


def backfill(store, connect, context=None, **event):
    return loader.handler({"mode": "ratings", **event}, context, store=store, connect=connect)


def runs_of(query):
    return query("SELECT source, status, item_count, error, details FROM collection_runs ORDER BY run_id")


def untouched(query):
    """평점 말고는 아무것도 바뀌지 않았다."""
    assert query("SELECT count(*) FROM matches WHERE apifootball_fixture_id IS NOT NULL")[0][0] == 0
    assert query("SELECT count(*) FROM match_stats")[0][0] == 0
    assert query("SELECT count(*) FROM lineups")[0][0] == 0
    assert query("SELECT count(*) FROM players WHERE apifootball_id IS NOT NULL")[0][0] == 0


def test_backfill_writes_only_ratings_from_every_stored_raw(seeded, store, connect, query):
    first = save(store, rated(rating="6.0"), 0)
    second = save(store, rated(rating="7.5", fetched_shift=60), 10)
    raya = starter(rated())

    result = backfill(store, connect)
    assert result["status"] == "success" and result["next"] is None
    assert (result["keys"], result["loaded"], result["left"], result["lastKey"]) == (2, 2, 0, second)
    # 두 원본 모두 48행을 썼다(같은 행을 더 새 원본이 덮었다). 짝은 아직 없다(이 모드는 짝을 저장하지 않는다)
    assert result["ratingCheck"]["rows"] == 96 and result["ratingCheck"]["paired"] == 0
    assert query("SELECT count(*) FROM current_match_player_ratings")[0][0] == 48
    assert query("SELECT rating FROM current_match_player_ratings WHERE apifootball_player_id = :a",
                 a=raya["id"]) == [[Decimal("7.50")]]
    untouched(query)

    [[source, status, count, error, details]] = runs_of(query)
    assert (source, status, count, error) == ("load-ratings", "success", 96, None)
    # pending 완료 판정·재적재·예상 선발 입력 판정이 보는 key·skippedBy가 없다
    assert "key" not in details and "skippedBy" not in details and details["loaded"] == 2
    assert first < second


def test_running_it_again_changes_nothing(seeded, store, connect, query):
    save(store, rated(rating="7.0"), 0)
    backfill(store, connect)
    before = query("SELECT * FROM match_player_ratings ORDER BY 1, 2")
    again = backfill(store, connect)
    assert again["status"] == "success" and again["ratingCheck"]["rows"] == 48
    assert query("SELECT * FROM match_player_ratings ORDER BY 1, 2") == before


def test_pending_still_loads_the_raw_files_after_a_backfill(seeded, store, connect, query):
    save(store, rated(rating="7.0"), 0)
    backfill(store, connect)
    result = loader.handler({"mode": "pending", "sources": [af.SOURCE], "entryPoint": "manual"}, None, store=store,
                            connect=connect, now=BASE + timedelta(hours=1))
    assert result["loaded"] == 1
    assert query("SELECT count(*) FROM lineups")[0][0] == 4
    assert query("SELECT count(*) FROM collection_runs WHERE source = 'collect-match-stats' AND status = 'success'"
                 )[0][0] == 1


def test_a_raw_that_cannot_be_read_is_reported_and_the_others_are_loaded(seeded, store, connect, query):
    bad = save(store, {"no": "fixtures"}, 0)
    save(store, rated(), 10)
    result = backfill(store, connect)
    assert result["status"] == "partial" and [b["key"] for b in result["badKeys"]] == [bad]
    assert "bundle has no fixtures" in result["badKeys"][0]["error"]
    assert result["loaded"] == 2 and result["ratingCheck"]["rows"] == 48
    assert runs_of(query)[0][1:4] == ["partial", 48, "1 raw file(s) could not be read"]


@pytest.mark.parametrize("payload, message", [
    ({"fixtures": []}, "bundle fixtures must be an object, got list"),
    ({"fixtures": {"1": None}}, "fixtures[1]: not an object"),
])
def test_a_raw_of_the_wrong_shape_is_reported_and_the_others_are_loaded(seeded, store, connect, query, payload,
                                                                         message):
    # 객체 자리에 목록·null이 온 원본: 예전에는 AttributeError가 빠져나가 백필 전체가 failed로 멈췄다
    bad = save(store, payload, 0)
    save(store, rated(), 10)
    result = backfill(store, connect)
    assert result["status"] == "partial" and [b["key"] for b in result["badKeys"]] == [bad]
    assert result["badKeys"][0]["error"].startswith("ParseError: ") and message in result["badKeys"][0]["error"]
    assert result["loaded"] == 2 and result["ratingCheck"]["rows"] == 48


def test_matches_not_found_are_counted(store, connect, query):
    save(store, rated(), 0)
    result = backfill(store, connect)
    assert result["status"] == "success" and result["matchNotFound"] == {"matchNotFound": 2}
    assert result["ratingCheck"]["rows"] == 0


def test_lambda_time_left_stops_and_tells_how_to_continue(seeded, store, connect, query):
    first = save(store, rated(rating="6.0"), 0)
    second = save(store, rated(rating="7.0", fetched_shift=60), 10)
    # 남은 시간이 MIN_SECONDS_PER_KEY(120초)면 시작하고, 그보다 1초라도 적으면 멈춘다
    least = ratings_backfill.MIN_SECONDS_PER_KEY
    assert least == 120
    result = backfill(store, connect, SteppedContext(least, least - 1))
    assert result["status"] == "partial" and (result["loaded"], result["left"]) == (1, 1)
    assert result["next"] == {"mode": "ratings", "after": first}
    assert "run again with" in runs_of(query)[0][3]

    rest = backfill(store, connect, **{k: v for k, v in result["next"].items() if k != "mode"})
    assert rest["status"] == "success" and (rest["keys"], rest["loaded"], rest["lastKey"]) == (1, 1, second)


def test_no_time_for_the_first_raw(seeded, store, connect):
    save(store, rated(), 0)
    result = backfill(store, connect, SteppedContext(30))
    assert result["next"] == {"mode": "ratings"} and result["loaded"] == 0 and result["status"] == "partial"


def test_an_unexpected_error_marks_the_run_failed_and_raises(seeded, store, connect, query, monkeypatch):
    save(store, rated(), 0)

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(api_football, "find_match", broken)
    with pytest.raises(RuntimeError, match="boom"):
        backfill(store, connect)
    assert runs_of(query)[0][1] == "failed" and query("SELECT count(*) FROM match_player_ratings")[0][0] == 0


@pytest.mark.parametrize("event, message", [
    ({"days": 3}, "Unknown ratings event field: days"),
    ({"after": "raw/fpl-history/2026-11-09/0100.json"}, "after must be"),
    ({"after": "../etc/passwd"}, "after must be"),
])
def test_bad_events_fail_before_connecting(store, event, message):
    def connect():
        raise AssertionError("must not connect")

    with pytest.raises(loader.LoadError, match=message):
        backfill(store, connect, **event)


def test_the_ratings_mode_is_listed():
    assert "ratings" in loader.MODES and ratings_backfill.SOURCE == "load-ratings"
    assert fixture(rated(), FX_ARS_COV)["players"]
