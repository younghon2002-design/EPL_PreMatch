"""설정은 환경변수에서만 읽는다. 값은 로그·예외 메시지에 넣지 않는다 (이름만 넣는다)."""

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEFAULT_DB_HOST = "localhost"
DEFAULT_DB_PORT = 5432
DEFAULT_DB_NAME = "epl"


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


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)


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


def db_settings():
    host, port, database = parse_jdbc_url(get("DB_URL"))
    return DbSettings(host, port, database, require("DB_USER"), require("DB_PASSWORD"))
