"""news 원본(collect-news, 모양은 collect_news/handler.py 맨 위) → news_articles (V1, V10 thumbnail_url).

원본에는 새 기사·이번에 요약을 시도한 기사·팀이 바뀐 기사만 있다. 같은 기사(article_id = sha256(url))가 다시 오면:
    team_ids              원본 값으로 바꾼다 (수집 함수가 이전 원본과 합친 팀이다)
    title_ko, summary_ko  이미 있으면 그대로, 없을 때만 원본 값 (좋은 요약을 나중 원본의 null이 덮지 않게)
    title, summary_src, url, published_at, source  처음 값 그대로 (요약한 제목과 어긋나지 않게)
    thumbnail_url         새 값이 있으면 바꾸고, 원본이 null이면 그대로 (RSS가 사진을 잠깐 빼먹어도 지우지 않게)
    click_count           건드리지 않는다 (V10, POST /api/news/{id}/click만 늘린다)
썸네일 (V10, 11-26): 수집 함수가 고른 주소를 같은 규칙으로 다시 본다(https, MAX_THUMBNAIL_URL자, 매체별 IMAGE_HOSTS,
URL_UNSAFE 문자 없음). 어긋나면 그 사진만 null로 두고 warnings badThumbnail(→ partial). 사진 하나로 기사를 막지 않는다.
끄는 스위치: 환경변수 NEWS_THUMBNAILS=off(app.yaml NewsThumbnails, deploy-app.ps1 -NewsThumbnails off)면 사진을 null로 쓰고,
같은 트랜잭션에서 이미 저장된 사진도 모두 null로 바꾼다(details.thumbnailsCleared). epl_loader의 UPDATE 권한으로 된다.
허용 밖 사진 (11-27): 켜져 있을 때도 적재마다 같은 트랜잭션에서, 그 매체의 IMAGE_HOSTS에 없는 호스트로 저장된 사진을 null로
바꾼다(details.thumbnailsNotAllowed, 있을 때만). 매체 하나를 빼려면 feeds.json imageHosts와 IMAGE_HOSTS에서 빼고
deploy-app.ps1만 하면 다음 뉴스 적재가 그 매체의 저장된 사진을 지운다(runbook 1-d '매체 하나 빼기').
V10 전 DB(열 없음)에서는 뉴스 적재만 실패한다(다른 적재는 V9로 충분해 load_to_rds의 REQUIRED_SCHEMA_VERSION은 9 그대로).
보관 (11-26 결정): 기사는 지우지 않고 계속 둔다. 적재 사용자 epl_loader에는 DELETE 권한이 없다(infra/sql/loader-role.sql,
최소 권한). 11-25에 정한 '30일 지난 기사 지우기'는 11-26 첫 AWS 적재에서 permission denied로 뉴스 적재를 모두 실패시켜
뺐다. 수집은 발행 72시간 안 기사만 내보내므로 30일 넘은 기사를 따로 거르지도 않는다. 화면(/api/news)은 최신순 페이지라
쌓여도 앞 페이지는 같다.
teams에 없는 팀 ID는 빼고 warnings unknownTeam(→ partial). 원본 모양이 다르면 ParseError로 아무것도 쓰지 않는다.
url은 https이고 그 매체의 호스트(HOSTS)이며 따옴표·<>·공백이 없어야 한다(7-1 리뷰 M3, 화면의 '원문 보기' 링크).
수집 실행의 status·problem(run)은 적재 쪽 run_status가 collection_runs에 남긴다(partial이면 'collector run partial: …').
"""

import hashlib
import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, as_utc, counters_of

COLLECTOR = "collect-news"
SOURCE = "news"
SOURCES = ("bbc", "sky", "athletic")  # news_articles.source CHECK (V1)
# 매체별 기사 링크 호스트 (7-1 리뷰 M3). collect_news/feeds.json paths.*.hosts와 같아야 한다(테스트). 적재 zip에는
# feeds.json이 없어 여기 다시 적는다. 수집 함수가 이미 걸렀으므로 다르면 버그·변조라 원본 전체를 멈춘다(ParseError)
HOSTS = {"bbc": ("www.bbc.co.uk", "www.bbc.com"), "sky": ("www.skysports.com",), "athletic": ("www.nytimes.com",)}
# 수집 함수가 %XX로 바꾸는 문자 (collect_news/rss.PATH_SAFE 밖): 화면 링크의 속성을 깨는 따옴표·<>·공백·백틱
URL_UNSAFE = re.compile(r"[\"'<>`\s\\]")
# 매체별 사진 호스트와 주소 상한. collect_news/feeds.json paths.*.imageHosts·rss.MAX_THUMBNAIL_URL과 같아야 한다(테스트).
# 상한은 여기서 관리한다(V10 CHECK 2048자는 안전망)
IMAGE_HOSTS = {"bbc": ("ichef.bbci.co.uk",), "sky": ("e0.365dm.com", "e1.365dm.com", "e2.365dm.com"),
               "athletic": ("static01.nyt.com",)}
MAX_THUMBNAIL_URL = 500


@dataclass(frozen=True)
class NewsRow:
    article_id: str
    source: str
    team_ids: list
    title: str
    title_ko: str | None
    summary_src: str | None
    summary_ko: str | None
    url: str
    published_at: object
    thumbnail_url: str | None = None


def _text(value, what, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise ParseError(f"{what} must be a {'non-empty ' if required else ''}string")
    return value


def parse(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise ParseError("news bundle must have an articles list")
    fetched = as_utc(payload.get("fetchedAt"), "fetchedAt")
    if fetched is None:
        raise ParseError("news bundle has no fetchedAt")
    skipped, warnings = SkipCounter(), SkipCounter()
    rows = [read_article(article, f"articles[{i}]", warnings) for i, article in enumerate(payload["articles"])]
    return Rows(rows, skipped.counts, warnings.counts, collector_run=payload.get("run"))


def read_article(article, what, warnings):
    """원본 기사 하나 → NewsRow. 모양이 틀리면 ParseError(원본 전체를 멈춘다), 값 하나만 빠지면 warnings."""
    if not isinstance(article, dict):
        raise ParseError(f"{what} must be an object")
    url = _text(article.get("url"), f"{what}.url", required=True)
    if not url.startswith("https://"):
        raise ParseError(f"{what}.url must start with https://")
    if article.get("articleId") != hashlib.sha256(url.encode("utf-8")).hexdigest():
        raise ParseError(f"{what}.articleId is not sha256(url)")
    if article.get("source") not in SOURCES:
        raise ParseError(f"{what}.source must be one of {SOURCES}")
    if urlsplit(url).hostname not in HOSTS[article["source"]] or URL_UNSAFE.search(url):
        raise ParseError(f"{what}.url is not a {article['source']} article link")
    published = as_utc(article.get("publishedAt"), f"{what}.publishedAt")
    if published is None:
        raise ParseError(f"{what}.publishedAt is missing")
    team_ids = article.get("teamIds")
    if not isinstance(team_ids, list) or not all(isinstance(t, int) and not isinstance(t, bool) for t in team_ids):
        raise ParseError(f"{what}.teamIds must be a list of integers")
    ai = article.get("ai") if isinstance(article.get("ai"), dict) else {}
    ok = ai.get("status") == "ok"
    return NewsRow(article["articleId"], article["source"], sorted(set(team_ids)),
                   _text(article.get("title"), f"{what}.title", required=True),
                   _ai_text(ai.get("titleKo"), f"{what}.ai.titleKo", warnings) if ok else None,
                   _text(article.get("summarySrc"), f"{what}.summarySrc") or None,
                   _ai_text(ai.get("summaryKo"), f"{what}.ai.summaryKo", warnings) if ok else None,
                   url, published, _thumbnail(article.get("thumbnailUrl"), article["source"], warnings))


def _thumbnail(value, source, warnings):
    """원본의 사진 주소. 없으면(썸네일 전 원본·사진 없음) None, 검사를 못 넘으면 None + badThumbnail."""
    if value is None:
        return None
    if not isinstance(value, str) or not thumbnail_allowed(source, value):
        warnings.add("badThumbnail")
        return None
    return value


def thumbnail_allowed(source, url):
    """collect_news/rss.thumbnail_allowed와 같은 규칙 (적재 zip에는 rss.py가 없어 다시 적는다)."""
    if len(url) > MAX_THUMBNAIL_URL or URL_UNSAFE.search(url) or not url.startswith("https://"):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if parts.username is not None or parts.password is not None or port is not None or "@" in parts.netloc:
        return False
    return parts.hostname in IMAGE_HOSTS.get(source, ())


def thumbnails_on():
    """끄는 스위치 NEWS_THUMBNAILS (on 기본, off). 다른 값은 설정 오류라 적재를 멈춘다."""
    value = os.environ.get("NEWS_THUMBNAILS", "on").strip().lower()
    if value not in ("on", "off"):
        raise ValueError(f"NEWS_THUMBNAILS must be on or off, not {value!r}")
    return value == "on"


def _ai_text(value, what, warnings):
    """AI 한국어 제목·요약. 제어 문자(NUL 등)·짝 없는 서로게이트가 있으면 PostgreSQL text가 받지 않아 원본 적재 전체가
    실패하므로(7-1 리뷰 H1), 그 값만 null로 두고 badAiText 경고(→ partial)를 남긴다. 수집 함수의 검사를 지나온 것이라 드물다."""
    text = _text(value, what)
    if text is not None and any(unicodedata.category(c) in ("Cc", "Cs") for c in text):
        warnings.add("badAiText")
        return None
    return text


# click_count는 쓰지 않는다 (V10, 조회 수는 백엔드 클릭 API만 늘린다)
UPSERT = """
INSERT INTO news_articles (article_id, source, team_ids, title, title_ko, summary_src, summary_ko, url, published_at,
                           thumbnail_url)
VALUES (:article_id, :source, CAST(:team_ids AS integer[]), :title, :title_ko, :summary_src, :summary_ko, :url,
        :published_at, :thumbnail_url)
ON CONFLICT (article_id) DO UPDATE SET
    team_ids = EXCLUDED.team_ids,
    title_ko = COALESCE(news_articles.title_ko, EXCLUDED.title_ko),
    summary_ko = COALESCE(news_articles.summary_ko, EXCLUDED.summary_ko),
    thumbnail_url = COALESCE(EXCLUDED.thumbnail_url, news_articles.thumbnail_url)
"""

# 스위치 off: 이미 저장된 사진을 모두 지운다 (같은 트랜잭션)
CLEAR_THUMBNAILS = """
WITH cleared AS (UPDATE news_articles SET thumbnail_url = NULL WHERE thumbnail_url IS NOT NULL RETURNING 1)
SELECT count(*) FROM cleared
"""

# 켜져 있을 때: 그 매체의 IMAGE_HOSTS 밖 호스트로 저장된 사진을 지운다 (같은 트랜잭션). 저장된 주소는 검사를 통과한
# https 주소(userinfo·포트 없음)라 호스트는 'https://' 뒤 첫 / ? # 앞이다. 호스트를 못 읽는 주소도 지운다
CLEAR_NOT_ALLOWED = """
WITH cleared AS (
    UPDATE news_articles SET thumbnail_url = NULL
    WHERE thumbnail_url IS NOT NULL
      AND NOT coalesce(source || ' ' || lower(substring(thumbnail_url from '^https://([^/?#]+)'))
                       = ANY(CAST(:allowed AS text[])), false)
    RETURNING 1)
SELECT count(*) FROM cleared
"""


def allowed_pairs():
    """CLEAR_NOT_ALLOWED의 '매체 호스트' 목록 (IMAGE_HOSTS에서, 적재할 때마다 읽는다)."""
    return [f"{source} {host}" for source, hosts in IMAGE_HOSTS.items() for host in hosts]


def upsert(con, rows):
    skipped, warnings = counters_of(rows)
    known = {r[0] for r in con.run("SELECT team_id FROM teams")}
    pictures = thumbnails_on()
    summarized = 0
    for row in rows:
        params = asdict(row)
        if not pictures:
            params["thumbnail_url"] = None
        unknown = [t for t in row.team_ids if t not in known]
        if unknown:
            warnings.add("unknownTeam", len(unknown))
            params["team_ids"] = [t for t in row.team_ids if t in known]
        con.run(UPSERT, **params)
        summarized += row.title_ko is not None
    details = {"summarized": summarized}
    if not pictures:
        details["thumbnailsCleared"] = con.run(CLEAR_THUMBNAILS)[0][0]
    else:
        removed = con.run(CLEAR_NOT_ALLOWED, allowed=allowed_pairs())[0][0]
        if removed:
            details["thumbnailsNotAllowed"] = removed
    return LoadResult(len(rows), skipped.counts, warnings.counts, details)
