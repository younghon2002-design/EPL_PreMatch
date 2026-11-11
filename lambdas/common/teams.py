"""팀 ID 대응: football-data.org 팀 ID(teams.team_id) → API-Football 팀 ID (teams.apifootball_id).

수집 함수는 DB에 닿지 않으므로(VPC 밖) backend seed(backend/src/main/resources/seed/teams.csv, V2)와 같은 값을 여기에 둔다.
tests/test_backfill.py가 teams.csv와 같은지 비교한다. 시즌이 바뀌어 승격팀이 들어오면 seed와 함께 고친다.
"""

FOOTBALL_DATA_TO_API_FOOTBALL = {
    1044: 35,   # Bournemouth
    57: 42,     # Arsenal
    58: 66,     # Aston Villa
    402: 55,    # Brentford
    397: 51,    # Brighton Hove
    61: 49,     # Chelsea
    1076: 1346,  # Coventry City
    354: 52,    # Crystal Palace
    62: 45,     # Everton
    63: 36,     # Fulham
    322: 64,    # Hull City
    349: 57,    # Ipswich Town
    341: 63,    # Leeds United
    64: 40,     # Liverpool
    65: 50,     # Man City
    66: 33,     # Man United
    67: 34,     # Newcastle
    351: 65,    # Nottingham
    71: 746,    # Sunderland
    73: 47,     # Tottenham
}


def api_football_id(football_data_id):
    """없으면 None (seed에 없는 팀)."""
    return FOOTBALL_DATA_TO_API_FOOTBALL.get(football_data_id)
