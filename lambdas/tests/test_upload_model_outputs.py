"""팀원 모델 결과 업로드 도구 (tools/upload_model_outputs.py, 9-a).

로컬 저장소(tmp_path)와 가짜 S3(moto)로 본다. git 테스트는 tmp_path에 만든 임시 저장소만 쓴다(fetch·원격 없음).
"""

import json
import subprocess
from datetime import date, datetime, timezone

import boto3
import pytest
from moto import mock_aws

from common import storage
from conftest import fixture_bytes
from tools import upload_model_outputs as up

STAMP = "20261120T010203Z"
TODAY = date(2026, 11, 21)
BUCKET = "epl-prematch-test-raw"


def branch_files():
    """브랜치와 같은 구조: 네 폴더 + 무시할 README."""
    files = {f"predictions/predictions_{STAMP}.csv": fixture_bytes(f"model/predictions_{STAMP}.csv")}
    for kind in ("ratings", "simulation", "performance"):
        files[f"{kind}/{kind}_{STAMP}.json"] = fixture_bytes(f"model/{kind}_{STAMP}.json")
    files["README.md"] = b"model outputs\n"
    return files


KEYS = {f"predictions/predictions_{STAMP}.csv": "raw/model-predictions/2026-11-20/010203.csv",
        f"ratings/ratings_{STAMP}.json": "raw/model-ratings/2026-11-20/010203.json",
        f"simulation/simulation_{STAMP}.json": "raw/model-simulation/2026-11-20/010203.json",
        f"performance/performance_{STAMP}.json": "raw/model-performance/2026-11-20/010203.json"}


class NoPut(storage.LocalStorage):
    def put(self, key, body):
        raise AssertionError(f"should not upload {key}")


def test_keys_come_from_the_file_names(store):
    result = up.run(branch_files(), store, today=TODAY)
    assert {e["path"]: e["key"] for e in result["uploaded"]} == KEYS
    assert result["ignored"] == ["README.md"] and result["invalid"] == [] and result["conflicts"] == []
    assert result["oldestDate"] == date(2026, 11, 20) and result["days"] == 2
    assert result["sources"] == ["model-predictions", "model-ratings", "model-simulation", "model-performance"]
    for path, key in KEYS.items():
        assert store.get(key) == branch_files()[path]           # 바이트 그대로

def test_a_second_run_uploads_nothing(store):
    up.run(branch_files(), store, today=TODAY)
    again = up.run(branch_files(), NoPut(store.root), today=TODAY)
    assert again["uploaded"] == [] and len(again["unchanged"]) == 4 and again["conflicts"] == []


def test_different_bytes_at_the_same_key_are_a_conflict_and_the_rest_go_on(store):
    store.put(KEYS[f"ratings/ratings_{STAMP}.json"], b'{"other": "batch in the same minute"}')
    result = up.run(branch_files(), store, today=TODAY)
    assert [c["path"] for c in result["conflicts"]] == [f"ratings/ratings_{STAMP}.json"]
    assert len(result["uploaded"]) == 3
    assert store.get(KEYS[f"ratings/ratings_{STAMP}.json"]) == b'{"other": "batch in the same minute"}'   # 덮지 않음


def test_two_batches_in_the_same_minute_keep_both_files(store):
    files = branch_files()
    second = "predictions/predictions_20261120T010245Z.csv"                    # 같은 분, 42초 뒤 (11-19 같은 날)
    files[second] = files[f"predictions/predictions_{STAMP}.csv"].replace(b"2026-11-20T01:02:03Z",
                                                                           b"2026-11-20T01:02:45Z")
    result = up.run(files, store, today=TODAY)
    assert result["conflicts"] == [] and result["invalid"] == [] and len(result["uploaded"]) == 5
    assert storage.keys_of(store, "model-predictions") == ["raw/model-predictions/2026-11-20/010203.csv",
                                                           "raw/model-predictions/2026-11-20/010245.csv"]
    again = up.run(files, NoPut(store.root), today=TODAY)
    assert again["uploaded"] == [] and len(again["unchanged"]) == 5


def test_a_conflict_or_invalid_file_makes_the_exit_code_1(tmp_path, capsys):
    folder = tmp_path / "branch"
    for path, body in branch_files().items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(body)
    data = tmp_path / "data"
    assert up.main(["--dir", str(folder), "--storage", "local", "--local-dir", str(data)]) == 0
    assert json.loads(capsys.readouterr().out)["oldestDate"] == "2026-11-20"
    (folder / "simulation" / "simulation_20261120T090000Z.json").write_text("{}", encoding="utf-8")
    assert up.main(["--dir", str(folder), "--storage", "local", "--local-dir", str(data)]) == 1


def test_bad_names_are_invalid_and_other_paths_are_ignored(store):
    files = branch_files()
    files["predictions/latest.csv"] = b"x"
    files[f"ratings/ratings_{STAMP}.csv"] = b"x"
    files[f"ratings/simulation_{STAMP}.json"] = b"x"
    files["notes/predictions_20261120T010203Z.csv"] = b"x"
    result = up.run(files, store, today=TODAY)
    assert sorted(i["path"] for i in result["invalid"]) == ["predictions/latest.csv", f"ratings/ratings_{STAMP}.csv",
                                                            f"ratings/simulation_{STAMP}.json"]
    assert result["ignored"] == ["README.md", "notes/predictions_20261120T010203Z.csv"]
    assert len(result["uploaded"]) == 4


def test_contents_are_checked_with_the_loader_parsers_before_upload(store):
    files = branch_files()
    late = "predictions/predictions_20261120T020000Z.csv"
    files[late] = files[f"predictions/predictions_{STAMP}.csv"]                 # 이름 시각 ≠ predicted_at
    files["ratings/ratings_20261120T030000Z.json"] = json.dumps({"items": []}).encode()   # modelVersion 없음
    moved = "simulation/simulation_20261120T040000Z.json"
    files[moved] = files[f"simulation/simulation_{STAMP}.json"]                 # 이름 시각 ≠ asOf
    result = up.run(files, store, today=TODAY)
    errors = {i["path"]: i["error"] for i in result["invalid"]}
    assert "does not match the file time" in errors[late]
    assert "missing or unknown" in errors["ratings/ratings_20261120T030000Z.json"]
    assert "asOf 2026-11-20T01:02:03Z does not match the file time 2026-11-20T04:00:00" in errors[moved]
    assert len(result["uploaded"]) == 4
    assert storage.keys_of(store, "model-predictions") == ["raw/model-predictions/2026-11-20/010203.csv"]


def test_dry_run_uploads_nothing(store):
    result = up.run(branch_files(), NoPut(store.root), dry_run=True, today=TODAY)
    assert len(result["uploaded"]) == 4 and result["dryRun"] is True


@pytest.mark.parametrize(("oldest", "today", "days"), [(date(2026, 11, 19), date(2026, 11, 21), 3),
                                                      (date(2026, 11, 21), date(2026, 11, 21), 2),
                                                      (date(2026, 8, 1), date(2026, 11, 21), 60)])
def test_the_pending_window_covers_the_oldest_file(oldest, today, days):
    output = up.OutputFile("p", "ratings", datetime.combine(oldest, datetime.min.time(), timezone.utc), "json", b"")
    assert up.window_days([output], today) == days


def git(repo, *args, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, check=True).stdout


def test_git_blobs_are_read_as_stored_whatever_the_line_ending_setting(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    for name, value in (("user.name", "test"), ("user.email", "test@example.com"), ("core.autocrlf", "true")):
        git(repo, "config", name, value)
    git(repo, "switch", "-q", "--orphan", "model-outputs")
    files = branch_files()
    for path, body in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(body)
    (repo / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "outputs")
    read = up.git_files("model-outputs", repo)
    assert {p: b for p, b in read.items() if p != ".gitattributes"} == {p: b.replace(b"\r\n", b"\n")
                                                                         for p, b in files.items()}
    assert all(b"\r\n" not in body for body in read.values())


@pytest.fixture
def s3(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                        "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield storage.S3Storage(BUCKET, client=client)


def test_s3_compares_by_etag_and_never_overwrites(s3):
    first = up.run(branch_files(), s3, today=TODAY)
    assert len(first["uploaded"]) == 4
    puts = []
    original = s3.put
    s3.put = lambda key, body: puts.append(key) or original(key, body)
    again = up.run(branch_files(), s3, today=TODAY)
    assert len(again["unchanged"]) == 4 and puts == []
    changed = branch_files()
    changed[f"performance/performance_{STAMP}.json"] = changed[f"performance/performance_{STAMP}.json"] + b" "
    third = up.run(changed, s3, today=TODAY)
    assert [c["path"] for c in third["conflicts"]] == [f"performance/performance_{STAMP}.json"] and puts == []
    assert s3.get(KEYS[f"performance/performance_{STAMP}.json"]) == branch_files()[f"performance/performance_{STAMP}.json"]
