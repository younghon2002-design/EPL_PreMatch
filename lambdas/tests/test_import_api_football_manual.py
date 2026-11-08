"""수동 원본 가져오기 도구 (외부 호출 없음, DB 없음)."""

import json
from datetime import datetime, timezone

from common import api_football as af
from common import storage
from test_collect_match_stats import NOW, fixture
from tools import import_api_football_manual as importer


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_import_wraps_backfill_and_merges_separate_files(tmp_path):
    root = tmp_path / "season2026"
    write(root / "backfill_meta/raw_1.json", [fixture(1)])
    write(root / "backfill_meta/raw_2.json", [fixture(2, "NS")])
    day = root / "2026-11-07"
    write(day / "fixtures.json", [fixture(1), fixture(3), fixture(4, "1H"), fixture(5)])
    stats = [{"team": {"id": 42}, "statistics": [{"type": "Total Shots", "value": 9}]}]
    lineups = [{"team": {"id": 42}, "formation": "4-3-3", "startXI": [], "substitutes": []}]
    write(day / "stats_3.json", stats)
    write(day / "lineups_3.json", lineups)
    write(day / "stats_5.json", stats)  # lineups 없음 → 넣지 않음
    store = storage.LocalStorage(tmp_path / "store")

    result = importer.run(root, store, now=NOW)
    assert result["imported"] == [1, 3]
    assert result["skipped"] == {"notFinished": [2, 4], "incomplete": [5]}
    bundle = storage.load_raw(store, result["key"])
    one = bundle["fixtures"]["1"]
    assert one["response"] == [fixture(1)] and one["errors"] == [] and one["importedFrom"].startswith("backfill")
    merged = af.fixture_of(bundle["fixtures"]["3"])
    assert merged["statistics"] == stats and merged["lineups"] == lineups and merged["events"] == []
    assert set(bundle["fetchedAt"]) == {"1", "3"}
    # 다시 돌려도 이미 저장된 경기는 넣지 않는다
    again = importer.run(root, store, now=datetime(2026, 11, 9, 1, 0, tzinfo=timezone.utc))
    assert again["imported"] == [] and again["key"] is None and again["alreadyStored"] == [1, 3]
