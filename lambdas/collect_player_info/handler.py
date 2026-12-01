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

잘못된 event·키 없음·같은 분의 두 번째 실행·저장 실패는 다른 수집 함수처럼 예외다.
"""

import logging
import time
from datetime import datetime, timezone

from common import api_football as af
from common import config, http, storage
from common.deadline import Deadline
from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL

COLLECTOR = "collect-player-info"
FD_SQUADS, AF_SQUADS = "fd-squads", "af-squads"
# 모드 → event에 올 수 있는 키
MODES = {FD_SQUADS: frozenset({"mode"}), AF_SQUADS: frozenset({"mode", "teams"})}

FD_SOURCE = "football-data-teams"
FD_URL = "https://api.football-data.org/v4/competitions/PL/teams"
AF_SOURCE = "api-football-squads"
AF_SQUADS_MAX_CALLS = 20
AF_KEEP_REMAINING = 30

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
    if mode == AF_SQUADS:
        settings["teams"] = _teams(event.get("teams"))
    return mode, settings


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
