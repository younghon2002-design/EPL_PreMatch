"""API 키 읽기 (common/config.secret): 환경변수 먼저, 없고 SECRET_ID가 있으면 Secrets Manager(가짜 moto).

8-a: 수집 함수 3개는 SECRET_ID=epl/api-keys(JSON 키/값)를 받는다. 로컬(run_local, .env)은 환경변수라 그대로다.
값은 오류·로그에 나오지 않는다. 가짜 자격 증명만 넣어 진짜 AWS에 닿지 않는다.
"""

import json
import logging

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from collect_football_data import handler as football_data
from common import config, storage

SECRET_ID = "epl/api-keys"
FAKE_TOKEN = "fd-token-from-the-secret-0123456789"
FAKE_KEY = "af-key-from-the-secret-9876543210"


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    monkeypatch.setattr(config, "_secret_cache", None)


@pytest.fixture
def aws(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                        "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    for name in ("FOOTBALL_DATA_TOKEN", "APIFOOTBALL_KEY", "SECRET_ID"):
        monkeypatch.delenv(name, raising=False)
    with mock_aws():
        yield boto3.client("secretsmanager", region_name="us-east-1")


@pytest.fixture
def secret(aws, monkeypatch):
    aws.create_secret(Name=SECRET_ID, SecretString=json.dumps({"FOOTBALL_DATA_TOKEN": FAKE_TOKEN,
                                                               "APIFOOTBALL_KEY": FAKE_KEY}))
    monkeypatch.setenv("SECRET_ID", SECRET_ID)
    return aws


class CountingClient:
    def __init__(self, client, fail_first=0):
        self.client, self.calls, self.fail_first = client, 0, fail_first

    def get_secret_value(self, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_first:
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "GetSecretValue")
        return self.client.get_secret_value(**kwargs)


def test_reads_the_value_from_the_secret(secret):
    assert config.secret("FOOTBALL_DATA_TOKEN") == FAKE_TOKEN
    assert config.secret("APIFOOTBALL_KEY") == FAKE_KEY


def test_an_environment_variable_wins_and_the_secret_is_not_read(secret, monkeypatch):
    monkeypatch.setenv("APIFOOTBALL_KEY", "from-env")
    monkeypatch.setattr(config, "secrets_client", lambda: pytest.fail("must not read the secret"))
    assert config.secret("APIFOOTBALL_KEY") == "from-env"


def test_the_secret_is_read_once_per_container(secret, monkeypatch):
    counting = CountingClient(secret)
    monkeypatch.setattr(config, "secrets_client", lambda: counting)
    config.secret("FOOTBALL_DATA_TOKEN")
    config.secret("APIFOOTBALL_KEY")
    config.secret("FOOTBALL_DATA_TOKEN")
    assert counting.calls == 1


def test_a_failed_read_is_not_cached(secret, monkeypatch, caplog):
    counting = CountingClient(secret, fail_first=1)
    monkeypatch.setattr(config, "secrets_client", lambda: counting)
    with pytest.raises(config.ConfigError, match=r"Could not read SECRET_ID epl/api-keys: AccessDeniedException"):
        config.secret("FOOTBALL_DATA_TOKEN")
    assert config.secret("FOOTBALL_DATA_TOKEN") == FAKE_TOKEN
    assert counting.calls == 2


def test_a_name_missing_from_the_secret_names_only_the_setting(aws, monkeypatch):
    aws.create_secret(Name=SECRET_ID, SecretString=json.dumps({"OTHER": FAKE_TOKEN}))
    monkeypatch.setenv("SECRET_ID", SECRET_ID)
    with pytest.raises(config.ConfigError) as raised:
        config.secret("APIFOOTBALL_KEY")
    assert str(raised.value) == "Missing required setting: APIFOOTBALL_KEY (not in SECRET_ID epl/api-keys)"
    assert FAKE_TOKEN not in str(raised.value)


@pytest.mark.parametrize("body", ['{"FOOTBALL_DATA_TOKEN": "' + FAKE_TOKEN + '"', '["' + FAKE_TOKEN + '"]'])
def test_a_malformed_secret_never_shows_its_value(aws, monkeypatch, caplog, body):
    aws.create_secret(Name=SECRET_ID, SecretString=body)
    monkeypatch.setenv("SECRET_ID", SECRET_ID)
    # Lambda 로그 레벨(INFO) 기준. botocore는 DEBUG에서 응답 본문(비밀값 포함)을 남기므로 DEBUG로 올리지 않는다(runbook)
    with caplog.at_level(logging.INFO), pytest.raises(config.ConfigError) as raised:
        config.secret("FOOTBALL_DATA_TOKEN")
    assert str(raised.value) == "SECRET_ID epl/api-keys is not a JSON object of key/value pairs"
    # 원래 예외(JSONDecodeError는 .doc에 본문 전체를 들고 있다)를 연결하지 않는다: 로그·트레이스백에 따라가지 않게
    error = raised.value
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)
    assert FAKE_TOKEN not in caplog.text


@pytest.mark.parametrize("value", [FAKE_KEY + "\n", FAKE_KEY + "\r\n", " " + FAKE_KEY, FAKE_KEY + " ",
                                   FAKE_KEY[:5] + " " + FAKE_KEY[5:], FAKE_KEY + "\t", FAKE_KEY + "​",
                                   FAKE_KEY + "\x00"])
def test_a_secret_value_with_spaces_or_control_characters_is_refused(aws, monkeypatch, caplog, value):
    # 7-1 리뷰 M4: 콘솔에 붙여 넣은 값 끝의 줄바꿈은 http.client의 ValueError 문장에 키 전체를 실었다
    aws.create_secret(Name=SECRET_ID, SecretString=json.dumps({"APIFOOTBALL_KEY": value}))
    monkeypatch.setenv("SECRET_ID", SECRET_ID)
    with caplog.at_level(logging.INFO), pytest.raises(config.ConfigError) as raised:
        config.secret("APIFOOTBALL_KEY")
    assert str(raised.value) == ("APIFOOTBALL_KEY in SECRET_ID epl/api-keys has spaces, line breaks or other control "
                                 "characters; paste the value again without them")
    assert FAKE_KEY[:8] not in str(raised.value) and FAKE_KEY[:8] not in caplog.text


@pytest.mark.parametrize("value", [FAKE_KEY + "\r", FAKE_KEY + " "])
def test_an_environment_value_with_spaces_or_control_characters_is_refused(aws, monkeypatch, value):
    monkeypatch.setenv("APIFOOTBALL_KEY", value)
    with pytest.raises(config.ConfigError, match="^APIFOOTBALL_KEY in the environment has spaces") as raised:
        config.secret("APIFOOTBALL_KEY")
    assert FAKE_KEY[:8] not in str(raised.value)


def test_a_missing_secret_names_the_secret_and_the_error_code(aws, monkeypatch):
    monkeypatch.setenv("SECRET_ID", "epl/missing")
    with pytest.raises(config.ConfigError, match=r"Could not read SECRET_ID epl/missing: ResourceNotFoundException"):
        config.secret("FOOTBALL_DATA_TOKEN")


def test_without_secret_id_it_is_the_old_missing_setting_error(aws):
    with pytest.raises(config.ConfigError, match=r"^Missing required setting: FOOTBALL_DATA_TOKEN$"):
        config.secret("FOOTBALL_DATA_TOKEN")


def test_the_secrets_client_bounds_waits_and_retries(aws):
    cfg = config.secrets_client().meta.config
    assert (cfg.connect_timeout, cfg.read_timeout) == (2, 4)
    assert cfg.retries == {"total_max_attempts": 2, "mode": "standard"}


def test_a_collector_uses_the_key_from_the_secret(secret, tmp_path):
    calls = []

    def fetch(url, headers):
        calls.append(headers)
        return {"url": url}

    result = football_data.handler({"season": 2026}, None, fetch=fetch, sleep=lambda s: None,
                                   store=storage.LocalStorage(tmp_path))
    assert result["status"] == "success"
    assert {h["X-Auth-Token"] for h in calls} == {FAKE_TOKEN}


def test_the_worst_secret_read_matches_the_client_settings(aws):
    # collect_news가 첫 요약 요청 전에 남겨 두는 시간 (7-1 리뷰 L5)
    cfg = config.secrets_client().meta.config
    attempts = cfg.retries["total_max_attempts"]
    assert config.secret_worst_seconds() == attempts * (cfg.connect_timeout + cfg.read_timeout) + (attempts - 1) == 13
