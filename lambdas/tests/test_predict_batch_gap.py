"""12-11 상황(9-b): 지난 시즌 마지막 경기에서 201일이 지난 날에도 예측 배치는 export까지 성공하고 원본 4종을 저장·적재한다.

팀원 export_outputs의 state()는 예전에 남은 짝을 오늘 날짜에 두었다. 그래서 오늘이 지난 시즌 마지막 경기에서 200일
(step1 NEW_STINT_GAP_DAYS)을 넘으면 0라운드 상태에서 모든 팀이 '새 구간'이 되어 check_stints가 멈췄다(실제 데이터에서는
25/26 마지막 경기 2026-05-24 + 201일 = 2026-12-11부터). 팀원 수정(9f664e4)은 그 날짜를 반영한 마지막 경기 다음 날로 둔다.
합성 데이터(predict_batch_data.py)의 여름 휴식을 105일로 두면 그 간격이 201일이다. 이번 시즌 첫 경기까지의 간격도 105일이라
predict 단계는 수정 전에도 됐다. 실제 팀원 CLI를 Testcontainers PostgreSQL과 읽기 전용 사용자 epl_predict로 돌린다.

H1 보험(export만 실패하면 검사한 예측 CSV만 저장하고 실패, 9-b 리뷰)은 같은 데이터에서 export에 시간을 거의 주지 않아
실제 export를 시간 초과로 멈추게 해서 본다: CSV만 저장되고, 적재는 그 CSV를 success로 넣고 결과 3종은 앞 실행의 것을 둔다.
"""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone

import pandas as pd
import pg8000.native
import pytest

import predict_batch_data as data
from common import storage
from conftest import PREDICT_ROLE_SQL, PREDICT_TEST_PASSWORD, run_sql_file
from load_to_rds import handler as loader
from predict_batch import handler as pb
from test_predict_batch import BLOCKER, CLEAR, SOURCES, KINDS, Shrinking, db_env, rows_of
from tools import model_ref

GAP_DAYS = 201
SUMMER_DAYS = GAP_DAYS - (7 * data.FINISHED_ROUNDS - 2)            # 0라운드 간격 = 96일 + 여름 휴식 (predict_batch_data 설명)
EXPORT_SECONDS = 2                                                  # H1: export 자식 제한 시간 (실제 export는 훨씬 길다)


class Keep(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.records = []

    def emit(self, record):
        self.records.append(record)


@pytest.fixture(scope="module")
def gap(pg, tmp_path_factory):
    base = tmp_path_factory.mktemp("predict-gap")
    con = pg8000.native.Connection(**pg)
    con.run(CLEAR)
    run_sql_file(con, PREDICT_ROLE_SQL)
    con.run(f"ALTER ROLE epl_predict PASSWORD '{PREDICT_TEST_PASSWORD}'")
    info = data.build(con, base / "inputs", summer_days=SUMMER_DAYS)
    (base / "blocker").mkdir()
    (base / "blocker" / "sitecustomize.py").write_text(BLOCKER, encoding="utf-8")
    env = {**db_env(pg, "epl_predict", PREDICT_TEST_PASSWORD), "MODEL_INPUT_DIR": str(base / "inputs"),
           "PREDICT_WORK_DIR": str(base / "work"), "PYTHONPATH": str(base / "blocker")}
    yield {"pg": pg, "base": base, "info": info, "env": env}
    con.run(CLEAR)
    con.close()


@contextmanager
def lambda_env(gap):
    """핸들러 환경변수를 두고, 그동안 핸들러 로거의 ERROR 기록을 모은다."""
    keep = Keep()
    logger = logging.getLogger(pb.__name__)
    logger.addHandler(keep)
    try:
        with pytest.MonkeyPatch.context() as mp:
            for name, value in gap["env"].items():
                mp.setenv(name, value)
            mp.delenv("MODEL_SOURCE", raising=False)
            yield keep.records
    finally:
        logger.removeHandler(keep)


def load(gap, store):
    pg = gap["pg"]
    return loader.handler({"mode": "pending", "days": 2, "sources": list(SOURCES), "entryPoint": "manual"}, None,
                          store=store, connect=lambda: pg8000.native.Connection(**pg))


def query(gap, sql, **params):
    con = pg8000.native.Connection(**gap["pg"])
    try:
        return con.run(sql, **params)
    finally:
        con.close()


def saved(store):
    return sorted(k for s in SOURCES for k in storage.keys_of(store, s))


def at_of(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.fixture(scope="module")
def ok(gap):
    store = storage.LocalStorage(gap["base"] / "ok")
    with lambda_env(gap) as errors:
        result = pb.handler({"entryPoint": "schedule"}, None, store=store)
    return {"store": store, "result": result, "errors": list(errors)}


@pytest.fixture(scope="module")
def ok_loaded(gap, ok):
    return load(gap, ok["store"])


@pytest.fixture(scope="module")
def timed_out(gap, ok_loaded):
    """성공한 실행이 적재된 뒤, 같은 데이터에서 export만 시간 초과 (H1)."""
    store = storage.LocalStorage(gap["base"] / "timed-out")
    with lambda_env(gap) as errors:
        with pytest.raises(pb.ExportFailed) as raised:
            pb.handler({"entryPoint": "schedule"}, Shrinking(300, pb.STEP_MARGIN_SECONDS + EXPORT_SECONDS), store=store)
    return {"store": store, "error": raised.value, "errors": list(errors), "loaded": load(gap, store)}


def test_the_inputs_really_are_201_days_after_the_last_season(gap):
    step1 = model_ref.load_module("step1_adjusted_xg")
    hist = pd.read_csv(gap["base"] / "inputs" / pb.HISTORY, parse_dates=["date"])
    last = hist[hist.season == gap["info"]["season"] - 1].date.max().date()
    assert (datetime.now(timezone.utc).date() - last).days == GAP_DAYS > step1.NEW_STINT_GAP_DAYS


def test_201_days_after_the_last_season_the_export_succeeds_and_saves_all_four(gap, ok):
    result, store = ok["result"], ok["store"]
    assert result["status"] == "success" and set(result["keys"]) == set(SOURCES)
    assert saved(store) == sorted(result["keys"].values())
    assert ok["errors"] == []
    rows = rows_of(storage.load_raw_bytes(store, result["keys"]["model-predictions"]))
    assert len(rows) == result["predictions"] == gap["info"]["upcoming"] > 0
    for kind in KINDS:
        assert json.loads(storage.load_raw_bytes(store, result["keys"][f"model-{kind}"]))["asOf"] == result["at"]
    sim = json.loads(storage.load_raw_bytes(store, result["keys"]["model-simulation"]))
    trend = sim["titleTrend"]                                           # 0라운드 점이 예전에 멈추던 곳
    assert [t["afterRound"] for t in trend] == list(range(data.FINISHED_ROUNDS + 1))
    assert all(abs(sum(i["p"] for i in t["items"]) - 1) <= 0.003 for t in trend)
    assert set(result["durations"]) == {"predict", "export", "total"}
    assert list((gap["base"] / "work").iterdir()) == []


def test_the_loader_loads_all_four(gap, ok, ok_loaded):
    at, upcoming = at_of(ok["result"]["at"]), gap["info"]["upcoming"]
    assert (ok_loaded["loaded"], ok_loaded["success"], ok_loaded["failed"]) == (4, 4, 0)
    assert query(gap, "SELECT status, count(*) FROM collection_runs WHERE source = 'model-batch' GROUP BY 1") == [
        ["success", 4]]
    assert query(gap, "SELECT count(*), count(fixture_id) FROM prediction_history WHERE model_version = 'xg-poisson-v1' "
                      "AND predicted_at = :t", t=at) == [[upcoming, 0]]
    assert query(gap, "SELECT kind, generated_at FROM model_results ORDER BY kind") == [
        [k, at] for k in ("performance", "ratings", "simulation")]


def test_when_the_export_times_out_only_the_predictions_are_saved(gap, timed_out):
    [key] = saved(timed_out["store"])
    assert storage.source_of(key) == "model-predictions"
    lines = str(timed_out["error"]).splitlines()
    assert lines[0] == (f"export failed, saved the predictions only ({key}); ratings, simulation and performance "
                        "were not written")
    assert lines[1] == f"export: timed out after {EXPORT_SECONDS}s" and "stdout (last 20 lines):" in lines
    rows = rows_of(storage.load_raw_bytes(timed_out["store"], key))
    assert len(rows) == gap["info"]["upcoming"]
    # ERROR 한 줄 → epl-failed-runs(지표 필터 level = ERROR), 다시 던진 예외 → epl-lambda-errors(Lambda Errors)
    [record] = timed_out["errors"]
    assert record.getMessage().startswith("Predict batch failed (schedule): ExportFailed: export failed, saved the "
                                          "predictions only (raw/model-predictions/")
    assert list((gap["base"] / "work").iterdir()) == []


def test_the_loader_loads_those_predictions_and_keeps_the_earlier_results(gap, ok, timed_out):
    first = at_of(ok["result"]["at"])
    [key] = saved(timed_out["store"])
    second = storage.key_time(key)
    assert second > first
    assert (timed_out["loaded"]["loaded"], timed_out["loaded"]["success"], timed_out["loaded"]["failed"]) == (1, 1, 0)
    upcoming = gap["info"]["upcoming"]
    assert query(gap, "SELECT count(*), count(fixture_id) FROM prediction_history WHERE model_version = 'xg-poisson-v1' "
                      "AND predicted_at = :t", t=second) == [[upcoming, 0]]
    assert query(gap, "SELECT count(*) FROM predictions WHERE model_version = 'xg-poisson-v1' AND predicted_at = :t",
                 t=second) == [[upcoming]]
    assert query(gap, "SELECT kind, generated_at FROM model_results ORDER BY kind") == [
        [k, first] for k in ("performance", "ratings", "simulation")]               # 앞 실행의 결과 3종 그대로
