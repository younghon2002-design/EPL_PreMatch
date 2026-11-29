"""예측 배치(9-b) 시간·메모리 실측 (도구, Lambda zip에 들어가지 않는다).

    lambdas\\.venv\\Scripts\\python.exe lambdas\\tools\\measure_predict_batch.py --synthetic        # Docker 필요
    lambdas\\.venv\\Scripts\\python.exe lambdas\\tools\\measure_predict_batch.py                    # 지금 DB·입력으로

--synthetic: Testcontainers PostgreSQL에 마이그레이션 + 합성 데이터(tests/predict_batch_data.py, 실제 크기)를 넣고 잰다.
없으면 지금 환경변수의 DB(DB_URL·DB_USER·DB_PASSWORD, 리포 .env를 run_local처럼 읽음, 값은 출력하지 않음)와
MODEL_INPUT_DIR(기본 리포 data/model)로 잰다. 결과는 임시 폴더의 LocalStorage에만 쓴다(S3·리포 data/raw에 쓰지 않음).
출력(실행마다): 단계 시간(predict·export·total, 초), 자식 프로세스 최대 메모리, 부모 최대 메모리(MB).
Lambda의 Max Memory Used는 부모 + 그때 도는 자식이다(자식은 한 번에 하나). Windows는 PeakWorkingSetSize, Linux는 ru_maxrss.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAMBDAS_DIR))

MB = 1024 * 1024


def _windows_peak(handle=None):
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    if handle is None:
        handle = ctypes.windll.kernel32.GetCurrentProcess()
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.PeakWorkingSetSize


def parent_peak_mb():
    if os.name == "nt":
        return round(_windows_peak() / MB)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


# 자식이 자기 최대 메모리를 끝날 때 파일에 적는다. Windows venv의 python.exe는 진짜 인터프리터를 다시 띄우는 런처라
# 밖에서 재면 런처(약 11MB)만 잡힌다. 스크립트는 `python 스크립트`와 같게: argv, sys.path[0] = 스크립트 폴더, __main__
WRAPPER = r"""
import atexit, json, os, runpy, sys
def _peak():
    if os.name == "nt":
        sys.path.insert(0, os.environ["MEASURE_TOOLS_DIR"])
        from measure_predict_batch import _windows_peak
        return _windows_peak()
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
def _write():
    with open(os.environ["MEASURE_PEAK_FILE"], "w") as fp:
        json.dump(_peak(), fp)
atexit.register(_write)
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.path[0] = os.path.dirname(os.path.abspath(script))
runpy.run_path(script, run_name="__main__")
"""


class MeasuringRun:
    """subprocess.run 대신(핸들러의 run=). 자식(모델 단계)마다 최대 메모리를 적는다."""

    def __init__(self):
        self.children = []

    def __call__(self, args, cwd=None, env=None, timeout=None, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            peak_file = Path(tmp) / "peak.json"
            env = {**(env or os.environ), "MEASURE_PEAK_FILE": str(peak_file), "MEASURE_TOOLS_DIR": str(Path(__file__).parent)}
            r = subprocess.run([args[0], "-c", WRAPPER, *args[1:]], cwd=cwd, env=env, timeout=timeout,
                               capture_output=True, text=True, encoding=kwargs.get("encoding", "utf-8"),
                               errors=kwargs.get("errors", "replace"))
            peak = json.loads(peak_file.read_text()) if peak_file.is_file() else None
        self.children.append({"script": Path(args[1]).name, "peakMB": round(peak / MB) if peak else None})
        return subprocess.CompletedProcess(args, r.returncode, r.stdout, r.stderr)


def synthetic_db(stack):
    """Testcontainers PostgreSQL + 마이그레이션 + epl_predict + 합성 데이터. (env 변경, 입력 폴더)."""
    sys.path.insert(0, str(LAMBDAS_DIR / "tests"))
    import pg8000.native
    from testcontainers.community.postgres import PostgresContainer

    import conftest
    import predict_batch_data

    container = stack.enter_context(PostgresContainer("postgres:16", username="test", password="test", dbname="epl"))
    pg = {"host": container.get_container_host_ip(), "port": int(container.get_exposed_port(5432)), "user": "test",
          "password": "test", "database": "epl"}
    con = pg8000.native.Connection(**pg)
    try:
        for path in conftest.migration_files():
            for statement in conftest.split_sql(path.read_text(encoding="utf-8")):
                con.run(statement)
        conftest.record_migrations(con)
        conftest.run_sql_file(con, conftest.PREDICT_ROLE_SQL)
        con.run(f"ALTER ROLE epl_predict PASSWORD '{conftest.PREDICT_TEST_PASSWORD}'")
        inputs = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "inputs"
        info = predict_batch_data.build(con, inputs)
    finally:
        con.close()
    env = {"DB_URL": f"jdbc:postgresql://{pg['host']}:{pg['port']}/epl", "DB_USER": "epl_predict",
           "DB_PASSWORD": conftest.PREDICT_TEST_PASSWORD, "DB_SSLMODE": "disable", "MODEL_INPUT_DIR": str(inputs)}
    return env, info


def main(argv=None):
    from contextlib import ExitStack

    ap = argparse.ArgumentParser(description="예측 배치 시간·메모리 실측")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--synthetic", action="store_true", help="Testcontainers + 합성 데이터 (Docker 필요)")
    a = ap.parse_args(argv)
    with ExitStack() as stack:
        if a.synthetic:
            env, info = synthetic_db(stack)
            os.environ.update(env)
            print(f"합성 데이터: {json.dumps(info, ensure_ascii=False)}")
        else:
            import run_local
            run_local.load_dotenv(LAMBDAS_DIR.parent / ".env")
        from common import storage
        from predict_batch import handler as pb

        out = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        rows = []
        for i in range(a.runs):
            run = MeasuringRun()
            result = pb.handler({"entryPoint": "manual"}, None, store=storage.LocalStorage(out / str(i)), run=run)
            rows.append({"run": i + 1, "at": result["at"], "predictions": result["predictions"],
                         "durations": result["durations"], "children": run.children, "parentPeakMB": parent_peak_mb()})
            print(json.dumps(rows[-1], ensure_ascii=False))
        totals = sorted(r["durations"]["total"] for r in rows)
        child = max(c["peakMB"] for r in rows for c in r["children"])
        print(json.dumps({"runs": len(rows), "totalSecondsMedian": totals[len(totals) // 2], "totalSecondsMax": totals[-1],
                          "childPeakMB": child, "parentPeakMB": max(r["parentPeakMB"] for r in rows),
                          "python": sys.version.split()[0], "platform": sys.platform}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
