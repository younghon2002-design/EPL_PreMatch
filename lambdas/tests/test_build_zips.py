"""배포용 zip(build_zips.py): 들어갈 것과 들어가면 안 되는 것, CA 확인, 같은 입력 → 같은 해시, 압축을 푼 곳에서 import.

pip는 부르지 않는다(가짜 설치기가 최소 pg8000 흉내를 만든다. predict_batch는 requirements-predict.txt의 패키지 이름마다
빈 패키지를 만든다). predict_batch의 고정 입력은 가짜 파일로 두고 고정 sha256을 그 값으로 바꿔 끼운다.
실제 PyPI 휠로 확인하려면 BUILD_ZIPS_REAL_PIP=1 로 test_real_pip_build_imports_the_loader 를 켠다(네트워크 필요).
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import build_zips

NOW = datetime.now(timezone.utc)


def make_cert(cn, not_before, not_after):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(not_before).not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    return key, cert.public_bytes(serialization.Encoding.PEM)


@pytest.fixture
def ca_file(tmp_path):
    _, old = make_cert("old-ca", NOW - timedelta(days=900), NOW - timedelta(days=10))
    _, current = make_cert("current-ca", NOW - timedelta(days=1), NOW + timedelta(days=400))
    path = tmp_path / "global-bundle.pem"
    path.write_bytes(old + current)
    return path


IMPORT_NAMES = {"python-dateutil": "dateutil"}


def fake_predict_packages(requirements, target):
    """-r requirements-predict.txt: 고정한 이름마다 빈 패키지 + dist-info, tzdata Europe/London, 빼야 할 tests 폴더."""
    for line in Path(requirements[requirements.index("-r") + 1]).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, version = line.split()[0].split("==")
        module = IMPORT_NAMES.get(name, name.replace("-", "_"))
        (target / module).mkdir()
        (target / module / "__init__.py").write_text("", encoding="utf-8")
        (target / f"{name.replace('-', '_')}-{version}.dist-info").mkdir()
    (target / "numpy" / "tests").mkdir()
    (target / "numpy" / "tests" / "test_core.py").write_text("", encoding="utf-8")
    (target / "tzdata" / "zoneinfo" / "Europe").mkdir(parents=True)
    (target / "tzdata" / "zoneinfo" / "Europe" / "London").write_bytes(b"TZif")


def fake_installer(calls):
    """pip 대신: requirements를 기록하고 pg8000 흉내와 dist-info, 버려야 할 캐시를 만든다."""
    def install(requirements, target):
        calls.append(list(requirements))
        if "-r" in requirements:
            fake_predict_packages(requirements, target)
            if any(r.startswith("boto3==") for r in requirements):
                (target / "boto3").mkdir()
                (target / "boto3" / "__init__.py").write_text("", encoding="utf-8")
                (target / "boto3-1.43.121.dist-info").mkdir()
            return
        pkg = target / "pg8000"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "native.py").write_text("class DatabaseError(Exception):\n    pass\n\n"
                                       "class InterfaceError(Exception):\n    pass\n\n"
                                       "class Connection:\n    pass\n", encoding="utf-8")
        (target / "pg8000-1.31.6.dist-info").mkdir()
        (target / "pg8000-1.31.6.dist-info" / "METADATA").write_text("Name: pg8000\n", encoding="utf-8")
        (pkg / "__pycache__").mkdir()
        (pkg / "__pycache__" / "native.cpython-313.pyc").write_bytes(b"x")
        if any(r.startswith("boto3==") for r in requirements):
            (target / "boto3").mkdir()
            (target / "boto3" / "__init__.py").write_text("", encoding="utf-8")
            (target / "boto3-1.43.121.dist-info").mkdir()
    return install


@pytest.fixture
def model_inputs(tmp_path, monkeypatch):
    """predict_batch 고정 입력 가짜 두 개. 고정 sha256을 이 파일들 값으로 바꿔 끼운다."""
    folder = tmp_path / "model-inputs"
    folder.mkdir()
    pins = {}
    for name in build_zips.PREDICT_INPUTS:
        (folder / name).write_bytes(f"fake {name}".encode())
        pins[name] = build_zips.sha256_of(folder / name)
    monkeypatch.setattr(build_zips, "PREDICT_INPUTS", pins)
    return folder


@pytest.fixture
def main_with_fake_pip(monkeypatch):
    """가짜 pip로 도는 build_zips.main. build의 installer 기본값은 정의할 때 묶여서 pip_install을 바꿔도 main이
    실제 pip(PyPI)를 부른다. 그래서 build를 감싸 가짜 installer만 쓰게 하고, 커밋도 고정한다."""
    real_build = build_zips.build
    monkeypatch.setattr(build_zips, "build", lambda *a, **k: real_build(*a, installer=fake_installer([]), **k))
    monkeypatch.setattr(build_zips, "git_commit", lambda: "test")
    return build_zips.main


@pytest.fixture
def built(tmp_path, ca_file, model_inputs):
    calls = []
    out = tmp_path / "out"
    manifest = build_zips.build(out, ca_file, installer=fake_installer(calls), commit="test", model_inputs=model_inputs)
    return out, manifest, calls


def names(path):
    with zipfile.ZipFile(path) as zf:
        return zf.namelist()


def test_every_function_gets_a_zip_with_its_package_and_common(built):
    out, manifest, _ = built
    assert set(manifest["functions"]) == set(build_zips.FUNCTIONS)
    for fn in build_zips.FUNCTIONS:
        entries = names(out / f"{fn}.zip")
        assert {f"{fn}/__init__.py", f"{fn}/handler.py", "common/__init__.py", "common/storage.py"} <= set(entries)
        assert manifest["functions"][fn]["handler"] == f"{fn}.handler.handler"
    assert "collect_match_stats/backfill.py" in names(out / "collect_match_stats.zip")


def test_nothing_forbidden_goes_into_any_zip(built):
    out, _, _ = built
    for fn in build_zips.FUNCTIONS:
        for name in names(out / f"{fn}.zip"):
            parts = name.split("/")
            assert not ({"tests", "tools", "__pycache__"} & set(parts)), name
            assert not name.endswith((".pyc", ".env")) and not any(p.startswith(".env") for p in parts), name
            assert name not in ("run_local.py", "build_zips.py", "labsuser.pem"), name
            if name.endswith(".pem"):
                assert fn in ("load_to_rds", "predict_batch") and name == "certs/global-bundle.pem"
            # 다른 함수의 코드가 섞이지 않는다 (예측 배치의 적재 파서만 예외: 쓰기 전 검사)
            if parts[0] in set(build_zips.FUNCTIONS) - {fn}:
                assert fn == "predict_batch" and name in build_zips.PREDICT_SHARED, name


def test_only_the_db_functions_get_packages_and_the_ca(built, ca_file):
    out, manifest, calls = built
    assert calls == [["pg8000==1.31.6", "scramp==1.5.0", "asn1crypto==1.5.1", "python-dateutil==2.9.0.post0",
                      "six==1.17.0"],
                     ["-r", str(build_zips.LAMBDAS_DIR / "requirements-predict.txt"), "--no-deps", "--require-hashes",
                      "--platform", "manylinux_2_28_x86_64"]]
    loader = names(out / "load_to_rds.zip")
    assert "pg8000/native.py" in loader and "pg8000-1.31.6.dist-info/METADATA" in loader
    with zipfile.ZipFile(out / "load_to_rds.zip") as zf:
        assert zf.read("certs/global-bundle.pem") == ca_file.read_bytes()
    for fn in build_zips.COLLECTORS:
        assert not any(n.startswith(("pg8000", "certs/")) for n in names(out / f"{fn}.zip"))
        assert manifest["functions"][fn]["packages"] == {}
    assert manifest["functions"]["load_to_rds"]["packages"] == {"pg8000": "1.31.6"}
    assert manifest["ca"]["pathInLambda"] == "/var/task/certs/global-bundle.pem"


def test_only_the_loader_gets_the_elo_coefficients(built):
    out, _, _ = built
    with zipfile.ZipFile(out / "collect_news.zip") as zf:  # 수집 함수 중 데이터 파일은 뉴스 피드 표뿐
        assert zf.read("collect_news/feeds.json") == (build_zips.LAMBDAS_DIR / "collect_news" / "feeds.json").read_bytes()
        assert not any(n.startswith("load_to_rds/") for n in zf.namelist())
    with zipfile.ZipFile(out / "load_to_rds.zip") as zf:
        assert zf.read("load_to_rds/elo_baseline_v1.json") ==             (build_zips.LAMBDAS_DIR / "load_to_rds" / "elo_baseline_v1.json").read_bytes()
    for fn in build_zips.COLLECTORS:
        assert [n for n in names(out / f"{fn}.zip") if n.endswith(".json")] == list(build_zips.DATA_FILES.get(fn, ()))


def test_the_korean_names_dictionary_goes_only_to_the_loader(built):
    # 리뷰 L14: 사전(common/names_ko.json)은 적재만 읽는다. 뉴스 zip에는 넣지 않는다
    out, _, _ = built
    with zipfile.ZipFile(out / "load_to_rds.zip") as zf:
        assert zf.read("common/names_ko.json") == (build_zips.LAMBDAS_DIR / "common" / "names_ko.json").read_bytes()
    for fn in build_zips.COLLECTORS:
        assert "common/names_ko.json" not in names(out / f"{fn}.zip")


def test_a_missing_data_file_stops_the_build(tmp_path, ca_file, monkeypatch):
    monkeypatch.setitem(build_zips.DATA_FILES, build_zips.LOADER, ("load_to_rds/no_such_file.json",))
    with pytest.raises(build_zips.BuildError, match="data file load_to_rds/no_such_file.json not found"):
        build_zips.build(tmp_path / "out", ca_file, functions=(build_zips.LOADER,), installer=fake_installer([]),
                         commit="test")


def test_ca_check_reports_count_hash_and_expiry(ca_file):
    info = build_zips.check_ca(ca_file)
    assert info.count == 2 and info.expired == 1
    assert info.sha256 == hashlib.sha256(ca_file.read_bytes()).hexdigest()
    assert datetime.fromisoformat(info.earliest_expiry) < NOW


@pytest.mark.parametrize("problem", ["missing", "private_key", "garbage", "all_expired"])
def test_bad_ca_stops_the_build(tmp_path, problem):
    path = tmp_path / "global-bundle.pem"
    key, cert = make_cert("ca", NOW - timedelta(days=1), NOW + timedelta(days=30))
    if problem == "private_key":
        path.write_bytes(cert + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
    elif problem == "garbage":
        path.write_bytes(b"-----BEGIN CERTIFICATE-----\nnot a cert\n-----END CERTIFICATE-----\n")
    elif problem == "all_expired":
        path.write_bytes(make_cert("old", NOW - timedelta(days=90), NOW - timedelta(days=1))[1])
    with pytest.raises(build_zips.BuildError):
        build_zips.build(tmp_path / "out", path, installer=fake_installer([]), commit="test")
    assert not (tmp_path / "out" / "load_to_rds.zip").exists()


def test_collectors_build_without_a_ca(tmp_path):
    manifest = build_zips.build(tmp_path / "out", tmp_path / "missing.pem", functions=("collect_fpl",),
                                installer=fake_installer([]), commit="test")
    assert list(manifest["functions"]) == ["collect_fpl"] and "ca" not in manifest


def test_same_input_gives_the_same_bytes(tmp_path, ca_file):
    first = build_zips.build(tmp_path / "a", ca_file, installer=fake_installer([]), commit="test")
    second = build_zips.build(tmp_path / "b", ca_file, installer=fake_installer([]), commit="test")
    assert {fn: v["sha256"] for fn, v in first["functions"].items()} == \
           {fn: v["sha256"] for fn, v in second["functions"].items()}
    with zipfile.ZipFile(tmp_path / "a" / "load_to_rds.zip") as zf:
        infos = zf.infolist()
    assert [i.filename for i in infos] == sorted(i.filename for i in infos)
    assert {i.date_time for i in infos} == {(1980, 1, 1, 0, 0, 0)}
    assert {i.external_attr >> 16 for i in infos} == {0o100644}


def test_manifest_matches_the_files(built):
    out, manifest, _ = built
    on_disk = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert on_disk == manifest
    for fn, info in manifest["functions"].items():
        assert info["sha256"] == hashlib.sha256((out / info["zip"]).read_bytes()).hexdigest()
        assert info["directUploadOk"] is True
    assert manifest["python"] == "3.13" and manifest["boto3Bundled"] is False


def test_bundle_boto3_goes_into_every_zip_but_the_hashed_predict_zip(tmp_path, ca_file, model_inputs):
    """9-b 리뷰 L7: --require-hashes 설치에 해시 없는 boto3 줄을 더하면 pip가 거절한다(MissingHashes). 그래서
    predict_batch에는 넣지 않고 빌드는 끝까지 간다(zip 9개와 manifest가 같은 빌드)."""
    calls = []
    manifest = build_zips.build(tmp_path / "out", ca_file, installer=fake_installer(calls), bundle_boto3=True,
                                commit="test", model_inputs=model_inputs)
    assert len(calls) == len(build_zips.FUNCTIONS)
    [hashed] = [c for c in calls if "--require-hashes" in c]
    assert not any(a.startswith(("boto3", "botocore")) for a in hashed)
    assert all(c[-2:] == ["boto3==1.43.121", "botocore==1.43.121"] for c in calls if c is not hashed)
    assert manifest["boto3Bundled"] is True
    assert {fn: info["boto3Bundled"] for fn, info in manifest["functions"].items()} == {
        **dict.fromkeys(build_zips.FUNCTIONS, True), "predict_batch": False}
    for fn in build_zips.FUNCTIONS:
        assert ("boto3/__init__.py" in names(tmp_path / "out" / f"{fn}.zip")) is (fn != "predict_batch")
    on_disk = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert on_disk == manifest and all(
        info["sha256"] == hashlib.sha256((tmp_path / "out" / info["zip"]).read_bytes()).hexdigest()
        for info in on_disk["functions"].values())


def test_main_says_the_predict_zip_uses_the_runtime_boto3(tmp_path, ca_file, model_inputs, main_with_fake_pip, capsys):
    main = main_with_fake_pip
    args = ["--out", str(tmp_path / "out"), "--ca", str(ca_file), "--model-inputs", str(model_inputs)]
    assert main(args + ["--bundle-boto3"]) == 0
    err = capsys.readouterr().err
    assert "WARNING: predict_batch.zip has no bundled boto3 (--bundle-boto3 ignored" in err
    assert err.count("WARNING") == 1
    assert main(args) == 0 and "WARNING" not in capsys.readouterr().err      # 플래그 없으면 경고 없음


def test_unknown_function_is_refused(tmp_path, ca_file):
    with pytest.raises(build_zips.BuildError, match="Unknown function"):
        build_zips.build(tmp_path / "out", ca_file, functions=("collect_unknown",), installer=fake_installer([]))


def test_package_cannot_overwrite_project_code(tmp_path, ca_file):
    def install(requirements, target):
        fake_installer([])(requirements, target)
        (target / "common").mkdir()
        (target / "common" / "config.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(build_zips.BuildError, match="overwrite project code"):
        build_zips.build(tmp_path / "out", ca_file, installer=install, commit="test")


def import_from_zip(zip_path, module, tmp_path):
    """압축을 풀고 별도 프로세스에서 site-packages 없이(-I -S) import한다: zip만으로 import되는지."""
    root = tmp_path / zip_path.stem
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(root)
    code = f"import sys; sys.path.insert(0, {str(root)!r}); import {module}; print({module}.__name__)"
    return subprocess.run([sys.executable, "-I", "-S", "-c", code], cwd=root, capture_output=True, text=True,
                          timeout=60)


def test_the_unzipped_loader_reads_its_elo_coefficients(built, tmp_path):
    """Lambda 안처럼 압축을 푼 폴더만으로 계수 JSON을 읽는다 (elo.COEFFICIENTS_FILE은 모듈 옆 경로)."""
    out, _, _ = built
    root = tmp_path / "load_to_rds"
    with zipfile.ZipFile(out / "load_to_rds.zip") as zf:
        zf.extractall(root)
    code = (f"import sys; sys.path.insert(0, {str(root)!r}); from load_to_rds import elo; "
            "c = elo.load_coefficients(elo.COEFFICIENTS_FILE); print(c.model_version, len(c.intercept), len(c.coef))")
    result = subprocess.run([sys.executable, "-I", "-S", "-c", code], cwd=root, capture_output=True, text=True,
                            timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["elo-baseline-v1", "3", "3"]


@pytest.mark.parametrize("fn", build_zips.FUNCTIONS)
def test_handler_imports_from_the_unzipped_folder_alone(built, fn, tmp_path):
    out, _, _ = built
    result = import_from_zip(out / f"{fn}.zip", f"{fn}.handler", tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"{fn}.handler"


@pytest.mark.skipif(os.environ.get("BUILD_ZIPS_REAL_PIP") != "1", reason="set BUILD_ZIPS_REAL_PIP=1 (needs PyPI)")
def test_real_pip_build_imports_the_loader(tmp_path, ca_file):
    manifest = build_zips.build(tmp_path / "out", ca_file, functions=("load_to_rds",), commit="test")
    assert manifest["functions"]["load_to_rds"]["packages"]["pg8000"] == "1.31.6"
    result = import_from_zip(tmp_path / "out" / "load_to_rds.zip", "load_to_rds.handler", tmp_path)
    assert result.returncode == 0, result.stderr


def test_the_unzipped_news_collector_reads_its_feed_table(built, tmp_path):
    """Lambda 안처럼 압축을 푼 폴더만으로 피드 표를 읽고 핸들러를 import한다 (rss.FEEDS_FILE은 모듈 옆 경로)."""
    out, _, _ = built
    root = tmp_path / "collect_news"
    with zipfile.ZipFile(out / "collect_news.zip") as zf:
        zf.extractall(root)
    code = (f"import sys; sys.path.insert(0, {str(root)!r}); from collect_news import handler, rss; "
            "t = rss.load_table(); print(len(t.feeds), len(t.teams), handler.COLLECTOR)")
    result = subprocess.run([sys.executable, "-I", "-S", "-c", code], cwd=root, capture_output=True, text=True,
                            timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["62", "20", "collect-news"]


# 예측 배치 (9-b)

def test_the_predict_zip_holds_the_model_inputs_parsers_and_packages(built, model_inputs, ca_file):
    out, manifest, _ = built
    entries = names(out / "predict_batch.zip")
    with zipfile.ZipFile(out / "predict_batch.zip") as zf:
        for name in build_zips.MODEL_FILES:
            assert zf.read(f"model/{name}") == (build_zips.REPO_ROOT / "model" / name).read_bytes()
        for name in build_zips.PREDICT_INPUTS:
            assert zf.read(f"predict_batch/inputs/{name}") == (model_inputs / name).read_bytes()
        assert zf.read("certs/global-bundle.pem") == ca_file.read_bytes()
    assert set(build_zips.PREDICT_SHARED) <= set(entries)
    assert not any(n.startswith("load_to_rds/") and n not in build_zips.PREDICT_SHARED for n in entries)
    assert "numpy/__init__.py" in entries and "tzdata/zoneinfo/Europe/London" in entries
    assert not any("/tests/" in n for n in entries)                     # 패키지 tests 폴더는 뺀다
    assert not any(n.startswith("model/") and n[6:] not in build_zips.MODEL_FILES for n in entries)
    info = manifest["functions"]["predict_batch"]
    assert info["inputsPinned"] is True and info["inputs"] == build_zips.PREDICT_INPUTS
    assert info["unzippedBytes"] == sum(i.file_size for i in zipfile.ZipFile(out / "predict_batch.zip").infolist())
    assert set(info["packages"]) == set(build_zips.pinned_names("requirements-predict.txt"))
    assert manifest["skipped"] == {}


@pytest.mark.parametrize("problem", ["missing", "unpinned", "different"])
def test_unusable_inputs_skip_only_the_predict_zip(tmp_path, ca_file, model_inputs, monkeypatch, capsys, problem):
    out = tmp_path / "out"
    out.mkdir()
    (out / "predict_batch.zip").write_bytes(b"from an earlier build")
    if problem == "missing":
        (model_inputs / "apifootball_matches.csv").unlink()
    elif problem == "unpinned":
        monkeypatch.setitem(build_zips.PREDICT_INPUTS, "apifootball_matches.csv", None)
    else:
        (model_inputs / "apifootball_matches.csv").write_bytes(b"another file")
    manifest = build_zips.build(out, ca_file, installer=fake_installer([]), commit="test", model_inputs=model_inputs)
    assert set(manifest["functions"]) == set(build_zips.FUNCTIONS) - {"predict_batch"}
    reason = manifest["skipped"]["predict_batch"]
    assert {"missing": "not in", "unpinned": "no pinned sha256 yet", "different": "is not the pinned"}[problem] in reason
    assert not (out / "predict_batch.zip").exists()                      # 지난 zip이 남아 올라가지 않게
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8"))["skipped"] == manifest["skipped"]


def test_main_warns_and_only_fails_when_nothing_was_built(tmp_path, ca_file, model_inputs, main_with_fake_pip, capsys):
    # 네트워크 없이 (예전에는 pip_install만 바꿔서 나머지 8개 zip을 실제 pip로 받았다)
    main = main_with_fake_pip
    (model_inputs / "apifootball_matches.csv").unlink()
    common = ["--out", str(tmp_path / "out"), "--ca", str(ca_file), "--model-inputs", str(model_inputs)]
    assert main(common) == 0
    assert "WARNING: predict_batch.zip skipped" in capsys.readouterr().err
    assert main(common + ["--only", "predict_batch"]) == 1


def test_rehearsal_inputs_skip_the_pin_and_say_so(tmp_path, ca_file, model_inputs, monkeypatch):
    monkeypatch.setattr(build_zips, "PREDICT_INPUTS", dict.fromkeys(build_zips.PREDICT_INPUTS))   # 고정값 없음
    manifest = build_zips.build(tmp_path / "out", ca_file, functions=("predict_batch",), installer=fake_installer([]),
                                commit="test", rehearsal_inputs=model_inputs)
    info = manifest["functions"]["predict_batch"]
    assert info["inputsPinned"] is False and set(info["inputs"]) == set(build_zips.PREDICT_INPUTS)


def test_packages_must_be_exactly_the_pinned_ones(tmp_path, ca_file, model_inputs):
    def install(requirements, target):
        fake_installer([])(requirements, target)
        (target / "requests-2.0.dist-info").mkdir()                       # 목록에 없는 패키지가 따라옴

    with pytest.raises(build_zips.BuildError, match="differ from requirements-predict.txt"):
        build_zips.build(tmp_path / "out", ca_file, functions=("predict_batch",), installer=install, commit="test",
                         model_inputs=model_inputs)


def test_the_unzipped_size_limit_stops_the_build(tmp_path, ca_file, model_inputs, monkeypatch):
    monkeypatch.setattr(build_zips, "LAMBDA_UNZIPPED_LIMIT", 1000)
    with pytest.raises(build_zips.BuildError, match="over the Lambda limit"):
        build_zips.build(tmp_path / "out", ca_file, functions=("predict_batch",), installer=fake_installer([]),
                         commit="test", model_inputs=model_inputs)


def test_predict_requirements_are_fully_pinned_and_match_the_model():
    lines = build_zips.read_requirements("requirements-predict.txt")
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+==[^ ]+ --hash=sha256:[0-9a-f]{64}", line) for line in lines), lines
    ours = build_zips.pinned_names("requirements-predict.txt")
    batch = {}
    for line in (build_zips.REPO_ROOT / "model" / "requirements-batch.txt").read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, version = line.split("#")[0].split("==")
            batch[name.strip().lower()] = version.strip()
    assert {k: ours[k] for k in batch} == batch                          # numpy·pandas·openpyxl
    loader = {line.split("==")[0].lower(): line.split("==")[1] for line in build_zips.read_requirements("requirements.txt")}
    assert {k: ours[k] for k in loader} == loader                        # pg8000과 그 의존성
    assert "tzdata" in ours and not {"scipy", "scikit-learn"} & set(ours)



@pytest.mark.parametrize(("name", "allowed"), [
    ("pandas/core/tools/datetimes.py", True),      # 패키지 코드 (pd.to_datetime)
    ("tools/model_ref.py", False), ("common/tools/x.py", False), ("collect_fpl/tools/x.py", False),
    ("numpy/tests/test_x.py", False), ("pg8000/__pycache__/x.pyc", False),
], ids=["package-tools", "repo-tools", "common-tools", "function-tools", "package-tests", "pycache"])
def test_tools_is_only_forbidden_in_our_folders(name, allowed):
    entries = ["collect_fpl/__init__.py", "collect_fpl/handler.py", "common/__init__.py", name]
    if allowed:
        build_zips.check_entries("collect_fpl", entries)
    else:
        with pytest.raises(build_zips.BuildError, match="forbidden entry"):
            build_zips.check_entries("collect_fpl", entries)


def test_another_functions_code_is_refused_except_the_predict_parsers():
    with pytest.raises(build_zips.BuildError, match="belongs to another function"):
        build_zips.check_entries("collect_fpl", ["collect_fpl/__init__.py", "collect_fpl/handler.py",
                                                 "common/__init__.py", "load_to_rds/base.py"])
    required = sorted({f"predict_batch/{n}" for n in ("__init__.py", "handler.py")} | {"common/__init__.py"}
                      | set(build_zips.SPECS["predict_batch"].required) | {"certs/global-bundle.pem"})
    build_zips.check_entries("predict_batch", required + list(build_zips.PREDICT_SHARED))
    with pytest.raises(build_zips.BuildError, match="belongs to another function"):
        build_zips.check_entries("predict_batch", required + ["load_to_rds/handler.py"])
