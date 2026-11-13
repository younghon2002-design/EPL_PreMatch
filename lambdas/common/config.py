"""설정은 환경변수에서만 읽는다. 값은 로그·예외 메시지에 넣지 않는다 (이름만 넣는다)."""

import os
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

DEFAULT_DB_HOST = "localhost"
DEFAULT_DB_PORT = 5432
DEFAULT_DB_NAME = "epl"

# DB TLS (DB_SSLMODE). 이름은 libpq·JDBC의 sslmode와 같다. 검증 없는 TLS(require·verify-ca)는 두지 않는다:
# 암호화만 하고 서버를 확인하지 않으면 중간자를 막지 못한다
SSLMODE_DISABLE = "disable"
SSLMODE_VERIFY_FULL = "verify-full"
SSLMODES = (SSLMODE_DISABLE, SSLMODE_VERIFY_FULL)
# 시간 제한(초): (기본값, 최소, 최대)
DB_CONNECT_TIMEOUT = (10, 1, 60)
DB_STATEMENT_TIMEOUT = (60, 1, 600)
# 트랜잭션 안에서 아무 문장도 오지 않으면 서버가 세션을 끝내는 시간(초, 환경변수 없음). 적재의 문장 사이 공백은 파이썬 매핑
# 계산뿐이라 1초 안팎이다. 클라이언트가 죽으면(Lambda 강제 종료·네트워크 끊김) 30초 안에 잠금이 풀려 다음 적재가 막히지 않는다
IDLE_IN_TRANSACTION_SECONDS = 30


class ConfigError(Exception):
    pass


def get(name, default=None):
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def require(name):
    value = get(name)
    if value is None:
        raise ConfigError(f"Missing required setting: {name}")
    return value


def bounded_int(name, default, low, high):
    """정수 설정. 비면 default, 정수가 아니거나 범위 밖이면 ConfigError (값은 넣지 않는다)."""
    value = get(name)
    if value is None:
        return default
    text = value.strip()
    if not text.isdigit() or not low <= int(text) <= high:
        raise ConfigError(f"{name} must be an integer {low}..{high}")
    return int(text)


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)
    sslmode: str = SSLMODE_DISABLE
    sslrootcert: str | None = None
    connect_timeout: int = DB_CONNECT_TIMEOUT[0]
    statement_timeout: int = DB_STATEMENT_TIMEOUT[0]
    idle_in_transaction_timeout: int = IDLE_IN_TRANSACTION_SECONDS  # 테스트만 바꾼다


def jdbc_sslmodes(url):
    """DB_URL 쿼리의 sslmode 값들 (backend JDBC용으로 넣었을 수 있다). 없으면 빈 목록."""
    if url is None or "?" not in url:
        return []
    return [v for k, v in parse_qsl(url.split("?", 1)[1], keep_blank_values=True) if k == "sslmode"]


def parse_jdbc_url(url):
    """jdbc:postgresql://host:port/db 형식(.env의 DB_URL)을 (host, port, db)로. 비어 있으면 로컬 기본값."""
    if url is None or url.strip() == "":
        return DEFAULT_DB_HOST, DEFAULT_DB_PORT, DEFAULT_DB_NAME
    text = url.strip()
    if text.startswith("jdbc:"):
        text = text[len("jdbc:"):]
    parts = urlsplit(text)
    if parts.scheme != "postgresql" or not parts.hostname:
        raise ConfigError("DB_URL must look like jdbc:postgresql://host:port/database")
    database = parts.path.lstrip("/") or DEFAULT_DB_NAME
    return parts.hostname, parts.port or DEFAULT_DB_PORT, database


def db_sslmode():
    """DB_SSLMODE (비우면 disable). DB_URL에 sslmode가 있으면 같아야 한다: backend용으로 DB_URL에 verify-full을 넣고
    DB_SSLMODE를 빠뜨리면 lambdas만 조용히 평문으로 붙는 일을 막는다."""
    mode = get("DB_SSLMODE", SSLMODE_DISABLE).strip()
    if mode not in SSLMODES:
        raise ConfigError(f"DB_SSLMODE must be one of {', '.join(SSLMODES)}")
    if any(m != mode for m in jdbc_sslmodes(get("DB_URL"))):
        raise ConfigError("DB_URL has an sslmode that differs from DB_SSLMODE; set DB_SSLMODE to the same mode")
    return mode


def db_settings():
    host, port, database = parse_jdbc_url(get("DB_URL"))
    sslmode = db_sslmode()
    sslrootcert = get("DB_SSLROOTCERT")
    if sslrootcert is not None and sslmode == SSLMODE_DISABLE:
        # CA를 줬는데 TLS가 꺼져 있으면 의도와 달리 평문이다
        raise ConfigError("DB_SSLROOTCERT is set but DB_SSLMODE is disable; set DB_SSLMODE=verify-full")
    return DbSettings(host, port, database, require("DB_USER"), require("DB_PASSWORD"), sslmode=sslmode,
                      sslrootcert=sslrootcert,
                      connect_timeout=bounded_int("DB_CONNECT_TIMEOUT_SECONDS", *DB_CONNECT_TIMEOUT),
                      statement_timeout=bounded_int("DB_STATEMENT_TIMEOUT_SECONDS", *DB_STATEMENT_TIMEOUT))
