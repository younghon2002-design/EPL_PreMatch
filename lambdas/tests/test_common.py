import os
from datetime import datetime, timedelta, timezone

import pytest

import run_local
from common import config, storage
from common.config import ConfigError


# config

@pytest.mark.parametrize(("url", "expected"), [
    ("jdbc:postgresql://localhost:5432/epl", ("localhost", 5432, "epl")),
    ("jdbc:postgresql://db.example.internal:6543/prod?sslmode=require", ("db.example.internal", 6543, "prod")),
    ("jdbc:postgresql://host-only/epl", ("host-only", 5432, "epl")),
    ("postgresql://127.0.0.1:5432/x", ("127.0.0.1", 5432, "x")),
    ("", ("localhost", 5432, "epl")),
    (None, ("localhost", 5432, "epl")),
])
def test_parse_jdbc_url(url, expected):
    assert config.parse_jdbc_url(url) == expected


@pytest.mark.parametrize("url", ["jdbc:mysql://h:3306/db", "localhost:5432/epl", "jdbc:postgresql:///epl"])
def test_parse_jdbc_url_rejects_other_formats(url):
    with pytest.raises(ConfigError):
        config.parse_jdbc_url(url)


def test_db_settings_hides_password_and_names_missing_setting(monkeypatch):
    monkeypatch.setenv("DB_URL", "")
    monkeypatch.setenv("DB_USER", "u")
    monkeypatch.setenv("DB_PASSWORD", "s3cret-value")
    settings = config.db_settings()
    assert (settings.host, settings.port, settings.database) == ("localhost", 5432, "epl")
    assert "s3cret-value" not in repr(settings)
    monkeypatch.delenv("DB_PASSWORD")
    with pytest.raises(ConfigError, match="DB_PASSWORD"):
        config.db_settings()


# storage

def test_raw_key_uses_utc_date_and_minute():
    kst = timezone(timedelta(hours=9))
    # KST 11-08 08:05 = UTC 11-07 23:05
    assert storage.raw_key("football-data-matches", datetime(2026, 11, 8, 8, 5, tzinfo=kst)) == \
        "raw/football-data-matches/2026-11-07/2305.json"


@pytest.mark.parametrize("source", ["../etc", "Football", "a/b", "", "x--y"])
def test_invalid_source_names_are_rejected(source):
    with pytest.raises(storage.StorageError):
        storage.raw_key(source)


@pytest.mark.parametrize("key", ["raw/x/2026-11-07/2305.json/../../secret", "../raw/x/2026-11-07/2305.json",
                                 "raw/x/2026-11-07/2305.txt", "other/x/2026-11-07/2305.json"])
def test_load_rejects_keys_outside_the_rule(tmp_path, key):
    with pytest.raises(storage.StorageError):
        storage.load_raw(storage.LocalStorage(tmp_path), key)


def test_local_storage_round_trip_and_latest(tmp_path):
    st = storage.LocalStorage(tmp_path)
    utc = timezone.utc
    k1 = storage.save_raw(st, "src-a", {"n": 1}, datetime(2026, 11, 7, 23, 5, tzinfo=utc))
    k2 = storage.save_raw(st, "src-a", {"n": "두번째"}, datetime(2026, 11, 8, 0, 30, tzinfo=utc))
    storage.save_raw(st, "src-b", {"n": 3}, datetime(2026, 11, 9, 0, 0, tzinfo=utc))
    assert (tmp_path / k1).is_file()
    assert storage.latest_raw_key(st, "src-a") == k2
    assert storage.load_raw(st, k2) == {"n": "두번째"}
    assert storage.latest_raw_key(st, "src-none") is None
    # 날짜 폴더만 (collect_lineups가 S3 목록을 매번 전부 읽지 않게)
    assert storage.keys_of(st, "src-a", [datetime(2026, 11, 8).date()]) == [k2]
    assert storage.keys_of(st, "src-a", [datetime(2026, 11, d).date() for d in (8, 7, 6)]) == [k1, k2]


def test_same_source_in_same_minute_is_not_overwritten(tmp_path):
    # 3-1 확인 중 시즌 2026과 2025를 같은 분에 받아 2026 원본이 덮어써졌다. 이제는 두 번째 저장이 실패한다
    st = storage.LocalStorage(tmp_path)
    at = datetime(2026, 11, 8, 14, 25, 3, tzinfo=timezone.utc)
    key = storage.save_raw(st, "src-a", {"season": 2026}, at)
    with pytest.raises(storage.StorageError, match="already exists"):
        storage.save_raw(st, "src-a", {"season": 2025}, at.replace(second=50))
    assert storage.load_raw(st, key) == {"season": 2026}


def test_storage_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    assert storage.from_env().root == tmp_path
    monkeypatch.setenv("STORAGE", "s3")
    monkeypatch.delenv("S3_BUCKET", raising=False)
    with pytest.raises(ConfigError, match="S3_BUCKET"):
        storage.from_env()
    monkeypatch.setenv("STORAGE", "ftp")
    with pytest.raises(ConfigError):
        storage.from_env()


def test_default_local_dir_is_repo_data():
    assert storage.DEFAULT_LOCAL_DIR == run_local.REPO_ROOT / "data"


# run_local

def test_load_dotenv_does_not_override_existing(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nRUNLOCAL_A=one\nRUNLOCAL_B=\"two words\"\nRUNLOCAL_C=three\nnot a line\n",
                   encoding="utf-8")
    monkeypatch.setenv("RUNLOCAL_C", "kept")
    for name in ("RUNLOCAL_A", "RUNLOCAL_B"):
        monkeypatch.delenv(name, raising=False)
    try:
        assert run_local.load_dotenv(env) == 2
        assert os.environ["RUNLOCAL_A"] == "one"
        assert os.environ["RUNLOCAL_B"] == "two words"
        assert os.environ["RUNLOCAL_C"] == "kept"
    finally:
        # load_dotenv가 직접 넣은 값은 monkeypatch가 모르므로 직접 지운다
        for name in ("RUNLOCAL_A", "RUNLOCAL_B"):
            os.environ.pop(name, None)


def test_set_builds_event_without_json_quotes():
    assert run_local.parse_set(["source=fpl-bootstrap", "season=2026", "rounds=all", "rounds2=[3, 4]"]) == {
        "source": "fpl-bootstrap", "season": 2026, "rounds": "all", "rounds2": [3, 4]}
    with pytest.raises(SystemExit):
        run_local.parse_set(["no-equals"])
