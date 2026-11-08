"""FPL 공통: 호출 설정과 '경기별로 나눌 수 있는 기록인가' 판단 (collect_fpl_history와 load_to_rds가 같이 쓴다).

event/{라운드}/live/의 stats는 라운드 합계다. explain에 그 선수 팀의 경기(fixture)가 나오는데, 아래 경우에는
합계를 경기 하나와 소속 팀 하나에 붙일 수 없어 element-summary/{id}/의 경기별 기록이 필요하다.
  - double: 그 라운드에 경기가 둘 이상(더블 게임위크)
  - transfer: 지금 소속 팀(bootstrap)이 그 경기 두 팀에 없거나, 지금 팀 합류일(team_join_date)이 킥오프보다 늦음
    (두 번째 조건은 서로 맞붙은 두 팀 사이 이적까지 잡는다)
  - unknown: 경기나 선수를 bootstrap·fixtures에서 찾지 못함
출전 시간이 0인 기록은 저장하지 않으므로 판단하지 않는다.
"""

BASE_URL = "https://fantasy.premierleague.com/api"
# scripts/fetch_samples.py와 같은 값
USER_AGENT = "EPL-PreMatch-student-project"
MIN_INTERVAL_SECONDS = 1.5

HEADERS = {"User-Agent": USER_AGENT}


def url(path):
    return BASE_URL + path


def fixture_ids(live_element):
    return sorted({x["fixture"] for x in live_element.get("explain") or []})


def split_reason(live_element, fixtures_by_id, elements_by_id):
    """경기별로 나누려면 element-summary가 필요한 이유. 필요 없으면 None."""
    ids = fixture_ids(live_element)
    if len(ids) > 1:
        return "double"
    if len(ids) == 0:
        return "unknown"
    fixture = fixtures_by_id.get(ids[0])
    element = elements_by_id.get(live_element["id"])
    if fixture is None or element is None:
        return "unknown"
    if element["team"] not in (fixture["team_h"], fixture["team_a"]):
        return "transfer"
    joined = element.get("team_join_date")
    kickoff = fixture.get("kickoff_time")
    if joined and kickoff and joined > kickoff[:10]:
        return "transfer"
    return None


def summary_needs(live_by_round, bootstrap, fixtures):
    """{element id: reason}. 출전 기록(minutes > 0)이 있고 경기별로 나눌 수 없는 선수만."""
    fixtures_by_id = {f["id"]: f for f in fixtures}
    elements_by_id = {e["id"]: e for e in bootstrap["elements"]}
    needs = {}
    for live in live_by_round.values():
        for element in live["elements"]:
            if (element["stats"].get("minutes") or 0) <= 0:
                continue
            reason = split_reason(element, fixtures_by_id, elements_by_id)
            if reason is not None:
                needs.setdefault(element["id"], reason)
    return needs
