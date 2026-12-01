"""한글 이름 검수 목록: 팀마다 출전 시간 상위 N명(기본 5, 20팀이면 100명)을 사전 값과 함께 출력한다 (외부 호출·DB 없음).

출전 시간은 가장 새 FPL 원본(data/raw/fpl-bootstrap/<날짜>/<시각>.json)에서 읽고, 한글은 lambdas/common/names_ko.json이다.
리포 루트에서 실행한다:

    python scripts\\names_review_list.py               # 표(마크다운)를 화면에
    python scripts\\names_review_list.py --top 3       # 팀마다 3명

검수한 값은 names_ko.json에서 ko를 고치고 "reviewed": true로 바꾼다(한 커밋으로). status u(이적·임대)는 빼고 센다.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOTSTRAP_DIR = ROOT / "data" / "raw" / "fpl-bootstrap"
DICTIONARY = ROOT / "lambdas" / "common" / "names_ko.json"


def latest_bootstrap():
    files = sorted(BOOTSTRAP_DIR.glob("*/*.json"))
    if not files:
        raise SystemExit(f"no FPL bootstrap under {BOOTSTRAP_DIR}")
    return files[-1]


def review_rows(bootstrap, dictionary, top):
    teams = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    entries = {p["fplCode"]: p for p in dictionary["players"]}
    by_team = {}
    for e in bootstrap["elements"]:
        if e["status"] != "u":
            by_team.setdefault(teams[e["team"]], []).append(e)
    rows = []
    for team in sorted(by_team):
        best = sorted(by_team[team], key=lambda e: (-e["minutes"], e["web_name"]))[:top]
        for e in best:
            entry = entries.get(e["code"])
            name = e["known_name"] or f"{e['first_name']} {e['second_name']}"
            rows.append((team, e["code"], name, e["minutes"], entry["ko"] if entry else None,
                         bool(entry and entry["reviewed"])))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="List the top players per team for the Korean name review")
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    path = latest_bootstrap()
    rows = review_rows(json.loads(path.read_text(encoding="utf-8")),
                       json.loads(DICTIONARY.read_text(encoding="utf-8")), args.top)
    print(f"FPL 원본 {path.relative_to(ROOT)}, 팀마다 출전 상위 {args.top}명, {len(rows)}명")
    print("| 팀 | fplCode | 이름 | 출전(분) | 한글 | 검수 |")
    print("| --- | --- | --- | --- | --- | --- |")
    for team, code, name, minutes, ko, reviewed in rows:
        print(f"| {team} | {code} | {name} | {minutes} | {ko or '(사전에 없음)'} | {'예' if reviewed else ''} |")
    print(f"\n검수 끝: {sum(1 for r in rows if r[5])}/{len(rows)}")


if __name__ == "__main__":
    main()
