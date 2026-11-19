"""테스트용 football-data.co.uk 과거 시즌 묶음 만들기 (2011~2025, 시즌마다 20팀·380경기, 시즌마다 3팀 승강).

2025 시즌 팀은 V5 teams.fduk_name 20팀에서 2026 승격팀(PROMOTED_2026)을 뺀 17팀 + 2025 뒤 강등팀(RELEGATED_2025).
그 전 시즌은 거꾸로 3팀씩 바꿔 만든다. 점수는 시드 고정 난수라 언제나 같다.
"""

import hashlib
import random
from datetime import date, timedelta

V5_NAMES = ("Bournemouth", "Arsenal", "Aston Villa", "Brentford", "Brighton", "Chelsea", "Coventry", "Crystal Palace",
            "Everton", "Fulham", "Hull", "Ipswich", "Leeds", "Liverpool", "Man City", "Man United", "Newcastle",
            "Nott'm Forest", "Sunderland", "Tottenham")
PROMOTED_2026 = ("Coventry", "Hull", "Ipswich")
RELEGATED_2025 = ("Burnley", "West Ham", "Wolves")
POOL = ("Wigan", "Swansea", "Stoke", "Norwich", "QPR", "Reading", "Bolton", "Blackburn", "Cardiff", "Watford",
        "Middlesbrough", "Huddersfield", "Sheffield United", "Luton", "Leicester", "Southampton", "West Brom")
SEASONS = tuple(range(2011, 2026))


def label(season):
    return f"{season % 100:02d}{(season + 1) % 100:02d}"


def season_teams():
    """{시즌: 20팀}. 시즌 경계마다 정확히 3팀이 바뀐다."""
    teams = {2025: sorted(set(V5_NAMES) - set(PROMOTED_2026) | set(RELEGATED_2025))}
    rng = random.Random(7)
    for season in range(2024, 2010, -1):
        later = teams[season + 1]
        promoted = rng.sample(later, 3)              # season+1에 새로 온 팀 = season에는 없던 팀
        candidates = [t for t in POOL + V5_NAMES + RELEGATED_2025 if t not in later]
        relegated = rng.sample(candidates, 3)        # season에만 있고 season+1에 없는 팀
        teams[season] = sorted(set(later) - set(promoted) | set(relegated))
    return teams


def round_robin(teams, rng):
    """[[(홈, 원정)] × 38 라운드]. 원형 방식: 라운드마다 모든 팀이 한 경기(실제 리그처럼 한 팀이 하루 두 경기는 없다).
    뒤 19라운드는 앞 19라운드의 홈·원정을 바꾼다."""
    order = list(teams)
    rng.shuffle(order)
    n = len(order)
    rounds = []
    for r in range(n - 1):
        pairs = [(order[i], order[n - 1 - i]) for i in range(n // 2)]
        rounds.append([(a, b) if (r + i) % 2 else (b, a) for i, (a, b) in enumerate(pairs)])
        order = [order[0], order[-1]] + order[1:-1]
    return rounds + [[(a, h) for h, a in rnd] for rnd in rounds]


def season_matches(season, teams, seed=0):
    """(날짜, 홈, 원정, 홈 점수, 원정 점수) 380개. 라운드마다 토요일 하루, 첫 라운드는 8월 둘째 주 토요일
    (날짜로 본 시즌이 표기와 같다. 토요일이라 2월 29일(2016은 월요일)을 피해 날짜를 1년 옮기는 테스트도 된다)."""
    rng = random.Random(season * 100 + seed)
    first = date(season, 8, 8)
    first += timedelta(days=(5 - first.weekday()) % 7)
    return [(first + timedelta(weeks=r), h, a, rng.choice((0, 0, 1, 1, 1, 2, 2, 3)), rng.choice((0, 0, 1, 1, 2, 2, 3)))
            for r, rnd in enumerate(round_robin(teams, rng)) for h, a in rnd]


def csv_text(season, matches, *, two_digit_year=None, blank_lines=0, extra_columns=True):
    """football-data.co.uk 모양의 CSV. 2017 전 시즌은 dd/mm/yy (실제 파일처럼 시즌마다 형식이 다르다)."""
    two = season < 2017 if two_digit_year is None else two_digit_year
    fmt = "%d/%m/%y" if two else "%d/%m/%Y"
    head = "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR" + (",B365H,B365D,B365A" if extra_columns else "")
    lines = [head]
    for d, h, a, hs, as_ in matches:
        ftr = "H" if hs > as_ else "D" if hs == as_ else "A"
        lines.append(f"E0,{d.strftime(fmt)},{h},{a},{hs},{as_},{ftr}" + (",2.1,3.3,3.6" if extra_columns else ""))
    commas = "," * (head.count(","))
    lines.extend([commas] * blank_lines)
    return "\n".join(lines) + "\n"


def file_entry(season, text, encoding="utf-8"):
    body = text.encode(encoding)
    return {"season": label(season), "url": f"https://football-data.co.uk/mmz4281/{label(season)}/E0.csv",
            "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(), "encoding": encoding, "text": text}


def bundle(texts=None):
    """{"fetchedAt", "files"}. texts={시즌: CSV 문자열}로 시즌 하나를 바꿔 넣을 수 있다."""
    teams = season_teams()
    texts = dict(texts or {})
    files = []
    for season in SEASONS:
        text = texts.get(season)
        if text is None:
            text = csv_text(season, season_matches(season, teams[season]), blank_lines=2 if season == 2011 else 0)
        files.append(file_entry(season, text))
    return {"fetchedAt": "2026-11-19T09:30:00+00:00", "files": files}
