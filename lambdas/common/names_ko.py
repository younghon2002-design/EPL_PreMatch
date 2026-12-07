"""선수 한글 이름·국적 한글 사전 (common/names_ko.json, 12-1 결정 ⑨). 뉴스 요약도 쓸 수 있게 한 파일로 둔다.

zip에는 build_zips.DATA_FILES에 적은 함수만 이 JSON이 들어간다(지금은 load_to_rds만. 뉴스 요약이 쓰게 되면 collect_news에도).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

PATH = Path(__file__).resolve().parent / "names_ko.json"
# 한글 낱말을 한 칸 띄어쓰기로 이은 것만 (12-08 검수): 가운데점·하이픈·두 칸·영문·괄호·숫자·탭·제로폭 문자 등은 사전을 읽을 때
# 멈춘다. fullmatch로 본다($는 끝 줄바꿈을 통과시킨다)
KO_TEXT = re.compile(r"[가-힣]+( [가-힣]+)*")
# DB 열 길이 (V14: players.name_ko varchar(50), nationality_ko varchar(30)). 넘으면 사전을 읽을 때 멈춘다(리뷰 L11):
# 적재 중 DB 오류로 football-data 명단 적재 전체가 실패하지 않게
NAME_KO_MAX = 50
NATIONALITY_KO_MAX = 30


@dataclass(frozen=True)
class NamesKo:
    players: dict        # {fpl_code: 한글 이름}
    reviewed: frozenset  # 검수한 fpl_code
    nationalities: dict  # {football-data 국적 영어 원문: 한글}


def load(path=PATH):
    """사전을 읽고 모양을 확인한다. 같은 fpl_code가 두 번이거나, 한글 낱말을 한 칸으로 이은 값(KO_TEXT)이 아니거나,
    DB 열보다 긴 값이면 ValueError."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    players, reviewed = {}, set()
    for i, entry in enumerate(data["players"]):
        code, ko = entry["fplCode"], entry["ko"]
        if isinstance(code, bool) or not isinstance(code, int):
            raise ValueError(f"players[{i}].fplCode must be an integer")
        if code in players:
            raise ValueError(f"players[{i}]: fplCode {code} appears twice")
        if not isinstance(ko, str) or not KO_TEXT.fullmatch(ko):
            raise ValueError(f"players[{i}].ko must be Korean words joined by single spaces, got {ko!r}")
        if len(ko) > NAME_KO_MAX:
            raise ValueError(f"players[{i}].ko is longer than {NAME_KO_MAX} characters (players.name_ko)")
        if not isinstance(entry.get("reviewed"), bool):
            raise ValueError(f"players[{i}].reviewed must be true or false")
        players[code] = ko
        if entry["reviewed"]:
            reviewed.add(code)
    nationalities = data["nationalities"]
    for name, ko in nationalities.items():
        if not isinstance(ko, str) or not KO_TEXT.fullmatch(ko):
            raise ValueError(f"nationalities[{name!r}] must be Korean words joined by single spaces, got {ko!r}")
        if len(ko) > NATIONALITY_KO_MAX:
            raise ValueError(f"nationalities[{name!r}] is longer than {NATIONALITY_KO_MAX} characters "
                             "(players.nationality_ko)")
    return NamesKo(players, frozenset(reviewed), dict(nationalities))
