"""load-to-rds가 적재 도중 실패할 때: 원래 오류를 먼저 남기고, ROLLBACK·실행 기록·닫기 실패가 그것을 가리지 않는다.
네트워크가 끊긴 연결은 리뷰 검토자의 재현(TCP는 붙어 있는데 아무것도 전달하지 않는 프록시)을 옮겼다."""

import logging
import socket
import threading
import time

import pg8000.native
import pytest

from common import db
from common.config import DbSettings
from load_to_rds import handler as loader

KEY = "raw/football-data-matches/2026-11-21/1400.json"
EVENT = {"source": "football-data-matches", "key": KEY}


def fake_loader(monkeypatch, upsert):
    monkeypatch.setitem(loader.LOADERS, "football-data-matches",
                        loader.Loader("collect-football-data", parse=lambda raw: [], upsert=upsert,
                                      read=lambda store, key: {}))


# DB 없이: 기록·롤백·닫기가 모두 실패하는 연결

class BrokenAfterUpsert:
    """스키마 확인과 실행 시작은 되고, 그 뒤 ROLLBACK·실패 기록·닫기는 모두 실패하는 연결."""

    def __init__(self):
        self.sql = []

    def run(self, sql, **params):
        self.sql.append(sql.split()[0])
        if sql.startswith("SELECT version FROM flyway_schema_history"):
            return [[str(loader.REQUIRED_SCHEMA_VERSION)]]
        if sql.startswith("INSERT INTO collection_runs"):
            return [[1]]
        if sql.startswith("START TRANSACTION"):
            return []
        if sql.startswith("SELECT pg_advisory_xact_lock"):  # 적재 잠금 (handler.LOAD_LOCK_ID)
            return [[""]]
        raise OSError("cannot read from timed out object")

    def close(self):
        raise OSError("cannot write to closed socket")


def test_original_error_survives_failed_rollback_record_and_close(monkeypatch, caplog):
    def upsert(con, rows):
        raise TimeoutError("timed out")

    fake_loader(monkeypatch, upsert)
    con = BrokenAfterUpsert()
    with caplog.at_level(logging.WARNING), pytest.raises(TimeoutError):
        loader.handler(EVENT, None, store=object(), connect=lambda: con)
    # 잠금을 잡고, 롤백과 실패 기록을 시도했다
    assert con.sql == ["SELECT", "INSERT", "START", "SELECT", "ROLLBACK", "UPDATE"]
    messages = [(r.levelname, r.getMessage()) for r in caplog.records]
    assert messages[0][0] == "ERROR" and "TimeoutError: timed out" in messages[0][1]  # 원래 오류가 ROLLBACK보다 먼저
    assert any(level == "ERROR" and "Load failed" in m and "TimeoutError" in m for level, m in messages)
    assert any("ROLLBACK failed after TimeoutError" in m for _, m in messages)
    assert any("Could not record run 1 as failed" in m for _, m in messages)
    assert any("Could not close the DB connection" in m for _, m in messages)


def test_failed_rollback_does_not_replace_the_original_error():
    con = BrokenAfterUpsert()
    with pytest.raises(ValueError, match="original"):
        with db.transaction(con):
            raise ValueError("original")


# 실제 PostgreSQL: 네트워크가 끊긴 연결

class FreezableProxy:
    """TCP 연결은 유지하고, frozen이면 어느 쪽으로도 아무것도 전달하지 않는다(케이블이 뽑힌 것처럼)."""

    def __init__(self, target):
        self.target = target
        self.frozen = threading.Event()
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(5)
        self.port = self.server.getsockname()[1]
        self.conns = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            upstream = socket.create_connection(self.target)
            self.conns += [client, upstream]
            for a, b in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pump, args=(a, b), daemon=True).start()

    def _pump(self, src, dst):
        while True:
            try:
                data = src.recv(65536)
            except OSError:
                return
            if not data:
                return
            while self.frozen.is_set():
                time.sleep(0.05)
            try:
                dst.sendall(data)
            except OSError:
                return

    def close(self):
        self.server.close()
        for c in self.conns:
            c.close()


@pytest.fixture
def proxy(pg):
    p = FreezableProxy((pg["host"], pg["port"]))
    yield p
    p.close()


def through(proxy, pg, **changes):
    return DbSettings("127.0.0.1", proxy.port, pg["database"], pg["user"], pg["password"], connect_timeout=2,
                      statement_timeout=1, **changes)


def test_network_cut_mid_load_raises_the_original_timeout_and_logs_it_first(pg, connect, proxy, monkeypatch,
                                                                            caplog):
    # 리뷰 재현: 예전에는 ROLLBACK·실행 기록의 OSError가 원래 TimeoutError를 가렸고 log.error는 남지 않았다
    def upsert(con, rows):
        proxy.frozen.set()
        con.run("SELECT 1")

    fake_loader(monkeypatch, upsert)
    started = time.monotonic()
    with caplog.at_level(logging.WARNING), pytest.raises(TimeoutError):
        loader.handler(EVENT, None, store=object(), connect=lambda: db.connect(through(proxy, pg)))
    assert time.monotonic() - started < db.socket_timeout(through(proxy, pg)) + 5  # 소켓 대기(1 + 10초)에서 끝난다
    errors = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert errors and all("TimeoutError" in e for e in errors) and any("Load failed" in e for e in errors)
    con = connect()
    try:
        # 끊긴 연결로는 실패를 기록할 수 없어 running으로 남는다 (README 'collection_runs에 남지 않는 실패')
        assert con.run("SELECT status FROM collection_runs ORDER BY run_id DESC LIMIT 1") == [["running"]]
    finally:
        con.close()


def test_server_ends_the_transaction_of_a_dead_client_and_releases_its_locks(pg, connect, proxy, monkeypatch):
    # 리뷰 재현: 예전에는 죽은 클라이언트의 세션이 'idle in transaction'으로 남아 다음 쓰기가 statement_timeout까지 막혔다
    locked = []

    def upsert(con, rows):
        locked.append(con.run("SELECT team_id FROM teams ORDER BY team_id LIMIT 1 FOR UPDATE")[0][0])
        proxy.frozen.set()
        con.run("SELECT 1")

    fake_loader(monkeypatch, upsert)
    with pytest.raises(TimeoutError):
        loader.handler(EVENT, None, store=object(),
                       connect=lambda: db.connect(through(proxy, pg, idle_in_transaction_timeout=1)))
    other = connect()
    try:
        other.run("SET statement_timeout = 3000")
        started = time.monotonic()
        other.run("UPDATE teams SET name = name WHERE team_id = :t", t=locked[0])  # 잠금이 풀려 있다
        assert time.monotonic() - started < 1
    finally:
        other.close()


def test_connection_sets_the_idle_in_transaction_timeout(pg):
    con = db.connect(DbSettings(pg["host"], pg["port"], pg["database"], pg["user"], pg["password"]))
    try:
        assert con.run("SHOW idle_in_transaction_session_timeout") == [["30s"]]
    finally:
        con.close()


def test_idle_transaction_is_ended_by_the_server(pg):
    con = db.connect(DbSettings(pg["host"], pg["port"], pg["database"], pg["user"], pg["password"],
                                idle_in_transaction_timeout=1))
    try:
        con.run("START TRANSACTION")
        time.sleep(1.5)
        # 서버가 세션을 끝냈다 (pg8000 오류 또는 Windows에서는 ConnectionAbortedError)
        with pytest.raises((pg8000.native.DatabaseError, pg8000.native.InterfaceError, OSError)):
            con.run("SELECT 1")
    finally:
        db.close_quietly(con)
