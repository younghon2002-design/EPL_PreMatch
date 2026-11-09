"""collect-fpl: FPL bootstrap-static(선수·부상·팀·라운드)과 fixtures를 원본 그대로 저장한다 (VPC 밖, DB 접근 없음).

collect_fpl_history가 이 두 원본(가장 최근 것)을 읽으므로 그보다 먼저 실행한다.
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage

COLLECTOR = "collect-fpl"

# 저장 source → 요청 경로
REQUESTS = (
    ("fpl-bootstrap", "/bootstrap-static/"),
    ("fpl-fixtures", "/fixtures/"),
)

log = logging.getLogger(__name__)


def handler(event, context, *, fetch=http.get_json, sleep=time.sleep, store=None, now=None):
    store = store or storage.from_env()
    saved_at = now or datetime.now(timezone.utc)
    saved = []
    with storage.reserve(store, [storage.raw_key(source, saved_at) for source, _ in REQUESTS]):
        for i, (source, path) in enumerate(REQUESTS):
            if i > 0:
                sleep(fpl.MIN_INTERVAL_SECONDS)
            payload = fetch(fpl.url(path), fpl.HEADERS)
            key = storage.save_raw(store, source, payload, saved_at)
            log.info("Saved %s to %s", source, key)
            saved.append({"source": source, "key": key})
    return {"collector": COLLECTOR, "saved": saved}
