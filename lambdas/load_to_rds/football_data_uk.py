"""football-data.co.uk 이번 시즌 CSV(E0.csv) → matches.home_xg, away_xg, xg_source.

팀 이름은 teams.fduk_name(V5)으로 매핑하고, 시즌 안의 (홈, 원정) 쌍으로 경기를 찾는다.
스코어·상태·배당 등 다른 값은 DB에 넣지 않는다(원본 CSV에만 남는다). HxG·AxG가 빈 행은 건드리지 않는다.
"""

import csv
import io
from dataclasses import dataclass
from datetime import datetime

from common import storage
from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, as_decimal, season_of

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
    for i, r in enumerate(reader, start=2):  # 1행은 머리글
        what = f"CSV line {i}"
        try:
            date = datetime.strptime(r["Date"].strip(), "%d/%m/%Y")
        except (ValueError, AttributeError) as e:
            raise ParseError(f"{what}: Date {r['Date']!r} is not dd/mm/yyyy") from e
        home, away = (r["HomeTeam"] or "").strip(), (r["AwayTeam"] or "").strip()
        if not home or not away:
            raise ParseError(f"{what}: empty team name")
        parsed.append((date, home, away, as_decimal((r["HxG"] or "").strip(), f"{what}.HxG", 99),
                       as_decimal((r["AxG"] or "").strip(), f"{what}.AxG", 99)))
    season = season_of([d for d, *_ in parsed])
    skipped = SkipCounter()
    rows = []
    for _, home, away, hxg, axg in parsed:
        if hxg is None or axg is None:
            skipped.add("noXg")
            continue
        rows.append(XgRow(season, home, away, hxg, axg))
    return Rows(rows, skipped.counts)


def upsert_xg(con, rows):
    teams = {r[0]: r[1] for r in con.run("SELECT fduk_name, team_id FROM teams WHERE fduk_name IS NOT NULL")}
    skipped = SkipCounter(getattr(rows, "skipped", {}))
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
    return LoadResult(upserted, skipped.total, {"skippedBy": skipped.counts,
                                                "unknownTeamNames": sorted(unknown_names)})
