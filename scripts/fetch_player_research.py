"""선수 정보·사진·이적 이력 착수 전 조사: 출처 원본을 data/research/에 받는다 (영훈 PC에서 실행, Claude Code는 부르지 않는다).

리포 루트에서 실행한다. 파이썬 표준 라이브러리만 쓴다.

    python scripts\\fetch_player_research.py                                   # 전체 (최대 8회)
    python scripts\\fetch_player_research.py --sources wikipedia               # 일부만 (football-data, api-football,
                                                                               #         wikipedia, wikidata)
    python scripts\\fetch_player_research.py --sources wikipedia --wiki-title "다른 제목"
    python scripts\\fetch_player_research.py --sources wikidata                # 위키데이터만 (최대 2회)

호출 상한 (실행 한 번 기준, 코드에 고정. 넘기려 하면 호출하지 않고 멈춘다):
    football-data  1  GET /v4/competitions/PL/teams
    api-football   3  GET /transfers?team=42 (아스널), /transfers?team=50 (맨시티), /players/squads?team=42
    wikipedia      2  action=parse&prop=wikitext&redirects=1 1회. 페이지가 없을 때만 제목 검색(list=search) 1회 더
    wikidata       2  query.wikidata.org/sparql 구단마다 1회: 지금 아스널·맨시티 소속(P54, 끝 날짜 P582 없음)인 사람(P31=Q5)의
                      이름·생년월일(P569, 정밀도 포함)·소속 팀 전체(P54 + 시작 P580·끝 P582·영입 방식 P1642).
                      구단은 Q-id 대신 영어 위키백과 문서 주소(schema:about)로 찾는다

- 키(FOOTBALL_DATA_TOKEN, APIFOOTBALL_KEY)는 .env에서 읽어 헤더로만 보낸다. 화면·파일 어디에도 쓰지 않는다.
  요청 실패는 예외 종류 이름만 출력한다(메시지에 헤더가 섞이지 않게)
- API-Football은 /status를 부르지 않는다. 남은 한도는 응답 헤더(x-ratelimit-requests-remaining)로 본다.
  키·한도 오류(errors의 token·requests·rateLimit·access)가 오면 남은 API-Football 호출은 하지 않는다. 호출 사이 7초(분당 10회)
- 위키백과·위키데이터 User-Agent는 프로젝트 이름 + GitHub 저장소 주소(이메일 없음)
- 응답 본문을 받은 그대로 data/research/<출처>-<UTC시각>.json에 저장한다(오류 응답도 저장). 같은 실행은 같은 시각을 쓴다.
  실행 기록(요청 경로·HTTP 코드·바이트·남은 한도, 키 없음)은 data/research/_run-<UTC시각>.json. data/는 커밋하지 않는다
- 분석은 scripts/analyze_player_research.py (외부 호출 없음)
"""

import argparse
import datetime as dt
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "research"

FD_BASE = "https://api.football-data.org/v4"
AF_BASE = "https://v3.football.api-sports.io"
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_TITLE = "List of English football transfers summer 2026"
WIKI_SEARCH = "English football transfers summer 2026"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
# (저장 이름, 구단의 영어 위키백과 문서 주소)
WIKIDATA_CLUBS = [
    ("wikidata-arsenal", "https://en.wikipedia.org/wiki/Arsenal_F.C."),
    ("wikidata-mancity", "https://en.wikipedia.org/wiki/Manchester_City_F.C."),
]
# 한 줄 = (사람, 생년월일 값 하나, 소속 문장 하나, 영입 방식 하나). 사람·문장은 분석에서 묶는다
WIKIDATA_QUERY = """
SELECT ?club ?clubLabel ?player ?playerLabel ?dob ?dobPrecision ?st ?team ?teamLabel ?rank
       ?start ?startPrecision ?end ?endPrecision ?how ?howLabel WHERE {
  <ARTICLE> schema:about ?club .
  ?cur ps:P54 ?club ;
       wikibase:rank ?curRank .
  ?player p:P54 ?cur .
  FILTER(?curRank != wikibase:DeprecatedRank)
  FILTER NOT EXISTS { ?cur pq:P582 ?curEnd . }
  ?player wdt:P31 wd:Q5 .
  OPTIONAL {
    ?player p:P569/psv:P569 ?dobValue .
    ?dobValue wikibase:timeValue ?dob ;
              wikibase:timePrecision ?dobPrecision .
  }
  ?player p:P54 ?st .
  ?st ps:P54 ?team ;
      wikibase:rank ?rank .
  OPTIONAL { ?st pqv:P580 ?startValue . ?startValue wikibase:timeValue ?start ; wikibase:timePrecision ?startPrecision . }
  OPTIONAL { ?st pqv:P582 ?endValue . ?endValue wikibase:timeValue ?end ; wikibase:timePrecision ?endPrecision . }
  OPTIONAL { ?st pq:P1642 ?how . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
"""
WIKIDATA_TIMEOUT_SECONDS = 90  # 서버 쪽 제한(60초)보다 길게

PROJECT_UA = "EPL-PreMatch/0.1 (https://github.com/younghon2002-design/EPL_PreMatch)"

# 출처별 호출 상한. 바꾸려면 이 파일을 고친다(명령줄로는 늘릴 수 없다)
LIMITS = {"football-data": 1, "api-football": 3, "wikipedia": 2, "wikidata": 2}
AF_PAUSE_SECONDS = 7
WIKI_PAUSE_SECONDS = 1
TIMEOUT_SECONDS = 60
AF_FATAL_ERRORS = {"token", "requests", "rateLimit", "access"}

# (저장 이름, 경로) — API-Football 요청 목록도 고정
AF_REQUESTS = [
    ("api-football-transfers-team42", "/transfers?team=42"),
    ("api-football-transfers-team50", "/transfers?team=50"),
    ("api-football-squads-team42", "/players/squads?team=42"),
]

used = {source: 0 for source in LIMITS}
log = []  # 실행 기록 (키·헤더 값은 남기지 않는다)


class LimitReached(Exception):
    pass


def load_env(path):
    env = {}
    if not path.is_file():
        return env
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip("\"'")
    return env


def fetch(source, url, label, headers, timeout=TIMEOUT_SECONDS):
    """GET 한 번. 상한을 넘기려 하면 LimitReached. (status, body, 응답 헤더) — 실패하면 status None."""
    if used[source] >= LIMITS[source]:
        raise LimitReached(f"{source} 호출 상한 {LIMITS[source]}회")
    used[source] += 1
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, body, resp_headers = r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        status, body, resp_headers = e.code, e.read(), e.headers
    except Exception as e:  # noqa: BLE001 - 메시지에 요청 헤더가 섞이지 않게 예외 종류만 남긴다
        log.append({"source": source, "request": label, "status": None, "error": type(e).__name__})
        print(f"  [{source}] {label} -> 실패 ({type(e).__name__})")
        return None, b"", {}
    entry = {"source": source, "request": label, "status": status, "bytes": len(body)}
    log.append(entry)
    print(f"  [{source}] {label} -> HTTP {status}, {len(body):,} bytes")
    return status, body, resp_headers


def save(name, stamp, body):
    path = OUT / f"{name}-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    log[-1]["file"] = path.name
    print(f"    저장: {path.relative_to(ROOT)}")
    return path


def as_json(body):
    try:
        return json.loads(body)
    except ValueError:
        return None


def fetch_football_data(env, stamp):
    token = env.get("FOOTBALL_DATA_TOKEN")
    if not token:
        print("  [football-data] .env에 FOOTBALL_DATA_TOKEN 없음, 건너뜀")
        return
    label = "/competitions/PL/teams"
    status, body, headers = fetch("football-data", FD_BASE + label, label,
                                  {"User-Agent": PROJECT_UA, "X-Auth-Token": token})
    if status is None:
        return
    save("football-data-pl-teams", stamp, body)
    left = headers.get("X-Requests-Available-Minute")
    if left is not None:
        log[-1]["remainingPerMinute"] = left
    data = as_json(body)
    if isinstance(data, dict) and "teams" in data:
        squads = [len(t.get("squad") or []) for t in data["teams"]]
        season = (data.get("season") or {}).get("startDate")
        print(f"    팀 {len(squads)}개, 선수 {sum(squads)}명 (팀당 {min(squads, default=0)}~{max(squads, default=0)}), "
              f"시즌 시작 {season}")
    else:
        print(f"    팀 목록이 아님: {(data or {}).get('message') if isinstance(data, dict) else '(JSON 아님)'}")


def fetch_api_football(env, stamp):
    key = env.get("APIFOOTBALL_KEY")
    if not key:
        print("  [api-football] .env에 APIFOOTBALL_KEY 없음, 건너뜀")
        return
    headers = {"User-Agent": PROJECT_UA, "x-apisports-key": key}
    for i, (name, path) in enumerate(AF_REQUESTS):
        if i:
            time.sleep(AF_PAUSE_SECONDS)
        status, body, resp_headers = fetch("api-football", AF_BASE + path, path, headers)
        if status is None:
            continue
        save(name, stamp, body)
        remaining = resp_headers.get("x-ratelimit-requests-remaining")
        if remaining is not None:
            log[-1]["remainingToday"] = remaining
        data = as_json(body)
        errors = data.get("errors") if isinstance(data, dict) else None
        if errors:
            # errors는 {"이름": "설명"} 또는 목록. 키 값은 담기지 않는다
            print(f"    errors: {errors}")
            if isinstance(errors, dict) and AF_FATAL_ERRORS & set(errors):
                print("    키·한도 오류라 남은 API-Football 호출은 하지 않는다")
                return
        elif isinstance(data, dict):
            print(f"    results {data.get('results')}, 오늘 남은 호출 {remaining if remaining is not None else '?'}")


def wiki_get(params, label):
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    return fetch("wikipedia", f"{WIKI_API}?{query}", label, {"User-Agent": PROJECT_UA})


def fetch_wikipedia(stamp, title):
    status, body, _ = wiki_get({"action": "parse", "page": title, "prop": "wikitext", "redirects": "1"},
                               f"action=parse page={title}")
    if status is None:
        return
    save("wikipedia-transfers-summer-2026", stamp, body)
    data = as_json(body) or {}
    if "parse" in data:
        parse = data["parse"]
        redirects = parse.get("redirects") or []
        moved = f" (넘겨주기: {redirects[0].get('from')} → {redirects[0].get('to')})" if redirects else ""
        print(f"    페이지 있음: '{parse.get('title')}'{moved}, wikitext {len(parse.get('wikitext') or ''):,}자")
        return
    error = data.get("error") or {}
    if error.get("code") != "missingtitle":
        print(f"    페이지를 읽지 못함: {error.get('code')} {error.get('info')}")
        return
    print(f"    페이지 없음: '{title}'. 제목 검색 1회로 후보를 찾는다")
    time.sleep(WIKI_PAUSE_SECONDS)
    status, body, _ = wiki_get({"action": "query", "list": "search", "srsearch": WIKI_SEARCH, "srnamespace": "0",
                                "srlimit": "10"}, f"list=search srsearch={WIKI_SEARCH}")
    if status is None:
        return
    save("wikipedia-search", stamp, body)
    hits = ((as_json(body) or {}).get("query") or {}).get("search") or []
    for h in hits:
        print(f"    후보: {h.get('title')}")
    if hits:
        print('    맞는 제목이 있으면 --sources wikipedia --wiki-title "제목"으로 다시 받는다')


def fetch_wikidata(stamp):
    for i, (name, article) in enumerate(WIKIDATA_CLUBS):
        if i:
            time.sleep(WIKI_PAUSE_SECONDS)
        query = WIKIDATA_QUERY.replace("ARTICLE", article)
        url = f"{WIKIDATA_SPARQL}?{urllib.parse.urlencode({'query': query, 'format': 'json'})}"
        status, body, _ = fetch("wikidata", url, f"sparql {article.rsplit('/', 1)[-1]}",
                                {"User-Agent": PROJECT_UA, "Accept": "application/sparql-results+json"},
                                timeout=WIKIDATA_TIMEOUT_SECONDS)
        if status is None:
            continue
        save(name, stamp, body)
        data = as_json(body)
        rows = ((data.get("results") or {}).get("bindings")) if isinstance(data, dict) else None
        if rows is None:
            print(f"    SPARQL 결과가 아님 (앞 200자): {body[:200].decode('utf-8', 'replace')}")
            continue
        people = {r["player"]["value"] for r in rows if "player" in r}
        club = next((r["clubLabel"]["value"] for r in rows if "clubLabel" in r), "?")
        print(f"    구단 '{club}', 행 {len(rows):,}, 사람 {len(people)}명")


def main():
    sys.stdout.reconfigure(errors="replace")  # cp949 콘솔에서 악센트 글자로 멈추지 않게
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sources", nargs="+", choices=list(LIMITS), default=list(LIMITS))
    p.add_argument("--env-file", default=str(ROOT / ".env"))
    p.add_argument("--wiki-title", default=WIKI_TITLE)
    a = p.parse_args()
    env = load_env(pathlib.Path(a.env_file))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    print(f"UTC {stamp}, 상한 {', '.join(f'{s} {LIMITS[s]}회' for s in a.sources)}")
    try:
        for source in a.sources:
            print(source)
            if source == "football-data":
                fetch_football_data(env, stamp)
            elif source == "api-football":
                fetch_api_football(env, stamp)
            elif source == "wikipedia":
                fetch_wikipedia(stamp, a.wiki_title)
            elif source == "wikidata":
                fetch_wikidata(stamp)
    except LimitReached as e:
        print(f"  멈춤: {e}")
    finally:
        OUT.mkdir(parents=True, exist_ok=True)
        run_file = OUT / f"_run-{stamp}.json"
        run_file.write_text(json.dumps({"stamp": stamp, "calls": used, "log": log}, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        print(f"호출 수: {', '.join(f'{s} {n}' for s, n in used.items() if n)} (기록 {run_file.relative_to(ROOT)})")


if __name__ == "__main__":
    main()
