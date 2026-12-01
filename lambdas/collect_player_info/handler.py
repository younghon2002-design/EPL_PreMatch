"""collect-player-info: 선수 정보 원본을 받은 그대로 저장한다 (docs/intent/stage-player-info.md, 12-1). VPC 밖, DB 접근 없음.

event의 "mode"가 꼭 있어야 하고, 모드마다 받는 키가 정해져 있다(모르는 키는 예외).

    {"mode": "fd-squads"}
        football-data.org 대회 팀 명단(/competitions/PL/teams) 1회 → raw/football-data-teams/{날짜}/{HHmm}.json
        (응답 그대로: {count, season, teams: [{id, name, tla, squad: [{id, name, position, dateOfBirth, nationality}]}]}).
        선수 국적·생년월일의 출처. 호출이 실패하거나 teams 목록이 없으면 저장하지 않고 status failed와 ERROR 한 줄.

    {"mode": "af-squads"[, "teams": [57, 65]]}
        API-Football 팀 명단(/players/squads?team=) 우리 팀(teams.team_id)마다 1회. teams가 없으면 20팀. 수동만 부른다.
        사진 짝(players.apifootball_id)과 등번호의 출처. 하루 100회는 예약 수집과 같은 키라 상한을 코드에 고정한다:
          - 한 실행 최대 AF_SQUADS_MAX_CALLS(20)회
          - 응답 헤더의 남은 하루 호출 수가 AF_KEEP_REMAINING(30) 이하가 되면 남은 팀은 부르지 않는다(그날 예약 수집 몫,
            runbook 2절 예산). 첫 응답 전에는 남은 수를 모른다. 이렇게 멈추면 status partial이고 남은 팀은
            skipped.keepRemaining에 있다(다음 날 teams로 이어 받는다)
        묶음 raw/api-football-squads/{날짜}/{HHmm}.json:
            {"teams": {"<우리 team_id>": GET /players/squads 응답 전체}, "fetchedAt": ISO 시각,
             "run": {collector, status, calls, quota, failed: [{team, error, at}], stoppedBy, skipped, requested, problem?}}
        팀별 호출이 실패하면(HTTP 오류·API errors·응답 모양) 그 팀만 failed에 남기고 다음 팀으로 간다. 하루 한도·키 오류처럼
        다음 호출도 실패할 오류면 남은 팀은 부르지 않는다(afterStop). 실패·멈춤·시간 부족이 있으면 status failed와 ERROR 한 줄.
        받은 것이 없어도 run을 담아 저장한다(적재가 collection_runs에 결과를 남긴다).

    {"mode": "wiki-transfers"[, "windows": ["2025-06", "2026-01", "2026-06"]]}
        위키백과 'List of English football transfers <창>' 문서(action=parse, wikitext·revid) 창마다 1회, 1초 간격.
        windows가 없으면 자동 갱신(EventBridge 2시간마다·session-start): 오늘(UTC)이 이적 시장 기간(여는 날 ~ 마감 + 7일,
        common/transfer_windows.py)이 아니거나 오늘 받은 원본 중 run.status가 success인 것이 이미 있으면 부르지 않고
        success(skipped에 이유)로 끝난다. 그래서 세션이 열린 날 하루 1회다. 실패한 실행의 원본은 세지 않아 다음 예약
        (2시간 뒤)이 다시 받는다. windows를 주면(수동) 기간·오늘 원본과 관계없이 그 창들을 받는다.
        묶음 raw/wiki-transfers/{날짜}/{HHmm}.json:
            {"pages": [{"window", "title", "response": action=parse 응답 그대로}], "fetchedAt": ISO 시각,
             "run": {collector, status, calls, failed: [{window, error, at}], skipped, requested}}
        문서가 없거나(missingtitle 등 API error)·HTTP 오류면 그 창만 failed. 하나라도 실패하면 status failed와 ERROR 한 줄.
        응답이 WIKI_MAX_BYTES(5MB)를 넘거나 WIKI_TOTAL_SECONDS(30초)보다 오래 걸리면 그 창만 failed.
        User-Agent는 프로젝트 이름 + 저장소 주소(이메일 없음, common/wiki.py).

    {"mode": "wikidata"[, "teams": [57, 65]]}
        위키데이터 SPARQL(query.wikidata.org) 우리 팀마다 1회(teams가 없으면 20팀), 1초 간격. 수동만 부른다(경력은 거의 안 바뀐다).
        질의(WIKIDATA_QUERY): 그 구단(영어 위키백과 문서 제목으로 찾는다)에 끝 날짜 없는 소속(P54) 문장이 있는 사람 중
        생년월일이 1980-01-01 이후인 사람의 영어·한국어 이름, 생년월일(정밀도), 소속 문장 전부(구단 영어·한국어 이름,
        시작 P580·끝 P582와 정밀도, 영입 방식 P1642). deprecated 문장은 뺀다.
        묶음 raw/wikidata-careers/{날짜}/{HHmm}.json: {"clubs": {"<우리 team_id>": "<받은 SPARQL JSON 글자 그대로>"},
            "fetchedAt", "run": {collector, status, calls, failed: [{team, error, at}], skipped, requested}}
        원문을 글자로 두는 것은 적재가 팀별로 따로 풀어 메모리를 아끼려는 것이다(20팀 약 18MB).
        팀별 호출이 실패하거나 SPARQL 결과가 아니면 그 팀만 failed. 서버 제한이 60초라 호출마다 90초까지 기다린다.
        팀당 응답이 WIKIDATA_MAX_BYTES(10MB)를 넘거나 전체 90초를 넘으면 그 팀만 failed.

잘못된 event·키 없음·같은 분의 두 번째 실행·저장 실패는 다른 수집 함수처럼 예외다.
"""

import json
import logging
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from common import api_football as af
from common import config, http, storage, transfer_windows, wiki
from common.deadline import Deadline
from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL, WIKIPEDIA_TITLES

COLLECTOR = "collect-player-info"
FD_SQUADS, AF_SQUADS, WIKI_TRANSFERS, WIKIDATA = "fd-squads", "af-squads", "wiki-transfers", "wikidata"
# 모드 → event에 올 수 있는 키
MODES = {FD_SQUADS: frozenset({"mode"}), AF_SQUADS: frozenset({"mode", "teams"}),
         WIKI_TRANSFERS: frozenset({"mode", "windows"}), WIKIDATA: frozenset({"mode", "teams"})}

FD_SOURCE = "football-data-teams"
FD_URL = "https://api.football-data.org/v4/competitions/PL/teams"
AF_SOURCE = "api-football-squads"
AF_SQUADS_MAX_CALLS = 20
AF_KEEP_REMAINING = 30
WIKI_SOURCE = "wiki-transfers"
WIKIDATA_SOURCE = "wikidata-careers"
WIKIDATA_TIMEOUT_SECONDS = 90  # 서버 쪽 제한(60초)보다 길게
# 응답 상한 (12-1 리뷰 L3, 누구나 고치는 출처): 넘으면 그 창·그 팀만 실패(http.TooLarge, 다 받기 전에 멈춘다).
# 위키백과 이적 문서는 action=parse JSON 약 0.4MB(2026-06), 위키데이터는 팀당 약 0.9MB(20팀 약 18MB)라 넉넉하다.
# 전체 시간은 Deadline이 호출 1회에 잡아 두는 최악 시간과 같게 둔다(위키백과 30초, 위키데이터 90초): 조금씩 흘려 보내는
# 응답이 그보다 오래 걸려 저장할 시간을 먹지 않게
WIKI_MAX_BYTES = 5 * 1024 * 1024
WIKI_TOTAL_SECONDS = http.DEFAULT_TIMEOUT_SECONDS
WIKIDATA_MAX_BYTES = 10 * 1024 * 1024
WIKIDATA_TOTAL_SECONDS = WIKIDATA_TIMEOUT_SECONDS
# 한 줄 = (사람, 생년월일 값 하나, 소속 문장 하나, 영입 방식 하나). 사람·문장은 적재가 묶는다. TITLE은 영어 위키백과 문서 제목.
# 12-1 조사 질의에 더한 것(2차 수정): 생년월일 1980-01-01 이후, 사람·구단 한국어 라벨, 소속 문장의 deprecated 거르기.
# 구단은 문서 주소 대신 문서 이름(schema:name)으로 찾는다(주소의 '&' 같은 글자 인코딩을 신경 쓰지 않게)
WIKIDATA_QUERY = """
SELECT ?club ?player ?playerLabel ?playerLabelKo ?dob ?dobPrecision ?st ?team ?teamLabel ?teamLabelKo ?rank
       ?start ?startPrecision ?end ?endPrecision ?how ?howLabel WHERE {
  ?article schema:about ?club ;
           schema:isPartOf <https://en.wikipedia.org/> ;
           schema:name "TITLE"@en .
  ?cur ps:P54 ?club ;
       wikibase:rank ?curRank .
  ?player p:P54 ?cur .
  FILTER(?curRank != wikibase:DeprecatedRank)
  FILTER NOT EXISTS { ?cur pq:P582 ?curEnd . }
  ?player wdt:P31 wd:Q5 .
  ?player p:P569/psv:P569 ?dobValue .
  ?dobValue wikibase:timeValue ?dob ;
            wikibase:timePrecision ?dobPrecision .
  FILTER(?dob >= "1980-01-01T00:00:00Z"^^xsd:dateTime)
  ?player p:P54 ?st .
  ?st ps:P54 ?team ;
      wikibase:rank ?rank .
  FILTER(?rank != wikibase:DeprecatedRank)
  OPTIONAL { ?st pqv:P580 ?startValue . ?startValue wikibase:timeValue ?start ; wikibase:timePrecision ?startPrecision . }
  OPTIONAL { ?st pqv:P582 ?endValue . ?endValue wikibase:timeValue ?end ; wikibase:timePrecision ?endPrecision . }
  OPTIONAL { ?st pq:P1642 ?how . }
  OPTIONAL { ?player rdfs:label ?playerLabelKo . FILTER(LANG(?playerLabelKo) = "ko") }
  OPTIONAL { ?team rdfs:label ?teamLabelKo . FILTER(LANG(?teamLabelKo) = "ko") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""
# Wikimedia API는 요청을 이어서 보내도 되지만 예의상 사이를 둔다
WIKI_INTERVAL_SECONDS = 1

log = logging.getLogger(__name__)


def parse_event(event):
    """(모드, 설정) 설정: af-squads는 {"teams": 우리 team_id 튜플(순서 유지)}."""
    if not isinstance(event, dict):
        raise ValueError('event must be an object such as {"mode": "fd-squads"}')
    mode = event.get("mode")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    unknown = set(event) - MODES[mode]
    if unknown:
        raise ValueError(f"mode {mode} does not take {', '.join(sorted(unknown))}")
    settings = {}
    if mode in (AF_SQUADS, WIKIDATA):
        settings["teams"] = _teams(event.get("teams"))
    if mode == WIKI_TRANSFERS:
        settings["windows"] = _windows(event.get("windows"))
    return mode, settings


def _windows(value):
    """None(자동 갱신) 또는 창 튜플(수동)."""
    if value is None:
        return None
    if not isinstance(value, list) or not value or any(not isinstance(w, str) for w in value):
        raise ValueError('windows must be a non-empty list of window codes such as ["2026-06"]')
    if len(set(value)) != len(value):
        raise ValueError("windows has the same window twice")
    unknown = [w for w in value if w not in transfer_windows.BY_CODE]
    if unknown:
        raise ValueError(f"windows has unknown codes {unknown}; known: {', '.join(transfer_windows.BY_CODE)}")
    return tuple(transfer_windows.BY_CODE[w] for w in value)


def _teams(value):
    if value is None:
        return tuple(FOOTBALL_DATA_TO_API_FOOTBALL)
    if (not isinstance(value, list) or not value
            or any(isinstance(t, bool) or not isinstance(t, int) for t in value)):
        raise ValueError("teams must be a non-empty list of team ids such as [57, 65]")
    if len(set(value)) != len(value):
        raise ValueError("teams has the same team twice")
    unknown = [t for t in value if t not in FOOTBALL_DATA_TO_API_FOOTBALL]
    if unknown:
        raise ValueError(f"teams has ids that are not our teams: {unknown}")
    return tuple(value)


def handler(event, context, *, fetch=None, sleep=time.sleep, store=None, now=None):
    mode, settings = parse_event(event)
    if mode == FD_SQUADS:
        return collect_fd_squads(context, fetch or http.get_json, store, now)
    if mode == WIKI_TRANSFERS:
        return collect_wiki_transfers(settings["windows"], context, fetch or http.get_json, sleep, store, now)
    if mode == WIKIDATA:
        return collect_wikidata(settings["teams"], context, fetch or http.get_bytes, sleep, store, now)
    return collect_af_squads(settings["teams"], context, fetch or http.get_json_with_headers, sleep, store, now)


# fd-squads

def _fd_failed(error, skipped=None):
    return {"collector": COLLECTOR, "mode": FD_SQUADS, "status": "failed", "key": None, "teams": 0, "players": 0,
            "failed": [{"source": FD_SOURCE, "error": error}] if error else [], "skipped": skipped or {}}


def collect_fd_squads(context, fetch, store, now):
    token = config.secret("FOOTBALL_DATA_TOKEN")
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    with storage.reserve(store, [storage.raw_key(FD_SOURCE, at)]):
        # 호출 뒤 저장할 시간이 없으면 부르지 않는다 (common/deadline.py)
        if not deadline.allows(0):
            log.error("collect-player-info fd-squads has too little Lambda time left (%.1fs); not fetched",
                      deadline.remaining_seconds())
            return _fd_failed(None, {"overTime": [FD_SOURCE]})
        try:
            payload = fetch(FD_URL, {"X-Auth-Token": token})
        except http.FetchError as e:
            error = http.failure_text(e)
        else:
            teams = payload.get("teams") if isinstance(payload, dict) else None
            error = None if isinstance(teams, list) else "unexpected body: no teams list"
        if error is not None:
            log.error("collect-player-info fd-squads failed: %s", error)
            return _fd_failed(error)
        key = storage.save_raw(store, FD_SOURCE, payload, at)
    players = sum(len(t.get("squad") or []) for t in teams if isinstance(t, dict))
    log.info("Saved %s (%d teams, %d players) to %s", FD_SOURCE, len(teams), players, key)
    return {"collector": COLLECTOR, "mode": FD_SQUADS, "status": "success", "key": key, "teams": len(teams),
            "players": players, "failed": [], "skipped": {}}


# af-squads

def _check_squad(body, api_team_id, what):
    """응답에 그 팀 명단 하나가 있어야 한다: response = [{team: {id}, players: [...]}]."""
    with af.response_shape(what):
        response = body["response"]
        if len(response) != 1:
            raise af.ApiFootballError(f"{what}: expected one squad, got {len(response)}")
        squad = response[0]
        if squad["team"]["id"] != api_team_id or not isinstance(squad["players"], list):
            raise af.ApiFootballError(f"{what}: squad of team {squad['team']['id']}, not {api_team_id}")


def collect_af_squads(teams, context, fetch, sleep, store, now):
    key = config.secret("APIFOOTBALL_KEY")
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    caller = af.Caller(fetch, sleep, {af.KEY_HEADER: key}, min(len(teams), AF_SQUADS_MAX_CALLS), Deadline(context))
    fetched, failed = {}, []
    skipped = {"keepRemaining": [], "overLimit": [], "overQuota": [], "overTime": [], "afterStop": []}
    with storage.reserve(store, [storage.raw_key(AF_SOURCE, at)]):
        for i, team_id in enumerate(teams):
            remaining = caller.quota["dayRemaining"]
            if remaining is not None and remaining <= AF_KEEP_REMAINING:
                skipped["keepRemaining"] = list(teams[i:])
                break
            if caller.budget() <= 0:
                skipped[caller.skip_reason()] = list(teams[i:])
                break
            api_team_id = FOOTBALL_DATA_TO_API_FOOTBALL[team_id]
            what = f"team {team_id}"
            try:
                body = caller.get(f"/players/squads?team={api_team_id}", what)
                _check_squad(body, api_team_id, what)
            except af.CALL_ERRORS as e:
                failed.append({"team": team_id, "error": str(e)[:af.MAX_ERROR_LENGTH],
                               "at": datetime.now(timezone.utc).isoformat()})
                continue
            fetched[str(team_id)] = body
        skipped = {k: v for k, v in skipped.items() if v}
        status = af.run_status(failed, caller.stopped, skipped)
        if status == "success" and skipped.get("keepRemaining"):
            status = "partial"
        run = {"collector": COLLECTOR, "status": status, "calls": caller.calls, "quota": caller.quota,
               "failed": failed, "stoppedBy": caller.stopped, "skipped": skipped, "requested": list(teams)}
        if status == "partial":
            run["problem"] = (f"kept {AF_KEEP_REMAINING} daily calls for the scheduled collection; "
                              f"run again with teams {skipped['keepRemaining']}")
        saved_key = storage.save_raw(store, AF_SOURCE, {"teams": fetched, "fetchedAt": at.isoformat(), "run": run},
                                     at)
    result = {"collector": COLLECTOR, "mode": AF_SQUADS, "status": status, "key": saved_key,
              "saved": [int(t) for t in fetched], "failed": failed, "skipped": skipped, "calls": caller.calls,
              "quota": caller.quota, "stoppedBy": caller.stopped}
    if status == "failed":
        log.error("collect-player-info af-squads failed: %s; stopped by %s; skipped %s; saved %s", failed,
                  caller.stopped, skipped, result["saved"])
    elif status == "partial":
        log.warning("collect-player-info af-squads partial: %s", run["problem"])
    else:
        log.info("Saved %s (%d teams, %d calls) to %s", AF_SOURCE, len(fetched), caller.calls, saved_key)
    return result


# wiki-transfers

def _wiki_skipped(reason, detail):
    log.info("collect-player-info wiki-transfers skipped: %s %s", reason, detail)
    return {"collector": COLLECTOR, "mode": WIKI_TRANSFERS, "status": "success", "key": None, "saved": [],
            "failed": [], "skipped": {reason: [detail]}}


def _check_page(body, window):
    """action=parse 응답에 위키텍스트가 있어야 한다. API error(문서 없음 등)는 그 창 실패."""
    if not isinstance(body, dict):
        raise ValueError("unexpected body")
    if "error" in body:
        error = body["error"] if isinstance(body["error"], dict) else {}
        raise ValueError(f"API error {error.get('code')}: {str(error.get('info'))[:120]}")
    page = body.get("parse")
    if not isinstance(page, dict) or not isinstance(page.get("wikitext"), str) or not page["wikitext"]:
        raise ValueError(f"no wikitext for {window.title!r}")


def _succeeded(store, key):
    """오늘 원본이 '오늘 받음'인가: 수집 실행이 success로 끝난 것만 (리뷰 L6). 실패한 실행도 run을 담아 저장하므로
    그것까지 세면 위키가 잠깐 막힌 날은 하루 종일 다시 받지 않는다."""
    run = storage.load_raw(store, key).get("run")
    return isinstance(run, dict) and run.get("status") == "success"


def collect_wiki_transfers(windows, context, fetch, sleep, store, now):
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    if windows is None:
        window = transfer_windows.refreshing_on(at.date())
        if window is None:
            return _wiki_skipped("notInWindow", at.date().isoformat())
        if any(_succeeded(store, key) for key in storage.keys_of(store, WIKI_SOURCE, [at.date()])):
            return _wiki_skipped("alreadyToday", at.date().isoformat())
        windows = (window,)
    deadline = Deadline(context)
    pages, failed, over_time = [], [], []
    with storage.reserve(store, [storage.raw_key(WIKI_SOURCE, at)]):
        calls = 0
        for i, window in enumerate(windows):
            interval = WIKI_INTERVAL_SECONDS if calls else 0
            if over_time or not deadline.allows(interval):
                over_time.append(window.code)
                continue
            if calls:
                sleep(interval)
            calls += 1
            try:
                body = fetch(wiki.parse_url(window.title), {"User-Agent": wiki.USER_AGENT}, max_bytes=WIKI_MAX_BYTES,
                             total_seconds=WIKI_TOTAL_SECONDS)
                _check_page(body, window)
            except (http.FetchError, ValueError) as e:
                failed.append({"window": window.code, "error": str(e)[:http.MAX_FAILURE_TEXT],
                               "at": datetime.now(timezone.utc).isoformat()})
                continue
            pages.append({"window": window.code, "title": window.title, "response": body})
        skipped = {"overTime": over_time} if over_time else {}
        status = "failed" if failed or over_time else "success"
        run = {"collector": COLLECTOR, "status": status, "calls": calls, "failed": failed, "skipped": skipped,
               "requested": [w.code for w in windows]}
        key = storage.save_raw(store, WIKI_SOURCE, {"pages": pages, "fetchedAt": at.isoformat(), "run": run}, at)
    saved = [p["window"] for p in pages]
    if status == "failed":
        log.error("collect-player-info wiki-transfers failed: %s; skipped %s; saved %s", failed, skipped, saved)
    else:
        log.info("Saved %s (%s) to %s", WIKI_SOURCE, ", ".join(saved), key)
    return {"collector": COLLECTOR, "mode": WIKI_TRANSFERS, "status": status, "key": key, "saved": saved,
            "failed": failed, "skipped": skipped, "calls": calls}


# wikidata

def wikidata_query(title):
    """그 구단(영어 위키백과 문서 제목) 질의. 문서 제목은 SPARQL 문자열 안에 들어가므로 따옴표·역슬래시를 막는다."""
    if '"' in title or "\\" in title:
        raise ValueError(f"title cannot go into the query: {title!r}")
    return WIKIDATA_QUERY.replace("TITLE", title)


def wikidata_url(title):
    return wiki.WIKIDATA_SPARQL + "?" + urlencode({"query": wikidata_query(title), "format": "json"})


def _check_sparql(body, team_id):
    """SPARQL JSON 결과여야 한다. 글자(UTF-8)로 돌려준다."""
    try:
        text = body.decode("utf-8")
        data = json.loads(text)
        bindings = data["results"]["bindings"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as e:
        raise ValueError(f"team {team_id}: not a SPARQL JSON result ({type(e).__name__})") from None
    if not isinstance(bindings, list):
        raise ValueError(f"team {team_id}: bindings is not a list")
    return text


def collect_wikidata(teams, context, fetch, sleep, store, now):
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    clubs, failed, over_time = {}, [], []
    headers = {"User-Agent": wiki.USER_AGENT, "Accept": "application/sparql-results+json"}
    with storage.reserve(store, [storage.raw_key(WIKIDATA_SOURCE, at)]):
        calls = 0
        for team_id in teams:
            interval = WIKI_INTERVAL_SECONDS if calls else 0
            remaining = deadline.remaining_seconds()
            # 이 호출은 90초까지 기다리므로 Deadline.allows(30초 기준) 대신 직접 센다
            if over_time or (remaining is not None
                             and remaining < interval + WIKIDATA_TIMEOUT_SECONDS + deadline.margin):
                over_time.append(team_id)
                continue
            if calls:
                sleep(interval)
            calls += 1
            try:
                body = fetch(wikidata_url(WIKIPEDIA_TITLES[team_id]), headers, WIKIDATA_TIMEOUT_SECONDS,
                             max_bytes=WIKIDATA_MAX_BYTES, total_seconds=WIKIDATA_TOTAL_SECONDS)
                clubs[str(team_id)] = _check_sparql(body, team_id)
            except (http.FetchError, ValueError) as e:
                failed.append({"team": team_id, "error": str(e)[:http.MAX_FAILURE_TEXT],
                               "at": datetime.now(timezone.utc).isoformat()})
        skipped = {"overTime": over_time} if over_time else {}
        status = "failed" if failed or over_time else "success"
        run = {"collector": COLLECTOR, "status": status, "calls": calls, "failed": failed, "skipped": skipped,
               "requested": list(teams)}
        key = storage.save_raw(store, WIKIDATA_SOURCE, {"clubs": clubs, "fetchedAt": at.isoformat(), "run": run}, at)
    saved = [int(t) for t in clubs]
    size = sum(len(text) for text in clubs.values())
    if status == "failed":
        log.error("collect-player-info wikidata failed: %s; skipped %s; saved %s", failed, skipped, saved)
    else:
        log.info("Saved %s (%d teams, %d characters) to %s", WIKIDATA_SOURCE, len(saved), size, key)
    return {"collector": COLLECTOR, "mode": WIKIDATA, "status": status, "key": key, "saved": saved,
            "failed": failed, "skipped": skipped, "calls": calls, "characters": size}
