"""위키데이터 경력 적재: wikidata-careers 묶음 → players.wikidata_*, player_careers (V16, 결정 ⑩, 계획 4절).

묶음의 구단마다 SPARQL 결과(글자)를 풀어 사람 단위로 묶는다(한 사람이 여러 구단 결과에 나오면 합친다).
    사람: 위키데이터 Q-id, 영어·한국어 이름, 생년월일 값(날짜·정밀도)들
    소속 문장: 문장 id, 구단 Q-id·영어·한국어 이름, 시작·끝(날짜·정밀도), 영입 방식(loan 등)

FPL 선수와 짝(결정 ⑩: 이름과 생년월일이 둘 다 맞을 때만):
    1. 이미 그 Q-id가 저장된 선수(saved)
    2. 이름이 정확·악센트로 맞고(load_to_rds/player_match.name_stage, 전체 선수) 위키데이터 생년월일(일 정밀도) 중 하나가
       그 선수의 FPL 또는 football-data 생년월일과 같음 → 하나뿐이면 짝(다른 팀으로 옮긴 사람도 잡힌다)
    3. 그 사람이 나온 구단 결과의 우리 팀 선수 중 성만 맞고 생년월일(1월 1일 아님)이 같은 선수가 하나뿐 → surname
    이미 다른 Q-id가 저장된 선수는 후보가 아니고, 한 선수를 두 사람이 원하면 둘 다 짓지 않는다.
짝마다 players.wikidata_id(빈 칸만), wikidata_birth_date(일 정밀도 값이 하나일 때만, 아니면 NULL),
wikidata_label_ko(한국어 라벨, 사전 검수 대조용)를 바뀐 값만 고친다. name_ko(사전)는 건드리지 않는다.

경력(player_careers): 짝지은 선수의 소속 문장 중 국가대표(라벨에 national·olympic)와 여자 팀(women·ladies·W.F.C.)은 뺀다.
    is_youth: 라벨이 U-21·Under-23s·B·II·Reserves·Academy·Youth·Jong·Castilla·Atlètic·Primavera 등
    is_loan: 영입 방식 라벨에 loan
    team_id: 구단 Q-id가 우리 팀 Q-id면(이 묶음의 ?club, 없으면 전에 적재한 행에서 배운 값)
    날짜는 정밀도 9(연)·10(월)·11(일)만 남긴다(더 거칠면 NULL). 연·월 정밀도 날짜는 그 기간의 첫날이다.
    끝은 그 정밀도의 기간이 끝나는 날(연 → 12-31, 월 → 그달 마지막 날)도 시작보다 앞설 때만 버린다(badEnd).
    끝 기간이 시작을 품으면(예: 시작 2019-01-29 일, 끝 2019 연) 끝을 버리지 않고 ends_on을 시작 날짜로 올려 저장한다
    (정밀도는 그대로, 응답은 연도만 쓴다. V16 CHECK ends_on >= starts_on 때문, endRaised) (리뷰 L7)
    (선수, 문장 id)로 UPSERT하고, 이번에 받은 그 선수의 문장에 없는 행은 removed_at = now()(DELETE 없음).
    저장된 그 선수 행의 가장 새 fetched_at보다 오래된 원본이면 그 선수는 건너뛴다(olderThanStored).
짝을 못 찾은 FPL 선수(이번 묶음 구단의 status u 제외 선수)는 unmatched 목록(매칭 품질 경고, status는 그대로).
"""

import calendar
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from load_to_rds.base import LoadResult, ParseError, Rows, as_utc, counters_of
from load_to_rds.player_match import is_jan_first, name_stage, normalize

COLLECTOR = "collect-player-info"
SOURCE = "wikidata-careers"
MAX_LIST = 200
# 라벨 열 길이 (V16: players.wikidata_label_ko, player_careers.team_name·team_name_ko 모두 varchar(100))
LABEL_MAX = 100
NATIONAL_RE = re.compile(r"\b(national|olympic)\b", re.I)
WOMEN_RE = re.compile(r"\b(women|womens|ladies|wfc|w f c|femenino|feminin|feminine)\b")
YOUTH_RE = re.compile(r"\b(u ?\d{2}|under ?\d{2}s?|ii|b|reserves?|academy|youth|juniors?|jong|castilla|atletic|"
                      r"primavera)\b")
QID_RE = re.compile(r"/(Q[1-9][0-9]*)$")


@dataclass
class Statement:
    statement_id: str
    team_qid: str
    team_name: str
    team_name_ko: str | None = None
    start: tuple | None = None      # (date, 정밀도)
    end: tuple | None = None
    how: set = field(default_factory=set)


@dataclass
class Person:
    qid: str
    name: str
    name_ko: str | None = None
    dobs: dict = field(default_factory=dict)   # {date: 정밀도}
    clubs: set = field(default_factory=set)    # 이 사람이 나온 구단 결과의 우리 team_id
    statements: dict = field(default_factory=dict)


def _qid(uri):
    m = QID_RE.search(uri or "")
    return m.group(1) if m else None


def _time(value, precision):
    """(date, 정밀도) 또는 None. 정밀도 9(연)·10(월)·11(일)만, 기원전·이상한 값은 None."""
    try:
        p = int(precision)
    except (TypeError, ValueError):
        return None
    if p not in (9, 10, 11) or not isinstance(value, str):
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T", value)
    if not m:
        return None
    y, mon, d = (int(x) for x in m.groups())
    try:
        return date(y, mon if p >= 10 else 1, d if p == 11 else 1), p
    except ValueError:
        return None


def period_end(day, precision):
    """정밀도 기간이 끝나는 날: 연(9) → 그해 12-31, 월(10) → 그달 마지막 날, 일(11) → 그날."""
    if precision == 9:
        return date(day.year, 12, 31)
    if precision == 10:
        return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
    return day


def checked_end(start, end):
    """(저장할 끝, 결과). 결과: 'ok' | 'bad'(끝 기간이 시작보다 앞섬, 끝을 버림) | 'raised'(끝 기간이 시작을 품어
    ends_on을 시작 날짜로 올림, 정밀도는 그대로) (리뷰 L7)."""
    if not start or not end or end[0] >= start[0]:
        return end, "ok"
    if period_end(*end) < start[0]:
        return None, "bad"
    return (start[0], end[1]), "raised"


def _people(text, team_id, people, club_qids):
    try:
        bindings = json.loads(text)["results"]["bindings"]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"clubs[{team_id}]: not a SPARQL JSON result ({type(e).__name__})") from e
    for b in bindings:
        def v(key):
            item = b.get(key)
            return item.get("value") if isinstance(item, dict) else None

        club = _qid(v("club"))
        if club:
            club_qids[club] = team_id
        qid = _qid(v("player"))
        if qid is None:
            continue
        person = people.setdefault(qid, Person(qid, v("playerLabel") or qid))
        person.clubs.add(team_id)
        if v("playerLabelKo"):
            person.name_ko = v("playerLabelKo")
        dob = _time(v("dob"), v("dobPrecision"))
        if dob:
            person.dobs[dob[0]] = max(person.dobs.get(dob[0], 0), dob[1])
        statement_id = (v("st") or "").rsplit("/", 1)[-1]
        team = _qid(v("team"))
        # 질의가 deprecated 문장을 거르지만, 거르지 않던 조사 원본(12-1)도 같은 규칙으로 읽는다
        if not statement_id or team is None or (v("rank") or "").endswith("DeprecatedRank"):
            continue
        st = person.statements.setdefault(statement_id, Statement(statement_id, team, v("teamLabel") or team))
        if v("teamLabelKo"):
            st.team_name_ko = v("teamLabelKo")
        st.start = st.start or _time(v("start"), v("startPrecision"))
        st.end = st.end or _time(v("end"), v("endPrecision"))
        if v("howLabel"):
            st.how.add(v("howLabel"))


def parse(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("clubs"), dict):
        raise ParseError("wikidata-careers bundle has no clubs object")
    fetched_at = as_utc(payload.get("fetchedAt"), "fetchedAt")
    if fetched_at is None:
        raise ParseError("wikidata-careers bundle has no fetchedAt")
    people, club_qids = {}, {}
    for key, text in payload["clubs"].items():
        try:
            team_id = int(key)
        except ValueError as e:
            raise ParseError(f"clubs key {key!r} is not a team id") from e
        if not isinstance(text, str):
            raise ParseError(f"clubs[{key}] is not text")
        _people(text, team_id, people, club_qids)
    run = payload.get("run")
    rows = Rows(sorted(people.values(), key=lambda p: p.qid), collector_run=run if isinstance(run, dict) else None)
    rows.fetched_at = fetched_at
    rows.club_qids = club_qids
    rows.clubs = sorted({int(k) for k in payload["clubs"]})
    return rows


# 짝

def _players(con):
    rows = con.run("SELECT player_id, team_id, status, first_name, second_name, web_name, known_name, fpl_birth_date, "
                   "fd_birth_date, wikidata_id FROM players")
    return {r[0]: {"team_id": r[1], "status": r[2], "first_name": r[3] or "", "second_name": r[4] or "",
                   "web_name": r[5], "known_name": r[6] or "", "fpl_birth_date": r[7], "fd_birth_date": r[8],
                   "wikidata_id": r[9]} for r in rows}


def _day_dobs(person):
    return {d for d, p in person.dobs.items() if p == 11}


def _dob_matches(person, player, allow_jan_first=True):
    days = _day_dobs(person)
    ours = {player["fpl_birth_date"], player["fd_birth_date"]} - {None}
    if not allow_jan_first:
        ours = {d for d in ours if not is_jan_first(d)}
    return bool(days & ours)


def pair(people, players):
    """{player_id: (Person, 단계)}. 단계 = saved | exact | accent | surname."""
    by_qid = {p["wikidata_id"]: pid for pid, p in players.items() if p["wikidata_id"]}
    open_players = {pid for pid, p in players.items() if p["wikidata_id"] is None}
    wanted = defaultdict(list)
    for person in people:
        if person.qid in by_qid:
            wanted[by_qid[person.qid]].append((person, "saved"))
            continue
        hits = [(pid, name_stage(person.name, players[pid])) for pid in open_players]
        hits = [(pid, s) for pid, s in hits if s in ("exact", "accent") and _dob_matches(person, players[pid])]
        if len(hits) == 1:
            wanted[hits[0][0]].append((person, hits[0][1]))
            continue
        if hits:
            continue
        surname = [pid for pid in open_players if players[pid]["team_id"] in person.clubs
                   and name_stage(person.name, players[pid]) == "surname"
                   and _dob_matches(person, players[pid], allow_jan_first=False)]
        if len(surname) == 1:
            wanted[surname[0]].append((person, "surname"))
    return {pid: choices[0] for pid, choices in wanted.items() if len(choices) == 1}


# 적재

PLAYER = """
UPDATE players SET wikidata_id = :qid, wikidata_birth_date = :birth, wikidata_label_ko = :label_ko, updated_at = now()
WHERE player_id = :player_id AND (wikidata_id IS NULL OR wikidata_id = :qid)
  AND (wikidata_id IS NULL OR wikidata_birth_date IS DISTINCT FROM :birth
       OR wikidata_label_ko IS DISTINCT FROM :label_ko)
"""
UPSERT = """
INSERT INTO player_careers (player_id, statement_id, team_qid, team_name, team_name_ko, team_id, starts_on,
                            starts_precision, ends_on, ends_precision, is_loan, is_youth, fetched_at)
VALUES (:player_id, :statement_id, :team_qid, :team_name, :team_name_ko, :team_id, :starts_on, :starts_precision,
        :ends_on, :ends_precision, :is_loan, :is_youth, :fetched_at)
ON CONFLICT (player_id, statement_id) DO UPDATE SET
    team_qid = EXCLUDED.team_qid, team_name = EXCLUDED.team_name, team_name_ko = EXCLUDED.team_name_ko,
    team_id = EXCLUDED.team_id, starts_on = EXCLUDED.starts_on, starts_precision = EXCLUDED.starts_precision,
    ends_on = EXCLUDED.ends_on, ends_precision = EXCLUDED.ends_precision, is_loan = EXCLUDED.is_loan,
    is_youth = EXCLUDED.is_youth, fetched_at = EXCLUDED.fetched_at, removed_at = NULL, updated_at = now()
"""
MARK_REMOVED = """
UPDATE player_careers SET removed_at = now(), updated_at = now()
WHERE player_id = :player_id AND removed_at IS NULL AND NOT (statement_id = ANY(CAST(:ids AS text[])))
RETURNING statement_id
"""


def statement_kind(label):
    """'national' | 'women' | 'youth' | 'senior' (영어 라벨로)."""
    if NATIONAL_RE.search(label or ""):
        return "national"
    key = normalize(label)
    if WOMEN_RE.search(key):
        return "women"
    return "youth" if YOUTH_RE.search(key) else "senior"


def upsert(con, people):
    skipped, warnings = counters_of(people)
    players = _players(con)
    club_qids = dict(people.club_qids)
    for qid, team_id in con.run("SELECT DISTINCT team_qid, team_id FROM player_careers WHERE team_id IS NOT NULL"):
        club_qids.setdefault(qid, team_id)
    pairs = pair(people, players)
    stages, kinds = Counter(), Counter()
    upserted, ends = 0, Counter()
    for player_id, (person, stage) in sorted(pairs.items()):
        stored = con.run("SELECT max(fetched_at) FROM player_careers WHERE player_id = :p", p=player_id)[0][0]
        if stored is not None and stored > people.fetched_at:
            skipped.add("olderThanStored")
            continue
        stages[stage] += 1
        days = sorted(_day_dobs(person))
        # 한국어 라벨은 V16 varchar(100)까지 자른다(리뷰 L11, 구단 이름처럼)
        con.run(PLAYER, qid=person.qid, birth=days[0] if len(days) == 1 else None,
                label_ko=person.name_ko[:LABEL_MAX] if person.name_ko else None,
                player_id=player_id)
        kept = []
        for st in person.statements.values():
            kind = statement_kind(st.team_name)
            kinds[kind] += 1
            if kind in ("national", "women"):
                continue
            start = st.start
            end, check = checked_end(start, st.end)
            ends[check] += 1
            con.run(UPSERT, player_id=player_id, statement_id=st.statement_id, team_qid=st.team_qid,
                    team_name=st.team_name[:LABEL_MAX],
                    team_name_ko=(st.team_name_ko or None) and st.team_name_ko[:LABEL_MAX],
                    team_id=club_qids.get(st.team_qid), starts_on=start[0] if start else None,
                    starts_precision=start[1] if start else None, ends_on=end[0] if end else None,
                    ends_precision=end[1] if end else None, is_loan=any("loan" in h.lower() for h in st.how),
                    is_youth=kind == "youth", fetched_at=people.fetched_at)
            kept.append(st.statement_id)
            upserted += 1
        con.run(MARK_REMOVED, player_id=player_id, ids=kept)
    clubs = set(people.clubs)
    linked = {pid for pid in pairs} | {pid for pid, p in players.items() if p["wikidata_id"]}
    unmatched = [{"playerId": pid, "name": f"{p['first_name']} {p['second_name']}".strip(), "teamId": p["team_id"]}
                 for pid, p in sorted(players.items()) if p["team_id"] in clubs and p["status"] != "u"
                 and pid not in linked]
    if unmatched:
        warnings.add("unmatchedPlayers", len(unmatched))
    differs = con.run("SELECT count(*) FROM players WHERE wikidata_label_ko IS NOT NULL AND name_ko IS NOT NULL "
                      "AND wikidata_label_ko <> name_ko")[0][0]
    in_clubs = [pid for pid, p in players.items() if p["team_id"] in clubs and p["status"] != "u"]
    return LoadResult(upserted, skipped.counts, warnings.counts, {
        "matchStages": dict(stages), "unmatched": unmatched[:MAX_LIST],
        "careers": {"clubs": sorted(clubs), "people": len(people), "paired": len(pairs),
                    "playersInClubs": len(in_clubs),
                    "pairedInClubs": sum(1 for pid in in_clubs if pid in linked),
                    "statements": dict(kinds), "badEnd": ends["bad"], "endRaised": ends["raised"]},
        "koLabelDiffers": differs})
