"""collect-fpl-history: 라운드별 선수 기록(event/{라운드}/live/)과, 경기별로 나눌 수 없는 선수의 element-summary를 저장한다.

VPC 밖, DB 접근 없음. collect_fpl이 저장한 가장 최근 bootstrap·fixtures 원본을 읽어 라운드와 선수 소속을 판단한다.
한 번 실행에서 받은 응답은 원본 하나(fpl-history)로 묶어 저장한다. 판단에 쓴 bootstrap·fixtures 키도 함께 남겨
load_to_rds가 같은 기준으로 적재하게 한다.

event:
    {}                     끝난 마지막 라운드 + 진행 중인 라운드
    {"rounds": [1, 2, 3]}  지정한 라운드
    {"rounds": "all"}      시작된 모든 라운드 (개막전부터 백필)
    {"maxSummaries": 150}  element-summary 최대 호출 수 (기본 DEFAULT_MAX_SUMMARIES). 넘는 선수는 받지 않고
                           summariesNotFetched로 보고한다(그 선수의 그 라운드 기록은 적재에서 unsplittable로 빠진다).
                           라운드를 나눠 다시 실행하면 받을 수 있다
    {"bestXiRetry": [7]}   베스트 11에서 포기한(gaveUp) 라운드를 이번 실행에 한 번 더 부른다(아래 베스트 11 단계).
                           다른 키와 같이 쓸 수 있다

호출이 실패하면(HTTP 오류·연결·응답 형식, common/http.FetchError) 예외 대신 묶음 run.failed에 {path, error}를 남기고
다음 호출로 간다(멈추지 않는다: FPL은 호출 한도가 없고 403은 간헐적이다, 8-a 실측). 받지 못한 선수는 summariesNotFetched에도
넣는다. 실패나 시간 부족이 있으면 status failed와 ERROR 로그 한 줄이고, 받은 것이 없어도 묶음은 저장한다(load_to_rds가
collection_runs에 failed·partial로 남긴다). 잘못된 event·collect_fpl 원본 없음·같은 분의 두 번째 실행은 지금처럼 예외다.
200 응답인데 모양이 다른 경우(KeyError 등)는 잡지 않는다.

베스트 11 단계 (docs/intent/stage-best-xi-ratings.md, 위 수집 앞에 한다):
    FPL 공식 라운드 베스트 11(/dream-team/{라운드}/)을 끝났고 점수 확인까지 끝난(finished·data_checked) 라운드만,
    아직 저장하지 않은 라운드만 부른다. 원본(fpl-best-xi)은 누적 스냅숏이다: 가장 최근 원본 하나에 그 시즌에 저장한
    라운드가 모두 있고, 새 원본은 그것을 그대로 옮기고 새 라운드를 더한다. 그래서 '이미 저장한 라운드'는 가장 최근
    원본 하나만 읽어 안다(시즌이 다르면 없는 것으로 본다). 할 일이 없으면 자리도 잡지 않고 호출·저장 0이다.
    라운드마다 선정 당시 선수 포지션(element_type)·FPL code·팀을 같이 남긴다. 팀은 그 라운드 경기의 bps 홈/원정
    목록(fixtures)에서, 없으면 bootstrap의 지금 팀(teamFrom: bootstrap)이다.
    호출 실패(403 등)와 응답 모양이 다른 라운드(빈 team 포함)는 run.failed에 남기고 묶음에 넣지 않는다. 다음 실행이
    다시 부르되, 라운드별 실패 횟수를 묶음의 failedRounds {라운드: {attempts, error}}에 옮겨 적고 MAX_BEST_XI_ATTEMPTS번
    실패한 라운드는 더 부르지 않는다(gaveUp: 결과의 gaveUp 목록과 WARNING 한 줄, 실행 status는 바꾸지 않는다. 끝내
    실패하는 라운드가 4시간마다 알람을 울리지 않게). 손으로 다시 부르려면 event bestXiRetry(한 번 더, 또 실패하면 계속 포기).
    한 실행 최대 MAX_BEST_XI_CALLS번, 넘는 라운드는 skipped.roundsOverLimit(실패 아님, 다음 실행이 이어 받는다).
    호출 간격은 아래 수집과 같은 Pacer로 센다. 결과는 Lambda 결과의 bestXi, 실패면 Lambda status도 failed다.
    이 단계의 예외(앞 묶음을 못 읽음, 저장 실패 등)는 잡아서 bestXi status failed·error와 ERROR 한 줄로 남기고, 아래
    라운드 기록 수집은 그대로 한다.
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-fpl-history"
SOURCE = "fpl-history"
BEST_XI_SOURCE = "fpl-best-xi"
# 평소 실행은 0번(새로 확정된 라운드 없음)이나 1번(주 1회)이다. 첫 백필은 1~13라운드 13번.
# 20번 × (1.5초 + 응답 시간) ≈ 1분이라 아래 수집(제한 600초)의 시간을 크게 줄이지 않는다
MAX_BEST_XI_CALLS = 20
# 한 라운드를 몇 번 실패하면 더 부르지 않는가 (load_to_rds pending의 MAX_ATTEMPTS와 같다). 4시간 예약이라 약 12시간
MAX_BEST_XI_ATTEMPTS = 3
MAX_ERROR_LENGTH = 300
MAX_ROUND = 38
# 1~10라운드 백필(11-08)은 5명이었다. 더블 게임위크 라운드는 그 두 팀 선수(약 50명)가 다 필요하다.
# 150명 × (1.5초 + 응답 시간) ≈ 5분이라 38라운드 live 호출을 더해도 Lambda 15분 안에 든다
DEFAULT_MAX_SUMMARIES = 150
MAX_SUMMARIES = 600
# get()이 '호출 실패'를 알리는 표시. None은 JSON null 응답과 겹쳐 쓰지 않는다
_FAILED = object()

log = logging.getLogger(__name__)


class HistoryError(Exception):
    pass


def pick_rounds(event, events):
    """요청 라운드. 아직 시작하지 않은 라운드는 live 데이터가 없어 고르지 않는다."""
    requested = (event or {}).get("rounds")
    started = [e["id"] for e in events if e.get("finished") or e.get("is_current")]
    if requested == "all":
        return sorted(started)
    if requested is None:
        finished = [e["id"] for e in events if e.get("finished")]
        current = [e["id"] for e in events if e.get("is_current") and not e.get("finished")]
        return sorted(set(finished[-1:] + current))
    if not isinstance(requested, list) or not requested:
        raise HistoryError('rounds must be a list of round numbers or "all"')
    rounds = set()
    for r in requested:
        if isinstance(r, bool) or not isinstance(r, int) or not 1 <= r <= MAX_ROUND:
            raise HistoryError(f"round must be 1..{MAX_ROUND}, got {r!r}")
        rounds.add(r)
    return sorted(rounds)


def parse_max_summaries(event):
    value = (event or {}).get("maxSummaries", DEFAULT_MAX_SUMMARIES)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_SUMMARIES:
        raise HistoryError(f"maxSummaries must be 1..{MAX_SUMMARIES}")
    return value


def parse_best_xi_retry(event):
    """bestXiRetry: 포기한 베스트 11 라운드 중 이번 실행에 한 번 더 부를 라운드 집합 (없으면 빈 집합)."""
    requested = (event or {}).get("bestXiRetry")
    if requested is None:
        return frozenset()
    if not isinstance(requested, list) or not requested:
        raise HistoryError("bestXiRetry must be a non-empty list of round numbers")
    for r in requested:
        if isinstance(r, bool) or not isinstance(r, int) or not 1 <= r <= MAX_ROUND:
            raise HistoryError(f"bestXiRetry round must be 1..{MAX_ROUND}, got {r!r}")
    return frozenset(requested)


def latest(store, source):
    key = storage.latest_raw_key(store, source)
    if key is None:
        raise HistoryError(f"No {source} raw file. Run collect_fpl first")
    return key, storage.load_raw(store, key)


class Pacer:
    """한 실행의 FPL 호출 간격(fpl.MIN_INTERVAL_SECONDS). 실행 안의 모든 FPL 호출이 같은 Pacer를 쓴다.

    첫 호출은 기다리지 않고, 그 뒤 호출은 앞 호출과 MIN_INTERVAL_SECONDS 간격을 둔다.
    """

    def __init__(self, fetch, sleep):
        self._fetch = fetch
        self._sleep = sleep
        self.calls = 0

    def interval(self):
        """다음 호출 전에 기다릴 초 (Deadline.allows에 넘긴다)."""
        return fpl.MIN_INTERVAL_SECONDS if self.calls > 0 else 0

    def get(self, path):
        """응답. 호출 실패는 http.FetchError 그대로."""
        if self.calls > 0:
            self._sleep(fpl.MIN_INTERVAL_SECONDS)
        self.calls += 1
        return self._fetch(fpl.url(path), fpl.HEADERS)


def handler(event, context, *, fetch=http.get_json, sleep=time.sleep, store=None, now=None):
    store = store or storage.from_env()
    bootstrap_key, bootstrap = latest(store, "fpl-bootstrap")
    fixtures_key, fixtures = latest(store, "fpl-fixtures")
    rounds = pick_rounds(event, bootstrap["events"])
    max_summaries = parse_max_summaries(event)
    retry = parse_best_xi_retry(event)
    at = now or datetime.now(timezone.utc)
    pacer = Pacer(fetch, sleep)
    best_xi = collect_best_xi_or_fail(bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at, context,
                                      retry)
    with storage.reserve(store, [storage.raw_key(SOURCE, at)]):
        result = _collect(rounds, max_summaries, bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at,
                          Deadline(context))
    result["bestXi"] = best_xi
    if best_xi["status"] == "failed":
        result["status"] = "failed"
    return result


def saved_best_xi(store, season):
    """(가장 최근 fpl-best-xi 키, 그 원본의 rounds, failedRounds). 원본이 없거나 시즌이 다르면 (None, {}, {})."""
    key = storage.latest_raw_key(store, BEST_XI_SOURCE)
    if key is None or season is None:
        return None, {}, {}
    previous = storage.load_raw(store, key)
    if previous.get("season") != season:
        return None, {}, {}
    failed_rounds = previous.get("failedRounds")
    return key, previous.get("rounds") or {}, failed_rounds if isinstance(failed_rounds, dict) else {}


def attempts_of(failed_rounds, round_id):
    """그 라운드의 지금까지 실패 횟수 (기록이 없거나 모양이 다르면 0)."""
    entry = failed_rounds.get(str(round_id))
    attempts = entry.get("attempts") if isinstance(entry, dict) else None
    return attempts if isinstance(attempts, int) and not isinstance(attempts, bool) else 0


def _empty_result(status, saved, gave_up, **extra):
    return {"status": status, "key": None, "newRounds": [], "alreadySaved": sorted(int(r) for r in saved),
            "calls": 0, "failed": [], "skipped": {}, "gaveUp": gave_up, "retried": [], "teamFromBootstrap": 0,
            **extra}


def collect_best_xi_or_fail(bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at, context, retry):
    """collect_best_xi. 예외는 잡아서 status failed·error로 돌려준다(ERROR 한 줄): 베스트 11 단계가 어떻게 실패해도
    같은 실행의 라운드 기록 수집은 한다."""
    calls_before = pacer.calls
    try:
        return collect_best_xi(bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at, context, retry)
    except Exception as e:  # noqa: BLE001 - 베스트 11 단계의 어떤 오류도 fpl-history 수집을 막지 않는다
        error = f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH]
        log.error("collect-fpl-history best XI step stopped (fpl-history collection goes on): %s", error)
        return {**_empty_result("failed", {}, []), "calls": pacer.calls - calls_before, "error": error}


def collect_best_xi(bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at, context, retry=frozenset()):
    """베스트 11 단계의 결과(Lambda 결과의 bestXi). 할 일이 없으면 자리·호출·저장 없이 key None.
    retry(event bestXiRetry)에 든 포기한 라운드는 이번 실행에 한 번 더 부른다."""
    events = bootstrap["events"]
    season = fpl.season_of_events(events)
    previous_key, saved, failed_rounds = saved_best_xi(store, season)
    missing = [r for r in fpl.checked_rounds(events) if str(r) not in saved] if season is not None else []
    gave_up = [r for r in missing if attempts_of(failed_rounds, r) >= MAX_BEST_XI_ATTEMPTS and r not in retry]
    retried = [r for r in missing if attempts_of(failed_rounds, r) >= MAX_BEST_XI_ATTEMPTS and r in retry]
    to_call = [r for r in missing if r not in gave_up]
    if gave_up:
        log.warning("best XI rounds %s failed %d times and are not called again (event bestXiRetry calls them once "
                    "more): %s", gave_up, MAX_BEST_XI_ATTEMPTS,
                    {r: failed_rounds[str(r)].get("error") for r in gave_up})
    if not to_call:
        return _empty_result("success", saved, gave_up)
    with storage.reserve(store, [storage.raw_key(BEST_XI_SOURCE, at)]):
        result, called_rounds = _collect_best_xi(season, to_call, previous_key, saved, failed_rounds, bootstrap_key,
                                                 bootstrap, fixtures_key, fixtures, pacer, store, at,
                                                 Deadline(context))
    return {**result, "gaveUp": gave_up, "retried": [r for r in retried if r in called_rounds]}


def _best_xi_problem(body, elements):
    """응답을 묶음에 넣을 수 없는 이유, 넣을 수 있으면 None. 스냅숏에 쓸 선수가 bootstrap에 없어도 넣지 않는다."""
    problem = fpl.dream_team_problem(body)
    if problem is not None:
        return problem
    unknown = sorted(({p["element"] for p in body["team"]} | {body["top_player"]["id"]}) - elements.keys())
    return f"elements not in bootstrap: {unknown}" if unknown else None


def _element_snapshot(body, elements, round_teams):
    """{str(element): 선정 당시 element_type·code·팀}. 팀은 그 라운드 bps 목록, 없으면 bootstrap의 지금 팀."""
    out = {}
    for element_id in [p["element"] for p in body["team"]] + [body["top_player"]["id"]]:
        element = elements[element_id]
        team = round_teams.get(element_id)
        out[str(element_id)] = {"element_type": element["element_type"], "code": element["code"],
                                "team": element["team"] if team is None else team,
                                "teamFrom": "bootstrap" if team is None else "fixtures"}
    return out


def _by_round(item):
    return int(item[0])


def _collect_best_xi(season, missing, previous_key, saved, failed_rounds, bootstrap_key, bootstrap, fixtures_key,
                     fixtures, pacer, store, at, deadline):
    """(결과, 이번에 부른 라운드). failed_rounds는 앞 묶음의 라운드별 실패 기록이다."""
    elements = {e["id"]: e for e in bootstrap["elements"]}
    events = {e["id"]: e for e in bootstrap["events"]}
    calls, failed, new, over_time, called_rounds = 0, [], {}, [], []
    # 실패 기록: 앞 묶음 것을 옮기고, 이번에 실패한 라운드는 1 더하고, 받은 라운드는 지운다
    failures = {k: v for k, v in failed_rounds.items() if k not in saved}

    def fail(r, path, error):
        failed.append({"path": path, "error": error})
        failures[str(r)] = {"attempts": attempts_of(failed_rounds, r) + 1, "error": error[:MAX_ERROR_LENGTH]}

    for r in missing[:MAX_BEST_XI_CALLS]:
        if over_time or not deadline.allows(pacer.interval()):
            over_time.append(r)   # 한 번 모자라면 남은 라운드는 모두 부르지 않는다 (시도로 세지 않는다)
            continue
        path = f"/dream-team/{r}/"
        calls += 1
        called_rounds.append(r)
        try:
            body = pacer.get(path)
        except http.FetchError as e:
            fail(r, path, http.failure_text(e))
            continue
        problem = _best_xi_problem(body, elements)
        if problem is not None:
            fail(r, path, f"unexpected dream-team body: {problem}")
            continue
        failures.pop(str(r), None)
        new[str(r)] = {"event": {k: events[r].get(k) for k in ("id", "deadline_time", "finished", "data_checked")},
                       "dreamTeam": body,
                       "elements": _element_snapshot(body, elements, fpl.teams_by_round(fixtures, r)),
                       "fetchedAt": at.isoformat()}
    over_limit = missing[MAX_BEST_XI_CALLS:]
    skipped = {k: v for k, v in {"roundsOverTime": over_time, "roundsOverLimit": over_limit}.items() if v}
    status = "failed" if failed or over_time else "success"
    new_rounds = sorted(int(r) for r in new)
    bundle = {
        "season": season,
        "previousKey": previous_key,
        "bootstrapKey": bootstrap_key,
        "fixturesKey": fixtures_key,
        "newRounds": new_rounds,
        # 누적 스냅숏: 앞 원본의 라운드를 그대로 옮기고 새 라운드를 더한다 (저장한 라운드는 고치지 않는다)
        "rounds": dict(sorted({**new, **saved}.items(), key=_by_round)),
        # 아직 받지 못한 라운드의 실패 횟수 (MAX_BEST_XI_ATTEMPTS번이면 더 부르지 않는다)
        "failedRounds": dict(sorted(failures.items(), key=_by_round)),
        "run": {"collector": COLLECTOR, "status": status, "calls": calls, "quota": None, "failed": failed,
                "failedDates": [], "stoppedBy": None, "skipped": skipped},
    }
    key = storage.save_raw(store, BEST_XI_SOURCE, bundle, at)
    result = {"status": status, "key": key, "newRounds": new_rounds, "alreadySaved": sorted(int(r) for r in saved),
              "calls": calls, "failed": failed, "skipped": skipped,
              "teamFromBootstrap": sum(e["teamFrom"] == "bootstrap" for r in new.values()
                                       for e in r["elements"].values())}
    if status == "failed":
        now_given_up = sorted(int(k) for k, v in failures.items()
                              if k in {str(r) for r in called_rounds} and v["attempts"] >= MAX_BEST_XI_ATTEMPTS)
        log.error("collect-fpl-history best XI failed: calls failed %s; out of Lambda time: rounds %s; saved %s%s",
                  failed, over_time, key,
                  f"; rounds {now_given_up} failed {MAX_BEST_XI_ATTEMPTS} times and will not be called again"
                  if now_given_up else "")
    if over_limit:
        log.warning("best XI limit %d reached; rounds left for the next run: %s", MAX_BEST_XI_CALLS, over_limit)
    log.info("Saved %s: best XI %s", key, result)
    return result, called_rounds


def _collect(rounds, max_summaries, bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at, deadline):
    calls = 0
    out_of_time = False
    failed = []

    def can_call():
        """다음 호출 뒤 저장할 시간이 남는가 (common/deadline.py). 한 번 모자라면 남은 호출은 모두 하지 않는다."""
        nonlocal out_of_time
        out_of_time = out_of_time or not deadline.allows(pacer.interval())
        return not out_of_time

    def get(path):
        """응답, 실패하면 _FAILED (run.failed에 남긴다)."""
        nonlocal calls
        calls += 1
        try:
            return pacer.get(path)
        except http.FetchError as e:
            failed.append({"path": path, "error": http.failure_text(e)})
            return _FAILED

    live, rounds_over_time = {}, []
    for r in rounds:
        if can_call():
            body = get(f"/event/{r}/live/")
            if body is not _FAILED:
                live[str(r)] = body
        else:
            rounds_over_time.append(r)
    fetched_rounds = [r for r in rounds if str(r) in live]
    needs = fpl.summary_needs(live, bootstrap, fixtures)
    wanted = sorted(needs)
    summaries, summaries_over_time, summaries_failed = {}, [], []
    for element_id in wanted[:max_summaries]:
        if can_call():
            body = get(f"/element-summary/{element_id}/")
            if body is not _FAILED:
                summaries[str(element_id)] = body
            else:
                summaries_failed.append(element_id)
        else:
            summaries_over_time.append(element_id)
    over_limit = wanted[max_summaries:]
    not_fetched = sorted(summaries_over_time + over_limit + summaries_failed)
    skipped = {k: v for k, v in {"roundsOverTime": rounds_over_time, "summariesOverTime": summaries_over_time,
                                 "summariesOverLimit": over_limit}.items() if v}
    status = "failed" if rounds_over_time or summaries_over_time or failed else "success"

    bundle = {
        "rounds": fetched_rounds,
        "bootstrapKey": bootstrap_key,
        "fixturesKey": fixtures_key,
        "summaryReasons": {str(k): v for k, v in sorted(needs.items())},
        "live": live,
        "elementSummaries": summaries,
        "summariesNotFetched": not_fetched,
        # API-Football 묶음의 run과 같은 모양 (FPL은 멈추지 않으므로 stoppedBy는 늘 비어 있다. failed 항목은 {path, error})
        "run": {"collector": COLLECTOR, "status": status, "calls": calls, "quota": None, "failed": failed,
                "failedDates": [], "stoppedBy": None, "skipped": skipped},
    }
    key = storage.save_raw(store, SOURCE, bundle, at)
    reasons = list(needs.values())
    result = {
        "collector": COLLECTOR,
        "status": status,
        "key": key,
        "rounds": fetched_rounds,
        "liveCalls": len(live),
        "elementSummaryCalls": len(summaries),
        "doubleRoundPlayers": reasons.count("double"),
        "transferredPlayers": reasons.count("transfer"),
        "unknownPlayers": reasons.count("unknown"),
        "summariesNotFetched": not_fetched,
        "failed": failed,
        "skipped": skipped,
    }
    if status == "failed":
        log.error("collect-fpl-history failed: calls failed %s; out of Lambda time: rounds %s, element-summaries %s; "
                  "saved %s", failed, rounds_over_time, summaries_over_time, key)
    if over_limit:
        log.warning("element-summary limit %d reached; %d player(s) not fetched: %s", max_summaries,
                    len(over_limit), over_limit)
    log.info("Saved %s: %s", key, result)
    return result
