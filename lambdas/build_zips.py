"""Lambda 배포용 zip을 만든다 (8단계). AWS는 부르지 않는다. 올리기는 infra/aws 스크립트가 한다.

    cd lambdas
    .venv\\Scripts\\python.exe build_zips.py                      # 8개 모두, CA는 ../infra/certs/global-bundle.pem
    .venv\\Scripts\\python.exe build_zips.py --only load_to_rds   # 하나만
    .venv\\Scripts\\python.exe build_zips.py --bundle-boto3        # 런타임 boto3가 IfNoneMatch를 모를 때 (README)

zip 하나 = 그 함수 폴더 + common/ (+ load_to_rds만: requirements.txt 패키지, certs/global-bundle.pem, DATA_FILES).
- 소스는 .py만 넣는다. tests/, tools/, run_local.py, __pycache__, .env*, 그 밖의 pem은 들어가지 않는다
- .py가 아닌 파일은 DATA_FILES에 적은 것만 넣는다(load_to_rds: Elo 기준선 계수 JSON, collect_news: 피드 표 feeds.json).
  없으면 BuildError
- 패키지는 Lambda(python3.13, x86_64)용 휠만 받는다(--only-binary). 네이티브 휠이 섞여도 런타임에 맞는 것만 받는다
- 같은 입력이면 같은 zip이 나온다(항목 정렬, 시각 1980-01-01, 권한 644). manifest.json에 sha256을 남긴다
- CA 파일은 영훈이 받아 둔다(https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem). *.pem은 gitignore라
  커밋되지 않는다. 읽을 수 있는 인증서 묶음인지, 개인 키가 섞이지 않았는지 확인하고 개수·sha256·만료일을 출력한다
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parent
REPO_ROOT = LAMBDAS_DIR.parent
DEFAULT_OUT = LAMBDAS_DIR / "build" / "lambda"
DEFAULT_CA = REPO_ROOT / "infra" / "certs" / "global-bundle.pem"

PYTHON_VERSION = "3.13"           # Lambda 런타임 python3.13 (로컬 venv와 같다)
PLATFORM = "manylinux2014_x86_64"  # Lambda 아키텍처 x86_64
CA_ARCNAME = "certs/global-bundle.pem"
CA_PATH_IN_LAMBDA = "/var/task/" + CA_ARCNAME  # DB_SSLROOTCERT
# --bundle-boto3: requirements-dev.txt와 같은 버전 (테스트한 버전)
BOTO3_PINS = ("boto3==1.43.121", "botocore==1.43.121")
ZIP_DIRECT_UPLOAD_LIMIT = 50 * 1024 * 1024  # 이보다 크면 S3를 거쳐 올려야 한다 (CloudFormation은 늘 S3)
FIXED_TIME = (1980, 1, 1, 0, 0, 0)

COLLECTORS = ("collect_football_data", "collect_fpl", "collect_football_data_uk", "collect_fpl_history",
              "collect_match_stats", "collect_lineups", "collect_news")
LOADER = "load_to_rds"
FUNCTIONS = COLLECTORS + (LOADER,)
# 함수별로 zip에 함께 넣는 데이터 파일 (LAMBDAS_DIR 기준 경로 = zip 안 경로). 코드가 __file__ 옆에서 읽는다
DATA_FILES = {LOADER: ("load_to_rds/elo_baseline_v1.json",), "collect_news": ("collect_news/feeds.json",)}


@dataclass(frozen=True)
class Spec:
    """함수별 묶음 규칙. 소스(함수 폴더 + common/)와 DATA_FILES는 모든 함수에 같다."""
    requirements: str | None = None     # LAMBDAS_DIR 기준 requirements 파일 → 패키지를 zip 루트에
    ca: bool = False                    # DB TLS용 RDS CA 묶음(certs/global-bundle.pem)
    required: tuple = ()                # 반드시 들어 있어야 하는 항목 (패키지 확인)


SPECS = {**{fn: Spec() for fn in COLLECTORS},
         LOADER: Spec(requirements="requirements.txt", ca=True, required=("pg8000/__init__.py",))}

# zip에 들어가면 안 되는 이름 (복사 규칙이 바뀌어도 마지막에 한 번 더 막는다)
FORBIDDEN_PARTS = ("__pycache__", "tests", "tools", ".pytest_cache")
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".key")


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class CaInfo:
    sha256: str
    count: int
    earliest_expiry: str
    expired: int


def check_ca(path, now=None):
    """RDS CA 묶음을 확인한다. 없거나 읽을 수 없거나 개인 키가 있거나 지금 유효한 인증서가 없으면 BuildError."""
    import ssl

    path = Path(path)
    if not path.is_file():
        raise BuildError(f"CA bundle not found: {path} (download global-bundle.pem from the RDS trust store, "
                         f"see infra/runbook.md)")
    data = path.read_bytes()
    if b"PRIVATE KEY" in data:
        raise BuildError(f"{path} contains a private key; only the public CA bundle may go into the zip")
    try:
        ssl.create_default_context(cafile=str(path))
    except ssl.SSLError as e:
        raise BuildError(f"{path} is not a readable CA bundle: {e}") from e
    from cryptography import x509  # requirements-dev.txt (빌드는 로컬에서만 한다)

    try:
        certs = x509.load_pem_x509_certificates(data)
    except ValueError as e:
        raise BuildError(f"{path} is not a PEM certificate bundle: {e}") from e
    now = now or datetime.now(timezone.utc)
    expiries = sorted(c.not_valid_after_utc for c in certs)
    valid = [c for c in certs if c.not_valid_before_utc <= now <= c.not_valid_after_utc]
    if not valid:
        raise BuildError(f"{path}: no certificate is valid now")
    return CaInfo(hashlib.sha256(data).hexdigest(), len(certs), expiries[0].isoformat(),
                  sum(1 for e in expiries if e < now))


def source_files(name):
    """(zip 안 경로, 원본 경로): 패키지 폴더의 .py 파일만."""
    base = LAMBDAS_DIR / name
    if not (base / "__init__.py").is_file():
        raise BuildError(f"{base} is not a package")
    return [(p.relative_to(LAMBDAS_DIR).as_posix(), p) for p in base.rglob("*.py")
            if "__pycache__" not in p.parts]


def data_files(fn):
    """(zip 안 경로, 원본 경로): DATA_FILES에 적은 파일. 없으면 BuildError."""
    files = []
    for name in DATA_FILES.get(fn, ()):
        path = LAMBDAS_DIR / name
        if not path.is_file():
            raise BuildError(f"{fn}: data file {name} not found")
        files.append((name, path))
    return files


def read_requirements(name):
    return [line.strip() for line in (LAMBDAS_DIR / name).read_text("utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def pip_install(requirements, target):
    """Lambda용 휠을 target에 설치한다 (네트워크: PyPI)."""
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile", "--quiet",
           "--target", str(target), "--platform", PLATFORM, "--python-version", PYTHON_VERSION,
           "--implementation", "cp", "--only-binary=:all:", *requirements]
    subprocess.run(cmd, check=True)


def package_files(target):
    """설치된 패키지 파일 (캐시·바이트코드 제외)."""
    return [(p.relative_to(target).as_posix(), p) for p in sorted(target.rglob("*"))
            if p.is_file() and "__pycache__" not in p.relative_to(target).parts and p.suffix not in (".pyc", ".pyo")]


def installed_versions(target):
    versions = {}
    for info in sorted(target.glob("*.dist-info")):
        name, _, version = info.name[:-len(".dist-info")].partition("-")
        versions[name.lower().replace("_", "-")] = version
    return versions


def check_entries(fn, names):
    """금지 항목이 없는지, 필수 항목이 있는지."""
    for name in names:
        parts = name.split("/")
        if any(p in FORBIDDEN_PARTS for p in parts) or name.endswith(FORBIDDEN_SUFFIXES):
            raise BuildError(f"{fn}: forbidden entry {name}")
        if any(p.startswith(".env") for p in parts):
            raise BuildError(f"{fn}: forbidden entry {name}")
        if name.endswith(".pem") and not (SPECS[fn].ca and name == CA_ARCNAME):
            raise BuildError(f"{fn}: unexpected pem {name}")
    spec = SPECS[fn]
    required = {f"{fn}/__init__.py", f"{fn}/handler.py", "common/__init__.py", *DATA_FILES.get(fn, ()), *spec.required}
    if spec.ca:
        required.add(CA_ARCNAME)
    missing = sorted(required - set(names))
    if missing:
        raise BuildError(f"{fn}: missing {', '.join(missing)}")


def write_zip(path, entries):
    """entries: {zip 안 경로: bytes}. 정렬 순서·고정 시각·고정 권한으로 쓴다(같은 입력 → 같은 바이트)."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            info.create_system = 3  # unix: 권한 비트를 그대로 읽게
            zf.writestr(info, entries[name], compresslevel=9)


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_commit():
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "lambdas"], cwd=REPO_ROOT, capture_output=True,
                               text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return head + ("-dirty" if dirty else "")


def build(out_dir=DEFAULT_OUT, ca_path=DEFAULT_CA, functions=FUNCTIONS, bundle_boto3=False, installer=pip_install,
          commit=None):
    """zip을 만들고 manifest(dict)를 돌려준다. installer(requirements, target)는 테스트가 바꿔 끼운다."""
    unknown = sorted(set(functions) - set(FUNCTIONS))
    if unknown:
        raise BuildError(f"Unknown function: {', '.join(unknown)} (known: {', '.join(FUNCTIONS)})")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ca = check_ca(ca_path) if any(SPECS[fn].ca for fn in functions) else None
    manifest = {"python": PYTHON_VERSION, "platform": PLATFORM, "boto3Bundled": bundle_boto3,
                "gitCommit": commit if commit is not None else git_commit(), "functions": {}}
    if ca is not None:
        manifest["ca"] = {"file": CA_ARCNAME, "pathInLambda": CA_PATH_IN_LAMBDA, "sha256": ca.sha256,
                          "certificates": ca.count, "earliestExpiry": ca.earliest_expiry, "expired": ca.expired}
    common = source_files("common")
    with tempfile.TemporaryDirectory() as tmp:
        for fn in functions:
            entries = {name: p.read_bytes() for name, p in common + source_files(fn) + data_files(fn)}
            spec = SPECS[fn]
            requirements = ((read_requirements(spec.requirements) if spec.requirements else [])
                            + (list(BOTO3_PINS) if bundle_boto3 else []))
            versions = {}
            if requirements:
                target = Path(tmp) / fn
                target.mkdir()
                installer(requirements, target)
                for name, p in package_files(target):
                    if name in entries:
                        raise BuildError(f"{fn}: package file {name} would overwrite project code")
                    entries[name] = p.read_bytes()
                versions = installed_versions(target)
            if spec.ca:
                entries[CA_ARCNAME] = Path(ca_path).read_bytes()
            check_entries(fn, entries)
            zip_path = out_dir / f"{fn}.zip"
            write_zip(zip_path, entries)
            size = zip_path.stat().st_size
            manifest["functions"][fn] = {"zip": zip_path.name, "sha256": sha256_of(zip_path), "bytes": size,
                                         "entries": len(entries), "handler": f"{fn}.handler.handler",
                                         "packages": versions, "directUploadOk": size <= ZIP_DIRECT_UPLOAD_LIMIT}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build Lambda deployment zips (no AWS calls)")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--ca", default=str(DEFAULT_CA), help="RDS CA bundle (global-bundle.pem)")
    parser.add_argument("--only", nargs="+", choices=FUNCTIONS, help="build only these functions")
    parser.add_argument("--bundle-boto3", action="store_true",
                        help=f"put {' '.join(BOTO3_PINS)} into every zip (runtime boto3 too old for IfNoneMatch)")
    args = parser.parse_args(argv)
    try:
        manifest = build(args.out, args.ca, tuple(args.only or FUNCTIONS), args.bundle_boto3)
    except BuildError as e:
        print(f"build failed: {e}", file=sys.stderr)
        return 1
    if "ca" in manifest:
        ca = manifest["ca"]
        print(f"CA bundle: {ca['certificates']} certificates, sha256 {ca['sha256']}, earliest expiry "
              f"{ca['earliestExpiry']} ({ca['expired']} already expired)")
    for fn, info in manifest["functions"].items():
        note = "" if info["directUploadOk"] else "  (over 50 MB: upload through S3)"
        print(f"{fn}.zip  {info['bytes']:>10,} bytes  sha256 {info['sha256'][:12]}  {info['packages'] or ''}{note}")
    print(f"manifest: {Path(args.out) / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
