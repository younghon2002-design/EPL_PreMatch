"""collect-player-info (12-1 선수 정보): event 모양. 외부 호출은 가짜로 바꾼다."""

import pytest

from collect_player_info import handler as info
from common.teams import FOOTBALL_DATA_TO_API_FOOTBALL


# event

def test_mode_is_required_and_known():
    for event in (None, [], {}, {"mode": "squads"}, {"mode": None}):
        with pytest.raises(ValueError):
            info.parse_event(event)


def test_each_mode_takes_only_its_keys():
    assert info.parse_event({"mode": "fd-squads"}) == ("fd-squads", {})
    with pytest.raises(ValueError, match="does not take teams"):
        info.parse_event({"mode": "fd-squads", "teams": [57]})
    with pytest.raises(ValueError, match="does not take limit"):
        info.parse_event({"mode": "af-squads", "limit": 5})


def test_af_squads_teams_default_to_all_twenty_in_a_fixed_order():
    mode, settings = info.parse_event({"mode": "af-squads"})
    assert mode == "af-squads" and settings["teams"] == tuple(FOOTBALL_DATA_TO_API_FOOTBALL)
    assert len(settings["teams"]) == 20
    assert info.parse_event({"mode": "af-squads", "teams": [65, 57]})[1]["teams"] == (65, 57)


@pytest.mark.parametrize("teams", [[], [57, 57], [999], ["57"], [True], 57, {"team": 57}])
def test_af_squads_rejects_bad_teams(teams):
    with pytest.raises(ValueError):
        info.parse_event({"mode": "af-squads", "teams": teams})
