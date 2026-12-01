"""FPL 원본 적재: bootstrap → players, fixtures → matches.fpl_fixture_id, history(live + element-summary) → player_match_stats.

적재 순서가 있다: football-data 경기(matches) → fpl-bootstrap(players) → fpl-fixtures(fpl_fixture_id) → fpl-history.
앞 단계 데이터가 없어 연결하지 못한 행은 실패가 아니라 이유별로 건너뛴 건수로 돌려준다.
bootstrap에서 값 하나가 모르는 코드인 선수(element_type·status·chance_of_playing_next_round)는 그 선수만 건너뛴다.
"""

from dataclasses import asdict, dataclass
from datetime import date, datetime

from common import fpl as fpl_rules
from common import storage
from load_to_rds.base import (LoadResult, ParseError, Rows, SkipCounter, as_decimal, as_int, as_optional_date,
                              as_optional_int, as_utc, counters_of, require_some, season_of)

POSITIONS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
STATUSES = frozenset("adisun")
CHANCES = frozenset({None, 0, 25, 50, 75, 100})


def _fpl_team_map(con):
    return {r[0]: r[1] for r in con.run("SELECT fpl_id, team_id FROM teams WHERE fpl_id IS NOT NULL")}


# bootstrap → players

@dataclass(frozen=True)
class PlayerRow:
    player_id: int
    fpl_code: int
    fpl_team_id: int
    web_name: str
    first_name: str
    second_name: str
    position: str
    status: str
    news: str
    news_added_at: datetime | None
    chance_of_playing_next: int | None
    minutes: int
    starts: int
    goals: int
    assists: int
    clean_sheets: int
    yellow_cards: int
    red_cards: int
    saves: int
    xg: object
    xa: object
    fpl_birth_date: date | None
    team_join_date: date | None
    known_name: str | None
    # 원본에 그 키가 있었는가 (리뷰 L10 후속): 없으면 적재가 저장된 값을 그대로 둔다(NULL로 덮지 않는다)
    has_birth_date: bool = True
    has_team_join_date: bool = True
    has_known_name: bool = True


# 12-1 선수 정보 키 → 그 키가 없는 선수 수를 남기는 warnings 이름 (예상 밖 → partial)
PLAYER_INFO_KEYS = {"birth_date": "noBirthDateKey", "team_join_date": "noTeamJoinDateKey",
                    "known_name": "noKnownNameKey"}


def parse_bootstrap(payload):
    try:
        elements = payload["elements"]
    except (KeyError, TypeError) as e:
        raise ParseError("bootstrap has no elements list") from e
    rows = []
    skipped, warnings = SkipCounter(), SkipCounter()
    for i, e in enumerate(elements):
        what = f"elements[{i}]"
        try:
            # 값 하나가 모르는 코드인 선수는 그 선수만 건너뛴다 (예: 감독 칩 시즌의 element_type 5)
            position = POSITIONS.get(e["element_type"])
            if position is None:
                skipped.add("unknownElementType")
                continue
            if e["status"] not in STATUSES:
                skipped.add("unknownStatus")
                continue
            chance = e["chance_of_playing_next_round"]
            if chance not in CHANCES:
                skipped.add("badChance")
                continue
            rows.append(PlayerRow(
                player_id=as_int(e["id"], f"{what}.id"),
                fpl_code=as_int(e["code"], f"{what}.code"),
                fpl_team_id=as_int(e["team"], f"{what}.team"),
                web_name=e["web_name"],
                first_name=e["first_name"],
                second_name=e["second_name"],
                position=position,
                status=e["status"],
                news=e["news"],
                news_added_at=as_utc(e["news_added"], f"{what}.news_added"),
                chance_of_playing_next=chance,
                minutes=as_int(e["minutes"], f"{what}.minutes"),
                starts=as_int(e["starts"], f"{what}.starts"),
                goals=as_int(e["goals_scored"], f"{what}.goals_scored"),
                assists=as_int(e["assists"], f"{what}.assists"),
                clean_sheets=as_int(e["clean_sheets"], f"{what}.clean_sheets"),
                yellow_cards=as_int(e["yellow_cards"], f"{what}.yellow_cards"),
                red_cards=as_int(e["red_cards"], f"{what}.red_cards"),
                saves=as_int(e["saves"], f"{what}.saves"),
                xg=as_decimal(e["expected_goals"], f"{what}.expected_goals", 999),
                xa=as_decimal(e["expected_assists"], f"{what}.expected_assists", 999),
                # 12-1 선수 정보의 세 키는 없어도 된다(리뷰 L10): 선수 정보 보조 값이 빠져 핵심 FPL 적재(상태·부상 등)가
                # 통째로 실패하지 않게. 키가 없으면 저장된 값을 그대로 두고(L10 후속) warnings로 드러낸다(→ partial).
                # 키가 있고 값이 null이면 NULL로 쓴다. 값이 있는데 모양이 틀리면 지금처럼 파일 전체 실패
                fpl_birth_date=as_optional_date(e.get("birth_date"), f"{what}.birth_date"),
                team_join_date=as_optional_date(e.get("team_join_date"), f"{what}.team_join_date"),
                known_name=e.get("known_name") or None,  # 없으면 빈 문자열로 온다
                has_birth_date="birth_date" in e,
                has_team_join_date="team_join_date" in e,
                has_known_name="known_name" in e,
            ))
            for key, warning in PLAYER_INFO_KEYS.items():
                if key not in e:
                    warnings.add(warning)
        except (KeyError, TypeError) as err:
            raise ParseError(f"{what}: missing field {err}") from err
    require_some(rows, skipped, len(elements), "bootstrap elements")
    return Rows(rows, skipped.counts, warnings.counts)


# aliases(검색 별칭)와 다른 출처가 채우는 열(apifootball_id, V14의 football-data·사전·위키데이터 열)은 덮어쓰지 않는다.
# fpl_birth_date·team_join_date·known_name(V14)은 FPL 원문 그대로다(known_name 빈 문자열은 NULL). 보일 생년월일은 backend PlayerInfo가 출처별 값에서 고른다
# 원본에 그 키가 없으면(has_* false) 저장된 값을 그대로 둔다(리뷰 L10 후속, 새 선수는 NULL)
# 예외 하나: shirt_number(API-Football 팀 명단)는 FPL 팀이 바뀌면 NULL로 비운다(리뷰 L1). 옛 팀 번호가 새 팀 스쿼드·라인업에
# 나오지 않게(conventions: 지금 소속 팀 명단에 있을 때만). 새 팀 명단을 다시 받으면 af-squads 적재가 채운다.
# SET 안의 players.team_id는 고치기 전 값이다
UPSERT_PLAYER = """
INSERT INTO players (player_id, fpl_code, team_id, web_name, first_name, second_name, position, status, news,
                     news_added_at, chance_of_playing_next, minutes, starts, goals, assists, clean_sheets,
                     yellow_cards, red_cards, saves, xg, xa, fpl_birth_date, team_join_date, known_name, updated_at)
VALUES (:player_id, :fpl_code, :team_id, :web_name, :first_name, :second_name, :position, :status, :news,
        :news_added_at, :chance_of_playing_next, :minutes, :starts, :goals, :assists, :clean_sheets,
        :yellow_cards, :red_cards, :saves, :xg, :xa, :fpl_birth_date, :team_join_date, :known_name, now())
ON CONFLICT (player_id) DO UPDATE SET
    fpl_code = EXCLUDED.fpl_code, team_id = EXCLUDED.team_id, web_name = EXCLUDED.web_name,
    first_name = EXCLUDED.first_name, second_name = EXCLUDED.second_name, position = EXCLUDED.position,
    status = EXCLUDED.status, news = EXCLUDED.news, news_added_at = EXCLUDED.news_added_at,
    chance_of_playing_next = EXCLUDED.chance_of_playing_next, minutes = EXCLUDED.minutes,
    starts = EXCLUDED.starts, goals = EXCLUDED.goals, assists = EXCLUDED.assists,
    clean_sheets = EXCLUDED.clean_sheets, yellow_cards = EXCLUDED.yellow_cards, red_cards = EXCLUDED.red_cards,
    saves = EXCLUDED.saves, xg = EXCLUDED.xg, xa = EXCLUDED.xa,
    fpl_birth_date = CASE WHEN :has_birth_date THEN EXCLUDED.fpl_birth_date ELSE players.fpl_birth_date END,
    team_join_date = CASE WHEN :has_team_join_date THEN EXCLUDED.team_join_date ELSE players.team_join_date END,
    known_name = CASE WHEN :has_known_name THEN EXCLUDED.known_name ELSE players.known_name END,
    shirt_number = CASE WHEN players.team_id = EXCLUDED.team_id THEN players.shirt_number END, updated_at = now()
"""


def upsert_players(con, rows):
    teams = _fpl_team_map(con)
    skipped, warnings = counters_of(rows)
    unknown = set()
    upserted = 0
    for row in rows:
        team_id = teams.get(row.fpl_team_id)
        if team_id is None:
            skipped.add("unknownTeam")
            unknown.add(row.fpl_team_id)
            continue
        params = asdict(row)
        params.pop("fpl_team_id")
        con.run(UPSERT_PLAYER, team_id=team_id, **params)
        upserted += 1
    return LoadResult(upserted, skipped.counts, warnings.counts, {"unknownFplTeamIds": sorted(unknown)})


# fixtures → matches.fpl_fixture_id

@dataclass(frozen=True)
class FixtureRow:
    fpl_fixture_id: int
    season: int
    fpl_home: int
    fpl_away: int


def parse_fixtures(payload):
    if not isinstance(payload, list):
        raise ParseError("fixtures must be a list")
    parsed = []
    for i, f in enumerate(payload):
        what = f"fixtures[{i}]"
        try:
            parsed.append((as_int(f["id"], f"{what}.id"), as_int(f["team_h"], f"{what}.team_h"),
                           as_int(f["team_a"], f"{what}.team_a"), as_utc(f["kickoff_time"], f"{what}.kickoff_time")))
        except (KeyError, TypeError) as e:
            raise ParseError(f"{what}: missing field {e}") from e
    # FPL fixtures에는 시즌이 없어 킥오프 날짜로 정한다 (킥오프 미정 경기는 제외하고 계산)
    season = season_of([k for _, _, _, k in parsed if k is not None])
    return [FixtureRow(fid, season, h, a) for fid, h, a, _ in parsed]


def upsert_fixture_ids(con, rows):
    """시즌 안에서 (홈, 원정) 쌍은 하나뿐이라 팀 쌍으로 매칭한다(연기로 킥오프가 달라도 맞는다). 다른 칸은 건드리지 않는다."""
    teams = _fpl_team_map(con)
    skipped = SkipCounter()
    unmatched = []
    upserted = 0
    for row in rows:
        home, away = teams.get(row.fpl_home), teams.get(row.fpl_away)
        if home is None or away is None:
            skipped.add("unknownTeam")
            continue
        updated = con.run("UPDATE matches SET fpl_fixture_id = :fid WHERE season = :season AND home_team_id = :home "
                          "AND away_team_id = :away RETURNING match_id", fid=row.fpl_fixture_id, season=row.season,
                          home=home, away=away)
        if updated:
            upserted += 1
        else:
            skipped.add("matchNotFound")
            unmatched.append(row.fpl_fixture_id)
    return LoadResult(upserted, skipped.counts, {}, {"unmatchedFplFixtureIds": unmatched})


# history(live + element-summary) → player_match_stats

@dataclass(frozen=True)
class StatRow:
    player_id: int
    fpl_fixture_id: int
    fpl_team_id: int
    started: bool
    minutes: int
    goals: int
    assists: int
    own_goals: int
    yellow_cards: int
    red_cards: int
    saves: int
    bps: int | None
    xg: object
    xa: object


def read_history(store, key):
    """history 묶음과, 수집 때 판단에 쓴 bootstrap·fixtures 원본을 함께 읽는다."""
    bundle = storage.load_raw(store, key)
    try:
        bootstrap_key, fixtures_key = bundle["bootstrapKey"], bundle["fixturesKey"]
    except (KeyError, TypeError) as e:
        raise ParseError("history bundle has no bootstrapKey/fixturesKey") from e
    return {"bundle": bundle, "bootstrap": storage.load_raw(store, bootstrap_key),
            "fixtures": storage.load_raw(store, fixtures_key)}


def _stat_row(player_id, fixture, fpl_team_id, stats, what):
    return StatRow(
        player_id=player_id,
        fpl_fixture_id=fixture["id"],
        fpl_team_id=fpl_team_id,
        started=as_int(stats["starts"], f"{what}.starts") > 0,
        minutes=as_int(stats["minutes"], f"{what}.minutes"),
        goals=as_int(stats["goals_scored"], f"{what}.goals_scored"),
        assists=as_int(stats["assists"], f"{what}.assists"),
        own_goals=as_int(stats["own_goals"], f"{what}.own_goals"),
        yellow_cards=as_int(stats["yellow_cards"], f"{what}.yellow_cards"),
        red_cards=as_int(stats["red_cards"], f"{what}.red_cards"),
        saves=as_int(stats["saves"], f"{what}.saves"),
        bps=as_optional_int(stats.get("bps"), f"{what}.bps"),
        xg=as_decimal(stats["expected_goals"], f"{what}.expected_goals", 99),
        xa=as_decimal(stats["expected_assists"], f"{what}.expected_assists", 99),
    )


def parse_history(payload):
    """선수 × 경기 행으로 나눈다. 끝난 경기(finished 또는 finished_provisional)만, 출전 시간 0분은 저장하지 않는다.

    element-summary가 있는 선수는 그 경기별 기록과 그때 소속(was_home)을 쓰고, 없는 선수는 live 합계를
    explain의 경기 하나와 지금 소속 팀에 붙인다. 나눌 수 없는데 element-summary도 없으면 건너뛴다.
    묶음의 run(collect_fpl_history: 라운드·element-summary를 시간 안에 다 받았는지)은 적재 상태에 쓰도록 넘긴다.
    live가 비었으면(받은 라운드가 없음) warnings noRounds: 0행 적재가 success로 보이지 않게 한다.
    """
    try:
        bundle, bootstrap, fixtures = payload["bundle"], payload["bootstrap"], payload["fixtures"]
        live_by_round = bundle["live"]
        summaries = bundle.get("elementSummaries") or {}
        fixtures_by_id = {f["id"]: f for f in fixtures}
        elements_by_id = {e["id"]: e for e in bootstrap["elements"]}
    except (KeyError, TypeError) as e:
        raise ParseError(f"history bundle: missing field {e}") from e

    rows = []
    skipped, warnings = SkipCounter(), SkipCounter()
    if not live_by_round:
        warnings.add("noRounds")

    def add(player_id, fixture, team, stats, what):
        if (stats.get("minutes") or 0) <= 0:
            return
        if not (fixture.get("finished") or fixture.get("finished_provisional")):
            skipped.add("notFinished")
            return
        rows.append(_stat_row(player_id, fixture, team, stats, what))

    for round_key, live in live_by_round.items():
        try:
            round_no = int(round_key)
            elements = live["elements"]
        except (KeyError, TypeError, ValueError) as e:
            raise ParseError(f"live[{round_key!r}]: bad round or no elements") from e
        for i, element in enumerate(elements):
            what = f"live[{round_key}].elements[{i}]"
            try:
                if (element["stats"]["minutes"] or 0) <= 0:
                    continue
                player_id = as_int(element["id"], f"{what}.id")
                summary = summaries.get(str(player_id))
                if summary is not None:
                    in_round = [(j, h) for j, h in enumerate(summary["history"]) if h["round"] == round_no]
                    if not in_round:
                        # live에는 뛰었다고 나오는데 element-summary에 그 라운드가 없다 (조용히 버리지 않고 센다)
                        skipped.add("noRoundInSummary")
                    for j, h in in_round:
                        fixture = fixtures_by_id.get(h["fixture"])
                        if fixture is None:
                            skipped.add("unknownFixture")
                            continue
                        team = fixture["team_h"] if h["was_home"] else fixture["team_a"]
                        add(player_id, fixture, team, h, f"elementSummaries[{player_id}].history[{j}]")
                    continue
                if fpl_rules.split_reason(element, fixtures_by_id, elements_by_id) is not None:
                    skipped.add("unsplittable")
                    continue
                fixture = fixtures_by_id[fpl_rules.fixture_ids(element)[0]]
                add(player_id, fixture, elements_by_id[player_id]["team"], element["stats"], what)
            except (KeyError, TypeError) as e:
                raise ParseError(f"{what}: missing field {e}") from e
    run = bundle.get("run")
    return Rows(rows, skipped.counts, warnings.counts, collector_run=run if isinstance(run, dict) else None)


UPSERT_STAT = """
INSERT INTO player_match_stats (player_id, match_id, team_id, started, minutes, goals, assists, own_goals,
                                yellow_cards, red_cards, saves, bps, xg, xa)
VALUES (:player_id, :match_id, :team_id, :started, :minutes, :goals, :assists, :own_goals,
        :yellow_cards, :red_cards, :saves, :bps, :xg, :xa)
ON CONFLICT (player_id, match_id) DO UPDATE SET
    team_id = EXCLUDED.team_id, started = EXCLUDED.started, minutes = EXCLUDED.minutes, goals = EXCLUDED.goals,
    assists = EXCLUDED.assists, own_goals = EXCLUDED.own_goals, yellow_cards = EXCLUDED.yellow_cards,
    red_cards = EXCLUDED.red_cards, saves = EXCLUDED.saves, bps = EXCLUDED.bps, xg = EXCLUDED.xg, xa = EXCLUDED.xa
"""


def upsert_player_stats(con, rows):
    teams = _fpl_team_map(con)
    fixture_ids = sorted({r.fpl_fixture_id for r in rows})
    player_ids = sorted({r.player_id for r in rows})
    match_by_fixture = {r[1]: r[0] for r in con.run(
        "SELECT match_id, fpl_fixture_id FROM matches WHERE fpl_fixture_id = ANY(CAST(:ids AS integer[]))",
        ids=fixture_ids)} if fixture_ids else {}
    known_players = {r[0] for r in con.run(
        "SELECT player_id FROM players WHERE player_id = ANY(CAST(:ids AS integer[]))", ids=player_ids)} \
        if player_ids else set()
    skipped, warnings = counters_of(rows)
    upserted = 0
    for row in rows:
        match_id = match_by_fixture.get(row.fpl_fixture_id)
        team_id = teams.get(row.fpl_team_id)
        if match_id is None:
            skipped.add("matchNotFound")
            continue
        if team_id is None:
            skipped.add("unknownTeam")
            continue
        if row.player_id not in known_players:
            skipped.add("unknownPlayer")
            continue
        params = asdict(row)
        params.pop("fpl_fixture_id")
        params.pop("fpl_team_id")
        con.run(UPSERT_STAT, match_id=match_id, team_id=team_id, **params)
        upserted += 1
    return LoadResult(upserted, skipped.counts, warnings.counts)
