"""선수 한글 이름·국적 한글 사전 (common/names_ko.json, 12-1 결정 ⑨). 적재와 뉴스 요약이 같은 파일을 읽는다.

zip에는 build_zips.DATA_FILES에 적은 함수만 이 JSON이 들어간다(load_to_rds, collect_news).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

PATH = Path(__file__).resolve().parent / "names_ko.json"
HANGUL = re.compile(r"[가-힣]")


@dataclass(frozen=True)
class NamesKo:
    players: dict        # {fpl_code: 한글 이름}
    reviewed: frozenset  # 검수한 fpl_code
    nationalities: dict  # {football-data 국적 영어 원문: 한글}


def load(path=PATH):
    """사전을 읽고 모양을 확인한다. 같은 fpl_code가 두 번이거나 한글이 없는 값이면 ValueError."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    players, reviewed = {}, set()
    for i, entry in enumerate(data["players"]):
        code, ko = entry["fplCode"], entry["ko"]
        if isinstance(code, bool) or not isinstance(code, int):
            raise ValueError(f"players[{i}].fplCode must be an integer")
        if code in players:
            raise ValueError(f"players[{i}]: fplCode {code} appears twice")
        if not isinstance(ko, str) or not HANGUL.search(ko) or ko != ko.strip():
            raise ValueError(f"players[{i}].ko must be Korean text without outer spaces, got {ko!r}")
        if not isinstance(entry.get("reviewed"), bool):
            raise ValueError(f"players[{i}].reviewed must be true or false")
        players[code] = ko
        if entry["reviewed"]:
            reviewed.add(code)
    nationalities = data["nationalities"]
    for name, ko in nationalities.items():
        if not isinstance(ko, str) or not HANGUL.search(ko):
            raise ValueError(f"nationalities[{name!r}] must be Korean text, got {ko!r}")
    return NamesKo(players, frozenset(reviewed), dict(nationalities))
