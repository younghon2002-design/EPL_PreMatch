"""9-b 예측 배치: 팀원 모델(xg-poisson-v1)을 RDS 입력으로 돌려 원본 4종을 저장한다 (VPC 안, 외부 호출 없음).

흐름: RDS(matches·teams·match_stats·fduk_results, 읽기 전용 사용자) → 팀원 CLI 두 단계 → S3 원본 → load_to_rds(9-a)가 적재.
  1. python model/step3_model.py --predict-only        (팀원 daily_batch.py 3단계, MODEL_SOURCE=rds)
  2. python model/export_outputs.py --stamp <1의 계산 시각>   (4단계)
  수집·변환·브랜치 올리기(daily_batch 1·2·5)는 하지 않는다.

실행마다 새 폴더: model/의 DATA_DIR은 import 때 MODEL_DATA_DIR로 한 번 정해진다. 그래서 두 단계를 매번 새 자식
프로세스로 돌리고 MODEL_DATA_DIR = 이번 실행 폴더(run-*/data)를 넘긴다. warm 컨테이너가 다시 써도 지난 실행 파일을
읽지 않는다. 폴더는 끝나면 지우고, 시간 초과로 못 지운 지난 run-*는 다음 실행이 먼저 지운다(이 핸들러가 만든 것만:
표시 파일 RUN_MARKER가 있는 진짜 폴더. 링크·정션·표시 없는 폴더는 남기고 경고).

고정 입력(바뀌지 않음, data/라 커밋하지 않음. build_zips가 zip의 predict_batch/inputs/에 sha256을 확인해 넣는다):
  EPL_xG_538_2016-2023.xlsx  538 2016~2022 → 실행 폴더로 복사(DATA_DIR 안에서 읽는다)
  apifootball_matches.csv    API-Football 2025 이하 → MODEL_HISTORY_CSV로 그 자리에서 읽기만
DB 접속은 팀원 RdsSource가 lambdas/common/db.py로 한다(DB_URL·DB_USER·DB_PASSWORD 등을 자식이 물려받는다).

결과 키: raw/model-{predictions,ratings,simulation,performance}/{날짜}/{HHmmss}.{csv,json}. 시각 = 예측 CSV의 predicted_at
(예정 경기가 없으면 지금 초) = 결과 JSON의 asOf (9-a 규칙). 적재와 같은 parse로 예측 CSV는 export 전에, 결과 3종은
export 뒤에 검사하고, 검사가 하나라도 틀리면 아무것도 쓰지 않는다. CSV 먼저 쓴다. rds 입력이라 경기 키는
match_id·matchId다(적재가 둘 다 받는다).

export 단계만 실패하면(종료 코드 ≠ 0, 시간 초과, 남은 시간 없음) 검사를 통과한 예측 CSV만 저장하고 ExportFailed로
실패한다: 결과 3종은 없고 경기 예측은 계속 나온다(예: export 시간 초과. 팀원 export_outputs가 2026-12-11부터 0라운드
상태에서 멈추던 문제는 팀원 9f664e4로 해결, runbook 1-g '해결된 위험'). 예정 경기가 없어 CSV가 없으면 지금처럼 아무것도 쓰지 않는다. predict 단계가 실패하거나
export가 끝났는데 결과 파일이 없거나 틀리면 아무것도 쓰지 않는다.

실패: 예외를 ERROR 한 줄로 남기고(→ epl-failed-runs) 다시 던진다(Lambda Errors → epl-lambda-errors). 예측만 저장한
실행도 같다. DB 사용자가 읽기 전용이라 collection_runs 행은 없다(수집 함수가 예외로 끝날 때와 같은 한계,
lambdas/README '예측 배치').
"""

import csv
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from common import config, storage
from load_to_rds import model_predictions, model_results
from load_to_rds.base import ParseError

log = logging.getLogger(__name__)

FUNCTION_ROOT = Path(__file__).resolve().parents[1]      # Lambda: /var/task (zip 루트), 로컬: 리포/lambdas
ENTRY_POINTS = ("schedule", "session-start", "manual")
EXCEL = "EPL_xG_538_2016-2023.xlsx"
HISTORY = "apifootball_matches.csv"
RESULT_KINDS = ("ratings", "simulation", "performance")
RUN_PREFIX = "run-"
RUN_MARKER = ".epl-predict-batch-run"                     # 이 핸들러가 만든 실행 폴더의 표시 (지난 폴더는 이것만 지운다)
STEP_MARGIN_SECONDS = 20                                  # 자식 제한 시간 = Lambda 남은 시간 - 이만큼 (저장·정리 몫)
TAIL_LINES = 20


class PredictError(Exception):
    """모델 단계가 실패했다(종료 코드·stderr 끝을 담는다)."""


class ExportFailed(PredictError):
    """export 단계만 실패해 검사를 통과한 예측 CSV만 저장했다(결과 3종 없음). 실행은 실패로 끝난다(알람 둘)."""


def model_dir():
    """zip에는 루트에 model/, 리포에는 lambdas/ 옆에 model/."""
    inside = FUNCTION_ROOT / "model"
    return inside if inside.is_dir() else FUNCTION_ROOT.parent / "model"


def input_dir():
    """MODEL_INPUT_DIR → zip 안 predict_batch/inputs → 리포 data/model."""
    given = config.get("MODEL_INPUT_DIR")
    if given:
        return Path(given)
    inside = FUNCTION_ROOT / "predict_batch" / "inputs"
    return inside if inside.is_dir() else FUNCTION_ROOT.parent / "data" / "model"


def work_base():
    """실행 폴더를 만드는 곳. PREDICT_WORK_DIR → Lambda /tmp/predict-batch → 로컬 임시 폴더/epl-predict-batch."""
    given = config.get("PREDICT_WORK_DIR")
    if given:
        return Path(given)
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return Path("/tmp/predict-batch")
    return Path(tempfile.gettempdir()) / "epl-predict-batch"


def check_event(event):
    event = {} if event is None else event
    if not isinstance(event, dict):
        raise config.ConfigError("event must be an object")
    unknown = sorted(set(event) - {"entryPoint"})
    if unknown:
        raise config.ConfigError(f"unknown event keys {unknown} (only entryPoint)")
    entry = event.get("entryPoint", "manual")
    if entry not in ENTRY_POINTS:
        raise config.ConfigError(f"entryPoint must be one of {', '.join(ENTRY_POINTS)}")
    return entry


def inputs():
    folder = input_dir()
    paths = {name: folder / name for name in (EXCEL, HISTORY)}
    missing = [str(p) for p in paths.values() if not p.is_file()]
    if missing:
        raise config.ConfigError(f"model inputs not found: {missing} (MODEL_INPUT_DIR, lambdas/README '예측 배치')")
    return paths


def made_by_us(folder):
    """지난 실행 폴더로 지워도 되는가: 링크·정션이 아닌 진짜 폴더이고, 그 안에 이 핸들러의 표시 파일이 있다."""
    if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
        return False
    marker = folder / RUN_MARKER
    return marker.is_file() and not marker.is_symlink()


def new_run_dir(base):
    """지난 실행이 남긴 run-* 중 이 핸들러가 만든 것(made_by_us)만 지우고, 새 run-* 폴더를 만들어 표시한다.
    표시가 없는 run-*(사람이 만든 폴더, 링크)는 건드리지 않고 경고만 남긴다."""
    base.mkdir(parents=True, exist_ok=True)
    for old in base.glob(RUN_PREFIX + "*"):
        if made_by_us(old):
            shutil.rmtree(old, ignore_errors=True)
        elif old.is_dir() or old.is_symlink() or old.is_junction():
            log.warning("Left %s alone: not a run folder this handler made (no %s)", old, RUN_MARKER)
    work = Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=base))
    (work / RUN_MARKER).write_text("epl-predict-batch run folder (deleted by the next run if left behind)\n",
                                   encoding="utf-8")
    return work


def child_env(data_dir, history):
    source = os.environ.get("MODEL_SOURCE", "rds")
    if source != "rds":
        raise config.ConfigError(f"MODEL_SOURCE must be rds for the predict batch, got {source!r}")
    env = dict(os.environ)
    env.update({"MODEL_SOURCE": "rds", "MODEL_DATA_DIR": str(data_dir), "MODEL_HISTORY_CSV": str(history),
                "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
    # 팀원 RdsSource는 `from common import db`를 쓴다(Lambda에서는 함수 루트). 앞에 둔 기존 값(테스트 등)은 그대로 앞에
    env["PYTHONPATH"] = os.pathsep.join(p for p in (os.environ.get("PYTHONPATH"), str(FUNCTION_ROOT)) if p)
    return env


def remaining_seconds(context):
    if context is None or not hasattr(context, "get_remaining_time_in_millis"):
        return None
    return context.get_remaining_time_in_millis() / 1000 - STEP_MARGIN_SECONDS


def tail(output):
    """자식 출력의 끝 TAIL_LINES줄. 시간 초과(TimeoutExpired)의 출력은 text=True여도 bytes다(POSIX, 파이썬 문서)."""
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="replace")
    return "\n".join((output or "").strip().splitlines()[-TAIL_LINES:])


def timed_out(name, timeout, error):
    """시간 초과: 그때까지 받은 stdout·stderr 끝을 오류 문장에 담는다(어디서 멈췄는지 보이게)."""
    parts = [f"{name}: timed out after {timeout:.0f}s"]
    for label, output in (("stdout", error.stdout), ("stderr", error.stderr)):
        parts += [f"{label} (last {TAIL_LINES} lines):", tail(output) or "(none)"]
    return PredictError("\n".join(parts))


def run_step(name, args, cwd, env, context, run=subprocess.run):
    """모델 단계 하나를 자식 프로세스로. 표준 출력은 줄마다 INFO, 실패하면 PredictError(종료 코드 + stderr 끝)."""
    timeout = remaining_seconds(context)
    if timeout is not None and timeout <= 0:
        raise PredictError(f"{name}: no time left before the step")
    started = time.monotonic()
    try:
        r = run([sys.executable, *args], cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise timed_out(name, timeout, e) from e
    for line in (r.stdout or "").splitlines():
        if line.strip():
            log.info("[%s] %s", name, line)
    if r.returncode != 0:
        raise PredictError(f"{name} failed (exit {r.returncode}):\n{tail(r.stderr)}")
    return round(time.monotonic() - started, 1)


def computed_at(predictions_path, now):
    """예측 CSV의 predicted_at(모든 줄이 같다). 예정 경기가 없어 파일이 없으면 지금(초)."""
    if not predictions_path.is_file():
        return (now or datetime.now(timezone.utc)).replace(microsecond=0)
    with predictions_path.open(encoding="utf-8", newline="") as fp:
        first = next(csv.DictReader(fp), None)
    if first is None:
        raise PredictError(f"{predictions_path.name} has no rows")
    return datetime.fromisoformat(first["predicted_at"].replace("Z", "+00:00")).astimezone(timezone.utc)


def prediction_output(data_dir, at):
    """예측 CSV의 (source, 확장자, 바이트, 파싱 결과). 예정 경기가 없어 파일이 없으면 None. 적재와 같은 parse로 검사한다."""
    csv_path = data_dir / "predictions.csv"
    if not csv_path.is_file():
        return None
    body = csv_path.read_bytes()
    key = storage.raw_key(model_predictions.SOURCE, at, "csv")
    rows = model_predictions.parse({"key": key, "text": body.decode("utf-8-sig")})
    if rows.key_column != "match_id":
        raise ParseError(f"{key}: the predict batch reads RDS, so the match key must be match_id")
    return (model_predictions.SOURCE, "csv", body, rows)


def result_outputs(data_dir, at):
    """결과 JSON 3종의 (source, 확장자, 바이트, 파싱 결과). 없으면 PredictError, 틀리면 ParseError."""
    out = []
    tag = at.strftime("%Y%m%dT%H%M%SZ")
    for kind in RESULT_KINDS:
        path = data_dir / "outputs" / kind / f"{kind}_{tag}.json"
        if not path.is_file():
            raise PredictError(f"export_outputs did not write {path.relative_to(data_dir).as_posix()}")
        body = path.read_bytes()
        source = f"model-{kind}"
        key = storage.raw_key(source, at, "json")
        [result] = model_results.parse({"key": key, "payload": json.loads(body.decode("utf-8"))})
        if result.match_key == "fixtureId":
            raise ParseError(f"{key}: the predict batch reads RDS, so matches must be matchId")
        out.append((source, "json", body, result))
    return out


def save(store, files, at):
    """목록 순서대로 저장한다(예측 CSV가 먼저). source → 키."""
    return {source: storage.save_raw_bytes(store, source, body, ext, at) for source, ext, body, _ in files}


def predictions_only(store, predictions, at, error):
    """export 단계만 실패했을 때: 검사를 통과한 예측 CSV를 저장하고 던질 예외를 돌려준다. 첫 줄이 무엇을 했는지,
    그 뒤가 export의 원래 오류(종료 코드·stderr 끝)다. 저장도 실패하면 두 오류를 함께 담은 PredictError."""
    try:
        key = save(store, [predictions], at)[predictions[0]]
    except Exception as e:  # noqa: BLE001 - export의 원래 오류를 잃지 않게 함께 남긴다
        return PredictError(f"export failed and saving the predictions failed too ({type(e).__name__}: {e})\n{error}")
    return ExportFailed(f"export failed, saved the predictions only ({key}); ratings, simulation and performance "
                        f"were not written\n{error}")


def summary_of(entry, at, written, files, durations):
    payload = {source: parsed for source, _, _, parsed in files}
    sim = payload["model-simulation"].payload
    perf = payload["model-performance"].payload
    preds = payload.get(model_predictions.SOURCE)
    return {"status": "success", "entryPoint": entry, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "keys": written,
            "predictions": len(preds) if preds is not None else 0, "afterRound": sim.get("afterRound"),
            "remaining": sim.get("remaining"), "matchCount": perf.get("matchCount"), "durations": durations}


def handler(event, context, store=None, run=subprocess.run, now=None):
    entry = check_event(event)
    started = time.monotonic()
    work = None
    try:
        store = store or storage.from_env()
        paths = inputs()
        work = new_run_dir(work_base())
        data = work / "data"
        data.mkdir()
        shutil.copyfile(paths[EXCEL], data / EXCEL)
        env = child_env(data, paths[HISTORY])
        code = model_dir()
        durations = {"predict": run_step("predict", [str(code / "step3_model.py"), "--predict-only"], work, env,
                                         context, run)}
        at = computed_at(data / "predictions.csv", now)
        predictions = prediction_output(data, at)              # export 전에 검사: export만 실패하면 이것만 저장한다
        try:
            durations["export"] = run_step("export", [str(code / "export_outputs.py"), "--stamp",
                                                      at.strftime("%Y%m%dT%H%M%SZ")], work, env, context, run)
        except PredictError as e:
            if predictions is None:
                raise
            raise predictions_only(store, predictions, at, e) from e
        files = ([predictions] if predictions else []) + result_outputs(data, at)
        written = save(store, files, at)
        durations["total"] = round(time.monotonic() - started, 1)
        result = summary_of(entry, at, written, files, durations)
        log.info("Predict batch %s: %s", entry, json.dumps(result, ensure_ascii=False))
        return result
    except Exception as e:
        log.error("Predict batch failed (%s): %s: %s", entry, type(e).__name__, e)
        raise
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
