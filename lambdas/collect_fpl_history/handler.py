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

호출이 실패하면(HTTP 오류·연결·응답 형식, common/http.FetchError) 예외 대신 묶음 run.failed에 {path, error}를 남기고
다음 호출로 간다(멈추지 않는다: FPL은 호출 한도가 없고 403은 간헐적이다, 8-a 실측). 받지 못한 선수는 summariesNotFetched에도
넣는다. 실패나 시간 부족이 있으면 status failed와 ERROR 로그 한 줄이고, 받은 것이 없어도 묶음은 저장한다(load_to_rds가
collection_runs에 failed·partial로 남긴다). 잘못된 event·collect_fpl 원본 없음·같은 분의 두 번째 실행은 지금처럼 예외다.
200 응답인데 모양이 다른 경우(KeyError 등)는 잡지 않는다.
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage
from common.deadline import Deadline

COLLECTOR = "collect-fpl-history"
SOURCE = "fpl-history"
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
    at = now or datetime.now(timezone.utc)
    pacer = Pacer(fetch, sleep)
    with storage.reserve(store, [storage.raw_key(SOURCE, at)]):
        return _collect(rounds, max_summaries, bootstrap_key, bootstrap, fixtures_key, fixtures, pacer, store, at,
                        Deadline(context))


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
