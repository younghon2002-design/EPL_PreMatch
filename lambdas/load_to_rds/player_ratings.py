"""API-Football 선수 평점 → match_player_ratings (V17, docs/intent/stage-best-xi-ratings.md 7·9).

api-football-fixtures 원본(collect-match-stats, 끝난 경기)의 players[].statistics[0].games.rating을 경기·선수별로 쓴다.
API-Football 추가 호출은 없다. 평소에는 api_football.upsert_bundle이, 백필은 ratings_backfill이 같은 write()를 쓴다.

값 규칙 (로컬 원본 100경기 3600명 조사):
- 뛴 선수(minutes >= 1)만 행을 만든다. minutes가 null·0이면 행 없음(notPlayed). 8라운드쯤부터 미출전 교체가
  rating "0", minutes 0으로 온다. 뛴 시간 없이 0이 아닌 평점이 오면 행 없이 ratingWithoutMinutes로 센다
- 평점은 "7", "7.9", "6.85" 같은 문자열(숫자도 받는다) → 소수 둘째 자리 반올림. null → NULL. "0" → NULL(zeroRating:
  1분 뛴 선수가 "0"인 경우가 있다). 숫자가 아니거나 0~10 밖 → NULL(badRating, WARNING 로그 한 줄). 범위는
  반올림 전에 본다(아주 큰 수는 반올림에서 예외가 난다)
- 선수 id가 정수가 아닌 항목, 팀 id·선수 목록이 없는 블록은 뺀다(badPlayerEntry). 뛴 선수 가운데 DB 열에 넣을 수
  없는 항목(선수 id 1~2^31-1 밖, minutes 32767 초과, 100자로 자른 이름에 NUL이나 UTF-8로 바꿀 수 없는 문자)도
  뺀다(outOfRange). 한 경기에 같은 선수가 두 번이면 첫 것만(duplicatePlayer)
쓰기:
- 팀 단위로 쓴다. 그 팀에서 뛴 선수가 11명 이상이고(라인업 11명 규칙과 같은 생각, 아니면 incompleteTeam) 평점이
  있는 선수도 11명 이상일 때만(아니면 fewRatings) 쓴다. 통계·라인업처럼 나쁜 응답은 저장된 값을 덮지 않는다.
  players[]가 빈 경기(noPlayers)나 빠진 팀(noTeam)도 쓰지 않고 저장된 값을 둔다(늦은 재수집이 채운다)
- (match_id, 선수) UPSERT, 저장된 fetched_at보다 새롭거나 같을 때만 덮는다(막힌 행은 stale). epl_loader에 DELETE가 없어
  새 원본에서 빠진 선수 행은 남는다: 읽는 쪽은 경기·팀마다 가장 새 fetched_at 행만 보이는 뷰 current_match_player_ratings
- SAVEPOINT 안에서 쓰고 짝 수(paired)도 그 안에서 센다. DB 오류(V17 전 DB라 표 없음, CHECK 위반 등)는 평점만
  되돌리고 warnings ratingsFailed(partial)와 details ratingsError. 통계·라인업은 그대로 커밋된다
- 선수 짝은 저장하지 않는다. 읽을 때 players.apifootball_id(사진과 같은 키)로 잇는다. paired는 쓰는 시점의 짝 수
결과는 details ratingCheck {teams, rows, rated, nullRating, zeroRating, badRating, notPlayed, paired, unpaired, stale,
issues}(collection_runs.details에도 남는다). issues의 품질 수는 화면 보조 값이라 status를 바꾸지 않는다.
"""

import logging
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import pg8000.native

from common import api_football as af

log = logging.getLogger(__name__)

MAX_NAME_LENGTH = 100
MAX_PLAYER_ID = 2**31 - 1    # integer 열
MAX_MINUTES = 2**15 - 1      # smallint 열
MAX_ERROR_LENGTH = 300
CENT = Decimal("0.01")
MAX_RATING = Decimal(10)


@dataclass(frozen=True)
class PlayerRating:
    api_id: int
    name: str
    minutes: int
    rating: Decimal | None
    zero: bool = False   # 원본 평점이 0
    bad: bool = False    # 원본 평점이 숫자가 아니거나 범위 밖


@dataclass(frozen=True)
class TeamRatings:
    api_team_id: int
    players: tuple       # 뛴 선수 PlayerRating
    not_played: int


@dataclass(frozen=True)
class FixtureRatings:
    present: bool        # players[]에 항목이 있었다
    teams: tuple         # TeamRatings
    issues: tuple        # ((이유, 건수), ...) 파싱 단계에서 센 것


NO_RATINGS = FixtureRatings(False, (), ())


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_rating(value):
    """(Decimal 또는 None, zero, bad)."""
    if value is None:
        return None, False, False
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None, False, True
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None, False, True
    if not number.is_finite():
        return None, False, True
    if number == 0:
        return None, True, False
    if not 0 < number <= MAX_RATING:
        return None, False, True
    rounded = number.quantize(CENT, rounding=ROUND_HALF_UP)
    if not 0 < rounded <= MAX_RATING:
        return None, False, True
    return rounded, False, False


def _storable_text(text):
    """PostgreSQL text에 넣을 수 있는가 (NUL 없음, UTF-8로 바꿀 수 있음: 짝 없는 서로게이트는 안 된다)."""
    if "\x00" in text:
        return False
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _games(entry):
    stats = entry.get("statistics")
    games = stats[0].get("games") if isinstance(stats, list) and stats and isinstance(stats[0], dict) else None
    return games if isinstance(games, dict) else {}


def parse_fixture(f):
    """경기 하나의 players[] → FixtureRatings. 이상한 항목은 그 항목만 빼고 센다(예외를 내지 않는다)."""
    blocks = f.get("players")
    if not isinstance(blocks, list) or not blocks:
        return NO_RATINGS
    issues, seen, teams = {}, set(), []

    def count(reason):
        issues[reason] = issues.get(reason, 0) + 1

    for block in blocks:
        team = block.get("team") if isinstance(block, dict) else None
        entries = block.get("players") if isinstance(block, dict) else None
        if not isinstance(team, dict) or not _is_int(team.get("id")) or not isinstance(entries, list):
            count("badPlayerEntry")
            continue
        played, not_played = [], 0
        for entry in entries:
            player = entry.get("player") if isinstance(entry, dict) else None
            if not isinstance(player, dict) or not _is_int(player.get("id")):
                count("badPlayerEntry")
                continue
            games = _games(entry)
            minutes = games.get("minutes")
            if minutes is not None and (not _is_int(minutes) or minutes < 0):
                count("badPlayerEntry")
                continue
            rating, zero, bad = parse_rating(games.get("rating"))
            if not minutes:
                not_played += 1
                if rating is not None or bad:
                    count("ratingWithoutMinutes")
                continue
            # 행이 될 항목만 DB 열 범위를 본다 (실제 원본에 미출전 선수 id 0 항목이 있다: 그건 notPlayed)
            name = player.get("name") if isinstance(player.get("name"), str) else ""
            name = name[:MAX_NAME_LENGTH]
            if not 1 <= player["id"] <= MAX_PLAYER_ID or minutes > MAX_MINUTES or not _storable_text(name):
                count("outOfRange")
                continue
            if player["id"] in seen:
                count("duplicatePlayer")
                continue
            seen.add(player["id"])
            played.append(PlayerRating(player["id"], name, minutes, rating, zero, bad))
        teams.append(TeamRatings(team["id"], tuple(played), not_played))
    return FixtureRatings(True, tuple(teams), tuple(sorted(issues.items())))


UPSERT_RATING = """
INSERT INTO match_player_ratings (match_id, apifootball_player_id, team_id, apifootball_name, minutes, rating,
                                  fetched_at)
VALUES (:match_id, :api_id, :team_id, :name, :minutes, :rating, :fetched_at)
ON CONFLICT (match_id, apifootball_player_id) DO UPDATE
SET team_id = EXCLUDED.team_id, apifootball_name = EXCLUDED.apifootball_name, minutes = EXCLUDED.minutes,
    rating = EXCLUDED.rating, fetched_at = EXCLUDED.fetched_at
WHERE match_player_ratings.fetched_at <= EXCLUDED.fetched_at
RETURNING 1
"""

PAIRED = "SELECT apifootball_id FROM players WHERE apifootball_id = ANY(CAST(:ids AS integer[]))"

COUNTS = ("teams", "rows", "rated", "nullRating", "zeroRating", "badRating", "notPlayed", "paired", "unpaired",
          "stale")


def empty_check():
    return {**{k: 0 for k in COUNTS}, "issues": {}}


def _plan(resolved, issues):
    """쓸 팀 [(행, match_id, team_id, TeamRatings)]. 쓰지 않는 경기·팀은 issues에 센다."""
    def count(reason, n=1):
        issues[reason] = issues.get(reason, 0) + n

    out = []
    for row, match_id, home, away in resolved:
        ratings = row.ratings
        for reason, n in ratings.issues:
            count(reason, n)
        if not ratings.present:
            count("noPlayers")
            continue
        sides = {row.api_home: home, row.api_away: away}
        seen = set()
        for team in ratings.teams:
            team_id = sides.get(team.api_team_id)
            if team_id is None:
                count("teamNotInMatch")
                continue
            seen.add(team_id)
            if len(team.players) < af.STARTERS:
                count("incompleteTeam")
                continue
            if sum(p.rating is not None for p in team.players) < af.STARTERS:
                count("fewRatings")
                continue
            out.append((row, match_id, team_id, team))
        for _ in {home, away} - seen:
            count("noTeam")
    return out


def _error_text(error):
    detail = error.args[0] if error.args and isinstance(error.args[0], dict) else {}
    text = f"SQLSTATE {detail.get('C')}: {detail.get('M')}" if detail else f"{type(error).__name__}: {error}"
    return text[:MAX_ERROR_LENGTH]


def write(con, resolved, warnings):
    """resolved = [(FixtureRow, match_id, 홈 team_id, 원정 team_id)]의 평점을 쓴다(트랜잭션 안).
    (ratingCheck, 오류 문장 또는 None). DB 오류면 평점 쓰기만 되돌리고 warnings에 ratingsFailed를 센다."""
    check = empty_check()
    teams = _plan(resolved, check["issues"])
    if not teams:
        return check, None
    stale = 0
    players = [p for _, _, _, team in teams for p in team.players]
    con.run("SAVEPOINT player_ratings")
    try:
        for row, match_id, team_id, team in teams:
            for p in team.players:
                written = con.run(UPSERT_RATING, match_id=match_id, api_id=p.api_id, team_id=team_id, name=p.name,
                                  minutes=p.minutes, rating=p.rating, fetched_at=row.fetched_at)
                stale += not written
        paired = {r[0] for r in con.run(PAIRED, ids=sorted({p.api_id for p in players}))}
    except pg8000.native.DatabaseError as e:
        con.run("ROLLBACK TO SAVEPOINT player_ratings")
        warnings.add("ratingsFailed")
        return {**empty_check(), "issues": check["issues"]}, _error_text(e)
    con.run("RELEASE SAVEPOINT player_ratings")

    check.update(teams=len(teams), rows=len(players), rated=sum(p.rating is not None for p in players),
                 nullRating=sum(p.rating is None for p in players), zeroRating=sum(p.zero for p in players),
                 badRating=sum(p.bad for p in players), notPlayed=sum(t.not_played for _, _, _, t in teams),
                 paired=sum(p.api_id in paired for p in players), stale=stale)
    check["unpaired"] = check["rows"] - check["paired"]
    if check["badRating"]:
        log.warning("%d player rating(s) were not numbers in 0..10 and were stored as NULL", check["badRating"])
    return check, None
