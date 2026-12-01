"""한글 이름 사전과 위키데이터 한국어 라벨이 다른 선수 목록 (사전 검수용, 외부 호출 없음, DB는 읽기만).

위키데이터와 짝지어진 선수(players.wikidata_id) 중 사전 한글(name_ko)과 위키데이터 한국어 라벨(wikidata_label_ko)이
다르거나 한쪽이 빈 선수를 표로 출력한다. 위키데이터 라벨은 참고용이다(우리 표기 규칙과 다를 수 있다). 고칠 값은
lambdas/common/names_ko.json에서 ko를 고치고 reviewed를 true로 한다.

리포 루트에서 lambdas 가상환경 파이썬으로 실행한다(.env의 DB 접속 정보를 쓴다. 로컬 개발 DB):

    lambdas\\.venv\\Scripts\\python.exe scripts\\names_ko_vs_wikidata.py
    lambdas\\.venv\\Scripts\\python.exe scripts\\names_ko_vs_wikidata.py --all      # 같은 선수도 함께

RDS에서는 runbook의 같은 SQL을 쓴다.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lambdas"))

from common import db  # noqa: E402
from run_local import load_dotenv  # noqa: E402

DICTIONARY = ROOT / "lambdas" / "common" / "names_ko.json"
SQL = """
SELECT p.fpl_code, t.tla, coalesce(p.known_name, trim(coalesce(p.first_name, '') || ' ' || coalesce(p.second_name, ''))),
       p.name_ko, p.wikidata_label_ko
FROM players p JOIN teams t ON t.team_id = p.team_id
WHERE p.wikidata_id IS NOT NULL
ORDER BY t.tla, 3
"""


def compare(rows, reviewed, everything=False):
    """(표에 넣을 줄, 건수 요약)."""
    counts = {"paired": len(rows), "same": 0, "differ": 0, "noLabel": 0, "noDictionary": 0}
    out = []
    for code, tla, name, ko, label in rows:
        if ko and label and ko == label:
            counts["same"] += 1
            if not everything:
                continue
        elif not label:
            counts["noLabel"] += 1
        elif not ko:
            counts["noDictionary"] += 1
        else:
            counts["differ"] += 1
        out.append((tla, code, name, ko, label, code in reviewed))
    return out, counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Players whose Korean name differs from the Wikidata label")
    parser.add_argument("--all", action="store_true", help="include players whose names agree")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    reviewed = {p["fplCode"] for p in json.loads(DICTIONARY.read_text(encoding="utf-8"))["players"] if p["reviewed"]}
    con = db.connect()
    try:
        con.run("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        rows = con.run(SQL)
    finally:
        con.close()
    out, counts = compare(rows, reviewed, args.all)
    print(f"위키데이터와 짝지어진 선수 {counts['paired']}명: 같음 {counts['same']}, 다름 {counts['differ']}, "
          f"위키데이터 라벨 없음 {counts['noLabel']}, 사전에 없음 {counts['noDictionary']}")
    print("| 팀 | fplCode | 이름 | 우리 사전 | 위키데이터 라벨 | 검수 |")
    print("| --- | --- | --- | --- | --- | --- |")
    for tla, code, name, ko, label, done in out:
        print(f"| {tla} | {code} | {name} | {ko or '(없음)'} | {label or '(없음)'} | {'예' if done else ''} |")


if __name__ == "__main__":
    main()
