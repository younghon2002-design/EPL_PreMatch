"""collect-match-stats 7일 백필: 저장소만 보고 놓친 EPL 경기를 찾고, API-Football 경기 ID를 정한다 (DB 접근 없음).

놓친 경기 = 기간 폴더 안의 가장 최근 이번 시즌 football-data 경기 원본에서, 킥오프가 [지금 - days, 지금 - 150분]이고
연기·취소·중단·몰수가 아닌 경기 (FINISHED, 또는 원본이 오래돼 아직 TIMED 등으로 남은 경기).
그 원본이 없거나(noFootballData) 시즌이 바뀌었으면(seasonChanged) 백필하지 않고 실행을 failed로 둔다.
경기 ID 찾는 순서:
  1. 저장된 API-Football 원본(기간 폴더): 받은 응답, 날짜 조회 요약(dateQueries), 최신 상태(fixtureUpdates), 백필 기록(estimates)
  2. 번호 추정: 26/27 경기 ID는 1557367부터 라운드 순서로 10개씩 빈 번호 없이 이어져 있다(11-11 관찰, 1~10라운드 =
     1557367~1557466). 보장이 아니므로 추정 ID 응답은 league 39·season 2026·라운드·두 팀·킥오프(24시간 안)를 확인하고,
     끝난 경기일 때만 저장한다. 저장된 응답 중 라운드 블록 밖에 있는 경기가 있으면 번호 규칙이 깨진 것으로 보고 추정하지 않는다
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from common import api_football as af
from common import storage, teams

FOOTBALL_DATA_SOURCE = "football-data-matches"
SEASON = 2026
# 이 날이 지나거나 더 새 시즌 football-data 원본이 보이면 백필하지 않고 실패한다(seasonChanged): 시즌이 바뀌면
# SEASON·SEASON_FIRST_FIXTURE_ID·common/teams.py를 함께 고쳐야 한다. 고치지 않으면 백필이 조용히 꺼지기 때문이다
SEASON_LAST_DAY = date(2027, 6, 30)
# 관찰 결과(11-11, 저장된 1~10라운드 100경기): 보장 아님. 확인 조건과 블록 검사가 틀린 저장을 막는다
SEASON_FIRST_FIXTURE_ID = 1557367
ROUND_SIZE = 10
DEFAULT_DAYS = 7
DEFAULT_ESTIMATE_LIMIT = 10  # 한 라운드 블록. 최악의 헛호출이 하루 100회의 10%
MAX_ESTIMATE_LIMIT = 30
# 킥오프 뒤 이만큼 지나야 끝났다고 본다(90분 + 하프타임 + 추가 시간·지연 여유). 그 전 경기는 날짜 조회가 잡는다
FINISH_AFTER = timedelta(minutes=150)
# 추정 ID 응답의 킥오프가 football-data 킥오프와 이만큼 안이어야 같은 경기다
KICKOFF_TOLERANCE = timedelta(hours=24)
# football-data 원본이 이보다 오래되면 경고만 남긴다(놓친 경기 판단이 늦을 수 있다)
STALE_AFTER = timedelta(hours=24)
# 백필 창 끝까지 이만큼이 안 남은 대상을 이번 실행에서 받지 못하면 실패로 드러낸다(다음 실행 때는 창 밖일 수 있다)
EXPIRES_WITHIN = timedelta(hours=24)
# 놓친 경기로 볼 football-data 상태. POSTPONED·CANCELLED·SUSPENDED·AWARDED는 통계가 없거나 다른 날 열린다
TARGET_STATUSES = frozenset({"FINISHED", "SCHEDULED", "TIMED", "IN_PLAY", "PAUSED", "EXTRA_TIME", "PENALTY_SHOOTOUT"})


class BackfillError(Exception):
    """football-data 원본 형식이 달라 놓친 경기를 정할 수 없다."""


@dataclass(frozen=True)
class Target:
    match_id: int       # football-data 경기 ID
    home: int           # API-Football 팀 ID
    away: int
    round: int
    kickoff: datetime

    @property
    def pair(self):
        return self.home, self.away

    def describe(self, reason):
        return {"match": self.match_id, "round": self.round, "home": self.home, "away": self.away,
                "kickoff": self.kickoff.isoformat(), "reason": reason}


@dataclass
class Known:
    """저장된 원본에서 아는 경기: (홈, 원정) → 경기 ID, 정체를 아는 경기 ID, 경기 ID → 라운드(EPL 2026만).
    mismatched: 두 팀은 맞는데 킥오프가 football-data와 달랐던 추정 ID (홈, 원정) → 경기 ID. by_pair와 달리 '아는 경기'로
    받지 않고(확인 없이 저장하지 않게) 그 두 팀 대상의 추정에서 그 ID만 다시 확인한다"""
    by_pair: dict = field(default_factory=dict)
    ids: set = field(default_factory=set)
    rounds: dict = field(default_factory=dict)
    mismatched: dict = field(default_factory=dict)

    def add(self, fixture_id, home, away, round_=None):
        fixture_id = int(fixture_id)
        self.ids.add(fixture_id)
        self.by_pair.setdefault((int(home), int(away)), fixture_id)
        if round_ is not None:
            self.rounds[fixture_id] = int(round_)

    def add_bundle(self, bundle):
        """API-Football 묶음 하나(api-football-fixtures·api-football-lineups, 또는 이번 실행의 묶음)에서 아는 경기를 더한다.
        예전 묶음의 모양이 달라도 그 항목만 건너뛴다(아는 경기가 줄 뿐, 틀린 경기를 저장하지는 않는다)."""
        for envelope in (bundle.get("fixtures") or {}).values():
            try:
                fixture = af.fixture_of(envelope)
                if fixture is not None and is_this_season_epl(fixture):
                    s = af.summary(fixture)
                    self.add(s["id"], s["home"], s["away"], round_of(fixture))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        for s in _summaries(bundle):
            try:
                self.add(s["id"], s["home"], s["away"], s.get("round"))
            except (KeyError, TypeError, ValueError):
                continue
        for entry in bundle.get("unsaved") or []:
            try:
                if entry.get("result") == af.ESTIMATE_MISMATCH:
                    fixture_id, pair = int(entry["id"]), (int(entry["home"]), int(entry["away"]))
                    self.mismatched[pair] = fixture_id  # 오래된 묶음부터 더하므로 나중 것이 이긴다
                    self.ids.add(fixture_id)
            except (KeyError, TypeError, ValueError, AttributeError):
                continue


def round_name(round_):
    return f"Regular Season - {round_}"


def round_of(fixture):
    """'Regular Season - 12' → 12. 다른 모양이면 None."""
    name = str((fixture.get("league") or {}).get("round") or "")
    prefix = "Regular Season - "
    number = name[len(prefix):]
    return int(number) if name.startswith(prefix) and number.isdigit() else None


def block(round_):
    """그 라운드의 경기 ID 범위 (관찰한 번호 규칙)."""
    start = SEASON_FIRST_FIXTURE_ID + ROUND_SIZE * (round_ - 1)
    return range(start, start + ROUND_SIZE)


def is_this_season_epl(fixture):
    league = fixture.get("league") or {}
    return league.get("id") == af.EPL_LEAGUE_ID and str(league.get("season")) == str(SEASON)


def estimate_summary(fixture):
    """백필 기록(estimates)에 남기는 요약: 다음 실행이 같은 ID를 다시 부르지 않게."""
    return {**af.summary(fixture), "round": round_of(fixture)}


def latest_football_data(store, dates):
    """기간 폴더 안의 가장 최근 이번 시즌 football-data 경기 원본 (키, 내용, 더 새 시즌). 없으면 키·내용은 None.
    collect_football_data는 지난 시즌(최근 맞대결용)도 받으므로 시즌을 확인한다. '더 새 시즌'은 그 원본보다 나중에 받은
    원본 중 SEASON보다 큰 시즌(없으면 None): 있으면 시즌이 바뀐 것이다. 최근 것부터 읽어 이번 시즌 원본에서 멈춘다."""
    newer = None
    for key in reversed(storage.keys_of(store, FOOTBALL_DATA_SOURCE, dates)):
        payload = storage.load_raw(store, key)
        season = str((payload.get("filters") or {}).get("season"))
        if season == str(SEASON):
            return key, payload, newer
        if season.isdigit() and int(season) > SEASON:
            newer = max(newer or 0, int(season))
    return None, None, newer


def targets(payload, now, days):
    """(놓친 경기 후보 목록, 팀 대응이 없는 football-data 경기 ID 목록)."""
    start, end = now - timedelta(days=days), now - FINISH_AFTER
    found, unknown = [], []
    try:
        for m in payload["matches"]:
            if m["status"] not in TARGET_STATUSES:
                continue
            kickoff = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
            if not start <= kickoff <= end:
                continue
            home, away = teams.api_football_id(m["homeTeam"]["id"]), teams.api_football_id(m["awayTeam"]["id"])
            if home is None or away is None:
                unknown.append(m["id"])
                continue
            found.append(Target(int(m["id"]), home, away, int(m["matchday"]), kickoff))
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise BackfillError(f"football-data matches have an unexpected shape ({type(e).__name__}: {e})") from None
    return sorted(found, key=lambda t: (t.kickoff, t.match_id)), unknown


def _summaries(bundle):
    """묶음의 경기 요약 {id, home, away, (round)}: 날짜 조회·최신 상태·백필 기록."""
    for rows in (bundle.get("dateQueries") or {}).values():
        yield from rows or []
    yield from (bundle.get("fixtureUpdates") or {}).values()
    yield from (bundle.get("estimates") or {}).values()


def known_fixtures(bundles):
    """저장된 API-Football 묶음들(api-football-fixtures·api-football-lineups)에서 아는 경기."""
    known = Known()
    for bundle in bundles:
        known.add_bundle(bundle)
    return known


def outside_blocks(known):
    """라운드 블록 밖에 있는 저장 경기 ID (있으면 번호 규칙이 깨진 것)."""
    return sorted(fid for fid, r in known.rounds.items() if fid not in block(r))


def split(found, known):
    """(ID를 아는 경기 [(Target, 경기 ID)], ID를 모르는 경기 {라운드: [Target]})."""
    with_id, missing = [], {}
    for t in found:
        fixture_id = known.by_pair.get(t.pair)
        if fixture_id is not None:
            with_id.append((t, fixture_id))
        else:
            missing.setdefault(t.round, []).append(t)
    return with_id, missing


def round_order(waiting):
    """추정할 라운드 순서: 그 라운드 대상 중 가장 이른 킥오프 순 (창 끝에 가까운 경기부터).
    라운드 번호 순이면 이번 주에 열린 연기 경기(옛 라운드)가 추정 상한을 먼저 쓴다."""
    return sorted(waiting, key=lambda r: (min(t.kickoff for t in waiting[r]), r))


def candidates(round_, known):
    """그 라운드 블록에서 아직 정체를 모르는 경기 ID (오름차순)."""
    return [fid for fid in block(round_) if fid not in known.ids]


def check(fixture, round_, waiting):
    """추정 ID 응답 확인. (결과, 대상 Target 또는 None).
    결과: 'broken'(리그·시즌·라운드가 다름: 번호 규칙이 깨짐) / 'other'(그 라운드의 다른 경기) /
          'mismatch'(두 팀은 맞는데 킥오프가 24시간 밖) / 'notFinished' / 'ok'"""
    if not is_this_season_epl(fixture) or round_of(fixture) != round_:
        return "broken", None
    pair = (fixture["teams"]["home"]["id"], fixture["teams"]["away"]["id"])
    target = next((t for t in waiting if t.pair == pair), None)
    if target is None:
        return "other", None
    if abs(af.kickoff_of(fixture) - target.kickoff) > KICKOFF_TOLERANCE:
        return "mismatch", target
    if not af.is_finished(fixture):
        return "notFinished", target
    return "ok", target
