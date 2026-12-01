"""적재 공통: 파싱 오류, 결과, 값 검사."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ParseError(Exception):
    pass


class Rows(list):
    """파싱 결과 행 목록. 파싱 단계에서 버린 행(skipped)과 넣지만 일부가 빠진 것(warnings)의 이유별 건수를 적재 결과로 넘긴다.

    collector_run: 원본 묶음에 수집 함수의 실행 결과(run)가 있으면 그것 (API-Football, fpl-history). 없으면 None
    collector_backfill: 원본 묶음의 7일 백필 기록(backfill, collect-match-stats)이 있으면 그것. 없으면 None
    """

    def __init__(self, rows=(), skipped=None, warnings=None, collector_run=None, collector_backfill=None):
        super().__init__(rows)
        self.skipped = dict(skipped or {})
        self.warnings = dict(warnings or {})
        self.collector_run = collector_run
        self.collector_backfill = collector_backfill


@dataclass(frozen=True)
class LoadResult:
    """모든 적재가 같은 모양으로 돌려준다.

    skipped_by: DB에 넣지 않은 입력 단위의 이유별 건수 (단위는 적재마다: 경기, 선수, 선수×경기, CSV 줄 등)
    warnings:   넣었지만 일부가 빠졌거나(선발 한 명, 통계, 라인업 한 팀) 적재 순서 때문에 비어 있는 것의 이유별 건수
    details:    적재별 추가 정보 (목록 등)
    """
    upserted: int
    skipped_by: dict = field(default_factory=dict)
    warnings: dict = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    @property
    def skipped(self):
        return sum(self.skipped_by.values())

    def summary(self):
        return {"upserted": self.upserted, "skipped": self.skipped, "skippedBy": dict(self.skipped_by),
                "warnings": dict(self.warnings), **self.details}


class SkipCounter:
    """이유별 건수 (skippedBy와 warnings에 같이 쓴다)."""

    def __init__(self, initial=None):
        self.counts = dict(initial or {})

    def add(self, reason, n=1):
        self.counts[reason] = self.counts.get(reason, 0) + n

    @property
    def total(self):
        return sum(self.counts.values())


def counters_of(rows):
    """파싱 결과에서 이어 받은 (skipped, warnings) 카운터."""
    return SkipCounter(getattr(rows, "skipped", {})), SkipCounter(getattr(rows, "warnings", {}))


def require_some(rows, skipped, total, what):
    """입력 행이 있는데 모두 건너뛰었으면 형식이 바뀐 것으로 보고 실패한다."""
    if total and not rows:
        raise ParseError(f"{what}: every row was skipped ({skipped.counts})")


def as_int(value, what):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ParseError(f"{what} must be an integer, got {value!r}")
    return value


def as_optional_int(value, what):
    return None if value is None else as_int(value, what)


def as_decimal(value, what, max_abs):
    """FPL의 "0.35" 같은 문자열 숫자. 빈 값은 None."""
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation as e:
        raise ParseError(f"{what} must be a number, got {value!r}") from e
    if not number.is_finite() or abs(number) > max_abs:
        raise ParseError(f"{what} out of range: {value!r}")
    return number


def as_utc(value, what):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ParseError(f"{what} must be an ISO 8601 string, got {value!r}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise ParseError(f"{what} {value!r} is not ISO 8601") from e
    if parsed.tzinfo is None:
        raise ParseError(f"{what} {value!r} has no time zone")
    return parsed


def as_optional_date(value, what):
    """'YYYY-MM-DD' 날짜 하나. None은 None (FPL birth_date·team_join_date처럼 없을 수 있는 날짜)."""
    if value is None:
        return None
    # date.fromisoformat은 '20260210'·'2026-W06-2'도 받으므로 모양을 먼저 본다
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        raise ParseError(f"{what} must be a YYYY-MM-DD string, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as e:
        raise ParseError(f"{what} {value!r} is not a YYYY-MM-DD date") from e


def season_of(dates):
    """시즌 시작 연도: 가장 이른 날짜가 7월 이후면 그해, 아니면 전해 (2026/27 → 2026)."""
    if not dates:
        raise ParseError("no dates to derive the season from")
    first = min(dates)
    return first.year if first.month >= 7 else first.year - 1
