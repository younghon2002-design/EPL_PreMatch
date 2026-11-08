"""PostgreSQL 연결 (pg8000 native). native 연결은 문장마다 자동 커밋이고, transaction()으로 묶을 때만 한 트랜잭션이 된다."""

from contextlib import contextmanager

import pg8000.native

from common import config

CONNECT_TIMEOUT_SECONDS = 10


def connect(settings=None):
    s = settings or config.db_settings()
    return pg8000.native.Connection(user=s.user, password=s.password, host=s.host, port=s.port, database=s.database,
                                    timeout=CONNECT_TIMEOUT_SECONDS)


@contextmanager
def transaction(con):
    con.run("START TRANSACTION")
    try:
        yield con
    except BaseException:
        con.run("ROLLBACK")
        raise
    con.run("COMMIT")
