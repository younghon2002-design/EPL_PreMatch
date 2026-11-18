"""수집 함수 공통: Lambda 남은 실행 시간으로 다음 호출을 할지 정한다.

Lambda는 제한 시간에 닿으면 그 자리에서 끝나 받은 응답을 저장하지 못한다. 그래서 외부 호출마다 먼저
'다음 호출 1회의 최악 시간 + 저장 여유'가 남은 시간 안에 드는지 본다.

    다음 호출 1회의 최악 시간 = 호출 간격(첫 호출은 0) + HTTP 대기 최대(http.DEFAULT_TIMEOUT_SECONDS, 30초)
    호출해도 되는 조건       = 남은 시간 >= 위 시간 + 저장 여유(자리 파일 1개면 45초, 2개면 58초)

모자라면 수집 함수는 남은 호출을 하지 않고(overTime) 받은 것을 저장한다.
context가 없으면(run_local.py, 테스트) 시간 제한이 없으므로 언제나 허용한다.
"""

from common import http, storage

# 묶음 만들기·로그에 남기는 몇 초
SAVE_SLACK_SECONDS = 6


def save_margin_seconds(locks=1):
    """마지막 호출 뒤 저장에 쓰는 시간. S3 호출은 원본 PutObject, 응답을 잃고 412를 받았을 때 HeadObject로 확인,
    그리고 reserve()가 잡은 자리 파일마다 DeleteObject다(collect_fpl·collect_football_data는 원본 두 종류라 2개).
    S3 호출 하나의 최악은 common/storage.s3_worst_call_seconds() = 13초(연결 2·응답 4초 × 2번 시도 + 재시도 대기 1초)라
    자리 파일 1개면 3 × 13 + 6 = 45초, 2개면 4 × 13 + 6 = 58초. tests/test_s3_storage.py가 확인한다"""
    return (2 + locks) * storage.s3_worst_call_seconds() + SAVE_SLACK_SECONDS


# 자리 파일 1개(대부분의 수집 함수)의 저장 여유
SAVE_MARGIN_SECONDS = save_margin_seconds(1)


class Deadline:

    def __init__(self, context, margin=SAVE_MARGIN_SECONDS):
        self._remaining_ms = getattr(context, "get_remaining_time_in_millis", None)
        self.margin = margin

    def needed_seconds(self, interval):
        """간격 interval초 뒤 호출 1회를 하고 저장까지 하려면 남아 있어야 하는 시간."""
        return interval + http.DEFAULT_TIMEOUT_SECONDS + self.margin

    def remaining_seconds(self):
        """남은 실행 시간(초). context가 없으면 None."""
        return None if self._remaining_ms is None else self._remaining_ms() / 1000

    def allows(self, interval):
        """다음 호출(간격 interval초 뒤)을 해도 저장할 시간이 남는가."""
        remaining = self.remaining_seconds()
        return remaining is None or remaining >= self.needed_seconds(interval)
