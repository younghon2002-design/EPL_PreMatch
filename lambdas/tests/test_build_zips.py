"""배포용 zip(build_zips.py): 들어갈 것과 들어가면 안 되는 것, CA 확인, 같은 입력 → 같은 해시, 압축을 푼 곳에서 import.

pip는 부르지 않는다(가짜 설치기가 최소 pg8000 흉내를 만든다). 실제 PyPI 휠로 확인하려면
BUILD_ZIPS_REAL_PIP=1 로 test_real_pip_build_imports_the_loader 를 켠다(네트워크 필요).
"""

import hashlib
import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone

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


def fake_installer(calls):
    """pip 대신: requirements를 기록하고 pg8000 흉내와 dist-info, 버려야 할 캐시를 만든다."""
    def install(requirements, target):
        calls.append(list(requirements))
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
def built(tmp_path, ca_file):
    calls = []
    out = tmp_path / "out"
    manifest = build_zips.build(out, ca_file, installer=fake_installer(calls), commit="test")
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
                assert (fn, name) == ("load_to_rds", "certs/global-bundle.pem")
            # 다른 함수의 코드가 섞이지 않는다
            assert parts[0] not in set(build_zips.FUNCTIONS) - {fn}, name


def test_only_the_loader_gets_packages_and_the_ca(built, ca_file):
    out, manifest, calls = built
    assert calls == [["pg8000==1.31.6", "scramp==1.5.0", "asn1crypto==1.5.1", "python-dateutil==2.9.0.post0",
                      "six==1.17.0"]]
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


def test_bundle_boto3_goes_into_every_zip(tmp_path, ca_file):
    calls = []
    manifest = build_zips.build(tmp_path / "out", ca_file, installer=fake_installer(calls), bundle_boto3=True,
                                commit="test")
    assert len(calls) == len(build_zips.FUNCTIONS)
    assert all(c[-2:] == ["boto3==1.43.121", "botocore==1.43.121"] for c in calls)
    assert manifest["boto3Bundled"] is True
    assert all("boto3/__init__.py" in names(tmp_path / "out" / f"{fn}.zip") for fn in build_zips.FUNCTIONS)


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
