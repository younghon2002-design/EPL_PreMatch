"""PostgreSQL 연결 (pg8000 native). native 연결은 문장마다 자동 커밋이고, transaction()으로 묶을 때만 한 트랜잭션이 된다.

TLS (DB_SSLMODE): disable(기본)이면 평문, verify-full이면 서버 인증서(DB_SSLROOTCERT의 CA, 비우면 시스템 신뢰 저장소)와
호스트 이름까지 확인하고 TLS 1.2 이상만 쓴다. 서버가 TLS를 거절하면 평문으로 내려가지 않고 실패한다.
pg8000 기본값(ssl_context=None)은 서버가 되면 검증 없이 TLS, 안 되면 평문이라 쓰지 않는다.

시간 제한 (pg8000 공개 API만 쓴다):
  - 접속: TCP 접속만 DB_CONNECT_TIMEOUT_SECONDS. 소켓을 직접 만들어 pg8000에 넘긴다
  - SQL: 서버 statement_timeout = DB_STATEMENT_TIMEOUT_SECONDS (시작 파라미터로 넘긴다, 문장 하나마다)
  - 소켓 대기: statement_timeout + SOCKET_MARGIN_SECONDS. 서버가 먼저 끊고, 이것은 네트워크가 죽었을 때의 안전장치다
  - 트랜잭션 안 대기: 서버 idle_in_transaction_session_timeout = config.IDLE_IN_TRANSACTION_SECONDS(30초). 클라이언트가
    트랜잭션 도중 죽으면 서버가 그 세션을 끝내 잠금을 푼다
  TLS 핸드셰이크와 인증은 TCP 접속 뒤라 접속 제한 밖이고 소켓 대기 시간 안에서 끝난다 (README '시간 제한')
"""

import logging
import socket
import ssl
from contextlib import contextmanager
from pathlib import Path

import pg8000.native

from common import config

log = logging.getLogger(__name__)

SOCKET_MARGIN_SECONDS = 10


def ssl_context(settings):
    """pg8000의 ssl_context 값. disable이면 False(평문, TLS를 시도하지 않음)."""
    if settings.sslmode == config.SSLMODE_DISABLE:
        return False
    cafile = settings.sslrootcert
    if cafile is not None and not Path(cafile).is_file():
        # 경로는 비밀이 아니다. 어느 파일을 찾았는지 남겨야 고칠 수 있다
        raise config.ConfigError(f"DB_SSLROOTCERT file not found: {cafile}")
    # 기본 컨텍스트가 인증서 확인(CERT_REQUIRED)·호스트 이름 확인·TLS 1.2 이상을 이미 켠다 (Python 3.10+).
    # 다른 컨텍스트로 바꾸면 tests/test_db_tls.py의 컨텍스트 성질 테스트가 잡는다
    return ssl.create_default_context(cafile=cafile)


def socket_timeout(settings):
    return settings.statement_timeout + SOCKET_MARGIN_SECONDS


def open_socket(settings, create_connection=socket.create_connection):
    """TCP 접속만 connect_timeout으로 제한하고, 붙은 뒤에는 소켓 대기를 statement_timeout + 여유로 바꾼다."""
    where = f"{settings.host}:{settings.port}"
    try:
        sock = create_connection((settings.host, settings.port), settings.connect_timeout)
    except TimeoutError as e:
        # create_connection은 주소마다 따로 기다린다(이름이 주소 여럿으로 풀리면 그만큼 길어진다). DNS 조회는 제한 밖이다
        raise pg8000.native.InterfaceError(
            f"TCP connect to {where} timed out after {settings.connect_timeout}s per address "
            f"(DB_CONNECT_TIMEOUT_SECONDS)") from e
    except socket.gaierror as e:
        raise pg8000.native.InterfaceError(f"Can't resolve DB host {settings.host} (DB_URL): {e.strerror}") from e
    except ConnectionRefusedError as e:
        raise pg8000.native.InterfaceError(f"Connection to {where} refused (DB_URL): nothing listens there") from e
    except OSError as e:
        raise pg8000.native.InterfaceError(f"Can't connect to {where}: {type(e).__name__}: {e.strerror or e}") from e
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    sock.settimeout(socket_timeout(settings))
    return sock


def connect(settings=None, *, open_sock=open_socket):
    s = settings or config.db_settings()
    context = ssl_context(s)  # CA 파일 확인을 접속 전에
    sock = open_sock(s)
    try:
        return pg8000.native.Connection(user=s.user, password=s.password, host=s.host, port=s.port,
                                        database=s.database, ssl_context=context, sock=sock,
                                        startup_params={"statement_timeout": str(s.statement_timeout * 1000),
                                                        "idle_in_transaction_session_timeout":
                                                            str(s.idle_in_transaction_timeout * 1000)})
    except BaseException:
        sock.close()
        raise


def close_quietly(con):
    """연결을 닫는다. 끊긴 연결이라 닫기도 실패하면 경고만 남긴다(원래 오류나 결과를 가리지 않게)."""
    try:
        con.close()
    except Exception as e:  # noqa: BLE001 - 닫기 실패는 결과를 바꾸지 않는다
        log.warning("Could not close the DB connection: %s: %s", type(e).__name__, e)


@contextmanager
def transaction(con):
    con.run("START TRANSACTION")
    try:
        yield con
    except BaseException as error:
        # 원래 오류를 먼저 남긴다: 연결이 끊겼으면 아래 ROLLBACK도 실패해 원인이 묻히기 쉽다
        log.error("Transaction failed, rolling back: %s: %s", type(error).__name__, error)
        try:
            con.run("ROLLBACK")
        except Exception as rollback_error:  # noqa: BLE001
            # 끊긴 연결이면 ROLLBACK도 실패한다. 서버는 연결이 끊기거나 idle_in_transaction 시간이 지나면 스스로 롤백한다.
            # 이 실패가 원래 오류를 가리지 않게 경고만 남기고 원래 오류를 다시 던진다
            log.warning("ROLLBACK failed after %s: %s: %s", type(error).__name__, type(rollback_error).__name__,
                        rollback_error)
        raise
    con.run("COMMIT")
