"""팀원 모델 결과(전용 브랜치 model-outputs)를 원본 저장소에 올린다 (9-a, 영훈이 실행. 외부 API 호출 없음).

    python lambdas/tools/upload_model_outputs.py --ref origin/model-outputs --storage s3 --bucket <버킷>
    python lambdas/tools/upload_model_outputs.py --ref origin/model-outputs --storage local        (data/raw)
    python lambdas/tools/upload_model_outputs.py --dir <폴더> --storage local --dry-run           (브랜치와 같은 구조의 폴더)

보통은 infra/aws/upload-model-outputs.ps1이 git fetch 뒤에 부른다. 이 도구는 fetch·pull을 하지 않는다.

브랜치 구조 (파일 이름의 시각 = 팀원 배치의 계산 시각, UTC. 올린 파일은 고치거나 지우지 않는다):
    predictions/predictions_20261120T010203Z.csv
    ratings/ratings_20261120T010203Z.json
    simulation/simulation_20261120T010203Z.json
    performance/performance_20261120T010203Z.json
네 폴더 밖의 파일(README 등)은 무시하고 ignored로 알린다. 네 폴더 안의 이름이 틀린 파일은 invalid다.

키: raw/model-{종류}/{계산 날짜}/{계산 시각 HHmmss}.{csv|json} (common/storage.raw_key, model-*만 초까지).
    같은 파일은 언제 올려도 같은 키다. 같은 분에 배치가 두 번 돌아도(11-19 15:54:28·15:54:45) 키가 다르다.
    키가 이미 있으면 내용을 비교한다: 같으면 unchanged(올리지 않음), 다르면 conflict(덮지 않고 나머지는 계속, 종료 코드 1).
    conflict는 같은 초에 다른 파일이 생긴 경우다(뒤의 것이 빠진다). S3는 목록의 ETag(SSE-S3 단일 PUT = 본문 MD5)로,
    로컬은 바이트로 비교한다. 쓰기는 storage.put(S3 IfNoneMatch, 로컬 open("xb"))이라 덮어쓰기 금지는 그대로다.
바이트: git 저장소의 blob을 그대로 읽는다(git cat-file --batch). git archive·작업 트리를 거치지 않아 이 PC의
    core.autocrlf 같은 줄바꿈 설정과 관계없이 S3 바이트가 같다.
검사: 올리기 전에 적재와 같은 파싱 함수로 본다(load_to_rds/model_predictions.parse, model_results.parse, DB 없이).
    형식이 틀린 파일은 올리지 않는다(invalid, 종료 코드 1). 예측 CSV는 predicted_at이 파일 이름 시각과 같아야 한다.
결과의 days: 브랜치에서 가장 오래된 파일 날짜부터 오늘(UTC)까지 일수 + 1을 2~60으로 자른 값. pending을 이 창과
    sources(모델 원본 넷)로 부르면 며칠 늦게 올린 파일과 지난번에 적재에 실패한 파일도 창에 들어온다.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAMBDAS_DIR.parent
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from common import storage  # noqa: E402
from load_to_rds import model_predictions, model_results  # noqa: E402
from load_to_rds.base import ParseError  # noqa: E402

KINDS = {"predictions": "csv", "ratings": "json", "simulation": "json", "performance": "json"}
NAME = re.compile(r"^(?P<kind>[a-z]+)/(?P=kind)_(?P<at>\d{8}T\d{6}Z)\.(?P<ext>csv|json)$")
SOURCES = [f"model-{kind}" for kind in KINDS]
DAYS = (2, 60)


@dataclass(frozen=True)
class OutputFile:
    path: str
    kind: str
    at: datetime
    ext: str
    body: bytes

    @property
    def source(self):
        return f"model-{self.kind}"

    @property
    def key(self):
        return storage.raw_key(self.source, self.at, self.ext)


def git_files(ref, repo=REPO_ROOT):
    """{경로: blob 바이트}. ls-tree로 경로를, cat-file --batch로 바이트를 그대로 읽는다(줄바꿈 변환 없음)."""
    listing = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", "--name-only", ref],
                             capture_output=True, check=True).stdout
    paths = [p.decode("utf-8") for p in listing.split(b"\0") if p]
    if not paths:
        return {}
    request = b"".join(f"{ref}:{p}\n".encode("utf-8") for p in paths)
    out = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], input=request, capture_output=True,
                         check=True).stdout
    files, pos = {}, 0
    for path in paths:
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        if len(header) != 3 or header[1] != b"blob":
            raise RuntimeError(f"git cat-file: unexpected header for {path}: {out[pos:end]!r}")
        size = int(header[2])
        files[path] = out[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
    return files


def dir_files(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def classify(files):
    """(OutputFile 목록, invalid [{path, error}], ignored [path])."""
    outputs, invalid, ignored = [], [], []
    for path in sorted(files):
        folder = path.split("/", 1)[0]
        if folder not in KINDS or "/" not in path:
            ignored.append(path)
            continue
        m = NAME.match(path)
        if m is None or m["kind"] != folder or m["ext"] != KINDS[folder]:
            invalid.append({"path": path, "error": f"file name must be {folder}/{folder}_YYYYMMDDTHHMMSSZ.{KINDS[folder]}"})
            continue
        at = datetime.strptime(m["at"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        outputs.append(OutputFile(path, folder, at, m["ext"], files[path]))
    return outputs, invalid, ignored


def check(output):
    """적재와 같은 파싱으로 검사한다. 문제가 있으면 ParseError."""
    if output.kind == "predictions":
        try:
            text = output.body.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ParseError("not UTF-8") from None
        rows = model_predictions.parse({"key": output.key, "text": text})
        if rows.predicted_at != output.at:
            raise ParseError(f"predicted_at {rows.predicted_at.isoformat()} does not match the file name time "
                             f"{output.at.isoformat()}")
    else:
        try:
            payload = json.loads(output.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ParseError(f"not UTF-8 JSON: {e}") from None
        model_results.parse({"key": output.key, "payload": payload})


class Existing:
    """키가 이미 있으면 내용이 같은지. S3는 날짜 폴더마다 목록 한 번(ETag), 로컬은 바이트."""

    def __init__(self, store):
        self.store = store
        self.etags = {}

    def _s3_etags(self, prefix):
        if prefix not in self.etags:
            found = {}
            pages = self.store.client.get_paginator("list_objects_v2").paginate(Bucket=self.store.bucket, Prefix=prefix)
            for page in pages:
                for obj in page.get("Contents", []):
                    found[obj["Key"]] = obj.get("ETag", "").strip('"')
            self.etags[prefix] = found
        return self.etags[prefix]

    def state(self, key, body):
        """None(없음), 'same', 'different'."""
        if isinstance(self.store, storage.S3Storage):
            etag = self._s3_etags(key.rsplit("/", 1)[0] + "/").get(key)
            if etag is None:
                return None
            return "same" if etag == hashlib.md5(body, usedforsecurity=False).hexdigest() else "different"
        path = Path(self.store.root) / key
        if not path.is_file():
            return None
        return "same" if path.read_bytes() == body else "different"


def window_days(outputs, today):
    if not outputs:
        return None
    oldest = min(o.at.date() for o in outputs)
    return max(DAYS[0], min(DAYS[1], (today - oldest).days + 1))


def run(files, store, dry_run=False, today=None):
    today = today or datetime.now(timezone.utc).date()
    outputs, invalid, ignored = classify(files)
    valid = []
    for output in outputs:
        try:
            check(output)
        except ParseError as e:
            invalid.append({"path": output.path, "error": str(e)})
            continue
        valid.append(output)
    existing = Existing(store)
    uploaded, unchanged, conflicts = [], [], []
    for output in valid:
        entry = {"path": output.path, "key": output.key}
        state = existing.state(output.key, output.body)
        if state == "same":
            unchanged.append(entry)
            continue
        if state == "different":
            conflicts.append({**entry, "error": "the key already holds different bytes (two batches in one second?)"})
            continue
        if not dry_run:
            try:
                store.put(output.key, output.body)
            except storage.StorageError as e:
                conflicts.append({**entry, "error": str(e)})
                continue
        uploaded.append(entry)
    return {"dryRun": dry_run, "uploaded": uploaded, "unchanged": unchanged, "conflicts": conflicts,
            "invalid": sorted(invalid, key=lambda i: i["path"]), "ignored": ignored,
            "oldestDate": min((o.at.date() for o in outputs), default=None),
            "days": window_days(outputs, today), "sources": SOURCES}


def make_store(kind, bucket=None, local_dir=None):
    if kind == "s3":
        if not bucket:
            raise SystemExit("--bucket is required with --storage s3")
        return storage.S3Storage(bucket)
    return storage.LocalStorage(local_dir or storage.DEFAULT_LOCAL_DIR)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Upload the teammate's model outputs to the raw store")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--ref", help="git ref of the model-outputs branch (e.g. origin/model-outputs)")
    source.add_argument("--dir", help="a folder with the same layout as the branch")
    parser.add_argument("--repo", default=str(REPO_ROOT), help="git repository (default: this repository)")
    parser.add_argument("--storage", choices=("s3", "local"), default="local")
    parser.add_argument("--bucket", help="S3 bucket (with --storage s3)")
    parser.add_argument("--local-dir", help="local data folder (default: repository data/)")
    parser.add_argument("--dry-run", action="store_true", help="check and compare only, do not upload")
    args = parser.parse_args(argv)
    files = git_files(args.ref, args.repo) if args.ref else dir_files(args.dir)
    result = run(files, make_store(args.storage, args.bucket, args.local_dir), dry_run=args.dry_run)
    print(json.dumps({**result, "oldestDate": result["oldestDate"] and result["oldestDate"].isoformat()},
                     ensure_ascii=False, indent=2))
    return 1 if result["conflicts"] or result["invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
