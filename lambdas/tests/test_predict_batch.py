"""예측 배치 Lambda(predict_batch, 9-b): 팀원 모델을 RDS 입력으로 돌려 원본 4종 → load_to_rds 적재.

합성 데이터(predict_batch_data.py, 실제 크기)를 Testcontainers PostgreSQL에 넣고, 읽기 전용 사용자 epl_predict로
- 핸들러 한 번 (자식 PYTHONPATH의 sitecustomize가 scikit-learn·scipy import를 막는다: Lambda zip에 없으므로)
- 팀원 CLI를 리포 model/ 사본 두 벌에서 그대로 (step3_model.py --predict-only → export_outputs.py --stamp)
    new = 지금 model/, old = MODEL_DATA_DIR 한 줄만 바꾸기 전으로 되돌린 것. 둘 다 MODEL_DATA_DIR 없이(트리의 data/model)
를 돌려 비교한다. 핸들러 단위 동작(실행 폴더·쓰기 전 검사·실패)은 실제 결과 바이트를 내놓는 가짜 자식으로 본다.
이 모듈은 함수 단위 connect·query 픽스처를 쓰지 않는다(그 정리가 모듈 데이터를 지우므로). 네트워크·data/ 없이 돈다.
"""

import csv
import io
import json
import logging
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pg8000.native
import pytest
from moto import mock_aws

import predict_batch_data as data
from common import config, storage
from conftest import LAMBDAS_DIR, PREDICT_ROLE_SQL, PREDICT_TEST_PASSWORD, run_sql_file
from load_to_rds import handler as loader
from load_to_rds.base import ParseError
from predict_batch import handler as pb
from test_model_data_dir import NEW_LINE, OLD_LINE, copy_model

REPO = LAMBDAS_DIR.parent
TOL = 1e-9
KINDS = ("ratings", "simulation", "performance")
SOURCES = ("model-predictions", "model-ratings", "model-simulation", "model-performance")
CLEAR = ("TRUNCATE matches, standings, collection_runs, players, fduk_results, team_elo, model_results, news_articles "
         "RESTART IDENTITY CASCADE")
BLOCKER = '''import sys


class _NotInTheLambdaZip:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("sklearn", "scipy"):
            raise ImportError(name + " is not in the predict_batch zip (test blocker)")
        return None


sys.meta_path.insert(0, _NotInTheLambdaZip())
'''


def db_env(pg, user, password):
    return {"DB_URL": f"jdbc:postgresql://{pg['host']}:{pg['port']}/{pg['database']}", "DB_USER": user,
            "DB_PASSWORD": password, "DB_SSLMODE": "disable"}


def run_cli(tree, pg, stamp=None, step="predict"):
    """팀원이 하듯 트리의 model/ 스크립트를 그대로 실행 (MODEL_DATA_DIR·MODEL_HISTORY_CSV 없음 → 트리의 data/model)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("MODEL_") and k != "PYTHONPATH"}
    env.update(db_env(pg, "epl_predict", PREDICT_TEST_PASSWORD), MODEL_SOURCE="rds", PYTHONIOENCODING="utf-8",
               PYTHONPATH=str(LAMBDAS_DIR))       # 리포에서는 RdsSource가 ROOT/lambdas를 찾는다. 사본 트리에는 없어서
    args = ["model/step3_model.py", "--predict-only"] if step == "predict" else ["model/export_outputs.py", "--stamp", stamp]
    r = subprocess.run([sys.executable, *args], cwd=tree, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=1800)
    assert r.returncode == 0, r.stderr[-3000:]


def make_tree(base, name, inputs, old=False):
    tree = base / name
    copy_model(tree / "model")
    if old:
        step1 = tree / "model" / "step1_adjusted_xg.py"
        text = step1.read_text(encoding="utf-8")
        assert text.count(NEW_LINE) == 1
        step1.write_text(text.replace(NEW_LINE, OLD_LINE), encoding="utf-8")
    (tree / "data" / "model").mkdir(parents=True)
    for p in inputs.iterdir():
        shutil.copyfile(p, tree / "data" / "model" / p.name)
    return tree


def tree_files(tree):
    """트리 data/model 아래에서 실행이 만든 파일 → 바이트 (입력 두 개 제외)."""
    root = tree / "data" / "model"
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and p.name not in (pb.EXCEL, pb.HISTORY)}


@pytest.fixture(scope="module")
def batch(pg, tmp_path_factory):
    base = tmp_path_factory.mktemp("predict-batch")
    con = pg8000.native.Connection(**pg)
    con.run(CLEAR)
    run_sql_file(con, PREDICT_ROLE_SQL)
    con.run(f"ALTER ROLE epl_predict PASSWORD '{PREDICT_TEST_PASSWORD}'")
    info = data.build(con, base / "inputs")
    (base / "blocker").mkdir()
    (base / "blocker" / "sitecustomize.py").write_text(BLOCKER, encoding="utf-8")
    store = storage.LocalStorage(base / "store")
    with pytest.MonkeyPatch.context() as mp:
        for name, value in {**db_env(pg, "epl_predict", PREDICT_TEST_PASSWORD), "MODEL_INPUT_DIR": str(base / "inputs"),
                            "PREDICT_WORK_DIR": str(base / "work"), "PYTHONPATH": str(base / "blocker")}.items():
            mp.setenv(name, value)
        mp.delenv("MODEL_SOURCE", raising=False)
        result = pb.handler({"entryPoint": "manual"}, None, store=store)
    stamp = datetime.fromisoformat(result["at"].replace("Z", "+00:00")).strftime("%Y%m%dT%H%M%SZ")
    trees = {}
    for name in ("new", "old"):
        trees[name] = make_tree(base, name, base / "inputs", old=name == "old")
        run_cli(trees[name], pg)
        run_cli(trees[name], pg, stamp, step="export")
    yield {"pg": pg, "base": base, "info": info, "store": store, "result": result, "stamp": stamp, "trees": trees}
    con.run(CLEAR)
    con.close()


def stored(batch, source):
    return storage.load_raw_bytes(batch["store"], batch["result"]["keys"][source])


def rows_of(body):
    return list(csv.DictReader(io.StringIO(body.decode("utf-8"))))


def same_numbers(a, b, path="$"):
    """같은 모양이고 숫자는 TOL 안, 나머지는 같다. 다른 곳이 있으면 경로를 돌려준다."""
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return f"{path}: keys {sorted(a)} != {sorted(b)}"
        return next((d for k in a if (d := same_numbers(a[k], b[k], f"{path}.{k}"))), None)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} != {len(b)}"
        return next((d for i, (x, y) in enumerate(zip(a, b)) if (d := same_numbers(x, y, f"{path}[{i}]"))), None)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return None if math.isclose(a, b, rel_tol=0, abs_tol=TOL) else f"{path}: {a} != {b}"
    return None if a == b else f"{path}: {a!r} != {b!r}"


def number(cell):
    try:
        return float(cell)
    except ValueError:
        return None


# 실제 모델 (모듈에서 한 번)

def test_the_handler_writes_four_outputs_at_one_time(batch):
    result, at = batch["result"], batch["result"]["at"]
    assert result["status"] == "success" and set(result["keys"]) == set(SOURCES)
    times = {storage.key_time(k) for k in result["keys"].values()}
    assert times == {datetime.fromisoformat(at.replace("Z", "+00:00"))}
    rows = rows_of(stored(batch, "model-predictions"))
    assert {r["predicted_at"] for r in rows} == {at} and {r["model_version"] for r in rows} == {"xg-poisson-v1"}
    assert len(rows) == result["predictions"] == batch["info"]["upcoming"] == 20
    assert "match_id" in rows[0] and "fixture_id" not in rows[0]
    for kind in KINDS:
        assert json.loads(stored(batch, f"model-{kind}"))["asOf"] == at
    assert result["afterRound"] == data.FINISHED_ROUNDS and result["matchCount"] == batch["info"]["finished"]
    assert set(result["durations"]) == {"predict", "export", "total"}


def test_the_handler_matches_the_team_cli(batch):
    """같은 DB·같은 입력에서 핸들러 결과 = 팀원 CLI 결과 (확률 등 숫자 1e-9, 그 밖은 같음. predicted_at만 실행 시각)."""
    new = tree_files(batch["trees"]["new"])
    ours = rows_of(stored(batch, "model-predictions"))
    theirs = rows_of(new["predictions.csv"])
    assert list(ours[0]) == list(theirs[0]) and len(ours) == len(theirs)
    for a, b in zip(ours, theirs):
        for column in a:
            if column == "predicted_at":
                continue
            x, y = number(a[column]), number(b[column])
            if x is not None and y is not None:
                assert abs(x - y) <= TOL, (column, a[column], b[column])
            else:
                assert a[column] == b[column], column
    for kind in KINDS:
        theirs_json = json.loads(new[f"outputs/{kind}/{kind}_{batch['stamp']}.json"])
        assert same_numbers(json.loads(stored(batch, f"model-{kind}")), theirs_json) is None


def test_without_model_data_dir_the_files_are_byte_identical_to_the_old_model(batch):
    """MODEL_DATA_DIR이 없으면 바꾸기 전 model/과 같은 파일 이름·바이트 (예측 CSV는 실행 시각 predicted_at 한 칸만 다르다)."""
    old, new = tree_files(batch["trees"]["old"]), tree_files(batch["trees"]["new"])
    renamed = lambda files: {(n if not n.startswith("predictions_history/") else "predictions_history/*"): b
                             for n, b in files.items()}
    assert sorted(renamed(old)) == sorted(renamed(new))
    for name in renamed(new):
        a, b = renamed(old)[name], renamed(new)[name]
        if name.startswith("predictions"):          # predictions.csv와 이력 사본
            ta, tb = rows_of(a)[0]["predicted_at"], rows_of(b)[0]["predicted_at"]
            a, b = a.replace(ta.encode(), b"<T>"), b.replace(tb.encode(), b"<T>")
            assert a.count(b"<T>") == len(rows_of(new["predictions.csv"]))    # 그 칸 말고는 같은 바이트
        assert a == b, name


def test_the_outputs_pass_the_aws_sanity_checks(batch):
    """runbook 1-g의 확인과 같은 값 범위."""
    rows = rows_of(stored(batch, "model-predictions"))
    for r in rows:
        probs = [float(r[c]) for c in ("p_home", "p_draw", "p_away")]
        assert abs(sum(probs) - 1) <= 1e-6 and all(0.02 <= p <= 0.95 for p in probs)
    sim = json.loads(stored(batch, "model-simulation"))
    assert len(sim["items"]) == 20 and sim["simulations"] == 10_000
    for field, total in (("title", 1), ("top4", 4), ("relegation", 3)):
        assert abs(sum(i[field] for i in sim["items"]) - total) <= 0.003
    ratings = json.loads(stored(batch, "model-ratings"))
    assert len(ratings["items"]) == 20
    assert all(1200 <= i["elo"] <= 1900 and 0.3 <= i["att"] <= 3 and 0.3 <= i["dfn"] <= 3 for i in ratings["items"])


@pytest.fixture(scope="module")
def loaded(batch):
    pg = batch["pg"]
    result = loader.handler({"mode": "pending", "days": 2, "sources": list(SOURCES), "entryPoint": "manual"}, None,
                            store=batch["store"], connect=lambda: pg8000.native.Connection(**pg))
    con = pg8000.native.Connection(**pg)
    yield result, con
    con.close()


def test_the_loader_loads_the_four_outputs(batch, loaded):
    result, con = loaded
    at = datetime.fromisoformat(batch["result"]["at"].replace("Z", "+00:00"))
    assert result["loaded"] == 4 and result["success"] == 4
    assert con.run("SELECT status, count(*) FROM collection_runs WHERE source = 'model-batch' GROUP BY 1") == [
        ["success", 4]]
    history = con.run("SELECT count(*), count(fixture_id), min(predicted_at), max(predicted_at) FROM prediction_history "
                      "WHERE model_version = 'xg-poisson-v1'")
    assert history == [[20, 0, at, at]]                           # Lambda 행은 fixture_id가 없다
    shown = con.run("SELECT p.match_id FROM predictions p JOIN matches m USING (match_id) "
                    "WHERE p.model_version = 'xg-poisson-v1' AND p.predicted_at = :t AND m.kickoff_at > :t", t=at)
    assert len(shown) == 20
    results = con.run("SELECT kind, generated_at, payload->>'asOf' FROM model_results ORDER BY kind")
    assert results == [[k, at, batch["result"]["at"]] for k in ("performance", "ratings", "simulation")]
    [[key_match]] = con.run("SELECT payload->'keyMatch' FROM model_results WHERE kind = 'simulation'")
    if key_match is not None:                                   # 응답 모양이 PC 파일과 같다 (예정 경기라 fixtureId null)
        assert key_match["fixtureId"] is None and isinstance(key_match["matchId"], int)


def test_the_blocker_really_blocks(batch):
    env = {**os.environ, "PYTHONPATH": str(batch["base"] / "blocker")}
    r = subprocess.run([sys.executable, "-c", "import sklearn"], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "not in the predict_batch zip" in r.stderr


# 핸들러 동작 (가짜 자식: 실제 결과 바이트를 쓴다)

class FakeModel:
    """subprocess.run 대신. 실행마다 받은 MODEL_DATA_DIR과 그 안의 파일 목록을 적고, 실제 batch 결과를 그 폴더에 쓴다."""

    def __init__(self, batch, predictions=True, fail=None, as_of=None, change=None, csv_change=None):
        self.batch, self.predictions, self.fail, self.as_of, self.change = batch, predictions, fail, as_of, change
        self.csv_change = csv_change or (lambda body: body)
        self.calls = []

    def __call__(self, args, cwd, env, **kwargs):
        folder = Path(env["MODEL_DATA_DIR"])
        script = Path(args[1]).name
        self.calls.append({"script": script, "data": folder, "files": sorted(p.name for p in folder.rglob("*")),
                           "env": env, "timeout": kwargs.get("timeout")})
        if self.fail == script:
            return subprocess.CompletedProcess(args, 1, "started\n", "Traceback (most recent call last):\nRuntimeError: boom")
        if script == "step3_model.py" and self.predictions:
            (folder / "predictions.csv").write_bytes(self.csv_change(stored(self.batch, "model-predictions")))
        if script == "export_outputs.py":
            stamp = args[-1]
            for kind in KINDS:
                body = stored(self.batch, f"model-{kind}").decode("utf-8")
                if self.as_of:
                    body = body.replace(self.batch["result"]["at"], self.as_of)
                if self.change and self.change[0] == kind:
                    body = self.change[1](body)
                out = folder / "outputs" / kind / f"{kind}_{stamp}.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(body.encode("utf-8"))      # 팀원 export처럼 LF 그대로
        return subprocess.CompletedProcess(args, 0, "[모델] line\n", "")


@pytest.fixture
def unit(batch, tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_INPUT_DIR", str(batch["base"] / "inputs"))
    monkeypatch.setenv("PREDICT_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.delenv("MODEL_SOURCE", raising=False)
    return storage.LocalStorage(tmp_path / "store"), tmp_path / "work"


def written(store):
    return sorted(k for s in SOURCES for k in storage.keys_of(store, s))


def left_run(folder):
    """시간 초과로 남은 이 핸들러의 실행 폴더 (표시 파일 + 지난 결과)."""
    (folder / "data").mkdir(parents=True)
    (folder / pb.RUN_MARKER).write_text("epl-predict-batch\n", encoding="utf-8")
    (folder / "data" / "predictions.csv").write_text("old", encoding="utf-8")


def test_each_run_gets_a_new_folder_and_leaves_none(batch, unit):
    store, work = unit
    left_run(work / "run-left-by-a-timeout")
    (work / "not-ours").mkdir()
    first, second = FakeModel(batch), FakeModel(batch, predictions=False, as_of="2030-01-01T00:00:00Z")
    pb.handler({}, None, store=store, run=first)
    other = storage.LocalStorage(store.root / "second")
    later = pb.handler({}, None, store=other, run=second, now=datetime(2030, 1, 1, tzinfo=timezone.utc))
    folders = {c["data"] for c in first.calls} | {c["data"] for c in second.calls}
    assert len({c["data"] for c in first.calls}) == 1 and len(folders) == 2          # 실행 안에서는 같고, 실행마다 다르다
    assert second.calls[0]["files"] == [pb.EXCEL]                                  # 지난 실행 파일 없음 (엑셀만)
    assert sorted(p.name for p in work.iterdir()) == ["not-ours"]                    # 이번 것·지난 것 모두 지웠다
    assert later["predictions"] == 0 and later["at"] == "2030-01-01T00:00:00Z"
    assert set(later["keys"]) == set(SOURCES) - {"model-predictions"}                # 예정 경기가 없으면 결과 3종만


def make_link(link, target):
    """폴더 링크 (Windows는 정션: 관리자 권한 없이 된다). 만들 수 없으면 None."""
    try:
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    except (OSError, ImportError):
        return None
    return link


def test_only_run_folders_this_handler_made_are_removed(tmp_path, caplog):
    """L6: 이름이 run-*여도 표시 파일이 없는 폴더, 다른 곳을 가리키는 링크는 지우지 않는다."""
    base, elsewhere = tmp_path / "work", tmp_path / "elsewhere"
    left_run(base / "run-ours")
    (base / "run-someone-else").mkdir()
    (base / "run-someone-else" / "notes.txt").write_text("keep", encoding="utf-8")
    left_run(elsewhere)                                   # 표시 파일이 있어도 링크 너머는 지우지 않는다
    link = make_link(base / "run-link", elsewhere)
    new = pb.new_run_dir(base)
    expected = {"run-someone-else", new.name} | ({"run-link"} if link else set())
    assert {p.name for p in base.iterdir()} == expected
    assert (base / "run-someone-else" / "notes.txt").is_file() and (elsewhere / "data" / "predictions.csv").is_file()
    assert (new / pb.RUN_MARKER).is_file() and pb.made_by_us(new)
    warned = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warned) == (2 if link else 1) and all(pb.RUN_MARKER in w for w in warned)


def test_the_child_gets_the_model_settings(batch, unit, monkeypatch):
    store, _ = unit
    monkeypatch.setenv("PYTHONPATH", "first-on-path")
    fake = FakeModel(batch)
    pb.handler({"entryPoint": "schedule"}, None, store=store, run=fake)
    env = fake.calls[0]["env"]
    assert env["MODEL_SOURCE"] == "rds" and env["MODEL_DATA_DIR"] == str(fake.calls[0]["data"])
    assert env["MODEL_HISTORY_CSV"] == str(batch["base"] / "inputs" / "apifootball_matches.csv")
    assert env["PYTHONPATH"].split(os.pathsep) == ["first-on-path", str(LAMBDAS_DIR)]
    assert [c["script"] for c in fake.calls] == ["step3_model.py", "export_outputs.py"]


def test_a_failed_predict_step_writes_nothing(batch, unit):
    store, work = unit
    with pytest.raises(pb.PredictError, match=r"^predict failed \(exit 1\):\nTraceback.*\nRuntimeError: boom$") as raised:
        pb.handler({}, None, store=store, run=FakeModel(batch, fail="step3_model.py"))
    assert type(raised.value) is pb.PredictError
    assert written(store) == [] and list(work.iterdir()) == []


def error_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def test_a_failed_export_saves_the_checked_predictions_only(batch, unit, caplog):
    """H1 보험: export만 실패하면 예측 CSV는 저장하고 실패로 끝난다 (ERROR 한 줄 + 예외 = 알람 둘)."""
    store, work = unit
    with pytest.raises(pb.ExportFailed) as raised:
        pb.handler({"entryPoint": "schedule"}, None, store=store, run=FakeModel(batch, fail="export_outputs.py"))
    [key] = written(store)
    assert key == batch["result"]["keys"]["model-predictions"]                    # 같은 계산 시각의 같은 키
    assert storage.load_raw_bytes(store, key) == stored(batch, "model-predictions")
    lines = str(raised.value).splitlines()
    assert lines[0] == (f"export failed, saved the predictions only ({key}); ratings, simulation and performance "
                        "were not written")
    assert lines[1] == "export failed (exit 1):" and lines[-1] == "RuntimeError: boom"
    [error] = error_lines(caplog)
    assert error.startswith("Predict batch failed (schedule): ExportFailed: export failed, saved the predictions only")
    assert list(work.iterdir()) == []


class Shrinking:
    """Lambda context: 부를 때마다 다음 남은 시간(초)."""

    def __init__(self, *seconds):
        self.seconds = list(seconds)

    def get_remaining_time_in_millis(self):
        return int(self.seconds.pop(0) * 1000)


def test_no_time_left_for_the_export_also_saves_the_predictions(batch, unit):
    store, _ = unit
    fake = FakeModel(batch)
    with pytest.raises(pb.ExportFailed, match=r"(?s)saved the predictions only.*\nexport: no time left before the step$"):
        pb.handler({}, Shrinking(300, pb.STEP_MARGIN_SECONDS), store=store, run=fake)
    assert [c["script"] for c in fake.calls] == ["step3_model.py"]
    assert [storage.source_of(k) for k in written(store)] == ["model-predictions"]


@pytest.mark.parametrize("as_bytes", [True, False], ids=["posix-bytes", "windows-text"])
def test_a_timed_out_step_keeps_the_end_of_its_output(batch, unit, caplog, as_bytes):
    """L3: 시간 초과에도 stdout·stderr 끝 20줄이 오류 문장(→ ERROR 로그)에 남는다. POSIX는 bytes, Windows는 str로 온다."""
    from conftest import LambdaContext
    store, _ = unit
    out = "\n".join(f"out {i}" for i in range(30))
    err = "\n".join(f"err {i}" for i in range(29)) + "\n마지막 줄"

    def run(args, **kwargs):
        def as_output(text):
            return text.encode("utf-8") if as_bytes else text
        raise subprocess.TimeoutExpired(args, kwargs["timeout"], output=as_output(out), stderr=as_output(err))

    with pytest.raises(pb.PredictError) as raised:
        pb.handler({}, LambdaContext(300), store=store, run=run)
    lines = str(raised.value).splitlines()
    assert lines[0] == f"predict: timed out after {300 - pb.STEP_MARGIN_SECONDS}s"
    assert lines[1] == "stdout (last 20 lines):" and lines[2:22] == [f"out {i}" for i in range(10, 30)]
    assert lines[22] == "stderr (last 20 lines):" and lines[23:] == [f"err {i}" for i in range(10, 29)] + ["마지막 줄"]
    [error] = error_lines(caplog)
    assert "out 29" in error and error.endswith("마지막 줄")
    assert written(store) == []


def test_a_timeout_without_output_says_so(batch, unit):
    from conftest import LambdaContext
    store, _ = unit

    def run(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    with pytest.raises(pb.PredictError, match=r"\nstdout \(last 20 lines\):\n\(none\)\nstderr \(last 20 lines\):\n\(none\)$"):
        pb.handler({}, LambdaContext(300), store=store, run=run)


def test_a_failed_export_without_upcoming_matches_writes_nothing(batch, unit):
    store, _ = unit
    with pytest.raises(pb.PredictError, match=r"^export failed \(exit 1\):") as raised:
        pb.handler({}, None, store=store, run=FakeModel(batch, predictions=False, fail="export_outputs.py"))
    assert type(raised.value) is pb.PredictError and written(store) == []


def test_when_saving_the_predictions_fails_too_both_errors_are_kept(batch, unit, caplog):
    _, work = unit

    class FullDisk(storage.LocalStorage):
        def put(self, key, body):
            raise storage.StorageError("disk full (test)")

    with pytest.raises(pb.PredictError) as raised:
        pb.handler({}, None, store=FullDisk(work.parent / "full"), run=FakeModel(batch, fail="export_outputs.py"))
    assert type(raised.value) is pb.PredictError
    lines = str(raised.value).splitlines()
    assert lines[0] == "export failed and saving the predictions failed too (StorageError: disk full (test))"
    assert lines[1] == "export failed (exit 1):" and lines[-1] == "RuntimeError: boom"
    assert len(error_lines(caplog)) == 1


def test_the_predictions_are_checked_before_the_export_runs(batch, unit):
    store, _ = unit
    fake = FakeModel(batch, csv_change=lambda body: body.replace(b"xg-poisson-v1", b"xg-poisson-v9"))
    with pytest.raises(ParseError, match="unknown model_version 'xg-poisson-v9'"):
        pb.handler({}, None, store=store, run=fake)
    assert [c["script"] for c in fake.calls] == ["step3_model.py"] and written(store) == []


@pytest.mark.parametrize(("kind", "change", "message"), [
    ("ratings", lambda b: b.replace('"modelVersion": "xg-poisson-v1"', '"modelVersion": "xg-poisson-v2"'), "unknown"),
    ("performance", lambda b: b.replace('"matchId"', '"fixtureId"'), "must be matchId"),
    ("simulation", lambda b: b.replace('"asOf": "', '"asOf": "1999'), "asOf"),
], ids=["version", "fixture-key", "as-of"])
def test_a_bad_output_writes_nothing(batch, unit, kind, change, message):
    store, _ = unit
    with pytest.raises(ParseError, match=message):
        pb.handler({}, None, store=store, run=FakeModel(batch, change=(kind, change)))
    assert written(store) == []                                   # 예측 CSV도 쓰지 않았다 (검사가 쓰기보다 먼저)


def test_the_steps_get_the_lambda_time_left(batch, unit):
    from conftest import LambdaContext
    store, _ = unit
    fake = FakeModel(batch)
    pb.handler({}, LambdaContext(300), store=store, run=fake)
    assert [c["timeout"] for c in fake.calls] == [300 - pb.STEP_MARGIN_SECONDS] * 2
    with pytest.raises(pb.PredictError, match="no time left"):
        pb.handler({}, LambdaContext(pb.STEP_MARGIN_SECONDS), store=store, run=FakeModel(batch))


@pytest.mark.parametrize(("event", "message"), [
    ([], "must be an object"), ({"entryPoint": "cron"}, "entryPoint must be one of"),
    ({"entryPoint": "manual", "days": 2}, "unknown event keys"),
])
def test_bad_events_fail_before_anything(batch, unit, event, message):
    store, work = unit
    fake = FakeModel(batch)
    with pytest.raises(config.ConfigError, match=message):
        pb.handler(event, None, store=store, run=fake)
    assert fake.calls == [] and not work.exists()


def test_settings_that_would_change_the_inputs_fail(batch, unit, monkeypatch, tmp_path):
    store, _ = unit
    monkeypatch.setenv("MODEL_SOURCE", "csv")
    with pytest.raises(config.ConfigError, match="MODEL_SOURCE must be rds"):
        pb.handler({}, None, store=store, run=FakeModel(batch))
    monkeypatch.delenv("MODEL_SOURCE")
    monkeypatch.setenv("MODEL_INPUT_DIR", str(tmp_path / "empty"))
    with pytest.raises(config.ConfigError, match="model inputs not found"):
        pb.handler({}, None, store=store, run=FakeModel(batch))
    assert written(store) == []


def other_newlines(body):
    """같은 내용, 다른 바이트 (줄바꿈만 CRLF ↔ LF)."""
    crlf, lf = bytes([13, 10]), bytes([10])
    return body.replace(crlf, lf) if crlf in body else body.replace(lf, crlf)


def test_the_outputs_reach_s3_in_order(batch, unit, monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                        "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="epl-test")
        puts = []
        s3 = storage.S3Storage("epl-test", client=client)
        original = s3.put
        s3.put = lambda key, body: (puts.append(key), original(key, body))[1]
        result = pb.handler({}, None, store=s3, run=FakeModel(batch))
        assert [storage.source_of(k) for k in puts] == list(SOURCES)                  # 예측 CSV가 먼저
        for source, key in result["keys"].items():
            assert client.get_object(Bucket="epl-test", Key=key)["Body"].read() == stored(batch, source)
        again = pb.handler({}, None, store=s3, run=FakeModel(batch))                  # 같은 초·같은 바이트: 그대로 (멱등)
        assert again["keys"] == result["keys"]
        with pytest.raises(storage.StorageError):                                     # 같은 초·다른 바이트: 덮어쓰지 않는다
            pb.handler({}, None, store=s3, run=FakeModel(batch, csv_change=other_newlines))
