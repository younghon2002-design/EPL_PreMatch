"""조사 때 받은 원본(data/research/)을 수집 함수가 저장하는 모양으로 data/raw/에 옮긴다 (로컬 적재 확인용, 외부 호출 없음).

리포 루트에서 lambdas 가상환경 파이썬으로 실행한다:

    lambdas\\.venv\\Scripts\\python.exe scripts\\research_to_raw.py            # 옮길 수 있는 것 전부
    lambdas\\.venv\\Scripts\\python.exe scripts\\research_to_raw.py --dry-run  # 무엇을 어디에 쓸지만 출력

출처마다 가장 새 조사 파일 하나를 옮긴다. 키 시각은 조사 파일 이름의 UTC 시각(분까지)이다.
    football-data-pl-teams-<시각>.json        → raw/football-data-teams/...   응답 그대로 (collect-player-info fd-squads와 같다)
    api-football-squads-team<API 팀>-<시각>    → raw/api-football-squads/...   af-squads 묶음 {teams, fetchedAt, run}으로 감싼다.
                                                 run.importedFrom에 조사 파일 이름. 같은 시각의 팀 파일은 한 묶음으로 모은다
이미 같은 키가 있으면 덮지 않고 건너뛴다(저장 규칙과 같다). 적재는 그다음 run_local.py로:

    lambdas\\.venv\\Scripts\\python.exe lambdas\\run_local.py load_to_rds --set mode=pending --set days=30

위키백과·위키데이터(이적·경력 단계)는 그 적재를 만들 때 여기에 더한다. data/는 커밋하지 않는다.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lambdas"))

from common import storage  # noqa: E402
from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL  # noqa: E402

RESEARCH = ROOT / "data" / "research"
STAMP = re.compile(r"(\d{8}T\d{6}Z)")


def stamp_of(path):
    return datetime.strptime(STAMP.search(path.name)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def latest(pattern):
    files = sorted(RESEARCH.glob(pattern), key=stamp_of)
    return files[-1] if files else None


def football_data_teams():
    path = latest("football-data-pl-teams-*.json")
    if path is None:
        return []
    return [("football-data-teams", json.loads(path.read_text(encoding="utf-8")), stamp_of(path), path.name)]


def api_football_squads():
    """같은 시각의 팀 명단 파일을 한 묶음으로 (가장 새 시각 하나)."""
    by_api_team = {api: team for team, api in FOOTBALL_DATA_TO_API_FOOTBALL.items()}
    files = sorted(RESEARCH.glob("api-football-squads-team*-*.json"), key=stamp_of)
    if not files:
        return []
    at = stamp_of(files[-1])
    teams, names = {}, []
    for path in files:
        if stamp_of(path) != at:
            continue
        api_team = int(re.search(r"team(\d+)-", path.name)[1])
        teams[str(by_api_team[api_team])] = json.loads(path.read_text(encoding="utf-8"))
        names.append(path.name)
    run = {"collector": "collect-player-info", "status": "success", "calls": len(teams), "quota": {}, "failed": [],
           "stoppedBy": None, "skipped": {}, "requested": [int(t) for t in teams], "importedFrom": names}
    return [("api-football-squads", {"teams": teams, "fetchedAt": at.isoformat(), "run": run}, at, ", ".join(names))]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Copy research downloads into data/raw in the collector format")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    store = storage.LocalStorage(ROOT / "data")
    for source, payload, at, origin in football_data_teams() + api_football_squads():
        key = storage.raw_key(source, at)
        if (ROOT / "data" / key).exists():
            print(f"skip   {key} (already there)")
            continue
        if args.dry_run:
            print(f"would  {key} <- {origin}")
            continue
        storage.save_raw(store, source, payload, at)
        print(f"wrote  {key} <- {origin}")


if __name__ == "__main__":
    main()
