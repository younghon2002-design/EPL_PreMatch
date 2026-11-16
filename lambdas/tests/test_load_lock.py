"""적재 잠금: 모든 적재가 트랜잭션 안에서 같은 advisory 잠금(LOAD_LOCK_ID)을 잡아 한 번에 하나만 쓴다.

Lambda 예약 동시성 1은 Lambda끼리만 막는다. run_local·psql처럼 Lambda 밖에서 같은 DB에 적재해도 겹치지 않게 DB가 막는다.
"""

import threading
import time
from datetime import datetime, timezone

import pytest

from common import storage
from conftest import fixture_json
from load_to_rds import handler as loader

AT = datetime(2026, 11, 21, 17, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 11, 21, 18, 0, tzinfo=timezone.utc)


def waiting_for_the_lock(query):
    return query("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")[0][0]


@pytest.mark.parametrize("event", [{"source": "football-data-matches"}, {"mode": "pending"}],
                         ids=["one-source", "pending"])
def test_a_load_waits_while_another_holds_the_load_lock(store, connect, query, event):
    storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"), AT)
    holder = connect()
    holder.run("START TRANSACTION")
    holder.run("SELECT pg_advisory_xact_lock(:id)", id=loader.LOAD_LOCK_ID)
    outcome = {}

    def load():
        try:
            outcome["result"] = loader.handler(event, None, store=store, connect=connect, now=NOW)
        except Exception as e:  # noqa: BLE001 - 스레드 밖에서 확인한다
            outcome["error"] = e

    thread = threading.Thread(target=load)
    try:
        thread.start()
        deadline = time.monotonic() + 20
        while waiting_for_the_lock(query) == 0 and time.monotonic() < deadline:
            time.sleep(0.1)
        assert waiting_for_the_lock(query) == 1
        assert thread.is_alive()
        # 잠금을 기다리는 동안 아직 아무 행도 쓰지 않았다(쓰기 전에 잠금을 잡는다)
        assert query("SELECT count(*) FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                     "WHERE c.relname = 'matches' AND l.mode = 'RowExclusiveLock'")[0][0] == 0
    finally:
        holder.run("COMMIT")
        holder.close()
        thread.join(30)

    assert "error" not in outcome, outcome.get("error")
    assert outcome["result"]["status"] == "success"
    assert query("SELECT count(*) FROM matches")[0][0] == 6
    assert waiting_for_the_lock(query) == 0



def test_the_lock_is_released_at_commit_while_the_connection_stays_open(store, connect):
    # 세션 잠금이면 Lambda가 죽었을 때 연결이 끊길 때까지 남는다. 트랜잭션 잠금은 커밋하면 바로 풀린다
    key = storage.save_raw(store, "football-data-matches", fixture_json("matches_2026.json"), AT)
    con, other = connect(), connect()
    try:
        assert loader.load_key(con, store, "football-data-matches", key)["status"] == "success"
        assert other.run("SELECT pg_try_advisory_xact_lock(:id)", id=loader.LOAD_LOCK_ID) == [[True]]
    finally:
        con.close()
        other.close()
