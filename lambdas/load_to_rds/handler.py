"""load-to-rds: 수집 원본을 읽어 RDS에 upsert한다 (VPC 안).

source별 적재 대상 (적재 순서는 lambdas/README.md):
    football-data-matches → matches, football-data-standings → standings          (collect-football-data)
    fpl-bootstrap → players, fpl-fixtures → matches.fpl_fixture_id                 (collect-fpl)
    fpl-history → player_match_stats                                               (collect-fpl-history)
    football-data-uk-e0 → matches.home_xg·away_xg·xg_source                        (collect-football-data-uk)
    api-football-fixtures → matches.apifootball_fixture_id, match_stats, lineups(actual),
                            players.apifootball_id                                (collect-match-stats)
    api-football-lineups → matches.apifootball_fixture_id, lineups(official), players.apifootball_id  (collect-lineups)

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
from load_to_rds import api_football, football_data, football_data_uk, fpl

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Loader:
    collector: str
    parse: Callable
    upsert: Callable
    read: Callable = storage.load_raw


LOADERS = {
    "football-data-matches": Loader("collect-football-data", football_data.parse_matches,
                                    football_data.upsert_matches),
    "football-data-standings": Loader("collect-football-data", football_data.parse_standings,
                                      football_data.upsert_standings),
    "fpl-bootstrap": Loader("collect-fpl", fpl.parse_bootstrap, fpl.upsert_players),
    "fpl-fixtures": Loader("collect-fpl", fpl.parse_fixtures, fpl.upsert_fixture_ids),
    "fpl-history": Loader("collect-fpl-history", fpl.parse_history, fpl.upsert_player_stats, fpl.read_history),
    "football-data-uk-e0": Loader("collect-football-data-uk", football_data_uk.parse_csv, football_data_uk.upsert_xg,
                                  football_data_uk.read_csv),
    "api-football-fixtures": Loader("collect-match-stats", api_football.parse_bundle, api_football.upsert_bundle,
                                    api_football.read_bundle),
    "api-football-lineups": Loader("collect-lineups", api_football.parse_official, api_football.upsert_official,
                                   api_football.read_bundle),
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
            rows = loader.parse(loader.read(store, key))
            with db.transaction(con):
                result = loader.upsert(con, rows)
        except Exception as e:
            runs.finish(con, run_id, "failed", 0, f"{source} {key}: {type(e).__name__}: {e}")
            log.error("Load failed for %s %s: %s", source, key, e)
            raise
        runs.finish(con, run_id, "success", result.upserted)
        if result.skipped or result.warnings:
            log.warning("Skipped %d row(s) of %s: %s, warnings %s", result.skipped, key, result.skipped_by,
                        result.warnings)
        return {"source": source, "key": key, "collector": loader.collector, "runId": run_id, **result.summary()}
    finally:
        con.close()
