"""설정은 환경변수에서 읽는다. API 키(secret)만 환경변수가 없을 때 SECRET_ID의 Secrets Manager 비밀에서 읽는다(8-a).
값은 로그·예외 메시지에 넣지 않는다 (이름만 넣는다)."""

import json
import os
import unicodedata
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


# Secrets Manager 호출 하나의 대기 상한 (S3 클라이언트와 같은 값, common/storage.py). 최악 2 × (2 + 4) + 1 = 13초
SECRET_CONNECT_TIMEOUT = 2
SECRET_READ_TIMEOUT = 4
SECRET_MAX_ATTEMPTS = 2
SECRET_MAX_BACKOFF = 1  # 표준 재시도의 첫 대기 상한 (common/storage.S3_MAX_BACKOFF와 같은 근거)


def secret_worst_seconds():
    """Secrets Manager 호출 하나의 최악 시간 (storage.s3_worst_call_seconds와 같은 식): 2 × (2 + 4) + 1 = 13초.
    collect_news는 키를 처음 읽는 요청 전에 이만큼 더 남았는지 본다(7-1 리뷰 L5)."""
    return SECRET_MAX_ATTEMPTS * (SECRET_CONNECT_TIMEOUT + SECRET_READ_TIMEOUT) + (SECRET_MAX_ATTEMPTS - 1) * \
        SECRET_MAX_BACKOFF

# (SECRET_ID, {이름: 값}). Lambda 컨테이너가 살아 있는 동안 한 번만 읽는다. 실패는 담지 않는다(다음 호출이 다시 읽는다)
_secret_cache = None


def secrets_client():
    import boto3  # Lambda 런타임에 포함, 로컬은 requirements-dev.txt
    from botocore.config import Config

    return boto3.client("secretsmanager", config=Config(connect_timeout=SECRET_CONNECT_TIMEOUT,
                                                       read_timeout=SECRET_READ_TIMEOUT,
                                                       retries={"total_max_attempts": SECRET_MAX_ATTEMPTS,
                                                                "mode": "standard"}))


def _secret_values(secret_id):
    global _secret_cache
    if _secret_cache is not None and _secret_cache[0] == secret_id:
        return _secret_cache[1]
    try:
        response = secrets_client().get_secret_value(SecretId=secret_id)
    except Exception as e:  # noqa: BLE001 - botocore 오류 종류와 관계없이 이름과 오류 코드만 남긴다
        code = e.response.get("Error", {}).get("Code") if hasattr(e, "response") else type(e).__name__
        raise ConfigError(f"Could not read SECRET_ID {secret_id}: {code}") from None
    try:
        values = json.loads(response["SecretString"])
    except (KeyError, TypeError, ValueError):
        # JSONDecodeError는 본문 전체(.doc)를 들고 있다: 연결하지 않는다
        values = None
    if not isinstance(values, dict):
        raise ConfigError(f"SECRET_ID {secret_id} is not a JSON object of key/value pairs") from None
    _secret_cache = (secret_id, values)
    return values


def _check_secret_value(name, value, where):
    """키 값에 공백·제어 문자가 있으면 ConfigError (7-1 리뷰 M4). 지우지 않고 거부한다.
    그런 값을 요청 헤더에 넣으면 http.client가 값 전체가 든 ValueError('Invalid header value b'...\\n'')를 내고, 그 문장이
    Lambda 오류·로그에 남는다. 문장에는 설정 이름과 어디서 읽었는지만 넣는다(값·위치 없음)."""
    if any(c.isspace() or unicodedata.category(c) in ("Cc", "Cf") for c in value):
        raise ConfigError(f"{name} in {where} has spaces, line breaks or other control characters; "
                          f"paste the value again without them")
    return value


def secret(name):
    """API 키 같은 비밀값: 환경변수가 있으면 그것(로컬 run_local의 .env), 없고 SECRET_ID가 있으면 그 비밀(JSON)의 name.
    값에 공백·줄바꿈·제어 문자가 있으면 ConfigError다(_check_secret_value).
    오류에는 설정 이름·비밀 이름·AWS 오류 코드만 넣는다."""
    value = get(name)
    if value is not None:
        return _check_secret_value(name, value, "the environment")
    secret_id = get("SECRET_ID")
    if secret_id is None:
        raise ConfigError(f"Missing required setting: {name}")
    value = _secret_values(secret_id).get(name)
    if not isinstance(value, str) or value == "":
        raise ConfigError(f"Missing required setting: {name} (not in SECRET_ID {secret_id})")
    return _check_secret_value(name, value, f"SECRET_ID {secret_id}")


def bounded_int(name, default, low, high):
    """정수 설정. 비면 default, 정수가 아니거나 범위 밖이면 ConfigError (값은 넣지 않는다)."""
    value = get(name)
    if value is None:
        return default
    text = value.strip()
    # isdigit()만으로는 '²' 같은 숫자 문자도 통과해 int()에서 값이 든 ValueError가 난다
    if not (text.isascii() and text.isdigit()) or not low <= int(text) <= high:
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


def jdbc_tls_modes(url):
    """DB_URL이 backend(pgjdbc)에 시키는 TLS 모드들. pgjdbc SslMode.of와 같은 규칙이다: sslmode가 있으면 그 값들,
    없고 ssl이 참(대소문자 무시)이거나 값 없이 ssl만 있으면 verify-full. TLS를 말하지 않으면(ssl=false 포함) 빈 목록이고,
    그때 pgjdbc 기본값은 prefer(검증 없는 TLS 또는 평문)다."""
    if url is None or "?" not in url:
        return []
    params = parse_qsl(url.split("?", 1)[1], keep_blank_values=True)
    modes = [v for k, v in params if k == "sslmode"]
    if modes:
        return modes
    if any(k == "ssl" and (v == "" or v.lower() == "true") for k, v in params):
        return [SSLMODE_VERIFY_FULL]
    return []


def parse_jdbc_url(url):
    """jdbc:postgresql://host:port/db 형식(.env의 DB_URL)을 (host, port, db)로. 비어 있으면 로컬 기본값."""
    if url is None or url.strip() == "":
        return DEFAULT_DB_HOST, DEFAULT_DB_PORT, DEFAULT_DB_NAME
    text = url.strip()
    if text.startswith("jdbc:"):
        text = text[len("jdbc:"):]
    shape_error = ConfigError("DB_URL must look like jdbc:postgresql://host:port/database")
    try:
        # 포트 형식·범위가 틀리거나 여러 호스트(h1:5432,h2:5433)면 urllib이 값 일부가 든 ValueError를 낸다: 이름만 남긴다
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise shape_error from None
    if parts.scheme != "postgresql" or not parts.hostname:
        raise shape_error
    database = parts.path.lstrip("/") or DEFAULT_DB_NAME
    return parts.hostname, port or DEFAULT_DB_PORT, database


def db_sslmode():
    """DB_SSLMODE (비우면 disable). backend와 lambdas가 같은 DB_URL을 읽으므로 둘의 TLS가 어긋나지 않게 본다:
    - DB_URL이 TLS 모드를 말하면(sslmode=, ssl=true) DB_SSLMODE와 같아야 한다: lambdas만 조용히 평문으로 붙지 않게
    - DB_SSLMODE가 verify-full이면 DB_URL도 TLS를 말해야 한다: 말하지 않으면 backend(pgjdbc)는 검증 없는 prefer로 붙는다
    메시지에는 변수 이름만 넣는다."""
    mode = get("DB_SSLMODE", SSLMODE_DISABLE).strip()
    if mode not in SSLMODES:
        raise ConfigError(f"DB_SSLMODE must be one of {', '.join(SSLMODES)}")
    url_modes = jdbc_tls_modes(get("DB_URL"))
    if any(m != mode for m in url_modes):
        raise ConfigError("DB_URL asks for a TLS mode (sslmode= or ssl=true) that differs from DB_SSLMODE; "
                          "set DB_SSLMODE to the same mode")
    if mode == SSLMODE_VERIFY_FULL and not url_modes:
        raise ConfigError("DB_SSLMODE is verify-full but DB_URL has no sslmode; add sslmode=verify-full to DB_URL so "
                          "the backend verifies the server too")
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
