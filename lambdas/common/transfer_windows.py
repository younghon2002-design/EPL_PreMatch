"""이적 시장 기간과 위키백과 이적 페이지 (docs/intent/stage-player-info.md 결정 ⑤⑥, 12-1).

창 코드는 창이 열리는 연-월이다(2025-06 여름, 2026-01 겨울). 글자 순서가 시간 순서라 DB(transfers.window_code)와
API(window)가 그대로 쓴다. 날짜는 영국 기준이고 UTC 날짜로 비교한다(하루 차이는 GRACE_DAYS 안에 든다).

날짜 출처: 2026-06은 위키 원본 첫 문단('ran from 15 June to 23:00 BST on 1 September 2026', 12-1 조사 원본).
2025-06은 2025 클럽 월드컵 예외 기간(6-1~6-10)부터 9-1까지, 2026-01은 1-1~2-2, 2027-01은 1-1~2-1로 두었다.
이 셋은 페이지로 확인하지 않은 값이다: 지난 두 창은 수동 적재라 기간 판정에 쓰이지 않고, 2027-01은 페이지가 생기면
첫 문단으로 확인해 고친다(runbook). 새 창은 여기에 한 줄 더한다(페이지 제목도 함께 바뀌므로 코드 변경이다).
"""

from dataclasses import dataclass
from datetime import date, timedelta

# 마감 뒤에도 위키 편집(이적료·임대 끝 날짜 보충)이 이어지므로 자동 갱신을 며칠 더 한다
GRACE_DAYS = 7


@dataclass(frozen=True)
class Window:
    code: str
    title: str      # 영어 위키백과 문서 제목 (en dash 포함)
    opens: date
    closes: date

    def refreshes_on(self, day):
        """자동 갱신(하루 1회)이 이 창 페이지를 받는 날인가: 여는 날 ~ 마감 + GRACE_DAYS."""
        return self.opens <= day <= self.closes + timedelta(days=GRACE_DAYS)


WINDOWS = (
    Window("2025-06", "List of English football transfers summer 2025", date(2025, 6, 1), date(2025, 9, 1)),
    Window("2026-01", "List of English football transfers winter 2025–26", date(2026, 1, 1), date(2026, 2, 2)),
    Window("2026-06", "List of English football transfers summer 2026", date(2026, 6, 15), date(2026, 9, 1)),
    Window("2027-01", "List of English football transfers winter 2026–27", date(2027, 1, 1), date(2027, 2, 1)),
)
BY_CODE = {w.code: w for w in WINDOWS}


def refreshing_on(day):
    """그날 자동 갱신하는 창 (없으면 None). 창 기간은 겹치지 않는다."""
    hits = [w for w in WINDOWS if w.refreshes_on(day)]
    return hits[-1] if hits else None
