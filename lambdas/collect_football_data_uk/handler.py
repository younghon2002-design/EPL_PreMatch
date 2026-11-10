"""collect-football-data-uk: football-data.co.uk 이번 시즌 EPL CSV(E0.csv)를 받은 그대로 저장한다 (VPC 밖, DB 접근 없음).

결과·배당·경기별 xG(HxG·AxG)가 들어 있다. CSV라 원본 키의 확장자만 .csv다: raw/football-data-uk-e0/{날짜}/{HHmm}.csv

event: {"season": "2627"} (생략하면 DEFAULT_SEASON, 시즌 시작·끝 연도의 뒤 두 자리)
"""

import logging
import re
from datetime import datetime, timezone

from common import http, storage
from common.deadline import Deadline

COLLECTOR = "collect-football-data-uk"
SOURCE = "football-data-uk-e0"
DEFAULT_SEASON = "2627"
# www 주소는 이 주소로 302 리디렉션된다(11-10 확인). 리디렉션은 따라가지 않으므로 대상 주소를 바로 쓴다 (README 운영 메모)
URL = "https://football-data.co.uk/mmz4281/{season}/E0.csv"
USER_AGENT = "EPL-PreMatch-student-project"

log = logging.getLogger(__name__)


def handler(event, context, *, fetch=http.get_bytes, store=None, now=None):
    season = str((event or {}).get("season", DEFAULT_SEASON))
    if not re.fullmatch(r"\d{4}", season):
        raise ValueError('season must look like "2627"')
    store = store or storage.from_env()
    at = now or datetime.now(timezone.utc)
    deadline = Deadline(context)
    with storage.reserve(store, [storage.raw_key(SOURCE, at, "csv")]):
        # 호출 뒤 저장할 시간이 없으면 부르지 않는다 (common/deadline.py)
        if not deadline.allows(0):
            log.error("collect-football-data-uk has too little Lambda time left (%.1fs); not fetched",
                      deadline.remaining_seconds())
            return {"collector": COLLECTOR, "status": "failed", "season": season, "key": None, "bytes": 0,
                    "skipped": {"overTime": [SOURCE]}}
        body = fetch(URL.format(season=season), {"User-Agent": USER_AGENT})
        if not body:
            raise ValueError("empty CSV")
        key = storage.save_raw_bytes(store, SOURCE, body, "csv", at)
    log.info("Saved %s (%d bytes) to %s", SOURCE, len(body), key)
    return {"collector": COLLECTOR, "status": "success", "season": season, "key": key, "bytes": len(body),
            "skipped": {}}
