"""API-Football이 킥오프 몇 분 전에 라인업을 주는지 잰다 (영훈이 직접 실행. DB에 쓰지 않고 data/ 아래 파일과 화면에만 남긴다).

    python lambdas/tools/measure_lineup_timing.py                      곧 시작하는 경기 하나를 골라서
    python lambdas/tools/measure_lineup_timing.py --fixture 1557467     경기 ID를 직접 (예시 ID)
    python lambdas/tools/measure_lineup_timing.py --league 39          EPL에서 고른다 (11-21 첫 경기 등)
    python lambdas/tools/measure_lineup_timing.py --max-calls 8 --start-before 60 --interval 10

1. --fixture가 없으면 UTC 오늘 날짜 조회 1회로, 시작 전(NS)이고 킥오프까지 start-before분 이상 남은 경기 중 가장 이른 것을 고른다.
   라인업이 확실히 나오는 주요 리그(PREFERRED_LEAGUES, --league로 바꿀 수 있음)를 먼저 보고 없으면 리그와 상관없이 고른다.
   오늘 고를 경기가 없으면 내일을 한 번 더 조회한다
2. 킥오프 start-before분 전부터 interval분마다 /fixtures?id=를 부른다. 두 팀 선발 11명씩이 처음 보이면 멈춘다.
   경기가 시작됐거나(NS가 아님) 킥오프 + interval분이 지났거나 max-calls(날짜 조회 포함)를 다 쓰면 멈춘다
3. 매 확인을 화면에 쓰고 data/lineup-timing/{경기 ID}_{시작 시각 UTC}.json을 매번 다시 쓴다(Ctrl+C로 멈춰도 그때까지 남는다).
   firstSeen = 라인업을 처음 본 확인(킥오프까지 남은 분)과 그 직전 확인(아직 없던 때). 실제 발표는 그 사이다
"""

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = LAMBDAS_DIR.parent
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from common import api_football as af  # noqa: E402
from common import config, http  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "data/lineup-timing"
KST = timezone(timedelta(hours=9))
# EPL, 유럽 5대 리그·UEFA 대회, 그 밖에 라인업이 꾸준히 나오는 리그 (어느 시간대든 하나쯤 있게 남미·북미·아시아 포함)
PREFERRED_LEAGUES = (39, 140, 135, 78, 61, 2, 3, 848, 40, 88, 94, 144, 179, 203, 71, 128, 262, 253, 98, 292, 188, 307)


def _iso(at):
    return at.isoformat(timespec="seconds")


def _clock_text(at):
    return f"{at:%H:%M} UTC ({at.astimezone(KST):%H:%M} KST)"


def pick(response, now, start_before, leagues):
    """날짜 조회 응답에서 잴 경기 하나. 선호 리그 → 아무 리그 순, 그 안에서 킥오프가 이른 순. 없으면 None."""
    ready = [f for f in response if f["fixture"]["status"]["short"] == af.NOT_STARTED
             and af.kickoff_of(f) >= now + start_before]
    for group in ([f for f in ready if f["league"]["id"] in leagues], ready):
        if group:
            return min(group, key=lambda f: (af.kickoff_of(f), f["fixture"]["id"]))
    return None


class Measurement:

    def __init__(self, *, fetch, sleep, clock, headers, max_calls, start_before, interval, out_dir, echo=print):
        self.fetch, self.sleep, self.clock, self.headers = fetch, sleep, clock, headers
        self.max_calls, self.start_before, self.interval = max_calls, start_before, interval
        self.out_dir, self.echo = Path(out_dir), echo
        self.calls, self.last_call = 0, None
        self.record = {"settings": {"maxCalls": max_calls, "startBeforeMinutes": int(start_before.total_seconds() // 60),
                                    "intervalMinutes": int(interval.total_seconds() // 60)},
                       "startedAt": _iso(clock()), "fixture": None, "calls": 0, "polls": [], "firstSeen": None,
                       "ended": None}
        self.path = None

    def get(self, path, what):
        if self.last_call is not None:
            wait = af.MIN_INTERVAL_SECONDS - (self.clock() - self.last_call).total_seconds()
            if wait > 0:
                self.sleep(wait)
        self.calls += 1
        self.record["calls"] = self.calls
        self.last_call = self.clock()
        return af.check(self.fetch(af.url(path), self.headers), what)

    def wait_until(self, at):
        seconds = (at - self.clock()).total_seconds()
        if seconds > 0:
            self.echo(f"  다음 확인 {_clock_text(at)}까지 기다림")
            self.sleep(seconds)

    def save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def choose(self, leagues):
        now = self.clock()
        for day in (now.date(), now.date() + timedelta(days=1)):
            if self.calls >= self.max_calls:
                break
            body = self.get(f"/fixtures?date={day.isoformat()}", f"date {day}")
            chosen = pick(body["response"], self.clock(), self.start_before, leagues)
            if chosen is not None:
                return chosen
        return None

    def describe(self, f):
        self.record["fixture"] = {"id": f["fixture"]["id"], "kickoff": f["fixture"]["date"],
                                  "league": {k: f["league"].get(k) for k in ("id", "name", "country")},
                                  "home": f["teams"]["home"].get("name"), "away": f["teams"]["away"].get("name")}
        self.path = self.out_dir / f"{f['fixture']['id']}_{self.clock():%Y%m%dT%H%MZ}.json"

    def run(self, fixture_id=None, leagues=PREFERRED_LEAGUES):
        try:
            return self._run(fixture_id, leagues)
        except KeyboardInterrupt:
            self.record["ended"] = "interrupted"
            self.save()
            self.echo("중단됨. 그때까지의 기록을 남겼다")
            return self.record

    def _run(self, fixture_id, leagues):
        kickoff = None
        if fixture_id is None:
            chosen = self.choose(leagues)
            if chosen is None:
                self.record["ended"] = "noFixture"
                self.echo("고를 경기가 없다 (오늘·내일 시작 전 경기 중 킥오프까지 충분히 남은 것이 없음)")
                return self.record
            self.describe(chosen)
            fixture_id, kickoff = chosen["fixture"]["id"], af.kickoff_of(chosen)
            fx = self.record["fixture"]
            self.echo(f"경기 {fixture_id}: {fx['home']} - {fx['away']} ({fx['league']['name']}), "
                      f"킥오프 {_clock_text(kickoff)}")
        previous = None
        while self.calls < self.max_calls:
            if kickoff is not None:
                due = kickoff - self.start_before
                if previous is not None:
                    due = max(due, _at(previous["at"]) + self.interval)
                self.wait_until(due)
            body = self.get(f"/fixtures?id={fixture_id}", f"fixture {fixture_id}")
            at = self.clock()
            f = af.fixture_of(body)
            if f is None:
                self.record["ended"] = "notFound"
                self.echo(f"경기 {fixture_id}를 찾지 못했다")
                break
            if self.record["fixture"] is None:
                self.describe(f)
            kickoff = af.kickoff_of(f)
            state = af.lineup_state(f)
            poll = {"at": _iso(at), "minutesBeforeKickoff": round((kickoff - at).total_seconds() / 60),
                    "status": f["fixture"]["status"]["short"], "kickoff": f["fixture"]["date"], "lineup": state,
                    "formations": [lu.get("formation") for lu in f.get("lineups") or []]}
            self.record["polls"].append(poll)
            self.echo(f"  {_clock_text(at)} 킥오프 {poll['minutesBeforeKickoff']}분 전, {poll['status']}, "
                      f"라인업 {state} {poll['formations'] or ''}".rstrip())
            if state == "complete":
                self.record["firstSeen"] = {"at": poll["at"], "minutesBeforeKickoff": poll["minutesBeforeKickoff"],
                                            "previousCheckMinutesBefore": previous and previous["minutesBeforeKickoff"]}
                self.record["ended"] = "lineupSeen"
                break
            if poll["status"] != af.NOT_STARTED:  # 라인업 없이 시작했거나 연기·취소
                self.record["ended"] = "started" if poll["status"] in af.STARTED else "notScheduled"
                break
            if at >= kickoff + self.interval:
                self.record["ended"] = "afterKickoff"
                break
            previous = poll
            self.save()
        else:
            self.record["ended"] = "maxCalls"
        self.save()
        seen = self.record["firstSeen"]
        if seen:
            before = seen["previousCheckMinutesBefore"]
            span = f"{before}분 전 확인 때는 없었다" if before is not None else "첫 확인부터 있었다"
            self.echo(f"라인업을 처음 본 때: 킥오프 {seen['minutesBeforeKickoff']}분 전 ({span})")
        else:
            self.echo(f"라인업을 보지 못하고 끝남: {self.record['ended']}")
        if self.path:
            self.echo(f"기록: {self.path}")
        return self.record


def _at(value):
    return datetime.fromisoformat(value)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure how many minutes before kickoff API-Football has lineups")
    parser.add_argument("--fixture", type=int, help="API-Football fixture ID (default: pick an upcoming match)")
    parser.add_argument("--max-calls", type=int, default=8, help="max API calls including the date query (default 8)")
    parser.add_argument("--start-before", type=int, default=60, help="first check this many minutes before kickoff")
    parser.add_argument("--interval", type=int, default=10, help="minutes between checks (default 10)")
    parser.add_argument("--league", type=int, action="append", help="league IDs to prefer when picking (repeatable)")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="folder for the result file (default data/lineup-timing)")
    args = parser.parse_args(argv)
    if not 1 <= args.max_calls <= 20 or not 1 <= args.interval <= 60 or not 0 <= args.start_before <= 240:
        parser.error("--max-calls 1..20, --interval 1..60, --start-before 0..240")

    import run_local

    # 팀 이름의 악센트 글자를 cp949 출력(리디렉션 등)에서 못 쓰더라도 멈추지 않게
    sys.stdout.reconfigure(errors="replace")
    run_local.load_dotenv(REPO_ROOT / ".env")
    measurement = Measurement(fetch=http.get_json, sleep=time.sleep, clock=lambda: datetime.now(timezone.utc),
                              headers={af.KEY_HEADER: config.require("APIFOOTBALL_KEY")}, max_calls=args.max_calls,
                              start_before=timedelta(minutes=args.start_before),
                              interval=timedelta(minutes=args.interval), out_dir=args.out)
    measurement.run(args.fixture, tuple(args.league) if args.league else PREFERRED_LEAGUES)


if __name__ == "__main__":
    main()
