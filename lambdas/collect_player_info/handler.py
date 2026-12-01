"""collect-player-info: 선수 정보 원본을 받은 그대로 저장한다 (docs/intent/stage-player-info.md, 12-1). VPC 밖, DB 접근 없음.

event의 "mode"가 꼭 있어야 하고, 모드마다 받는 키가 정해져 있다(모르는 키는 예외).
    {"mode": "fd-squads"}
        football-data.org 대회 팀 명단 1회 → raw/football-data-teams/{날짜}/{HHmm}.json
    {"mode": "af-squads"[, "teams": [57, 65]]}
        API-Football 팀 명단(/players/squads?team=) 우리 팀마다 1회(teams가 없으면 20팀) → raw/api-football-squads/...
        수동만 (하루 100회 예산)

잘못된 event·키 없음·같은 분의 두 번째 실행·저장 실패는 다른 수집 함수처럼 예외다.
"""

from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL

COLLECTOR = "collect-player-info"
FD_SQUADS, AF_SQUADS = "fd-squads", "af-squads"
# 모드 → event에 올 수 있는 키
MODES = {FD_SQUADS: frozenset({"mode"}), AF_SQUADS: frozenset({"mode", "teams"})}


def parse_event(event):
    """(모드, 설정) 설정: af-squads는 {"teams": 우리 team_id 튜플(순서 유지)}."""
    if not isinstance(event, dict):
        raise ValueError('event must be an object such as {"mode": "fd-squads"}')
    mode = event.get("mode")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    unknown = set(event) - MODES[mode]
    if unknown:
        raise ValueError(f"mode {mode} does not take {', '.join(sorted(unknown))}")
    settings = {}
    if mode == AF_SQUADS:
        settings["teams"] = _teams(event.get("teams"))
    return mode, settings


def _teams(value):
    if value is None:
        return tuple(FOOTBALL_DATA_TO_API_FOOTBALL)
    if (not isinstance(value, list) or not value
            or any(isinstance(t, bool) or not isinstance(t, int) for t in value)):
        raise ValueError("teams must be a non-empty list of team ids such as [57, 65]")
    if len(set(value)) != len(value):
        raise ValueError("teams has the same team twice")
    unknown = [t for t in value if t not in FOOTBALL_DATA_TO_API_FOOTBALL]
    if unknown:
        raise ValueError(f"teams has ids that are not our teams: {unknown}")
    return tuple(value)


def handler(event, context, **kwargs):
    mode, settings = parse_event(event)
    raise NotImplementedError(f"{mode} is not implemented yet")
