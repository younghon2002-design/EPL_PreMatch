import os
from datetime import datetime, timedelta, timezone

import pytest

import run_local
from common import config, http, storage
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


@pytest.mark.parametrize("url", ["jdbc:postgresql://h:99999/epl", "jdbc:postgresql://h1:5432,h2:5433/epl",
                                 "jdbc:postgresql://h:pw-SECRET/epl", "jdbc:postgresql://[::1/epl"])
def test_bad_port_or_host_in_db_url_is_a_config_error_without_the_value(url):
    # 예전에는 urllib의 ValueError에 값 일부('pw-SECRET', '5432,h2:5433')가 그대로 나왔다
    with pytest.raises(ConfigError) as raised:
        config.parse_jdbc_url(url)
    assert str(raised.value) == "DB_URL must look like jdbc:postgresql://host:port/database"


def test_non_ascii_digits_in_a_timeout_are_a_config_error(monkeypatch):
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", "²")  # isdigit()은 참이지만 int()는 못 읽는다
    with pytest.raises(ConfigError, match="DB_CONNECT_TIMEOUT_SECONDS") as raised:
        config.bounded_int("DB_CONNECT_TIMEOUT_SECONDS", *config.DB_CONNECT_TIMEOUT)
    assert "²" not in str(raised.value)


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


DB_TLS_ENV = ("DB_URL", "DB_SSLMODE", "DB_SSLROOTCERT", "DB_CONNECT_TIMEOUT_SECONDS", "DB_STATEMENT_TIMEOUT_SECONDS")


@pytest.fixture
def db_env(monkeypatch):
    for name in DB_TLS_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_USER", "u")
    monkeypatch.setenv("DB_PASSWORD", "s3cret-value")
    return monkeypatch


def test_db_tls_and_timeouts_default_to_today(db_env):
    s = config.db_settings()
    assert (s.sslmode, s.sslrootcert, s.connect_timeout, s.statement_timeout) == ("disable", None, 10, 60)


def test_db_settings_read_tls_and_timeouts(db_env):
    db_env.setenv("DB_URL", "jdbc:postgresql://h:5432/epl?sslmode=verify-full")
    db_env.setenv("DB_SSLMODE", "verify-full")
    db_env.setenv("DB_SSLROOTCERT", "/var/task/certs/global-bundle.pem")
    db_env.setenv("DB_CONNECT_TIMEOUT_SECONDS", "5")
    db_env.setenv("DB_STATEMENT_TIMEOUT_SECONDS", "120")
    s = config.db_settings()
    assert (s.sslmode, s.sslrootcert, s.connect_timeout, s.statement_timeout) == (
        "verify-full", "/var/task/certs/global-bundle.pem", 5, 120)


@pytest.mark.parametrize("mode", ["require", "verify-ca", "prefer", "VERIFY-FULL", "on"])
def test_only_disable_or_verify_full(db_env, mode):
    db_env.setenv("DB_SSLMODE", mode)
    with pytest.raises(ConfigError, match="DB_SSLMODE"):
        config.db_settings()


@pytest.mark.parametrize(("name", "value"), [
    ("DB_CONNECT_TIMEOUT_SECONDS", "0"), ("DB_CONNECT_TIMEOUT_SECONDS", "61"), ("DB_CONNECT_TIMEOUT_SECONDS", "1.5"),
    ("DB_STATEMENT_TIMEOUT_SECONDS", "0"), ("DB_STATEMENT_TIMEOUT_SECONDS", "601"),
    ("DB_STATEMENT_TIMEOUT_SECONDS", "-5"), ("DB_STATEMENT_TIMEOUT_SECONDS", "ten"),
])
def test_timeouts_must_be_in_range(db_env, name, value):
    db_env.setenv(name, value)
    with pytest.raises(ConfigError, match=name):
        config.db_settings()


def test_ca_without_tls_is_a_mistake(db_env):
    db_env.setenv("DB_SSLROOTCERT", "/certs/ca.pem")
    with pytest.raises(ConfigError, match="DB_SSLROOTCERT"):
        config.db_settings()


@pytest.mark.parametrize("url_mode", ["verify-full", "require", "disable"])
def test_sslmode_in_db_url_must_match_db_sslmode(db_env, url_mode):
    # backend용으로 DB_URL에 sslmode를 넣고 DB_SSLMODE를 빠뜨리면 lambdas만 평문이 된다
    db_env.setenv("DB_URL", f"jdbc:postgresql://secret-host.internal:5432/epl?sslmode={url_mode}")
    db_env.setenv("DB_SSLMODE", "verify-full" if url_mode == "disable" else "disable")
    with pytest.raises(ConfigError) as raised:
        config.db_settings()
    message = str(raised.value)
    assert "DB_URL" in message and "DB_SSLMODE" in message
    assert "secret-host" not in message and url_mode not in message.replace("DB_SSLMODE", "")
    assert "s3cret-value" not in message


def test_sslmode_unset_but_db_url_wants_tls_fails(db_env):
    db_env.setenv("DB_URL", "jdbc:postgresql://h:5432/epl?sslmode=verify-full")
    with pytest.raises(ConfigError, match="DB_SSLMODE"):
        config.db_settings()


@pytest.mark.parametrize(("url", "mode"), [
    ("jdbc:postgresql://h:5432/epl?sslmode=verify-full&sslrootcert=/c.pem", "verify-full"),
    ("jdbc:postgresql://h:5432/epl?sslmode=disable", "disable"),
    ("jdbc:postgresql://h:5432/epl?ApplicationName=backend", "disable"),
    ("jdbc:postgresql://h:5432/epl", "disable"),
])
def test_matching_or_absent_sslmode_in_db_url_is_fine(db_env, url, mode):
    db_env.setenv("DB_URL", url)
    if mode != "disable":
        db_env.setenv("DB_SSLMODE", mode)
    assert config.db_settings().sslmode == mode


def test_jdbc_tls_modes_follow_pgjdbc():
    assert config.jdbc_tls_modes("jdbc:postgresql://h/epl?a=1&sslmode=require&sslmode=disable") == ["require", "disable"]
    # sslmode가 없으면 ssl=true(대소문자 무시)나 값 없는 ssl은 verify-full이다 (pgjdbc SslMode.of)
    for query in ("ssl=true", "ssl=TRUE", "ssl", "ssl=", "a=1&ssl"):
        assert config.jdbc_tls_modes(f"jdbc:postgresql://h/epl?{query}") == ["verify-full"], query
    assert config.jdbc_tls_modes("jdbc:postgresql://h/epl?ssl=true&sslmode=disable") == ["disable"]  # sslmode가 이긴다
    assert config.jdbc_tls_modes("jdbc:postgresql://h/epl?ssl=false") == []
    assert config.jdbc_tls_modes("jdbc:postgresql://h/epl") == []
    assert config.jdbc_tls_modes(None) == []


@pytest.mark.parametrize("query", ["ssl=true", "ssl", "ssl=True"])
def test_ssl_true_in_db_url_needs_db_sslmode_verify_full(db_env, query):
    # pgjdbc는 ssl=true를 verify-full로 본다: DB_SSLMODE를 빠뜨리면 lambdas만 평문이 된다
    db_env.setenv("DB_URL", f"jdbc:postgresql://secret-host.internal:5432/epl?{query}")
    with pytest.raises(ConfigError) as raised:
        config.db_settings()
    assert "DB_SSLMODE" in str(raised.value) and "secret-host" not in str(raised.value)
    db_env.setenv("DB_SSLMODE", "verify-full")
    assert config.db_settings().sslmode == "verify-full"


@pytest.mark.parametrize("url", [None, "jdbc:postgresql://secret-host.internal:5432/epl",
                                 "jdbc:postgresql://secret-host.internal:5432/epl?ssl=false",
                                 "jdbc:postgresql://secret-host.internal:5432/epl?ApplicationName=backend"])
def test_verify_full_needs_db_url_to_ask_for_tls_too(db_env, url):
    # backend(pgjdbc)는 DB_URL에 sslmode가 없으면 검증 없는 prefer로 붙는다: lambdas만 검증하는 설정을 막는다
    if url is not None:
        db_env.setenv("DB_URL", url)
    db_env.setenv("DB_SSLMODE", "verify-full")
    with pytest.raises(ConfigError) as raised:
        config.db_settings()
    message = str(raised.value)
    assert "DB_URL" in message and "DB_SSLMODE" in message and "secret-host" not in message


def test_local_default_stays_plain_text(db_env):
    db_env.setenv("DB_URL", "jdbc:postgresql://localhost:5432/epl")
    assert config.db_settings().sslmode == "disable"


# storage

def test_raw_key_uses_utc_date_and_minute():
    kst = timezone(timedelta(hours=9))
    # KST 11-08 08:05 = UTC 11-07 23:05
    assert storage.raw_key("football-data-matches", datetime(2026, 11, 8, 8, 5, tzinfo=kst)) == \
        "raw/football-data-matches/2026-11-07/2305.json"


def test_model_output_keys_keep_seconds_and_other_keys_do_not():
    at = datetime(2026, 11, 19, 15, 54, 28, tzinfo=timezone.utc)
    later = at.replace(second=45)                               # 팀원 배치가 같은 분에 두 번 돈 날(11-19)
    assert storage.raw_key("model-predictions", at, "csv") == "raw/model-predictions/2026-11-19/155428.csv"
    assert storage.raw_key("model-predictions", later, "csv") != storage.raw_key("model-predictions", at, "csv")
    assert storage.raw_key("api-football-lineups", at) == "raw/api-football-lineups/2026-11-19/1554.json"
    assert storage.key_time("raw/model-ratings/2026-11-19/155428.json") == at
    assert storage.key_time("raw/api-football-lineups/2026-11-19/1554.json") == at.replace(second=0)


@pytest.mark.parametrize("key", ["raw/model-ratings/2026-11-19/1554.json",          # model-*는 6자리만
                                 "raw/api-football-lineups/2026-11-19/155428.json",  # 나머지는 4자리만
                                 "raw/model-ratings/2026-11-19/15542.json"])
def test_each_source_has_one_time_format(tmp_path, key):
    with pytest.raises(storage.StorageError):
        storage.source_of(key)
    with pytest.raises(storage.StorageError):
        storage.key_time(key)
    st = storage.LocalStorage(tmp_path)
    st.put(key, b"{}")
    source = key.split("/")[1]
    good = storage.raw_key(source, datetime(2026, 11, 19, 16, 0, 1, tzinfo=timezone.utc))
    st.put(good, b"{}")
    assert storage.keys_of(st, source) == [good]                # 규칙에 맞지 않는 키는 목록에서 빠진다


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


RESERVE_AT = datetime(2026, 11, 21, 14, 0, tzinfo=timezone.utc)


def lock_files(root):
    return sorted(p.name for p in (root / "reservations").rglob("*.lock")) if (root / "reservations").exists() else []


def test_reserve_stops_a_second_run_in_the_same_minute_and_cleans_up(tmp_path):
    st = storage.LocalStorage(tmp_path)
    key = storage.raw_key("src-a", RESERVE_AT)
    with storage.reserve(st, [key]):
        assert lock_files(tmp_path) == ["1400.json.lock"]
        with pytest.raises(storage.StorageError, match="another run"):
            with storage.reserve(st, [key]):
                pytest.fail("second run must not get here")
        assert storage.keys_of(st, "src-a") == []  # 자리 표시는 원본 목록에 보이지 않는다
        storage.save_raw(st, "src-a", {"n": 1}, RESERVE_AT)
    assert lock_files(tmp_path) == []
    # 저장이 끝난 뒤 같은 분에 오면 원본이 있어서 멈춘다
    with pytest.raises(storage.StorageError, match="already saved"):
        with storage.reserve(st, [key]):
            pytest.fail("must not get here")
    assert storage.load_raw(st, key) == {"n": 1}


class Interleaved(storage.LocalStorage):
    """다음 저장소 동작(목록 보기·쓰기) 바로 뒤에 다른 실행의 일을 끼워 넣는다 (같은 분 두 실행의 경쟁 흉내)."""

    def __init__(self, root):
        super().__init__(root)
        self.after_next = None

    def _then(self):
        if self.after_next is not None:
            step, self.after_next = self.after_next, None
            step()

    def keys(self, prefix):
        found = super().keys(prefix)
        self._then()
        return found

    def put(self, key, body):
        try:
            super().put(key, body)
        finally:
            self._then()


def test_reserve_takes_the_lock_before_checking_the_raw_file(tmp_path):
    # 리뷰 재현: 실행 B가 '원본 없음'을 확인한 직후 실행 A가 원본을 저장하고 자리를 지우면, B가 자리를 잡고 외부 호출을 했다
    st = Interleaved(tmp_path)
    key = storage.raw_key("src-a", RESERVE_AT)
    lock = storage.reservation_key(key)
    st.put(lock, b"")  # 실행 A가 자리를 잡고 받는 중

    def a_finishes():
        storage.save_raw(st, "src-a", {"by": "A"}, RESERVE_AT)
        st.delete(lock)

    st.after_next = a_finishes  # B의 첫 저장소 동작 바로 뒤에 A가 끝난다
    calls = []
    with pytest.raises(storage.StorageError):
        with storage.reserve(st, [key]):
            calls.append("external call")
    assert calls == [] and storage.load_raw(st, key) == {"by": "A"} and lock_files(tmp_path) == []


def test_reserve_releases_on_failure_and_leaves_no_raw(tmp_path):
    st = storage.LocalStorage(tmp_path)
    keys = [storage.raw_key("src-a", RESERVE_AT), storage.raw_key("src-b", RESERVE_AT, "csv")]
    with pytest.raises(RuntimeError):
        with storage.reserve(st, keys):
            raise RuntimeError("api failed")
    assert lock_files(tmp_path) == [] and storage.keys_of(st, "src-a") == []
    # 두 번째 자리를 다른 실행이 잡고 있으면 첫 자리도 놓는다
    st.put(storage.reservation_key(keys[1]), b"")
    with pytest.raises(storage.StorageError):
        with storage.reserve(st, keys):
            pytest.fail("must not get here")
    assert lock_files(tmp_path) == ["1400.csv.lock"]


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


@pytest.mark.parametrize("storage_env, ok", [(None, False), ("local", True)])
def test_lambda_needs_storage_set_explicitly(monkeypatch, tmp_path, storage_env, ok):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "collect-lineups")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    if storage_env is None:
        monkeypatch.delenv("STORAGE", raising=False)
    else:
        monkeypatch.setenv("STORAGE", storage_env)
    if ok:
        assert isinstance(storage.from_env(), storage.LocalStorage)
    else:
        with pytest.raises(ConfigError, match="STORAGE"):
            storage.from_env()
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME")
    monkeypatch.delenv("STORAGE", raising=False)
    assert isinstance(storage.from_env(), storage.LocalStorage)  # Lambda 밖에서는 지금처럼 local이 기본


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


def test_set_reads_true_and_false_in_any_case_as_booleans():
    # 예전에는 --set refetch=False가 문자열 "False"(참)가 되어 refetch가 켜졌다
    assert run_local.parse_set(["a=True", "b=False", "c=false", "d=TRUE", "e=Falsey"]) == {
        "a": True, "b": False, "c": False, "d": True, "e": "Falsey"}


# 남은 실행 시간 (common/deadline.py)

def test_deadline_needs_interval_plus_http_wait_plus_save_margin():
    from common.deadline import SAVE_MARGIN_SECONDS, Deadline
    from conftest import LambdaContext
    assert Deadline(None).allows(6.5)  # 로컬 실행(context 없음)은 제한이 없다
    first = 0 + http.DEFAULT_TIMEOUT_SECONDS + SAVE_MARGIN_SECONDS  # 30 + 45
    assert first == 75
    assert Deadline(LambdaContext(first)).allows(0)
    assert not Deadline(LambdaContext(first - 0.01)).allows(0)
    assert not Deadline(LambdaContext(first)).allows(6.5)  # 두 번째 호출부터는 간격도 기다린다
    assert Deadline(LambdaContext(first + 6.5)).allows(6.5)


def test_run_local_exits_1_when_the_result_failed(monkeypatch, capsys):
    import types

    assert run_local.exit_code({"status": "failed"}) == 1
    assert run_local.exit_code({"status": "success"}) == 0 and run_local.exit_code({"saved": []}) == 0
    monkeypatch.setattr(run_local, "load_dotenv", lambda path: 0)  # 테스트에서 리포 .env를 읽지 않는다
    for status, code in (("failed", 1), ("success", 0)):
        module = types.SimpleNamespace(handler=lambda event, context, s=status: {"status": s, "event": event})
        monkeypatch.setattr(run_local.importlib, "import_module", lambda name, m=module: m)
        assert run_local.main(["collect_lineups", "--set", "limit=3"]) == code
        assert f'"status": "{status}"' in capsys.readouterr().out  # 실패여도 결과는 출력한다


def test_run_local_prints_utf8_even_on_a_cp949_console(monkeypatch):
    import io
    import types

    monkeypatch.setattr(run_local, "load_dotenv", lambda path: 0)
    module = types.SimpleNamespace(handler=lambda event, context: {"status": "success", "name": "Benítez Ødegaard 홀란"})
    monkeypatch.setattr(run_local.importlib, "import_module", lambda name: module)
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp949")  # Windows 콘솔 기본 인코딩: 'í'·'Ø'를 못 쓴다
    monkeypatch.setattr(run_local.sys, "stdout", console)
    assert run_local.main(["load_to_rds", "--set", "source=football-data-teams"]) == 0
    console.flush()
    assert "Benítez Ødegaard 홀란" in raw.getvalue().decode("utf-8")
