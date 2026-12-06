"""FPL 공통: 호출 설정, '경기별로 나눌 수 있는 기록인가' 판단, 베스트 11 라운드·응답 모양 판단
(collect_fpl_history와 load_to_rds가 같이 쓴다).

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


# 베스트 11 (docs/intent/stage-best-xi-ratings.md): FPL 공식 라운드 베스트 11 /dream-team/{라운드}/

BEST_XI_SIZE = 11


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def checked_rounds(events):
    """끝났고(finished) 점수 확인까지 끝난(data_checked) 라운드 id, 오름차순. 베스트 11은 이 라운드만 부른다(의도 3).
    키가 없으면 확정되지 않은 것으로 본다."""
    return sorted(e["id"] for e in events if e.get("finished") is True and e.get("data_checked") is True)


def season_of_events(events):
    """시즌 시작 연도: 가장 이른 라운드 마감일이 7월 이후면 그해, 아니면 전해 (load_to_rds/base.season_of와 같은 규칙).
    마감일이 하나도 없으면 None."""
    days = sorted(e["deadline_time"][:10] for e in events if e.get("deadline_time"))
    if not days:
        return None
    year, month = int(days[0][:4]), int(days[0][5:7])
    return year if month >= 7 else year - 1


def dream_team_problem(body):
    """/dream-team/ 응답 모양이 다르면 이유 한 줄, 맞으면 None.
    team 11명(element 서로 다름, position 1~11 한 번씩, 정수 points)과 top_player {id, points}."""
    if not isinstance(body, dict):
        return "body is not an object"
    team, top = body.get("team"), body.get("top_player")
    if not isinstance(team, list) or len(team) != BEST_XI_SIZE:
        return f"team must be a list of {BEST_XI_SIZE}"
    if not all(isinstance(p, dict) and all(_is_int(p.get(k)) for k in ("element", "points", "position")) for p in team):
        return "team entries need integer element, points, position"
    if len({p["element"] for p in team}) != BEST_XI_SIZE:
        return "team has a repeated element"
    if sorted(p["position"] for p in team) != list(range(1, BEST_XI_SIZE + 1)):
        return f"team positions must be 1..{BEST_XI_SIZE} once each"
    if not isinstance(top, dict) or not _is_int(top.get("id")) or not _is_int(top.get("points")):
        return "top_player needs integer id and points"
    return None


def teams_by_round(fixtures, round_id):
    """{element id: FPL 팀 id}: 그 라운드 경기 stats의 bps 홈(h)·원정(a) 목록에서 (선수의 그 라운드 당시 팀).
    bps가 0인 선수는 목록에 없을 수 있다. 두 팀에 다 나오는 선수(이 라운드 안 이적)는 뺀다."""
    found = {}
    for fixture in fixtures:
        if fixture.get("event") != round_id:
            continue
        for stat in fixture.get("stats") or []:
            if stat.get("identifier") != "bps":
                continue
            for side, team in (("h", fixture["team_h"]), ("a", fixture["team_a"])):
                for entry in stat.get(side) or []:
                    found.setdefault(entry["element"], set()).add(team)
    return {element: next(iter(teams)) for element, teams in found.items() if len(teams) == 1}
