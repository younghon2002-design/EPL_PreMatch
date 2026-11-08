"""collection_runs 기록 ('최근 업데이트' 표시와 장애 확인용, PLAN 10-1절).

수집 함수는 VPC 밖이라 DB에 닿지 않으므로 적재 함수(load-to-rds)가 쓴다. source는 데이터를 만든 수집 함수 이름
(예: collect-football-data)이고, /api/meta/freshness가 이 이름으로 묶는다. 각 문장은 바로 커밋되므로 적재 트랜잭션이
롤백돼도 기록은 남는다.
"""

MAX_ERROR_LENGTH = 1000


def start(con, source):
    rows = con.run("INSERT INTO collection_runs (source, started_at, status) VALUES (:source, now(), 'running') "
                   "RETURNING run_id", source=source)
    return rows[0][0]


def finish(con, run_id, status, item_count=None, error=None):
    if status not in ("success", "failed"):
        raise ValueError(f"Unknown run status: {status}")
    if error is not None:
        error = error[:MAX_ERROR_LENGTH]
    con.run("UPDATE collection_runs SET finished_at = now(), status = :status, item_count = :item_count, "
            "error = :error WHERE run_id = :run_id", status=status, item_count=item_count, error=error, run_id=run_id)
