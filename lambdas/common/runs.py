"""collection_runs 기록 ('최근 업데이트' 표시와 장애 확인용, PLAN 10-1절).

수집 함수는 VPC 밖이라 DB에 닿지 않으므로 적재 함수(load-to-rds)가 쓴다. source는 데이터를 만든 수집 함수 이름
(예: collect-football-data)이고, /api/meta/freshness가 이 이름으로 묶는다. 각 문장은 바로 커밋되므로 적재 트랜잭션이
롤백돼도 기록은 남는다.

status (V7):
    success  데이터를 넣었고 문제 없음
    partial  데이터는 넣었지만 수집 실행이 실패했거나, 예상 밖 이유로 건너뛴 행이나 경고가 있음
    failed   적재 실패(롤백), 또는 수집 실행이 실패해 넣은 것이 없음
details(jsonb, V7)는 {key, skippedBy, warnings, collectorRun} 요약이다. 적재가 시작할 때 {key}만 먼저 넣고, 끝까지 돈
적재만 skippedBy를 남긴다(load_to_rds/pending.py가 '완료'를 이것으로 가린다).
"""

import json

MAX_ERROR_LENGTH = 1000
STATUSES = ("success", "partial", "failed")


def start(con, source, details=None):
    """running 행을 만든다. details(예: {key})를 주면 시작할 때부터 남긴다: 시간 초과로 끝나지 않은 행도 어느 원본인지 보인다."""
    rows = con.run("INSERT INTO collection_runs (source, started_at, status, details) "
                   "VALUES (:source, now(), 'running', CAST(:details AS jsonb)) RETURNING run_id", source=source,
                   details=None if details is None else json.dumps(details))
    return rows[0][0]


def finish(con, run_id, status, item_count=None, error=None, details=None):
    if status not in STATUSES:
        raise ValueError(f"Unknown run status: {status}")
    if error is not None:
        error = error[:MAX_ERROR_LENGTH]
    con.run("UPDATE collection_runs SET finished_at = now(), status = :status, item_count = :item_count, "
            "error = :error, details = CAST(:details AS jsonb) WHERE run_id = :run_id", status=status,
            item_count=item_count, error=error, details=None if details is None else json.dumps(details),
            run_id=run_id)
