"""load-to-rds: 수집 원본을 읽어 RDS에 upsert한다 (VPC 안). 3-1은 football-data 경기·순위만.

event (둘 중 하나):
    {"source": "football-data-matches"}                         그 source의 가장 최근 원본
    {"source": "football-data-matches", "key": "raw/.../1425.json"}  지정한 원본
    S3 업로드 이벤트 {"Records": [{"s3": {"object": {"key": ...}}}]}   키에서 source를 읽는다(8단계용)

collection_runs는 이 함수가 쓴다(수집 함수는 VPC 밖이라 DB에 닿지 않음). source는 데이터를 만든 수집 함수 이름이다.
파싱이 끝난 뒤에만 한 트랜잭션으로 upsert하고, 실패하면 롤백한 뒤 run을 failed로 남긴다.
"""

import logging
from dataclasses import dataclass
from typing import Callable
from urllib.parse import unquote_plus

from common import db, runs, storage
from load_to_rds import football_data

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Loader:
    collector: str
    parse: Callable
    upsert: Callable


LOADERS = {
    "football-data-matches": Loader("collect-football-data", football_data.parse_matches,
                                    football_data.upsert_matches),
    "football-data-standings": Loader("collect-football-data", football_data.parse_standings,
                                      football_data.upsert_standings),
}


class LoadError(Exception):
    pass


def resolve(event, store):
    """(source, key). 잘못된 이벤트는 DB에 연결하기 전에 거른다."""
    event = event or {}
    records = event.get("Records")
    if records:
        key = unquote_plus(records[0]["s3"]["object"]["key"])
        source = storage.source_of(key)
    else:
        source = event.get("source")
        if source not in LOADERS:
            raise LoadError(f"Unknown source: {source!r} (known: {', '.join(sorted(LOADERS))})")
        key = event.get("key") or storage.latest_raw_key(store, source)
        if key is None:
            raise LoadError(f"No raw file for source {source}")
    if source not in LOADERS:
        raise LoadError(f"Unknown source: {source!r}")
    if storage.source_of(key) != source:
        raise LoadError(f"Key {key} does not belong to source {source}")
    return source, key


def handler(event, context, *, store=None, connect=db.connect):
    store = store or storage.from_env()
    source, key = resolve(event, store)
    loader = LOADERS[source]
    con = connect()
    try:
        run_id = runs.start(con, loader.collector)
        try:
            rows = loader.parse(storage.load_raw(store, key))
            known_team_ids = {r[0] for r in con.run("SELECT team_id FROM teams")}
            with db.transaction(con):
                result = loader.upsert(con, rows, known_team_ids)
        except Exception as e:
            runs.finish(con, run_id, "failed", 0, f"{source} {key}: {type(e).__name__}: {e}")
            log.error("Load failed for %s %s: %s", source, key, e)
            raise
        runs.finish(con, run_id, "success", result.upserted)
        if result.skipped:
            log.warning("Skipped %d row(s) of %s with teams not in teams table: %s", result.skipped, key,
                        list(result.unknown_team_ids))
        return {"source": source, "key": key, "collector": loader.collector, "runId": run_id,
                "upserted": result.upserted, "skipped": result.skipped,
                "unknownTeamIds": list(result.unknown_team_ids)}
    finally:
        con.close()
