"""
모델 결과 파일을 model-outputs 브랜치에 올린다 (백엔드 A 작업이 이 브랜치에서 읽는다, 11-20 영훈과 합의)

  python model/publish_outputs.py --init     처음 한 번: 브랜치(main과 이력 없음)와 작업 폴더 만들기 + push
  python model/publish_outputs.py            매일 배치 끝: 새 파일만 추가 → commit → push
  python model/publish_outputs.py --dry-run  올릴 파일만 보여 주기

- 작업 폴더: 저장소 옆 '<저장소 이름>-model-outputs' (git worktree). 환경변수 MODEL_OUTPUTS_DIR로 바꿀 수 있다
  지금 작업 중인 브랜치(main, feature/...)는 건드리지 않는다
- 브랜치 안 구조 (파일 이름 시각 = 계산 시각 UTC = CSV 안 predicted_at)
    predictions/predictions_20261120T010203Z.csv   ← data/model/predictions_history/
    ratings/ratings_20261120T010203Z.json          ← data/model/outputs/ratings/   (export_outputs.py)
    simulation/simulation_20261120T010203Z.json    ← data/model/outputs/simulation/
    performance/performance_20261120T010203Z.json  ← data/model/outputs/performance/
- 한 번 올린 파일은 고치거나 지우지 않는다: 같은 이름에 다른 내용이 있으면 멈춘다
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data", "model")
BRANCH = "model-outputs"
WORKTREE = os.environ.get("MODEL_OUTPUTS_DIR") or os.path.join(os.path.dirname(ROOT), os.path.basename(ROOT) + "-model-outputs")

STAMP = r"\d{8}T\d{6}Z"
SOURCES = {   # 브랜치 안 폴더 → (원본 폴더, 파일 이름 규칙)
    "predictions": (os.path.join(DATA, "predictions_history"), rf"^predictions_{STAMP}\.csv$"),
    "ratings": (os.path.join(DATA, "outputs", "ratings"), rf"^ratings_{STAMP}\.json$"),
    "simulation": (os.path.join(DATA, "outputs", "simulation"), rf"^simulation_{STAMP}\.json$"),
    "performance": (os.path.join(DATA, "outputs", "performance"), rf"^performance_{STAMP}\.json$"),
}
NEED_COLS = {"predicted_at", "model_version", "home_apifootball_id", "away_apifootball_id", "p_home", "p_draw", "p_away"}
KEY_COLS = ("fixture_id", "match_id")   # 경기 키: csv 입력이면 fixture_id, rds 입력이면 match_id (sources.py) — 둘 중 하나

README = """# model-outputs

모델 배치 결과만 쌓는 브랜치예요 (main과 이력 없음). `model/publish_outputs.py`가 매일 배치 끝에 파일을 **추가만** 해요.
한 번 올린 파일은 고치거나 지우지 않아요.

| 폴더 | 내용 |
|---|---|
| `predictions/predictions_<시각>.csv` | 예정 경기 예측. 시각 = 계산 시각(UTC) = 파일 안 `predicted_at` |
| `ratings/ratings_<시각>.json` | 팀 레이팅·추이 (`/api/ratings`) |
| `simulation/simulation_<시각>.json` | 시즌 시뮬레이션 (`/api/simulation`) |
| `performance/performance_<시각>.json` | 26/27 재현 성적 (`/api/predictions/performance`, basis: replay) |

경기는 API-Football `fixtureId`, 팀은 `{"apifootballId", "name"}`로 가리켜요. 형식은 main의 `frontend/API_PROPOSAL.md` 6절.
"""
GITATTRIBUTES = "*.csv text eol=lf\n*.json text eol=lf\n*.md text eol=lf\n"


def git(*args, cwd=ROOT, check=True, capture=False):
    print("  $ git " + " ".join(args))
    r = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=capture)
    if check and r.returncode != 0:
        if capture:
            print(r.stdout, r.stderr)
        sys.exit(f"[중단] git {' '.join(args)} 실패")
    return r


def same_text(a, b):
    """줄바꿈(CRLF/LF)만 다른 것은 같은 파일로 본다"""
    with open(a, "rb") as fa, open(b, "rb") as fb:
        return fa.read().replace(b"\r\n", b"\n") == fb.read().replace(b"\r\n", b"\n")


def check_worktree():
    if not os.path.isdir(WORKTREE):
        sys.exit(f"[중단] 작업 폴더 {WORKTREE} 없음 → 먼저 python model/publish_outputs.py --init")
    head = git("rev-parse", "--abbrev-ref", "HEAD", cwd=WORKTREE, capture=True).stdout.strip()
    if head != BRANCH:
        sys.exit(f"[중단] {WORKTREE}가 {BRANCH}가 아니라 {head} 브랜치에 있음")


def init():
    """브랜치와 작업 폴더 만들기. 원격에 이미 있으면 그걸 받아 온다"""
    if os.path.isdir(WORKTREE):
        check_worktree()
        print(f"[init] 이미 있음: {WORKTREE} ({BRANCH})")
        return
    git("fetch", "origin")
    remote = git("ls-remote", "--heads", "origin", BRANCH, capture=True).stdout.strip()
    if remote:
        print(f"[init] 원격 {BRANCH} 브랜치를 작업 폴더로 받아요")
        git("worktree", "add", "-B", BRANCH, WORKTREE, f"origin/{BRANCH}")
        git("branch", "--set-upstream-to", f"origin/{BRANCH}", BRANCH, cwd=WORKTREE)
        return
    print(f"[init] {BRANCH} 브랜치를 새로 만들어요 (main과 이력 없음)")
    git("worktree", "add", "--detach", WORKTREE)
    git("switch", "--orphan", BRANCH, cwd=WORKTREE)            # 작업 폴더의 파일이 모두 빠진 빈 브랜치
    for name, body in (("README.md", README), (".gitattributes", GITATTRIBUTES)):
        with open(os.path.join(WORKTREE, name), "w", encoding="utf-8", newline="\n") as fp:
            fp.write(body)
    git("add", "README.md", ".gitattributes", cwd=WORKTREE)
    git("commit", "-m", "model-outputs 브랜치 시작", cwd=WORKTREE)
    git("push", "-u", "origin", BRANCH, cwd=WORKTREE)
    print(f"[init] 완료: {WORKTREE} → origin/{BRANCH}")


def check_predictions(path):
    """CSV 안 predicted_at = 파일 이름 시각, 필요한 열이 다 있는지"""
    df = pd.read_csv(path)
    miss = NEED_COLS - set(df.columns)
    if not any(c in df.columns for c in KEY_COLS):
        miss |= {" 또는 ".join(KEY_COLS)}
    if miss:
        sys.exit(f"[중단] {os.path.basename(path)}에 열 없음: {sorted(miss)} (예전 형식 사본은 변환 후 올려요)")
    stamp = re.search(STAMP, os.path.basename(path)).group(0)
    at = set(df.predicted_at)
    want = pd.Timestamp(stamp).strftime("%Y-%m-%dT%H:%M:%SZ")
    if at != {want}:
        sys.exit(f"[중단] {os.path.basename(path)}: 파일 이름 시각 {want} ≠ predicted_at {sorted(at)}")


def publish(dry_run=False):
    check_worktree()
    if not dry_run and git("rev-parse", "--abbrev-ref", "@{u}", cwd=WORKTREE, check=False, capture=True).returncode == 0:
        git("pull", "--ff-only", cwd=WORKTREE)
    new = []
    for folder, (src, pattern) in SOURCES.items():
        for path in sorted(glob.glob(os.path.join(src, "*"))):
            name = os.path.basename(path)
            if not re.match(pattern, name):
                continue
            dst = os.path.join(WORKTREE, folder, name)
            if os.path.exists(dst):
                if not same_text(path, dst):
                    sys.exit(f"[중단] {folder}/{name}: 이미 올린 파일과 내용이 다름 (올린 파일은 고치지 않아요)")
                continue
            if folder == "predictions":
                check_predictions(path)
            new.append((path, dst, f"{folder}/{name}"))
    if not new:
        print("[올리기] 새 파일 없음")
        return
    print(f"[올리기] 새 파일 {len(new)}개:")
    for _, _, rel in new:
        print("   ", rel)
    if dry_run:
        return
    for path, dst, _ in new:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(path, dst)
    git("add", *[rel for _, _, rel in new], cwd=WORKTREE)
    stamps = sorted({re.search(STAMP, rel).group(0) for _, _, rel in new})
    git("commit", "-m", f"모델 결과 {stamps[-1]} ({len(new)}개 파일)", cwd=WORKTREE)
    git("push", cwd=WORKTREE)
    print(f"[올리기] 완료 → origin/{BRANCH}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="model-outputs 브랜치에 모델 결과 파일 올리기")
    ap.add_argument("--init", action="store_true", help="처음 한 번: 브랜치와 작업 폴더 만들기")
    ap.add_argument("--dry-run", action="store_true", help="올릴 파일만 보여 주기")
    a = ap.parse_args()
    init() if a.init else publish(a.dry_run)
