"""
매일 배치 한 번에 돌리기 (매일 10:00 KST 목표, 저장소 맨 위 폴더에서)

  $env:APIFOOTBALL_KEY = "..."                       # 이 PowerShell 창에서만 (파일에 적지 않는다)
  model\\.venv\\Scripts\\python.exe model/daily_batch.py

  --skip-collect   API-Football 수집을 건너뜀 (이미 받았거나 키가 없을 때)
  --no-publish     model-outputs 브랜치에 올리지 않음 (로컬 확인만)

순서: 수집 → 변환 → 예정 경기 예측 → 결과 파일 내보내기 → model-outputs 브랜치에 commit·push
중간에 하나라도 실패하면 거기서 멈춘다 (올리기 전에 멈추므로 잘못된 파일이 올라가지 않음)
"""
import argparse
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def run(label, *args):
    print(f"\n━━ {label} ━━")
    r = subprocess.run([sys.executable, *args], cwd=ROOT)
    if r.returncode != 0:
        sys.exit(f"[중단] {label} 실패 (종료 코드 {r.returncode})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="모델 일일 배치")
    ap.add_argument("--skip-collect", action="store_true")
    ap.add_argument("--no-publish", action="store_true")
    a = ap.parse_args()
    if not a.skip_collect:
        run("1 수집", "model/collect_xg.py", "--seasons", "2026")
    run("2 변환", "model/convert_apifootball.py")
    run("3 예측", "model/step3_model.py", "--predict-only")
    run("4 결과 파일", "model/export_outputs.py")
    if not a.no_publish:
        run("5 올리기", "model/publish_outputs.py")
    print("\n[배치] 끝")
