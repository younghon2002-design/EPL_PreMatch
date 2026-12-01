"""다른 출처의 선수 이름을 FPL 선수(players)와 짝짓는다 (docs/intent/stage-player-info.md 결정 ⑦, 계획 4절).

단계는 앞에서부터 본다. 한 이름에 가장 이른 단계의 후보가 하나뿐일 때만 짝이다.
    exact    이름 문자열이 FPL 'first_name second_name'·web_name·known_name 중 하나와 그대로 같음
    accent   악센트·대소문자·기호를 지운 뒤 같음(api_football.normalize). 'second_name first_name' 순서도 본다
    surname  마지막 단어가 FPL second_name·web_name·known_name의 마지막 단어와 같거나, 첫 단어를 뗀 나머지가
             second_name·web_name과 같음. **근거가 있을 때만** 짝이다(football-data는 같은 생년월일, 위키백과는
             이적 날짜 = FPL team_join_date). 1월 1일 생년월일끼리 같은 것은 근거가 아니다(임시값일 수 있음)
    dob      (football-data 팀 명단만, 12-1 수락) 이름은 안 맞지만 같은 팀에서 같은 생년월일이 양쪽 모두 하나뿐이고
             1월 1일이 아님
어느 단계에서 후보가 둘 이상이면 그 이름은 거기서 멈춘다(뒤 단계에서 다른 후보와 짓지 않는다).

players는 {player_id: {first_name, second_name, web_name, known_name, fpl_birth_date, ...}} (DB players 행).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from load_to_rds.api_football import normalize as _normalize

# 위키 이적 행마다 FPL 선수 전체를 보므로 정규화 결과를 다시 쓴다
normalize = lru_cache(maxsize=None)(_normalize)

NAME_STAGES = ("exact", "accent", "surname")
AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class Named:
    """짝지을 다른 출처의 선수 하나. key는 출처 안에서 유일한 값(football-data id 등)."""
    key: object
    name: str
    birth_date: date | None = None


def is_jan_first(day):
    return day is not None and day.month == 1 and day.day == 1


def same_birth_date(a, b):
    """생년월일이 근거가 되는가: 둘 다 있고 같고 1월 1일이 아님."""
    return a is not None and a == b and not is_jan_first(a)


def _last(text):
    tokens = normalize(text).split()
    return tokens[-1] if tokens else ""


def name_stage(name, player):
    """이 이름이 FPL 선수와 맞는 가장 이른 단계 (exact | accent | surname | None)."""
    first, second = player.get("first_name") or "", player.get("second_name") or ""
    web, known = player.get("web_name") or "", player.get("known_name") or ""
    full = f"{first} {second}".strip()
    raw = {full, web} | ({known} if known else set())
    if (name or "").strip() in raw:
        return "exact"
    n = normalize(name)
    if not n:
        return None
    if n in {normalize(x) for x in raw} | {normalize(f"{second} {first}")}:
        return "accent"
    tokens = n.split()
    surnames = {normalize(second), normalize(web)} - {""}
    lasts = {_last(second), _last(web), _last(known)} - {""}
    if tokens[-1] in lasts or " ".join(tokens[1:]) in surnames:
        return "surname"
    return None


def _hits(item, stage, open_candidates, players, evidence):
    hits = [pid for pid in open_candidates if name_stage(item.name, players[pid]) == stage]
    if stage == "surname":
        hits = [pid for pid in hits if evidence is not None and evidence(item, players[pid])]
    return hits


def match_one_to_one(items, candidates, players, *, evidence=None, by_birth_date=False):
    """items(Named)와 후보 player_id를 1:1로 짝짓는다 (한 FPL 선수는 한 번만).

    evidence(item, player) -> bool: surname 단계의 근거. None이면 surname 단계로는 짝짓지 않는다.
    by_birth_date: 이름 단계 뒤에 dob 단계(같은 생년월일이 양쪽 모두 하나뿐, 1월 1일 아님)를 더 본다.
    결과 {key: (player_id, 단계)}, 짝 못 찾은 key는 {key: 이유}(AMBIGUOUS 또는 None)로 따로 돌려준다.
    """
    pairs, stopped = {}, {}
    left, open_c = list(items), set(candidates)
    for stage in NAME_STAGES:
        proposals = defaultdict(list)
        for item in left:
            hits = _hits(item, stage, open_c, players, evidence)
            if len(hits) == 1:
                proposals[hits[0]].append(item.key)
            elif len(hits) > 1:
                stopped[item.key] = AMBIGUOUS
        for pid, keys in proposals.items():
            if len(keys) == 1:  # 같은 후보를 둘이 원하면 이 단계에서는 짓지 않는다
                pairs[keys[0]] = (pid, stage)
        left = [i for i in left if i.key not in pairs and i.key not in stopped]
        open_c -= {pid for pid, _ in pairs.values()}
    if by_birth_date:
        by_day_items, by_day_players = defaultdict(list), defaultdict(list)
        for item in left:
            if item.birth_date is not None and not is_jan_first(item.birth_date):
                by_day_items[item.birth_date].append(item.key)
        for pid in open_c:
            day = players[pid].get("fpl_birth_date")
            if day is not None:
                by_day_players[day].append(pid)
        for day, keys in by_day_items.items():
            if len(keys) == 1 and len(by_day_players.get(day, ())) == 1:
                pairs[keys[0]] = (by_day_players[day][0], "dob")
    unmatched = {i.key: stopped.get(i.key) for i in items if i.key not in pairs}
    return pairs, unmatched


def lookup(item, candidates, players, *, evidence=None, stages=NAME_STAGES):
    """한 이름을 후보에서 찾는다(1:1 아님, 이적 행처럼 같은 선수가 여러 번 나오는 곳).

    가장 이른 단계의 후보가 하나면 (player_id, 단계), 여럿이면 (None, AMBIGUOUS), 없으면 (None, None).
    surname 단계는 evidence가 참인 후보만 센다(evidence가 None이면 surname으로는 찾지 않는다).
    """
    for stage in stages:
        hits = _hits(item, stage, candidates, players, evidence)
        if len(hits) == 1:
            return hits[0], stage
        if hits:
            return None, AMBIGUOUS
    return None, None
