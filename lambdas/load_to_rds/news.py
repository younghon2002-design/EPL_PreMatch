"""news 원본(collect-news, 모양은 collect_news/handler.py 맨 위) → news_articles (V1, 마이그레이션 없음).

원본에는 새 기사·이번에 요약을 시도한 기사·팀이 바뀐 기사만 있다. 같은 기사(article_id = sha256(url))가 다시 오면:
    team_ids              원본 값으로 바꾼다 (수집 함수가 이전 원본과 합친 팀이다)
    title_ko, summary_ko  이미 있으면 그대로, 없을 때만 원본 값 (좋은 요약을 나중 원본의 null이 덮지 않게)
    title, summary_src, url, published_at, source  처음 값 그대로 (요약한 제목과 어긋나지 않게)
보관 (11-25 결정): 발행 30일이 지난 기사는 넣지 않고(olderThanRetention, 예상된 건너뛰기), 같은 트랜잭션에서
원본의 fetchedAt 기준 30일이 지난 행을 지운다(details.deleted). 기준을 DB 시각이 아니라 원본 시각으로 두어 같은 원본을
다시 적재해도 결과가 같다. 다만 옛 원본을 다시 적재하면 그 원본 기준으로는 30일 안인 옛 기사가 다음 뉴스 적재까지
다시 보이고(그때 지워진다), fetchedAt이 지금보다 1시간 넘게 미래인 원본은 ParseError로 적재하지 않는다(FUTURE_TOLERANCE).
teams에 없는 팀 ID는 빼고 warnings unknownTeam(→ partial). 원본 모양이 다르면 ParseError로 아무것도 쓰지 않는다.
url은 https이고 그 매체의 호스트(HOSTS)이며 따옴표·<>·공백이 없어야 한다(7-1 리뷰 M3, 화면의 '원문 보기' 링크).
수집 실행의 status·problem(run)은 적재 쪽 run_status가 collection_runs에 남긴다(partial이면 'collector run partial: …').
"""

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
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
RETENTION = timedelta(days=30)
# fetchedAt이 지금보다 이만큼 넘게 미래면 적재하지 않는다 (7-1 리뷰 L3: 시계가 틀린 원본이 모든 기사를 지우고 success였다)
FUTURE_TOLERANCE = timedelta(hours=1)
EXPECTED_SKIPS = frozenset({"olderThanRetention"})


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


class NewsRows(Rows):
    """parse 결과. cutoff: 이 시각보다 먼저 발행된 행을 지운다 (원본 fetchedAt - RETENTION)."""

    def __init__(self, rows, skipped, collector_run, cutoff, warnings=None):
        super().__init__(rows, skipped, warnings, collector_run=collector_run)
        self.cutoff = cutoff


def utc_now():
    """적재 쪽 지금 (테스트가 바꾼다)."""
    return datetime.now(timezone.utc)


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
    if fetched > utc_now() + FUTURE_TOLERANCE:
        raise ParseError(f"news bundle fetchedAt {fetched.isoformat()} is more than 1 hour in the future "
                         f"(its 30-day deletion would remove newer articles)")
    cutoff = fetched - RETENTION
    rows, skipped, warnings = [], SkipCounter(), SkipCounter()
    for i, article in enumerate(payload["articles"]):
        what = f"articles[{i}]"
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
        if published < cutoff:
            skipped.add("olderThanRetention")
            continue
        ai = article.get("ai") if isinstance(article.get("ai"), dict) else {}
        ok = ai.get("status") == "ok"
        rows.append(NewsRow(article["articleId"], article["source"], sorted(set(team_ids)),
                            _text(article.get("title"), f"{what}.title", required=True),
                            _ai_text(ai.get("titleKo"), f"{what}.ai.titleKo", warnings) if ok else None,
                            _text(article.get("summarySrc"), f"{what}.summarySrc") or None,
                            _ai_text(ai.get("summaryKo"), f"{what}.ai.summaryKo", warnings) if ok else None,
                            url, published))
    return NewsRows(rows, skipped.counts, payload.get("run"), cutoff, warnings.counts)


def _ai_text(value, what, warnings):
    """AI 한국어 제목·요약. 제어 문자(NUL 등)·짝 없는 서로게이트가 있으면 PostgreSQL text가 받지 않아 원본 적재 전체가
    실패하므로(7-1 리뷰 H1), 그 값만 null로 두고 badAiText 경고(→ partial)를 남긴다. 수집 함수의 검사를 지나온 것이라 드물다."""
    text = _text(value, what)
    if text is not None and any(unicodedata.category(c) in ("Cc", "Cs") for c in text):
        warnings.add("badAiText")
        return None
    return text


UPSERT = """
INSERT INTO news_articles (article_id, source, team_ids, title, title_ko, summary_src, summary_ko, url, published_at)
VALUES (:article_id, :source, CAST(:team_ids AS integer[]), :title, :title_ko, :summary_src, :summary_ko, :url,
        :published_at)
ON CONFLICT (article_id) DO UPDATE SET
    team_ids = EXCLUDED.team_ids,
    title_ko = COALESCE(news_articles.title_ko, EXCLUDED.title_ko),
    summary_ko = COALESCE(news_articles.summary_ko, EXCLUDED.summary_ko)
"""

DELETE_OLD = """
WITH gone AS (DELETE FROM news_articles WHERE published_at < :cutoff RETURNING 1)
SELECT count(*) FROM gone
"""


def upsert(con, rows):
    skipped, warnings = counters_of(rows)
    known = {r[0] for r in con.run("SELECT team_id FROM teams")}
    summarized = 0
    for row in rows:
        params = asdict(row)
        unknown = [t for t in row.team_ids if t not in known]
        if unknown:
            warnings.add("unknownTeam", len(unknown))
            params["team_ids"] = [t for t in row.team_ids if t in known]
        con.run(UPSERT, **params)
        summarized += row.title_ko is not None
    deleted = con.run(DELETE_OLD, cutoff=rows.cutoff)[0][0]
    return LoadResult(len(rows), skipped.counts, warnings.counts, {"summarized": summarized, "deleted": deleted})
