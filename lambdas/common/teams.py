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


# 우리 팀(teams.team_id) → 영어 위키백과 문서 제목 (12-1 선수 정보). 위키백과 이적 표의 구단 링크([[제목|글자]])를 우리 팀으로
# 잇고, 위키데이터 질의가 구단을 찾는 데 쓴다. 12-1 조사 원본(summer 2026 이적 페이지)의 링크에서 20팀 모두 하나씩 확인했다
WIKIPEDIA_TITLES = {
    1044: "AFC Bournemouth",
    57: "Arsenal F.C.",
    58: "Aston Villa F.C.",
    402: "Brentford F.C.",
    397: "Brighton & Hove Albion F.C.",
    61: "Chelsea F.C.",
    1076: "Coventry City F.C.",
    354: "Crystal Palace F.C.",
    62: "Everton F.C.",
    63: "Fulham F.C.",
    322: "Hull City A.F.C.",
    349: "Ipswich Town F.C.",
    341: "Leeds United F.C.",
    64: "Liverpool F.C.",
    65: "Manchester City F.C.",
    66: "Manchester United F.C.",
    67: "Newcastle United F.C.",
    351: "Nottingham Forest F.C.",
    71: "Sunderland A.F.C.",
    73: "Tottenham Hotspur F.C.",
}


def api_football_id(football_data_id):
    """없으면 None (seed에 없는 팀)."""
    return FOOTBALL_DATA_TO_API_FOOTBALL.get(football_data_id)
