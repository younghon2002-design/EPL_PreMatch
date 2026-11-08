"""적재 공통: 파싱 오류, 결과, 값 검사."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation


class ParseError(Exception):
    pass


class Rows(list):
    """파싱 결과 행 목록. 파싱 단계에서 버린 행의 이유별 건수를 skipped에 담아 적재 결과로 넘긴다."""

    def __init__(self, rows=(), skipped=None):
        super().__init__(rows)
        self.skipped = dict(skipped or {})


@dataclass(frozen=True)
class LoadResult:
    upserted: int
    skipped: int
    details: dict = field(default_factory=dict)


class SkipCounter:

    def __init__(self, initial=None):
        self.counts = dict(initial or {})

    def add(self, reason, n=1):
        self.counts[reason] = self.counts.get(reason, 0) + n

    @property
    def total(self):
        return sum(self.counts.values())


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


def season_of(dates):
    """시즌 시작 연도: 가장 이른 날짜가 7월 이후면 그해, 아니면 전해 (2026/27 → 2026)."""
    if not dates:
        raise ParseError("no dates to derive the season from")
    first = min(dates)
    return first.year if first.month >= 7 else first.year - 1
