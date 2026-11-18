"""S3 원본 저장소를 가짜 S3(moto)로 확인한다: 저장·읽기, 덮어쓰기 금지(IfNoneMatch 412·409), 응답을 잃은 재시도의 412,
자리 파일, 목록 페이지.

가짜 자격 증명만 넣어 진짜 AWS에 닿지 않는다. 실제 버킷 확인은 8단계.
"""

import logging
from datetime import datetime, timezone
from types import SimpleNamespace

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from common import storage
from common.config import ConfigError

BUCKET = "epl-prematch-test-raw"
AT = datetime(2026, 11, 21, 14, 0, tzinfo=timezone.utc)


@pytest.fixture
def aws(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                        "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def s3(aws):
    return storage.S3Storage(BUCKET, client=aws)


class Proxy:
    """moto 클라이언트에 호출 하나만 바꿔 끼운다 (권한 없음·동시 쓰기 같은 S3 응답 흉내)."""

    def __init__(self, client, **overrides):
        self._client, self._overrides = client, overrides

    def __getattr__(self, name):
        return self._overrides.get(name) or getattr(self._client, name)


def error(code, operation):
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


def test_save_and_load_round_trip_with_content_type(s3, aws):
    key = storage.save_raw(s3, "src-a", {"n": 1}, AT)
    csv = storage.save_raw_bytes(s3, "src-b", b"Div,Date\r\n", "csv", AT)
    assert storage.load_raw(s3, key) == {"n": 1}
    assert storage.load_raw_bytes(s3, csv) == b"Div,Date\r\n"
    assert aws.head_object(Bucket=BUCKET, Key=key)["ContentType"] == "application/json"
    assert aws.head_object(Bucket=BUCKET, Key=csv)["ContentType"] == "text/csv"
    assert storage.latest_raw_key(s3, "src-a") == key


def test_same_key_twice_is_refused_and_the_first_body_stays(s3):
    key = storage.save_raw(s3, "src-a", {"n": 1}, AT)
    with pytest.raises(storage.StorageError, match="already exists"):
        storage.save_raw(s3, "src-a", {"n": 2}, AT)
    assert storage.load_raw(s3, key) == {"n": 1}


def test_put_sends_if_none_match(aws):
    seen = []

    def put_object(**kwargs):
        seen.append(kwargs.get("IfNoneMatch"))
        return aws.put_object(**kwargs)

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object))
    storage.save_raw(st, "src-a", {"n": 1}, AT)
    assert seen == ["*"]


def test_a_retry_that_finds_its_own_body_counts_as_saved(aws, caplog):
    # 첫 PUT은 저장됐는데 응답을 잃어 boto3가 다시 보냈고, 다시 보낸 PUT이 412를 받은 경우
    def put_object(**kwargs):
        aws.put_object(**kwargs)
        return aws.put_object(**kwargs)

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object))
    with caplog.at_level(logging.WARNING):
        key = storage.save_raw(st, "src-a", {"n": 1}, AT)
    assert storage.load_raw(st, key) == {"n": 1}
    assert "already holds this exact body" in caplog.text


def test_a_412_with_another_body_is_still_refused(aws):
    def put_object(**kwargs):
        aws.put_object(**{**kwargs, "Body": b'{"n": 2}'})
        return aws.put_object(**kwargs)

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object))
    with pytest.raises(storage.StorageError, match="already exists"):
        storage.save_raw(st, "src-a", {"n": 1}, AT)


def test_a_412_that_cannot_be_checked_is_refused(aws, caplog):
    def put_object(**kwargs):
        aws.put_object(**kwargs)
        return aws.put_object(**kwargs)

    def head_object(**kwargs):
        raise error("AccessDenied", "HeadObject")

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object, head_object=head_object))
    with caplog.at_level(logging.WARNING), pytest.raises(storage.StorageError, match="already exists"):
        storage.save_raw(st, "src-a", {"n": 1}, AT)
    assert "Could not check the existing raw file" in caplog.text


def test_a_lock_file_412_still_means_another_run(s3):
    # 자리 파일은 모두 빈 파일이라 본문이 같아도 다른 실행의 것일 수 있다: 본문 확인을 하지 않는다
    key = storage.raw_key("src-a", AT)
    s3.put(storage.reservation_key(key), b"")
    with pytest.raises(storage.StorageError, match="another run"):
        with storage.reserve(s3, [key]):
            pytest.fail("must not get here")


def test_concurrent_write_conflict_is_not_an_overwrite(aws):
    def put_object(**kwargs):
        raise error("ConditionalRequestConflict", "PutObject")

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object))
    with pytest.raises(storage.StorageError, match="another run"):
        storage.save_raw(st, "src-a", {"n": 1}, AT)


class ConflictOnce:
    """reservations/ 키의 PUT에 처음 n번 409를 낸다 (앞 실행의 자리 파일 삭제와 겹친 경우 흉내)."""

    def __init__(self, client, times=1, prefix="reservations/"):
        self.client, self.times, self.prefix, self.calls = client, times, prefix, []

    def __call__(self, **kwargs):
        self.calls.append(kwargs["Key"])
        if kwargs["Key"].startswith(self.prefix) and len(self.calls) <= self.times:
            raise error("ConditionalRequestConflict", "PutObject")
        return self.client.put_object(**kwargs)


def test_a_lock_409_is_put_once_more_and_the_run_goes_on(aws, caplog):
    put = ConflictOnce(aws)
    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put))
    key = storage.raw_key("src-a", AT)
    with caplog.at_level(logging.WARNING):
        with storage.reserve(st, [key]):
            storage.save_raw(st, "src-a", {"n": 1}, AT)
    lock = storage.reservation_key(key)
    assert put.calls == [lock, lock, key]
    assert "(409); putting it once more" in caplog.text
    assert st.keys("reservations/") == [] and storage.load_raw(st, key) == {"n": 1}


def test_a_lock_409_twice_stops_the_run(aws):
    put = ConflictOnce(aws, times=2)
    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put))
    key = storage.raw_key("src-a", AT)
    with pytest.raises(storage.StorageError, match="another run"):
        with storage.reserve(st, [key]):
            pytest.fail("must not get here")
    assert len(put.calls) == 2  # 한 번만 다시 올린다


def test_a_lock_409_then_412_means_another_run(aws):
    key = storage.raw_key("src-a", AT)
    aws.put_object(Bucket=BUCKET, Key=storage.reservation_key(key), Body=b"")  # 다른 실행이 자리를 잡았다
    put = ConflictOnce(aws)
    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put))
    with pytest.raises(storage.StorageError, match="another run"):
        with storage.reserve(st, [key]):
            pytest.fail("must not get here")
    assert len(put.calls) == 2


def test_a_raw_409_is_not_put_again(aws):
    put = ConflictOnce(aws, prefix="raw/")
    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put))
    with pytest.raises(storage.StorageError, match="409"):
        storage.save_raw(st, "src-a", {"n": 1}, AT)
    assert len(put.calls) == 1


def test_other_put_errors_are_not_hidden(aws):
    def put_object(**kwargs):
        raise error("AccessDenied", "PutObject")

    st = storage.S3Storage(BUCKET, client=Proxy(aws, put_object=put_object))
    with pytest.raises(ClientError, match="AccessDenied"):
        storage.save_raw(st, "src-a", {"n": 1}, AT)


def test_missing_key_is_a_storage_error(s3):
    with pytest.raises(storage.StorageError, match="not found"):
        storage.load_raw(s3, storage.raw_key("src-a", AT))


def test_reserve_makes_and_removes_the_lock_and_refuses_a_second_run(s3, aws):
    key = storage.raw_key("src-a", AT)
    lock = storage.reservation_key(key)
    with storage.reserve(s3, [key]):
        assert lock in s3.keys("reservations/")
        with pytest.raises(storage.StorageError, match="another run"):
            with storage.reserve(s3, [key]):
                pytest.fail("must not get here")
        storage.save_raw(s3, "src-a", {"n": 1}, AT)
    assert s3.keys("reservations/") == []
    with pytest.raises(storage.StorageError, match="already saved"):
        with storage.reserve(s3, [key]):
            pytest.fail("must not get here")
    assert [o["Key"] for o in aws.list_objects_v2(Bucket=BUCKET)["Contents"]] == [key]


def test_failed_lock_delete_only_warns(aws, caplog):
    def delete_object(**kwargs):
        raise error("AccessDenied", "DeleteObject")

    st = storage.S3Storage(BUCKET, client=Proxy(aws, delete_object=delete_object))
    key = storage.raw_key("src-a", AT)

    def run():
        with storage.reserve(st, [key]):
            return storage.save_raw(st, "src-a", {"n": 1}, AT)

    with caplog.at_level(logging.WARNING):
        assert run() == key  # 원본은 저장되고 결과도 그대로다
    assert "Could not delete reservation" in caplog.text
    assert storage.reservation_key(key) in st.keys("reservations/")
    # 블록 안의 오류는 삭제 실패에 가려지지 않는다
    with pytest.raises(RuntimeError, match="api failed"):
        with storage.reserve(st, [storage.raw_key("src-b", AT)]):
            raise RuntimeError("api failed")


def test_listing_follows_pages_past_1000_keys(s3, aws):
    for i in range(1001):
        aws.put_object(Bucket=BUCKET, Key=f"raw/src-a/2026-11-{1 + i // 1440:02d}/{(i % 1440) // 60:02d}"
                                            f"{i % 60:02d}.json", Body=b"{}")
    assert len(s3.keys("raw/src-a/")) == 1001
    assert len(storage.keys_of(s3, "src-a")) == 1001


def test_keys_of_ignores_locks_and_files_outside_the_rule(s3, aws):
    key = storage.save_raw(s3, "src-a", {"n": 1}, AT)
    aws.put_object(Bucket=BUCKET, Key="raw/src-a/2026-11-21/notes.txt", Body=b"x")
    aws.put_object(Bucket=BUCKET, Key="raw/src-a/2026-11-21/1400.json.lock", Body=b"")
    assert storage.keys_of(s3, "src-a") == [key]


def old_client():
    """IfNoneMatch를 모르는 오래된 botocore 흉내."""
    shape = SimpleNamespace(members={"Bucket": None, "Key": None, "Body": None, "ContentType": None})
    model = SimpleNamespace(operation_model=lambda name: SimpleNamespace(input_shape=shape))

    def put_object(**kwargs):
        pytest.fail("must stop before any S3 call")

    return SimpleNamespace(meta=SimpleNamespace(service_model=model), put_object=put_object)


def test_old_boto3_without_if_none_match_stops_at_start():
    with pytest.raises(ConfigError, match="IfNoneMatch"):
        storage.S3Storage(BUCKET, client=old_client())


def test_installed_boto3_knows_if_none_match(aws):
    storage.check_conditional_put(aws)


def test_s3_client_bounds_waits_and_retries(aws, monkeypatch):
    # boto3 기본값(연결·응답 각 60초, 5번 시도)이면 저장 한 번이 몇 분 걸려 Lambda가 저장 전에 끝날 수 있다
    monkeypatch.setenv("STORAGE", "s3")
    monkeypatch.setenv("S3_BUCKET", BUCKET)
    config = storage.from_env().client.meta.config
    assert (config.connect_timeout, config.read_timeout) == (2, 4)
    assert config.retries == {"total_max_attempts": 2, "mode": "standard"}


def test_saving_the_raw_file_and_releasing_the_lock_fit_in_the_save_margin():
    # 마지막 외부 호출 뒤 S3 호출 세 번(원본 저장, 412면 본문 확인, 자리 표시 삭제)이 저장 여유 안에 든다
    # (묶음 만들기·로그에 2초 이상 남김)
    from common.deadline import SAVE_MARGIN_SECONDS

    from common.deadline import save_margin_seconds

    assert storage.s3_worst_call_seconds() == 2 * (2 + 4) + 1 == 13
    assert 3 * storage.s3_worst_call_seconds() + 2 <= SAVE_MARGIN_SECONDS == save_margin_seconds(1) == 45
    # 자리 파일이 2개면(collect_fpl·collect_football_data) 지우기가 한 번 더 있다
    assert 4 * storage.s3_worst_call_seconds() + 2 <= save_margin_seconds(2) == 58


def test_from_env_builds_s3_storage_with_boto3(aws, monkeypatch):
    monkeypatch.setenv("STORAGE", "s3")
    monkeypatch.setenv("S3_BUCKET", BUCKET)
    st = storage.from_env()
    assert isinstance(st, storage.S3Storage) and st.bucket == BUCKET
    key = storage.save_raw(st, "src-a", {"n": 1}, AT)
    assert storage.load_raw(st, key) == {"n": 1}
