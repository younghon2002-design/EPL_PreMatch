"""football-data.co.uk 과거 시즌 묶음(football-data-uk-history) → fduk_results (V8, Elo 기준선 입력).

묶음은 collect_football_data_uk의 {"mode": "history"}가 만든다: {"fetchedAt", "files": [{season, url, bytes, sha256,
encoding, text}]}. 과거 시즌은 바뀌지 않으므로 한 번 받아 한 번 적재한다. 팀 이름은 football-data.co.uk 표기 그대로
저장한다(teams에 없는 팀이 있어 매핑하지 않는다).

검사가 하나라도 어긋나면 ParseError로 끝나고 DB는 건드리지 않는다(시즌 하나가 빠지거나 틀리면 Elo가 틀리므로):
    - 묶음에 EXPECTED_SEASONS(2011~2025) 모두, 같은 시즌 두 번 없음, 파일마다 sha256이 text와 맞음
    - CSV 머리글에 REQUIRED_COLUMNS, 날짜는 dd/mm/yyyy 또는 dd/mm/yy, 점수는 0 이상 정수
    - 시즌마다 380경기, 20팀, 팀마다 홈 19·원정 19, 같은 (홈, 원정) 두 번 없음, 날짜로 본 시즌이 표기와 같음
    - 시즌 경계마다 새로 나온 팀이 정확히 3팀 (같은 팀의 표기가 시즌마다 바뀌면 여기서 걸린다)
쉼표만 있는 줄은 건너뛰고 건수를 센다(blankLine, 예상된 건너뛰기).
"""

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import date, datetime

from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, counters_of, season_of

SOURCE = "football-data-uk-history"
EXPECTED_SEASONS = tuple(range(2011, 2026))   # collect_football_data_uk.HISTORY_SEASONS와 같다 (테스트가 확인)
REQUIRED_COLUMNS = ("Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG")
DATE_FORMATS = ("%d/%m/%Y", "%d/%m/%y")
ENCODINGS = ("utf-8", "latin-1")
MATCHES_PER_SEASON = 380
TEAMS_PER_SEASON = 20
PROMOTED_PER_SEASON = 3


@dataclass(frozen=True)
class HistoryRow:
    season: int
    match_date: date
    home_name: str
    away_name: str
    home_score: int
    away_score: int


def season_from_label(label):
    """'1112' → 2011. 뒤 두 자리가 다음 해가 아니면 ParseError."""
    if not isinstance(label, str) or len(label) != 4 or not label.isdigit():
        raise ParseError(f"bad season label {label!r}")
    start = 2000 + int(label[:2])
    if int(label[2:]) != (start + 1) % 100:
        raise ParseError(f"bad season label {label!r}")
    return start


def parse_date(value, where):
    text = (value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ParseError(f"{where}: bad Date {value!r}")


def parse_score(value, where, column):
    text = (value or "").strip()
    if not text.isdigit():
        raise ParseError(f"{where}: {column} must be a non-negative integer, got {value!r}")
    return int(text)


def file_text(entry, where):
    """묶음 항목의 text. sha256이 받은 바이트(text를 encoding으로 되돌린 것)와 맞는지 본다."""
    text, encoding, sha = entry.get("text"), entry.get("encoding"), entry.get("sha256")
    if not isinstance(text, str) or encoding not in ENCODINGS or not isinstance(sha, str):
        raise ParseError(f"{where}: needs text, encoding ({'/'.join(ENCODINGS)}) and sha256")
    if hashlib.sha256(text.encode(encoding)).hexdigest() != sha:
        raise ParseError(f"{where}: sha256 does not match the text")
    return text.lstrip("﻿")


def parse_season(season, text, skipped):
    where = f"season {season}"
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ParseError(f"{where}: CSV is missing column(s): {', '.join(missing)}")
    rows = []
    for line, r in enumerate(reader, start=2):  # 1행은 머리글
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            skipped.add("blankLine")
            continue
        at = f"{where} line {line}"
        home, away = (r["HomeTeam"] or "").strip(), (r["AwayTeam"] or "").strip()
        if not home or not away or home == away:
            raise ParseError(f"{at}: bad team names {home!r}, {away!r}")
        rows.append(HistoryRow(season, parse_date(r["Date"], at), home, away, parse_score(r["FTHG"], at, "FTHG"),
                               parse_score(r["FTAG"], at, "FTAG")))
    check_season(season, rows)
    return rows


def check_season(season, rows):
    where = f"season {season}"
    if len(rows) != MATCHES_PER_SEASON:
        raise ParseError(f"{where}: {len(rows)} matches, expected {MATCHES_PER_SEASON}")
    pairs = {(r.home_name, r.away_name) for r in rows}
    if len(pairs) != len(rows):
        raise ParseError(f"{where}: the same home-away pair appears twice")
    teams = {r.home_name for r in rows} | {r.away_name for r in rows}
    if len(teams) != TEAMS_PER_SEASON:
        raise ParseError(f"{where}: {len(teams)} teams, expected {TEAMS_PER_SEASON}")
    per_team = TEAMS_PER_SEASON - 1
    for team in teams:
        home = sum(1 for r in rows if r.home_name == team)
        away = sum(1 for r in rows if r.away_name == team)
        if (home, away) != (per_team, per_team):
            raise ParseError(f"{where}: {team} has {home} home and {away} away matches, expected {per_team} each")
    by_date = season_of([r.match_date for r in rows])
    if by_date != season:
        raise ParseError(f"{where}: the dates belong to season {by_date}")


def check_promotions(by_season):
    """시즌 경계마다 새 팀이 정확히 PROMOTED_PER_SEASON팀인가 (표기가 바뀐 팀을 잡는다)."""
    seasons = sorted(by_season)
    for prev, season in zip(seasons, seasons[1:]):
        before = {r.home_name for r in by_season[prev]}
        now = {r.home_name for r in by_season[season]}
        new = sorted(now - before)
        if len(new) != PROMOTED_PER_SEASON:
            raise ParseError(f"season {season}: {len(new)} new team name(s) {new}, expected {PROMOTED_PER_SEASON} "
                             f"(a team spelled differently from season {prev}?)")


def parse_history(bundle):
    files = bundle.get("files") if isinstance(bundle, dict) else None
    if not isinstance(files, list):
        raise ParseError("history bundle needs a files list")
    skipped = SkipCounter()
    by_season = {}
    for i, entry in enumerate(files):
        if not isinstance(entry, dict):
            raise ParseError(f"files[{i}] is not an object")
        season = season_from_label(entry.get("season"))
        if season in by_season:
            raise ParseError(f"season {season} appears twice in the bundle")
        by_season[season] = parse_season(season, file_text(entry, f"season {season}"), skipped)
    if sorted(by_season) != list(EXPECTED_SEASONS):
        missing = sorted(set(EXPECTED_SEASONS) - set(by_season))
        extra = sorted(set(by_season) - set(EXPECTED_SEASONS))
        raise ParseError(f"history bundle seasons do not match {EXPECTED_SEASONS[0]}..{EXPECTED_SEASONS[-1]} "
                         f"(missing {missing}, unexpected {extra})")
    check_promotions(by_season)
    return Rows([r for season in sorted(by_season) for r in by_season[season]], skipped.counts)


UPSERT_RESULT = """
INSERT INTO fduk_results (season, match_date, home_name, away_name, home_score, away_score, updated_at)
VALUES (:season, :match_date, :home_name, :away_name, :home_score, :away_score, now())
ON CONFLICT (season, home_name, away_name) DO UPDATE SET
    match_date = EXCLUDED.match_date, home_score = EXCLUDED.home_score, away_score = EXCLUDED.away_score,
    updated_at = now()
"""


def upsert_history(con, rows):
    skipped, warnings = counters_of(rows)
    for row in rows:
        con.run(UPSERT_RESULT, **row.__dict__)
    seasons = sorted({r.season for r in rows})
    return LoadResult(len(rows), skipped.counts, warnings.counts, {"seasons": seasons})
