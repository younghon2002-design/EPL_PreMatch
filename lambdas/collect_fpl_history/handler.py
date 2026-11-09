"""collect-fpl-history: 라운드별 선수 기록(event/{라운드}/live/)과, 경기별로 나눌 수 없는 선수의 element-summary를 저장한다.

VPC 밖, DB 접근 없음. collect_fpl이 저장한 가장 최근 bootstrap·fixtures 원본을 읽어 라운드와 선수 소속을 판단한다.
한 번 실행에서 받은 응답은 원본 하나(fpl-history)로 묶어 저장한다. 판단에 쓴 bootstrap·fixtures 키도 함께 남겨
load_to_rds가 같은 기준으로 적재하게 한다.

event:
    {}                     끝난 마지막 라운드 + 진행 중인 라운드
    {"rounds": [1, 2, 3]}  지정한 라운드
    {"rounds": "all"}      시작된 모든 라운드 (개막전부터 백필)
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage

COLLECTOR = "collect-fpl-history"
SOURCE = "fpl-history"
MAX_ROUND = 38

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


def latest(store, source):
    key = storage.latest_raw_key(store, source)
    if key is None:
        raise HistoryError(f"No {source} raw file. Run collect_fpl first")
    return key, storage.load_raw(store, key)


def handler(event, context, *, fetch=http.get_json, sleep=time.sleep, store=None, now=None):
    store = store or storage.from_env()
    bootstrap_key, bootstrap = latest(store, "fpl-bootstrap")
    fixtures_key, fixtures = latest(store, "fpl-fixtures")
    rounds = pick_rounds(event, bootstrap["events"])
    at = now or datetime.now(timezone.utc)
    with storage.reserve(store, [storage.raw_key(SOURCE, at)]):
        return _collect(rounds, bootstrap_key, bootstrap, fixtures_key, fixtures, fetch, sleep, store, at)


def _collect(rounds, bootstrap_key, bootstrap, fixtures_key, fixtures, fetch, sleep, store, at):
    calls = 0

    def get(path):
        nonlocal calls
        if calls > 0:
            sleep(fpl.MIN_INTERVAL_SECONDS)
        calls += 1
        return fetch(fpl.url(path), fpl.HEADERS)

    live = {str(r): get(f"/event/{r}/live/") for r in rounds}
    needs = fpl.summary_needs(live, bootstrap, fixtures)
    summaries = {str(element_id): get(f"/element-summary/{element_id}/") for element_id in sorted(needs)}

    bundle = {
        "rounds": rounds,
        "bootstrapKey": bootstrap_key,
        "fixturesKey": fixtures_key,
        "summaryReasons": {str(k): v for k, v in sorted(needs.items())},
        "live": live,
        "elementSummaries": summaries,
    }
    key = storage.save_raw(store, SOURCE, bundle, at)
    reasons = list(needs.values())
    result = {
        "collector": COLLECTOR,
        "key": key,
        "rounds": rounds,
        "liveCalls": len(live),
        "elementSummaryCalls": len(summaries),
        "doubleRoundPlayers": reasons.count("double"),
        "transferredPlayers": reasons.count("transfer"),
        "unknownPlayers": reasons.count("unknown"),
    }
    log.info("Saved %s: %s", key, result)
    return result
