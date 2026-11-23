"""수집 원본 저장소. 키 규칙은 PLAN 9절: raw/{source}/{YYYY-MM-DD}/{HHmm}.json (UTC).
CSV 원본(football-data.co.uk)은 그대로 두기 위해 확장자만 .csv로 바꾼다: raw/{source}/{YYYY-MM-DD}/{HHmm}.csv
팀원 모델 결과(source가 model-로 시작)만 초까지 쓴다: raw/model-{종류}/{YYYY-MM-DD}/{HHmmss}.{csv|json}. 팀원 배치가
같은 분에 두 번 돌 수 있고(11-19 15:54:28·15:54:45), 키 시각이 파일 이름의 계산 시각과 같아야 하기 때문이다.
source마다 형식이 하나다: model-*는 6자리, 나머지는 4자리만 맞는 키다(raw_key가 source로 정한다).

STORAGE=local이면 LOCAL_DATA_DIR(기본: 리포 루트 data/) 아래에 같은 키 경로로, s3면 S3_BUCKET에 같은 키로 저장한다.
키가 분(model-*는 초) 단위라 같은 source를 같은 시각에 두 번 저장하면 키가 겹친다. 원본을 잃지 않도록 덮어쓰지 않고
StorageError를 낸다.

수집 함수는 외부 API를 부르기 전에 reserve()로 이번 실행의 저장 자리를 잡는다. 자리 표시는 원본이 아니라
reservations/{source}/{날짜}/{HHmm}.{확장자}.lock 빈 파일이고(원본 목록·S3 raw/ 이벤트에 걸리지 않음), 원본과 같은 방식
(로컬 'xb', S3 IfNoneMatch)으로 만들어 같은 분의 두 번째 실행은 호출 없이 멈춘다. 실행이 끝나면(성공·실패 모두) 지운다.
지우기가 실패하면 로그만 남기고 실행 결과는 그대로 둔다.
"""

import hashlib
import json
import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from common import config

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCAL_DIR = REPO_ROOT / "data"

SOURCE_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
EXTENSIONS = ("json", "csv")
KEY_PATTERN = re.compile(r"^raw/(?P<source>[a-z0-9]+(?:-[a-z0-9]+)*)/(?P<day>\d{4}-\d{2}-\d{2})/"
                         r"(?P<time>\d{4}|\d{6})\.(?:json|csv)$")
SECONDS_PREFIX = "model-"   # 이 접두어의 source(팀원 모델 결과)만 키 시각이 초까지


class StorageError(Exception):
    pass


def check_source(source):
    if not isinstance(source, str) or not SOURCE_PATTERN.match(source):
        raise StorageError(f"Invalid source name: {source!r}")
    return source


def _with_seconds(source):
    return source.startswith(SECONDS_PREFIX)


def _match(key):
    """규칙에 맞는 키면 match, 아니면 None. 시각 자리 수는 source가 정한다(model-* 6자리, 나머지 4자리)."""
    match = KEY_PATTERN.match(key) if isinstance(key, str) else None
    if match is None or (len(match.group("time")) == 6) != _with_seconds(match.group("source")):
        return None
    return match


def source_of(key):
    """키가 규칙에 맞는지 확인하고 source를 돌려준다 (이벤트로 받은 키로 임의 경로를 읽지 않도록)."""
    match = _match(key)
    if match is None:
        raise StorageError(f"Invalid raw key: {key!r}")
    return match.group("source")


def raw_key(source, at=None, ext="json"):
    if ext not in EXTENSIONS:
        raise StorageError(f"Unsupported raw extension: {ext!r}")
    at = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    time = at.strftime("%H%M%S" if _with_seconds(check_source(source)) else "%H%M")
    return f"raw/{source}/{at:%Y-%m-%d}/{time}.{ext}"


class LocalStorage:

    def __init__(self, root):
        self.root = Path(root)

    def put(self, key, body):
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as f:
                f.write(body)
        except FileExistsError:
            raise StorageError(f"Raw file already exists: {key} (same source saved twice at the same key time)") from None

    def get(self, key):
        path = self.root / key
        if not path.is_file():
            raise StorageError(f"Raw file not found: {key}")
        return path.read_bytes()

    def keys(self, prefix):
        base = self.root / prefix
        if not base.is_dir():
            return []
        return [p.relative_to(self.root).as_posix() for p in base.rglob("*")
                if p.is_file() and p.suffix[1:] in EXTENSIONS]

    def delete(self, key):
        (self.root / key).unlink(missing_ok=True)


# 덮어쓰기 금지(PutObject IfNoneMatch)를 아는 최소 버전: botocore 1.35.2 (2024-08, S3 conditional writes).
# boto3는 Lambda 런타임 것을 쓴다(zip에 넣지 않음). 런타임 것이 더 오래됐으면 S3Storage가 시작할 때 멈춘다(README 8단계)
MIN_BOTOCORE_FOR_IF_NONE_MATCH = "1.35.2"


def check_conditional_put(client):
    """boto3 클라이언트가 PutObject의 IfNoneMatch를 아는지. 모르면 덮어쓰기 금지가 안 되므로 외부 호출 전에 멈춘다."""
    members = client.meta.service_model.operation_model("PutObject").input_shape.members
    if "IfNoneMatch" not in members:
        raise config.ConfigError(f"boto3/botocore is too old for S3 IfNoneMatch (needs botocore >= "
                                 f"{MIN_BOTOCORE_FOR_IF_NONE_MATCH}); bundle a newer boto3 in the zip")


# S3 호출 하나의 대기 상한. boto3 기본값(연결·응답 각 60초, 5번 시도)이면 저장 한 번이 몇 분 걸릴 수 있어
# Lambda가 받은 원본을 저장하기 전에 시간 초과로 끝날 수 있다(common/deadline.py의 저장 여유를 넘음)
S3_CONNECT_TIMEOUT = 2   # 같은 리전 S3 연결은 보통 수십 ms
S3_READ_TIMEOUT = 4      # 요청을 보낸 뒤 응답 대기 (소켓 한 번 대기의 상한이라 큰 본문 업로드 전체를 자르지 않는다)
S3_MAX_ATTEMPTS = 2      # 표준 재시도로 한 번 더 (S3 일시 오류·연결 오류)
# 표준 재시도의 첫 재시도 대기 상한: botocore ExponentialBackoff = rand × min(scale × 2^0, 20), scale은 throttling 1·그 밖 0.05.
# 서버가 x-amz-retry-after 헤더를 주면 5초까지 늘 수 있다(S3 PutObject는 주지 않는 것으로 안다, README)
S3_MAX_BACKOFF = 1


def s3_worst_call_seconds():
    """S3 호출 하나의 최악 시간: 시도마다 연결 + 응답 대기, 시도 사이 재시도 대기. 지금 값이면 2 × (2 + 4) + 1 = 13초."""
    return S3_MAX_ATTEMPTS * (S3_CONNECT_TIMEOUT + S3_READ_TIMEOUT) + (S3_MAX_ATTEMPTS - 1) * S3_MAX_BACKOFF


def s3_client():
    """S3 원본 저장소가 쓰는 boto3 클라이언트 (대기·재시도 상한을 둔다)."""
    import boto3  # Lambda 런타임에 포함, 로컬은 requirements-dev.txt
    from botocore.config import Config

    return boto3.client("s3", config=Config(connect_timeout=S3_CONNECT_TIMEOUT, read_timeout=S3_READ_TIMEOUT,
                                            retries={"total_max_attempts": S3_MAX_ATTEMPTS, "mode": "standard"}))


class S3Storage:
    """S3 원본 저장소. 가짜 S3(moto) 테스트는 tests/test_s3_storage.py, 실제 버킷 확인은 8단계."""

    def __init__(self, bucket, client=None):
        if client is None:
            client = s3_client()
        check_conditional_put(client)
        self.bucket = bucket
        self.client = client

    def put(self, key, body):
        content_type = "text/csv" if key.endswith(".csv") else "application/json"
        # IfNoneMatch="*": 같은 키가 이미 있으면 S3가 412(PreconditionFailed)로 거절한다 (덮어쓰지 않음). 같은 키를 동시에
        # 조건부로 쓰면 먼저 끝난 쪽만 저장되고 나머지도 412다. 409(ConditionalRequestConflict)는 쓰는 도중 충돌하는 작업
        # (예: 그 키의 삭제)이 먼저 끝났을 때 나고, S3 문서는 다시 올리라고 한다.
        # - 자리 파일(reservations/): 앞 실행이 finally에서 지우는 것과 겹칠 수 있다. 외부 호출 전이라 한 번 다시 올린다
        #   (저장 여유와 관계없다). 다시 올려 412면 '다른 실행'으로 멈추고, 성공하면 reserve()가 원본이 있는지 본다
        # - 원본(raw/): 원본을 지우는 코드도 수명 주기 규칙도 없어 나지 않는다. 마지막 호출 뒤라 다시 올리지 않는다
        #   (저장 여유는 PUT·HEAD와 자리 파일마다 DELETE 기준, common/deadline.save_margin_seconds)
        attempts = 2 if key.startswith("reservations/") else 1
        for attempt in range(1, attempts + 1):
            try:
                self.client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=content_type,
                                       IfNoneMatch="*")
                return
            except self.client.exceptions.ClientError as e:
                code = e.response.get("Error", {}).get("Code")
                if code == "PreconditionFailed":
                    if key.startswith("raw/") and self._holds(key, body):
                        # 첫 PUT은 저장됐는데 응답을 잃고 boto3가 다시 보낸 경우: 내가 쓴 것과 같은 본문이면 저장된 것이다
                        log.warning("Raw file %s already holds this exact body (an earlier attempt of this put was "
                                    "stored); treating it as saved", key)
                        return
                    raise StorageError(f"Raw file already exists: {key} (same source saved twice at the same key time)") from e
                if code == "ConditionalRequestConflict":
                    if attempt < attempts:
                        log.warning("A conflicting operation hit %s during the put (409); putting it once more", key)
                        continue
                    raise StorageError(f"A conflicting operation hit {key} during the put (409, e.g. a delete); "
                                       f"another run may be using this minute") from e
                raise

    def _holds(self, key, body):
        """이미 있는 객체가 이 본문과 같은가. SSE-S3 단일 PUT의 ETag는 본문 MD5다(버킷 기본 암호화 SSE-S3, infra/aws).
        자리 파일은 빈 파일이라 누가 썼는지 알 수 없으므로 원본(raw/)에만 쓴다. 확인하지 못하면 다르다고 본다."""
        try:
            etag = self.client.head_object(Bucket=self.bucket, Key=key).get("ETag", "").strip('"')
        except self.client.exceptions.ClientError as e:
            log.warning("Could not check the existing raw file %s: %s", key, e.response.get("Error", {}).get("Code"))
            return False
        return etag == hashlib.md5(body, usedforsecurity=False).hexdigest()

    def get(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except self.client.exceptions.NoSuchKey as e:
            raise StorageError(f"Raw file not found: {key}") from e

    def keys(self, prefix):
        found = []
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            found.extend(obj["Key"] for obj in page.get("Contents", []))
        return found

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)


def from_env():
    # Lambda 안에서는 local(리포 data/)에 쓸 수 없다(읽기 전용). 빠뜨리면 호출을 다 한 뒤 저장에서 실패하므로 먼저 막는다
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") and config.get("STORAGE") is None:
        raise config.ConfigError("STORAGE must be set in Lambda (s3)")
    kind = config.get("STORAGE", "local")
    if kind == "local":
        return LocalStorage(config.get("LOCAL_DATA_DIR", str(DEFAULT_LOCAL_DIR)))
    if kind == "s3":
        return S3Storage(config.require("S3_BUCKET"))
    raise config.ConfigError("STORAGE must be local or s3")


def save_raw(storage, source, payload, at=None):
    key = raw_key(source, at)
    storage.put(key, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    return key


def save_raw_bytes(storage, source, body, ext, at=None):
    """JSON이 아닌 원본(CSV)을 받은 바이트 그대로 저장한다."""
    key = raw_key(source, at, ext)
    storage.put(key, body)
    return key


def load_raw(storage, key):
    source_of(key)
    return json.loads(storage.get(key).decode("utf-8"))


def load_raw_bytes(storage, key):
    source_of(key)
    return storage.get(key)


def keys_of(storage, source, dates=None):
    """그 source의 원본 키, 오래된 것부터 (키가 날짜·시각 순으로 정렬된다. source마다 시각 자리 수가 하나라
    문자열 순서가 시각 순서다). 규칙에 맞지 않는 키(예: model-*의 4자리 키)는 뺀다.

    dates(date 목록)를 주면 그 날짜 폴더만 본다. 자주 도는 함수가 S3 전체 목록을 읽지 않게.
    """
    base = f"raw/{check_source(source)}/"
    prefixes = [base] if dates is None else [f"{base}{d.isoformat()}/" for d in dates]
    return sorted({k for prefix in prefixes for k in storage.keys(prefix) if _match(k)})


def key_time(key):
    """원본 키의 저장 시각 (UTC, 분 단위. model-*는 초까지)."""
    match = _match(key)
    if match is None:
        raise StorageError(f"Invalid raw key: {key!r}")
    time = match.group("time")
    return datetime.fromisoformat(f"{match.group('day')}T{time[:2]}:{time[2:4]}:{time[4:6] or '00'}+00:00")


def latest_raw_key(storage, source):
    """그 source의 가장 최근 원본 키."""
    keys = keys_of(storage, source)
    return keys[-1] if keys else None


def reservation_key(raw):
    """원본 키의 자리 표시 키: raw/{source}/... → reservations/{source}/....lock"""
    source_of(raw)
    return "reservations/" + raw[len("raw/"):] + ".lock"


@contextmanager
def reserve(storage, raw_keys):
    """외부 API를 부르기 전에 이번 실행의 저장 자리(원본 키들)를 잡는다.

    원본이 이미 있거나 같은 분에 다른 실행이 자리를 잡고 있으면 StorageError (호출 전에 멈춘다).
    with 블록이 끝나면 성공·실패와 관계없이 자리 표시를 지운다. 원본은 블록 안에서 save_raw로 쓴다.
    """
    held = []
    try:
        for key in raw_keys:
            # 자리를 먼저 잡고 원본을 본다. 반대 순서면 '목록 확인 → (다른 실행이 저장하고 자리를 지움) → 자리 잡기'로
            # 같은 분의 두 번째 실행이 외부 호출까지 하고 저장에서야 실패한다
            lock = reservation_key(key)
            try:
                storage.put(lock, b"")
            except StorageError:
                message = f"{key} is being collected by another run this minute; run again in a minute"
                raise StorageError(message) from None
            held.append(lock)
            if key in storage.keys(key.rsplit("/", 1)[0] + "/"):
                raise StorageError(f"{key} was already saved this minute; run again in a minute")
        yield
    finally:
        for lock in held:
            # 자리 표시를 못 지워도 원본은 이미 저장됐거나 실패가 정해졌다. 여기서 예외를 내면 결과가 오류로 바뀌어
            # Lambda 재시도가 호출을 반복하므로 로그만 남긴다 (남은 자리 표시는 그 분에만 영향, S3 수명 주기 규칙으로 지운다)
            try:
                storage.delete(lock)
            except Exception as e:  # noqa: BLE001 - 어떤 삭제 실패도 실행 결과를 바꾸지 않는다
                log.warning("Could not delete reservation %s: %s: %s", lock, type(e).__name__, e)

