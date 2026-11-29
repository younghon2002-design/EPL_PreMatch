"""팀원 코드 model/step1_adjusted_xg.py의 MODEL_DATA_DIR 한 줄(9-b): 환경변수가 없거나 비면 바꾸기 전과 같다.

리포 밖 임시 폴더에 model/을 두 벌 복사한다. old는 그 한 줄만 바꾸기 전 문장으로 되돌린 것, new는 지금 그대로다.
두 트리에서 자식 프로세스로 모듈을 import해 모든 경로 상수를 트리 기준 상대 경로로 비교한다.
팀원 PC 배치(csv 모드)는 이 경로들로만 data 폴더를 고르므로, 경로가 같으면 결과도 같다.
실제 실행 결과(파일 바이트) 대조는 test_predict_batch.py가 테스트 DB로 한다. DB·네트워크·data/ 없이 돈다.
"""

import difflib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import LAMBDAS_DIR

MODEL_DIR = LAMBDAS_DIR.parent / "model"
NEW_LINE = ('DATA_DIR = os.environ.get("MODEL_DATA_DIR") or os.path.join(os.path.dirname(os.path.dirname('
            'os.path.abspath(__file__))), "data", "model")')
OLD_LINE = 'DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "model")'
MODEL_ENV = ("MODEL_DATA_DIR", "MODEL_HISTORY_CSV", "MODEL_SOURCE")

# 자식 프로세스: 트리의 model/을 sys.path 앞에 두고 import → 경로 상수를 트리 기준 상대 경로로 출력
PROBE = r"""
import json, os, sys
root = os.path.abspath(sys.argv[1])
sys.path.insert(0, os.path.join(root, "model"))
import step1_adjusted_xg as s1, step3_model as s3, export_outputs as eo, evaluation as ev, sources, convert_apifootball as cv

def rel(p):
    p = os.path.abspath(p)
    return os.path.relpath(p, root).replace(os.sep, "/") if p.startswith(root) else "OUTSIDE:" + p.replace(os.sep, "/")

out = {
    "step1.DATA_DIR": s1.DATA_DIR, "step1.DATA_PATH": s1.DATA_PATH, "step1.API_PATH": s1.API_PATH,
    "step3.DATA_DIR": s3.DATA_DIR, "step3.FIXTURES_FILE": s3.FIXTURES_FILE, "step3.MODEL_FILE": s3.MODEL_FILE,
    "step3.ELO_WARMUP_GLOB": s3.ELO_WARMUP_GLOB, "export.DATA_DIR": eo.DATA_DIR, "export.OUT_DIR": eo.OUT_DIR,
    "evaluation.ODDS_DIR": ev.ODDS_DIR, "CsvSource.data_dir": sources.CsvSource().data_dir,
    "RdsSource.history_csv": sources.RdsSource().history_csv, "convert.OUT_FILE": cv.OUT_FILE,
    "convert.FIXTURES_OUT": cv.FIXTURES_OUT, "convert.API_DIR": cv.API_DIR,
}
print(json.dumps({k: rel(v) for k, v in out.items()}, sort_keys=True))
"""


def copy_model(dst):
    dst.mkdir(parents=True)
    for p in MODEL_DIR.iterdir():
        if p.is_file() and p.suffix in (".py", ".json"):
            shutil.copyfile(p, dst / p.name)


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    base = tmp_path_factory.mktemp("model-trees")
    copy_model(base / "new" / "model")
    copy_model(base / "old" / "model")
    step1 = base / "old" / "model" / "step1_adjusted_xg.py"
    text = step1.read_text(encoding="utf-8")
    assert text.count(NEW_LINE) == 1, "step1_adjusted_xg.py의 DATA_DIR 줄이 예상과 다름 (이 테스트를 함께 고친다)"
    step1.write_text(text.replace(NEW_LINE, OLD_LINE), encoding="utf-8")
    return base / "old", base / "new"


def probe(root, **env):
    child = {k: v for k, v in os.environ.items() if k not in MODEL_ENV}
    child.update(env)
    child["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, "-I", "-c", PROBE, str(root)], env=child, cwd=root,
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_old_tree_differs_only_in_the_data_dir_line(trees):
    old, new = trees
    for p in sorted((new / "model").iterdir()):
        a = (old / "model" / p.name).read_text(encoding="utf-8").splitlines()
        b = p.read_text(encoding="utf-8").splitlines()
        changed = [line for line in difflib.unified_diff(a, b, lineterm="", n=0)
                   if line[:1] in "+-" and not line.startswith(("+++", "---"))]
        assert changed == ([] if p.name != "step1_adjusted_xg.py" else ["-" + OLD_LINE, "+" + NEW_LINE]), p.name


@pytest.mark.parametrize("env", [{}, {"MODEL_DATA_DIR": ""}], ids=["unset", "empty"])
def test_without_model_data_dir_every_path_is_unchanged(trees, env):
    old, new = trees
    before, after = probe(old, **env), probe(new, **env)
    assert after == before
    assert after["step1.DATA_DIR"] == "data/model"
    assert after["step3.MODEL_FILE"] == "model/model.json"
    assert after["export.OUT_DIR"] == "data/model/outputs"


def test_model_data_dir_moves_only_the_data_folder(trees, tmp_path):
    old, new = trees
    work = tmp_path / "work"
    before, after = probe(old), probe(new, MODEL_DATA_DIR=str(work))
    w = "OUTSIDE:" + str(work.resolve()).replace(os.sep, "/")
    moved = {"step1.DATA_DIR": w, "step1.DATA_PATH": w + "/EPL_xG_538_2016-2023.xlsx",
             "step1.API_PATH": w + "/apifootball_matches.csv", "step3.DATA_DIR": w,
             "step3.FIXTURES_FILE": w + "/fixtures.csv", "step3.ELO_WARMUP_GLOB": w + "/football_data/E0_*.csv",
             "export.DATA_DIR": w, "export.OUT_DIR": w + "/outputs", "evaluation.ODDS_DIR": w + "/football_data/odds",
             "CsvSource.data_dir": w}
    assert {k: v for k, v in after.items() if k in moved} == moved
    # 나머지(model.json, convert 경로, RdsSource 기본 CSV)는 리포 기준 그대로 (RdsSource는 MODEL_HISTORY_CSV로 바꾼다)
    assert {k: v for k, v in after.items() if k not in moved} == {k: v for k, v in before.items() if k not in moved}
    assert probe(old, MODEL_DATA_DIR=str(work)) == before    # 옛 코드는 환경변수를 모른다 (이 테스트가 차이를 볼 수 있다)
