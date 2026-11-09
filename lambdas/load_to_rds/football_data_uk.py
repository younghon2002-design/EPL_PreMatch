"""football-data.co.uk 이번 시즌 CSV(E0.csv) → matches.home_xg, away_xg, xg_source.

팀 이름은 teams.fduk_name(V5)으로 매핑하고, 시즌 안의 (홈, 원정) 쌍으로 경기를 찾는다.
스코어·상태·배당 등 다른 값은 DB에 넣지 않는다(원본 CSV에만 남는다). HxG·AxG가 빈 행은 건드리지 않는다.
머리글에 필요한 열이 없으면 실패. 값이 이상한 줄(쉼표만 → blankLine, 날짜 → badDate, 빈 팀 이름 → noTeamName,
xG가 숫자가 아님 → badXg)은 그 줄만 건너뛰고, 모든 줄을 건너뛰면 실패.
"""

import csv
import io
from dataclasses import dataclass
from datetime import datetime

from common import storage
from load_to_rds.base import (LoadResult, ParseError, Rows, SkipCounter, as_decimal, counters_of, require_some,
                              season_of)

XG_SOURCE = "football-data-uk"
REQUIRED_COLUMNS = ("Date", "HomeTeam", "AwayTeam", "HxG", "AxG")


@dataclass(frozen=True)
class XgRow:
    season: int
    home_name: str
    away_name: str
    home_xg: object
    away_xg: object


def read_csv(store, key):
    try:
        return storage.load_raw_bytes(store, key).decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ParseError(f"{key} is not UTF-8") from e


def parse_csv(text):
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ParseError(f"CSV is missing column(s): {', '.join(missing)}")
    parsed = []
    skipped = SkipCounter()
    lines = 0
    for i, r in enumerate(reader, start=2):  # 1행은 머리글
        lines += 1
        # 값이 이상한 줄은 그 줄만 건너뛴다: 쉼표만 있는 줄, 날짜·팀 이름·xG 값이 이상한 줄
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            skipped.add("blankLine")
            continue
        try:
            date = datetime.strptime((r["Date"] or "").strip(), "%d/%m/%Y")
        except ValueError:
            skipped.add("badDate")
            continue
        home, away = (r["HomeTeam"] or "").strip(), (r["AwayTeam"] or "").strip()
        if not home or not away:
            skipped.add("noTeamName")
            continue
        try:
            xg = (as_decimal((r["HxG"] or "").strip(), f"CSV line {i}.HxG", 99),
                  as_decimal((r["AxG"] or "").strip(), f"CSV line {i}.AxG", 99))
        except ParseError:
            skipped.add("badXg")
            continue
        parsed.append((date, home, away, *xg))
    require_some(parsed, skipped, lines, "CSV")
    season = season_of([d for d, *_ in parsed])
    rows = []
    for _, home, away, hxg, axg in parsed:
        if hxg is None or axg is None:
            skipped.add("noXg")
            continue
        rows.append(XgRow(season, home, away, hxg, axg))
    return Rows(rows, skipped.counts)


def upsert_xg(con, rows):
    teams = {r[0]: r[1] for r in con.run("SELECT fduk_name, team_id FROM teams WHERE fduk_name IS NOT NULL")}
    skipped, warnings = counters_of(rows)
    unknown_names = set()
    upserted = 0
    for row in rows:
        home, away = teams.get(row.home_name), teams.get(row.away_name)
        if home is None or away is None:
            skipped.add("unknownTeamName")
            unknown_names.update(n for n, t in ((row.home_name, home), (row.away_name, away)) if t is None)
            continue
        updated = con.run("UPDATE matches SET home_xg = :hxg, away_xg = :axg, xg_source = :source "
                          "WHERE season = :season AND home_team_id = :home AND away_team_id = :away RETURNING match_id",
                          hxg=row.home_xg, axg=row.away_xg, source=XG_SOURCE, season=row.season, home=home, away=away)
        if updated:
            upserted += 1
        else:
            skipped.add("matchNotFound")
    return LoadResult(upserted, skipped.counts, warnings.counts, {"unknownTeamNames": sorted(unknown_names)})
