"""Lambda 배포용 zip을 만든다 (8단계). AWS는 부르지 않는다. 올리기는 infra/aws 스크립트가 한다.

    cd lambdas
    .venv\\Scripts\\python.exe build_zips.py                      # 8개 모두, CA는 ../infra/certs/global-bundle.pem
    .venv\\Scripts\\python.exe build_zips.py --only load_to_rds   # 하나만
    .venv\\Scripts\\python.exe build_zips.py --bundle-boto3        # 런타임 boto3가 IfNoneMatch를 모를 때 (README)
    .venv\\Scripts\\python.exe build_zips.py --only predict_batch --rehearsal-inputs <폴더>   # 리허설용(배포 거절)

zip 하나 = 그 함수 폴더 + common/ (+ load_to_rds만: requirements.txt 패키지, certs/global-bundle.pem, DATA_FILES).
- 소스는 .py만 넣는다. tests/, tools/, run_local.py, __pycache__, .env*, 그 밖의 pem은 들어가지 않는다
- .py가 아닌 파일은 DATA_FILES에 적은 것만 넣는다(load_to_rds: Elo 기준선 계수 JSON, collect_news: 피드 표 feeds.json).
  없으면 BuildError
- 패키지는 Lambda(python3.13, x86_64)용 휠만 받는다(--only-binary). 네이티브 휠이 섞여도 런타임에 맞는 것만 받는다
- 같은 입력이면 같은 zip이 나온다(항목 정렬, 시각 1980-01-01, 권한 644). manifest.json에 sha256을 남긴다
- predict_batch(9-b): 함수 폴더 + common/ + 적재 파서(PREDICT_SHARED, 쓰기 전 검사용) + 팀원 model/의 배치 모듈과
  model.json(MODEL_FILES, zip 안 model/) + 고정 입력 두 개(PREDICT_INPUTS, data/model에서 zip 안 predict_batch/inputs/로 바로,
  소스 폴더에 복사하지 않음) + requirements-predict.txt 패키지(--no-deps --require-hashes, 패키지의 tests 폴더는 뺀다) + CA.
  입력 파일이 없거나, 고정 sha256이 아직 없거나(PREDICT_INPUTS 값 None), 다르면 predict_batch만 건너뛰고 경고한다
  (manifest.skipped). 나머지 zip은 그대로 만든다. --rehearsal-inputs는 sha 확인 없이 넣고 manifest에 inputsPinned=false
  (deploy-app.ps1이 올리기를 거절한다: Lambda 이미지 리허설·측정용)
  --bundle-boto3는 predict_batch에는 넣지 않는다(9-b 리뷰 L7): 해시 고정 설치(--require-hashes)에 해시 없는 boto3 줄을
  더하면 pip가 거절해 빌드가 traceback으로 멈추고 manifest.json이 지난 빌드 것으로 남았다. 그래서 predict_batch는 런타임
  boto3를 쓰고(너무 오래되면 S3Storage가 시작할 때 멈춘다), 빌드는 끝까지 가며 manifest에 함수마다 boto3Bundled를 남기고 경고한다
- zip마다 풀었을 때 크기(unzippedBytes)를 남기고 Lambda 한도 250MB(함수 + 레이어, 우리는 레이어 없음)를 넘으면 BuildError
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
# predict_batch에 더하는 휠 태그: numpy 2.5 휠은 manylinux_2_27/2_28뿐이다(Lambda python3.13 = AL2023, glibc 2.34)
PREDICT_PLATFORM = "manylinux_2_28_x86_64"
CA_ARCNAME = "certs/global-bundle.pem"
CA_PATH_IN_LAMBDA = "/var/task/" + CA_ARCNAME  # DB_SSLROOTCERT
# --bundle-boto3: requirements-dev.txt와 같은 버전 (테스트한 버전)
BOTO3_PINS = ("boto3==1.43.121", "botocore==1.43.121")
ZIP_DIRECT_UPLOAD_LIMIT = 50 * 1024 * 1024  # 이보다 크면 S3를 거쳐 올려야 한다 (CloudFormation은 늘 S3)
LAMBDA_UNZIPPED_LIMIT = 262_144_000          # 함수 + 레이어를 풀었을 때 한도 (250 MB)
FIXED_TIME = (1980, 1, 1, 0, 0, 0)

COLLECTORS = ("collect_football_data", "collect_fpl", "collect_football_data_uk", "collect_fpl_history",
              "collect_match_stats", "collect_lineups", "collect_news", "collect_player_info")
LOADER = "load_to_rds"
PREDICT = "predict_batch"
FUNCTIONS = COLLECTORS + (LOADER, PREDICT)
# 함수별로 zip에 함께 넣는 데이터 파일 (LAMBDAS_DIR 기준 경로 = zip 안 경로). 코드가 __file__ 옆에서 읽는다
# common/names_ko.json(12-1 선수 한글 이름·국적 사전)은 적재가 players로 옮기므로 적재 zip에만 넣는다.
# 뉴스 요약은 아직 쓰지 않는다(리뷰 L14). 쓰게 되면 그때 collect_news에 더한다
DATA_FILES = {LOADER: ("load_to_rds/elo_baseline_v1.json", "common/names_ko.json"),
              "collect_news": ("collect_news/feeds.json",)}


@dataclass(frozen=True)
class Spec:
    """함수별 묶음 규칙. 소스(함수 폴더 + common/)와 DATA_FILES는 모든 함수에 같다."""
    requirements: str | None = None     # LAMBDAS_DIR 기준 requirements 파일 → 패키지를 zip 루트에
    ca: bool = False                    # DB TLS용 RDS CA 묶음(certs/global-bundle.pem)
    required: tuple = ()                # 반드시 들어 있어야 하는 항목 (패키지 확인)
    hashed: bool = False                # requirements에 --hash가 있다: pip -r 파일 --no-deps --require-hashes
    platforms: tuple = ()               # PLATFORM에 더하는 휠 태그
    shared: tuple = ()                  # 다른 패키지에서 함께 넣는 .py (LAMBDAS_DIR 기준 = zip 안 경로)
    model: bool = False                 # 팀원 model/ 배치 모듈 + 고정 입력
    strip_tests: bool = False           # 패키지의 tests 폴더를 뺀다 (numpy·pandas 테스트, import에 쓰이지 않음)


# 예측 배치가 실행하는 팀원 CLI(step3_model.py --predict-only, export_outputs.py --stamp)가 import하는 것 + 계수
MODEL_FILES = ("step1_adjusted_xg.py", "step3_model.py", "export_outputs.py", "evaluation.py", "sources.py",
               "convert_apifootball.py", "model.json")
# 고정 입력: 이름 → sha256 (None = 아직 받지 않음 → predict_batch 건너뜀). 팀원 사본과 같은 값인지 확인한다(runbook 1-g)
PREDICT_INPUTS = {
    "EPL_xG_538_2016-2023.xlsx": "51fb7e32cb61c6c6808f9e76879b7ae87e9bb85e6795c41afa8789df1369e3f0",
    # 팀원 사본(11-29): 2023~2025 1,140경기 + 2026 110경기. rds 모드는 지난 시즌만 쓴다(sources.RdsSource.api_matches)
    "apifootball_matches.csv": "7406e816e47a167b8f821263025e431c9062963af5d320acc6ba4d871e6f9f8a",
}
DEFAULT_MODEL_INPUTS = REPO_ROOT / "data" / "model"
PREDICT_SHARED = ("load_to_rds/__init__.py", "load_to_rds/base.py", "load_to_rds/elo.py",
                  "load_to_rds/model_predictions.py", "load_to_rds/model_results.py")

SPECS = {**{fn: Spec() for fn in COLLECTORS},
         LOADER: Spec(requirements="requirements.txt", ca=True, required=("pg8000/__init__.py",)),
         PREDICT: Spec(requirements="requirements-predict.txt", ca=True, hashed=True, platforms=(PREDICT_PLATFORM,),
                       shared=PREDICT_SHARED, model=True, strip_tests=True,
                       required=("numpy/__init__.py", "pandas/__init__.py", "openpyxl/__init__.py",
                                 "pg8000/__init__.py", "tzdata/zoneinfo/Europe/London",
                                 *(f"model/{n}" for n in MODEL_FILES),
                                 *(f"{PREDICT}/inputs/{n}" for n in PREDICT_INPUTS)))}

# zip에 들어가면 안 되는 이름 (복사 규칙이 바뀌어도 마지막에 한 번 더 막는다)
FORBIDDEN_PARTS = ("__pycache__", "tests", ".pytest_cache")
# 우리 코드(리포 lambdas/의 폴더) 안에서만 막는 이름: lambdas/tools. 패키지 안의 같은 이름(pandas/core/tools = to_datetime)은 된다
PROJECT_FORBIDDEN_PARTS = ("tools",)
PROJECT_TOPS = frozenset(COLLECTORS + (LOADER, PREDICT, "common", "model", "tools", "certs"))
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".key")


class BuildError(Exception):
    pass


class Skip(Exception):
    """이 함수 zip만 건너뛴다 (다른 zip은 만든다). 이유는 manifest.skipped와 경고 줄에 남는다."""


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


def pinned_names(name):
    """requirements 파일의 '이름==버전' → {정규화한 이름: 버전}."""
    out = {}
    for line in read_requirements(name):
        pin = line.split()[0]
        package, _, version = pin.partition("==")
        out[package.lower().replace("_", "-")] = version
    return out


def requirement_args(spec):
    """installer에 넘길 인자. --hash가 있는 파일은 -r로만 읽힌다(줄을 그대로 인자로 주면 pip가 못 읽는다)."""
    if spec.hashed:
        args = ["-r", str(LAMBDAS_DIR / spec.requirements), "--no-deps", "--require-hashes"]
        for platform in spec.platforms:
            args += ["--platform", platform]
        return args
    return read_requirements(spec.requirements)


def pip_install(requirements, target):
    """Lambda용 휠을 target에 설치한다 (네트워크: PyPI)."""
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile", "--quiet",
           "--target", str(target), "--platform", PLATFORM, "--python-version", PYTHON_VERSION,
           "--implementation", "cp", "--only-binary=:all:", *requirements]
    subprocess.run(cmd, check=True)


def package_files(target, strip_tests=False):
    """설치된 패키지 파일 (캐시·바이트코드 제외, strip_tests면 tests 폴더도 뺀다)."""
    drop = {"__pycache__"} | ({"tests"} if strip_tests else set())
    return [(p.relative_to(target).as_posix(), p) for p in sorted(target.rglob("*"))
            if p.is_file() and not drop & set(p.relative_to(target).parts) and p.suffix not in (".pyc", ".pyo")]


def shared_files(spec):
    files = []
    for name in spec.shared:
        path = LAMBDAS_DIR / name
        if not path.is_file():
            raise BuildError(f"shared file {name} not found")
        files.append((name, path))
    return files


def model_files():
    folder = REPO_ROOT / "model"
    missing = [n for n in MODEL_FILES if not (folder / n).is_file()]
    if missing:
        raise BuildError(f"model files not found: {missing}")
    return [(f"model/{n}", folder / n) for n in MODEL_FILES]


def input_files(folder, pinned=True):
    """(zip 안 경로, 원본 경로, sha256). pinned면 PREDICT_INPUTS 값과 같아야 한다. 안 되면 Skip (이유)."""
    folder = Path(folder)
    out, problems = [], []
    for name, want in PREDICT_INPUTS.items():
        path = folder / name
        if not path.is_file():
            problems.append(f"{name} not in {folder}")
            continue
        got = sha256_of(path)
        if pinned and want is None:
            problems.append(f"{name} has no pinned sha256 yet (PREDICT_INPUTS; this file is {got})")
        elif pinned and got != want:
            problems.append(f"{name} sha256 {got} is not the pinned {want}")
        out.append((f"{PREDICT}/inputs/{name}", path, got))
    if problems:
        raise Skip("; ".join(problems))
    return out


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
        ours = parts[0] in PROJECT_TOPS or len(parts) == 1
        if (any(p in FORBIDDEN_PARTS for p in parts) or name.endswith(FORBIDDEN_SUFFIXES)
                or (ours and any(p in PROJECT_FORBIDDEN_PARTS for p in parts))):
            raise BuildError(f"{fn}: forbidden entry {name}")
        if any(p.startswith(".env") for p in parts):
            raise BuildError(f"{fn}: forbidden entry {name}")
        if parts[0] in FUNCTIONS and parts[0] != fn and name not in SPECS[fn].shared:
            raise BuildError(f"{fn}: entry {name} belongs to another function")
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
          commit=None, model_inputs=DEFAULT_MODEL_INPUTS, rehearsal_inputs=None):
    """zip을 만들고 manifest(dict)를 돌려준다. installer(requirements, target)는 테스트가 바꿔 끼운다.
    rehearsal_inputs: predict_batch 고정 입력을 sha 확인 없이 이 폴더에서 (manifest inputsPinned=false, 배포 거절)."""
    unknown = sorted(set(functions) - set(FUNCTIONS))
    if unknown:
        raise BuildError(f"Unknown function: {', '.join(unknown)} (known: {', '.join(FUNCTIONS)})")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ca = check_ca(ca_path) if any(SPECS[fn].ca for fn in functions) else None
    manifest = {"python": PYTHON_VERSION, "platform": PLATFORM, "boto3Bundled": bundle_boto3,
                "gitCommit": commit if commit is not None else git_commit(), "functions": {}, "skipped": {}}
    if ca is not None:
        manifest["ca"] = {"file": CA_ARCNAME, "pathInLambda": CA_PATH_IN_LAMBDA, "sha256": ca.sha256,
                          "certificates": ca.count, "earliestExpiry": ca.earliest_expiry, "expired": ca.expired}
    common = source_files("common")
    with tempfile.TemporaryDirectory() as tmp:
        for fn in functions:
            spec = SPECS[fn]
            entries = {name: p.read_bytes() for name, p in common + source_files(fn) + data_files(fn)
                       + shared_files(spec)}
            inputs = {}
            if spec.model:
                try:
                    found = input_files(rehearsal_inputs or model_inputs, pinned=rehearsal_inputs is None)
                except Skip as e:
                    manifest["skipped"][fn] = str(e)
                    (out_dir / f"{fn}.zip").unlink(missing_ok=True)          # 지난 빌드의 zip이 남아 올라가지 않게
                    continue
                entries.update({name: p.read_bytes() for name, p in model_files()})
                entries.update({name: p.read_bytes() for name, p, _ in found})
                inputs = {name.rsplit("/", 1)[1]: sha for name, _, sha in found}
            boto3_here = bundle_boto3 and not spec.hashed       # 해시 고정 묶음에는 boto3를 더하지 않는다 (모듈 설명)
            requirements = ((requirement_args(spec) if spec.requirements else [])
                            + (list(BOTO3_PINS) if boto3_here else []))
            versions = {}
            if requirements:
                target = Path(tmp) / fn
                target.mkdir()
                installer(requirements, target)
                for name, p in package_files(target, spec.strip_tests):
                    if name in entries:
                        raise BuildError(f"{fn}: package file {name} would overwrite project code")
                    entries[name] = p.read_bytes()
                versions = installed_versions(target)
                if spec.hashed and set(versions) != set(pinned_names(spec.requirements)):
                    raise BuildError(f"{fn}: installed {sorted(versions)} differ from {spec.requirements}")
            if spec.ca:
                entries[CA_ARCNAME] = Path(ca_path).read_bytes()
            check_entries(fn, entries)
            unzipped = sum(len(b) for b in entries.values())
            if unzipped > LAMBDA_UNZIPPED_LIMIT:
                raise BuildError(f"{fn}: {unzipped:,} bytes unzipped, over the Lambda limit {LAMBDA_UNZIPPED_LIMIT:,}")
            zip_path = out_dir / f"{fn}.zip"
            write_zip(zip_path, entries)
            size = zip_path.stat().st_size
            manifest["functions"][fn] = {"zip": zip_path.name, "sha256": sha256_of(zip_path), "bytes": size,
                                         "unzippedBytes": unzipped, "entries": len(entries),
                                         "handler": f"{fn}.handler.handler", "packages": versions,
                                         "boto3Bundled": boto3_here, "directUploadOk": size <= ZIP_DIRECT_UPLOAD_LIMIT}
            if spec.model:
                manifest["functions"][fn].update(inputs=inputs, inputsPinned=rehearsal_inputs is None)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build Lambda deployment zips (no AWS calls)")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--ca", default=str(DEFAULT_CA), help="RDS CA bundle (global-bundle.pem)")
    parser.add_argument("--only", nargs="+", choices=FUNCTIONS, help="build only these functions")
    parser.add_argument("--bundle-boto3", action="store_true",
                        help=f"put {' '.join(BOTO3_PINS)} into every zip (runtime boto3 too old for IfNoneMatch)")
    parser.add_argument("--model-inputs", default=str(DEFAULT_MODEL_INPUTS),
                        help="folder with the predict_batch fixed inputs (pinned sha256)")
    parser.add_argument("--rehearsal-inputs", help="predict_batch inputs without the sha256 check (deploy refuses it)")
    args = parser.parse_args(argv)
    try:
        manifest = build(args.out, args.ca, tuple(args.only or FUNCTIONS), args.bundle_boto3,
                         model_inputs=args.model_inputs, rehearsal_inputs=args.rehearsal_inputs)
    except BuildError as e:
        print(f"build failed: {e}", file=sys.stderr)
        return 1
    if "ca" in manifest:
        ca = manifest["ca"]
        print(f"CA bundle: {ca['certificates']} certificates, sha256 {ca['sha256']}, earliest expiry "
              f"{ca['earliestExpiry']} ({ca['expired']} already expired)")
    for fn, info in manifest["functions"].items():
        note = "" if info["directUploadOk"] else "  (over 50 MB: upload through S3)"
        if fn == PREDICT:
            note += (f"  unzipped {info['unzippedBytes']:,} bytes = {info['unzippedBytes'] / LAMBDA_UNZIPPED_LIMIT:.0%} "
                     f"of 250 MB" + ("" if info["inputsPinned"] else "  REHEARSAL INPUTS (deploy refuses)"))
        print(f"{fn}.zip  {info['bytes']:>10,} bytes  sha256 {info['sha256'][:12]}  {info['packages'] or ''}{note}")
    for fn, reason in manifest["skipped"].items():
        print(f"WARNING: {fn}.zip skipped: {reason}", file=sys.stderr)
    for fn, info in manifest["functions"].items():
        if manifest["boto3Bundled"] and not info["boto3Bundled"]:
            print(f"WARNING: {fn}.zip has no bundled boto3 (--bundle-boto3 ignored: its packages are installed with "
                  f"--require-hashes); it uses the runtime boto3 and stops at start if that is too old for IfNoneMatch",
                  file=sys.stderr)
    print(f"manifest: {Path(args.out) / 'manifest.json'}")
    return 1 if manifest["skipped"] and not manifest["functions"] else 0


if __name__ == "__main__":
    sys.exit(main())
