"""수동으로 저장해 둔 API-Football 원본을 collect_match_stats와 같은 표준 원본 묶음으로 바꿔 저장한다 (일회성, 외부 호출 없음).

    python lambdas/tools/import_api_football_manual.py            (기본: data/apifootball/season2026)
    python lambdas/tools/import_api_football_manual.py --dir data/apifootball/season2026 --dry-run

읽는 형식 (data/ 아래, 커밋 금지):
  backfill_meta/raw_{id}.json      /fixtures?id= 응답의 response 배열 → 응답 봉투({"response": [...]})로 감싼다
  {UTC 날짜}/fixtures.json         날짜 조회 response 배열(EPL만)
  {UTC 날짜}/stats_{id}.json       /fixtures/statistics response 배열
  {UTC 날짜}/lineups_{id}.json     /fixtures/lineups response 배열
     → fixtures.json의 그 경기에 statistics·lineups를 붙여 경기 ID 조회 응답과 같은 모양으로 합친다
       (events·players는 따로 받지 않아 빈 배열)
같은 경기가 두 형식에 다 있으면 backfill_meta(경기 ID 조회 원본)를 쓴다. 끝나지 않은 경기, 이미 저장소에 있는 경기는 넣지 않는다.
fetchedAt은 원본 파일을 저장한 시각(파일 수정 시각, UTC)이다. season2025/는 모델용이라 읽지 않는다.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAMBDAS_DIR.parent
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from common import api_football as af  # noqa: E402
from common import storage  # noqa: E402

DEFAULT_DIR = REPO_ROOT / "data/apifootball/season2026"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _mtime(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()


def envelope(response, fixture_id, imported_from):
    return {"get": "fixtures", "parameters": {"id": str(fixture_id)}, "errors": [], "results": len(response),
            "response": response, "importedFrom": imported_from}


def collect(root):
    """{경기 ID: (응답 봉투, fetchedAt)}와 건너뛴 경기. root는 season2026 폴더."""
    found = {}
    skipped = {"notFinished": [], "incomplete": []}
    for path in sorted((root / "backfill_meta").glob("raw_*.json")):
        response = _read(path)
        fixture = response[0] if response else None
        if fixture is None:
            skipped["incomplete"].append(path.name)
            continue
        fixture_id = fixture["fixture"]["id"]
        if not af.is_finished(fixture):
            skipped["notFinished"].append(fixture_id)
            continue
        found[fixture_id] = (envelope(response, fixture_id, f"backfill_meta/{path.name}"), _mtime(path))

    for day in sorted(p for p in root.iterdir() if p.is_dir() and p.name[:2] == "20"):
        fixtures_file = day / "fixtures.json"
        if not fixtures_file.is_file():
            continue
        for fixture in _read(fixtures_file):
            fixture_id = fixture["fixture"]["id"]
            if fixture_id in found or fixture["league"]["id"] != af.EPL_LEAGUE_ID:
                continue
            stats, lineups = day / f"stats_{fixture_id}.json", day / f"lineups_{fixture_id}.json"
            if not af.is_finished(fixture):
                skipped["notFinished"].append(fixture_id)
                continue
            if not (stats.is_file() and lineups.is_file()):
                skipped["incomplete"].append(fixture_id)
                continue
            merged = {**fixture, "events": [], "lineups": _read(lineups), "statistics": _read(stats), "players": []}
            found[fixture_id] = (envelope([merged], fixture_id, f"{day.name}/fixtures.json+stats+lineups"),
                                 max(_mtime(stats), _mtime(lineups)))
    return found, skipped


def run(root, store, now=None, dry_run=False):
    found, skipped = collect(Path(root))
    already = af.stored_fixture_ids(store)
    new = {i: v for i, v in found.items() if i not in already}
    result = {"found": len(found), "alreadyStored": sorted(set(found) & already), "imported": sorted(new),
              "skipped": {k: v for k, v in skipped.items() if v}, "key": None}
    if new and not dry_run:
        bundle = {"fixtures": {str(i): env for i, (env, _) in sorted(new.items())},
                  "fetchedAt": {str(i): at for i, (_, at) in sorted(new.items())},
                  "importedFrom": "manual: data/apifootball/season2026"}
        result["key"] = storage.save_raw(store, af.SOURCE, bundle, now or datetime.now(timezone.utc))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import manually saved API-Football raws into data/raw/")
    parser.add_argument("--dir", default=str(DEFAULT_DIR), help="season folder (default: data/apifootball/season2026)")
    parser.add_argument("--dry-run", action="store_true", help="only count, do not save")
    args = parser.parse_args(argv)
    result = run(args.dir, storage.from_env(), dry_run=args.dry_run)
    print(json.dumps({**result, "imported": len(result["imported"]), "importedIds": result["imported"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
