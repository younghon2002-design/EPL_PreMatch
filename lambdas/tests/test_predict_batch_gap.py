"""H1 보험(9-b 리뷰): 12-11 상황에서 예측 배치는 예측 CSV만 저장하고 실패로 끝나며, 적재는 그 CSV를 success로 넣는다.

팀원 export_outputs는 시즌 우승 확률 추이의 0라운드 상태를 만들 때 남은 모든 짝을 오늘 날짜에 둔다. 오늘이 지난 시즌
마지막 경기에서 200일(step1 NEW_STINT_GAP_DAYS)을 넘으면 모든 팀이 '새 구간'이 되어 check_stints가 멈춘다(실제 데이터에서는
25/26 마지막 경기 2026-05-24 + 201일 = 2026-12-11부터, runbook 1-g '알려진 위험').
합성 데이터(predict_batch_data.py)의 여름 휴식을 105일로 두면 그 간격이 201일이다. 이번 시즌 첫 경기의 간격도 105일이라
predict 단계는 그대로 된다. 실제 팀원 CLI를 Testcontainers PostgreSQL과 읽기 전용 사용자 epl_predict로 돌린다.
"""

import logging

import pg8000.native
import pytest

import predict_batch_data as data
from common import storage
from conftest import PREDICT_ROLE_SQL, PREDICT_TEST_PASSWORD, run_sql_file
from load_to_rds import handler as loader
from predict_batch import handler as pb
from test_predict_batch import BLOCKER, CLEAR, SOURCES, db_env, rows_of

GAP_DAYS = 201
SUMMER_DAYS = GAP_DAYS - (7 * data.FINISHED_ROUNDS - 2)            # 0라운드 간격 = 96일 + 여름 휴식 (모듈 설명)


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
    store = storage.LocalStorage(base / "store")
    keep = Keep()
    logging.getLogger(pb.__name__).addHandler(keep)
    try:
        with pytest.MonkeyPatch.context() as mp:
            for name, value in {**db_env(pg, "epl_predict", PREDICT_TEST_PASSWORD),
                                "MODEL_INPUT_DIR": str(base / "inputs"), "PREDICT_WORK_DIR": str(base / "work"),
                                "PYTHONPATH": str(base / "blocker")}.items():
                mp.setenv(name, value)
            mp.delenv("MODEL_SOURCE", raising=False)
            with pytest.raises(pb.ExportFailed) as raised:
                pb.handler({"entryPoint": "schedule"}, None, store=store)
    finally:
        logging.getLogger(pb.__name__).removeHandler(keep)
    yield {"pg": pg, "base": base, "info": info, "store": store, "error": raised.value, "logged": keep.records}
    con.run(CLEAR)
    con.close()


def saved(gap):
    return sorted(k for s in SOURCES for k in storage.keys_of(gap["store"], s))


def test_the_export_stops_at_check_stints_and_only_the_predictions_are_saved(gap):
    [key] = saved(gap)
    assert storage.source_of(key) == "model-predictions"
    lines = str(gap["error"]).splitlines()
    assert lines[0] == (f"export failed, saved the predictions only ({key}); ratings, simulation and performance "
                        "were not written")
    assert lines[1] == "export failed (exit 1):"
    assert any("in check_stints" in line for line in lines) and any("in state" in line for line in lines)
    assert lines[-1].startswith("AssertionError: ")                    # 원인 문장(팀원 check_stints)이 마지막 줄
    rows = rows_of(storage.load_raw_bytes(gap["store"], key))
    assert len(rows) == gap["info"]["upcoming"] > 0
    assert list((gap["base"] / "work").iterdir()) == []


def test_one_error_line_and_the_exception_raise_both_alarms(gap):
    # ERROR 한 줄 → epl-failed-runs(지표 필터 level = ERROR), 다시 던진 예외 → epl-lambda-errors(Lambda Errors)
    [record] = gap["logged"]
    assert record.levelno == logging.ERROR
    assert record.getMessage().startswith("Predict batch failed (schedule): ExportFailed: export failed, saved the "
                                          "predictions only (raw/model-predictions/")


def test_the_loader_loads_the_saved_predictions(gap):
    pg = gap["pg"]
    result = loader.handler({"mode": "pending", "days": 2, "sources": list(SOURCES), "entryPoint": "manual"}, None,
                            store=gap["store"], connect=lambda: pg8000.native.Connection(**pg))
    assert (result["loaded"], result["success"], result["failed"]) == (1, 1, 0)
    con = pg8000.native.Connection(**pg)
    try:
        assert con.run("SELECT source, status FROM collection_runs") == [["model-batch", "success"]]
        upcoming = gap["info"]["upcoming"]
        assert con.run("SELECT count(*), count(fixture_id) FROM prediction_history "
                       "WHERE model_version = 'xg-poisson-v1'") == [[upcoming, 0]]
        assert con.run("SELECT count(*) FROM predictions WHERE model_version = 'xg-poisson-v1'") == [[upcoming]]
        assert con.run("SELECT count(*) FROM model_results") == [[0]]
    finally:
        con.close()
