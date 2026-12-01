"""위키백과·위키데이터 공통 (12-1 선수 정보): User-Agent와 주소.

Wikimedia 정책상 User-Agent에 연락처가 있어야 한다. 이메일은 넣지 않고 프로젝트 이름과 GitHub 저장소 주소를 쓴다
(intent 4절). 조사 스크립트(scripts/fetch_player_research.py)와 같은 값이다.
"""

from urllib.parse import quote, urlencode

USER_AGENT = "EPL-PreMatch/0.1 (https://github.com/younghon2002-design/EPL_PreMatch)"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"


def parse_url(title):
    """action=parse로 문서 위키텍스트와 판 번호(revid). 넘겨주기는 따라간다(redirects=1, HTTP 넘겨주기가 아니다)."""
    return WIKIPEDIA_API + "?" + urlencode({"action": "parse", "page": title, "prop": "wikitext|revid",
                                            "redirects": "1", "format": "json", "formatversion": "2"})


def page_url(title, revid=None):
    """사람이 여는 원문 주소. 판 번호가 있으면 그 판(적재한 내용 그대로)."""
    if revid:
        return "https://en.wikipedia.org/w/index.php?" + urlencode({"title": title, "oldid": revid})
    return "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))

