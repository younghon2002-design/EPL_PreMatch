"""collect-fpl: FPL bootstrap-static(선수·부상·팀·라운드)과 fixtures를 원본 그대로 저장한다 (VPC 밖, DB 접근 없음).

collect_fpl_history가 이 두 원본(가장 최근 것)을 읽으므로 그보다 먼저 실행한다.

호출이 실패하면(HTTP 오류·연결·응답 형식, common/http.FetchError) 예외 대신 그 source를 결과의 failed에 남기고 다음 source를
받는다(멈추지 않는다: bootstrap-static의 403은 간헐적이고 다른 경로는 같은 시각에 성공한다, 8-a 실측). 실패나 시간 부족이
있으면 status failed와 ERROR 로그 한 줄. 잘못된 설정·같은 분의 두 번째 실행·저장 실패는 지금처럼 예외다.
"""

import logging
import time
from datetime import datetime, timezone

from common import fpl, http, storage
from common.deadline import Deadline, save_margin_seconds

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
    # 원본 두 종류라 자리 파일도 2개: 마지막 호출 뒤 지우기가 한 번 더 있다 (common/deadline.py)
    deadline = Deadline(context, save_margin_seconds(len(REQUESTS)))
    saved, over_time, failed = [], [], []
    with storage.reserve(store, [storage.raw_key(source, saved_at) for source, _ in REQUESTS]):
        for i, (source, path) in enumerate(REQUESTS):
            interval = fpl.MIN_INTERVAL_SECONDS if i > 0 else 0
            # 다음 호출 뒤 저장할 시간이 없으면 남은 source는 받지 않는다 (common/deadline.py)
            if over_time or not deadline.allows(interval):
                over_time.append(source)
                continue
            if i > 0:
                sleep(interval)
            try:
                payload = fetch(fpl.url(path), fpl.HEADERS)
            except http.FetchError as e:
                failed.append({"source": source, "error": http.failure_text(e)})
                continue
            key = storage.save_raw(store, source, payload, saved_at)
            log.info("Saved %s to %s", source, key)
            saved.append({"source": source, "key": key})
    status = "failed" if over_time or failed else "success"
    if status == "failed":
        log.error("collect-fpl failed: %s; over time %s; saved %s", failed, over_time, [s["source"] for s in saved])
    return {"collector": COLLECTOR, "status": status, "saved": saved, "failed": failed,
            "skipped": {"overTime": over_time} if over_time else {}}
