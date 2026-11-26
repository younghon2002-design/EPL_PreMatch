"""collect-news RSS: 피드 표 읽기, RSS 파싱, 기사 주소 정규화, 팀 태깅 (순수 함수, 네트워크 없음).

피드 표는 같은 폴더의 feeds.json 하나다(PLAN 7절, 7-1 intent): 팀마다 BBC·Sky·Athletic 구단 피드와 팀 이름·별칭·한국어 표기,
공통 피드(BBC 프리미어리그·Sky 11661), 매체별로 빼는 경로(라이브 블로그·영상).
쓰는 것은 제목·링크·요약문(description)·발행 시각과 사진 주소 하나(썸네일, 11-26)다. 본문은 읽지 않고 사진 파일도 받지 않는다.

썸네일 (11-26 영훈 결정): item 안(media:group 안도)의 후보 셋 가운데 주소 검사를 통과한 것 하나를 고른다(select_thumbnail).
    후보   media:thumbnail · media:content(medium="image" 또는 type image/*) · enclosure(type image/*). video·audio는 뺀다
    검사   https만, MAX_THUMBNAIL_URL자 이하, userinfo·포트 없음, 따옴표·<>·공백·백틱·백슬래시 없음, 호스트는 매체별
           feeds.json paths.*.imageHosts와 정확히 같아야 한다(밖이면 버린다). 쿼리는 그대로 둔다(Sky 캐시 번호)
    고르기 가로 폭(width)이 THUMBNAIL_WIDTH(640)에 가장 가까운 것(폭을 모르면 뒤로) → media:content → enclosure →
           media:thumbnail → 문서 순서. 카드 크기에 맞추되 BBC 240px 하나뿐이면 그것을 쓴다
    없으면 None. DB의 CHECK(V10, 2048자)는 안전망이고 실제 상한은 여기와 load_to_rds/news.py가 관리한다

기사 키(article_id)는 정규화한 주소의 SHA-256(64자 hex, news_articles.article_id)이고, 저장하는 url도 정규화한 주소라
article_id = sha256(url)이 유지된다. 정규화: https, 호스트 소문자, 쿼리·조각·userinfo·포트 제거(BBC ?at_medium=RSS…),
경로의 따옴표·<>·공백은 %XX(PATH_SAFE), 그리고 매체별 호스트(feeds.json paths.*.hosts)가 아니면 기사에서 뺀다(7-1 리뷰 M3),
Sky /football/news/{구역}/{번호}/{slug}에서 구역 번호를 뺀 /football/news/{번호}/{slug}(같은 기사가 피드마다 구역 번호만
달라서, 11-03 샘플. 11-25 확인: 구역을 바꾼 주소는 301이고 Location이 구역 없는 이 형태다).

팀 태깅 (11-25 결정, 계획 1절 (A)):
    구단 피드에 나온 기사 = 그 팀 (여러 구단 피드에 나오면 모두)
    공통 피드에 나온 기사 = 제목+요약문에 나온 팀 이름·별칭 (대소문자 구분, 단어 경계. 여자 팀 구간
                            '<별칭> (구단 이름 단어 0~3개) Women|WFC|Ladies'(women_pattern)는 먼저 지우고 찾는다(7-1 리뷰 M10: 예전에는
                            'Newcastle United Women'에서 정규식이 되돌아가 'Newcastle'로 맞췄다).
                            United·City·Manchester 단독, Forest·Palace처럼 다른 뜻으로도 흔한 단어는 별칭에 넣지 않는다)
    합쳐서 LEAGUE_WIDE_TEAMS팀 이상이면 리그 전체 기사 [] (Athletic 구단 피드 20곳에 다 나오는 순위 기사 등), 없어도 []
"""

import hashlib
import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree
from xml.parsers import expat

FEEDS_FILE = Path(__file__).with_name("feeds.json")
SOURCES = ("bbc", "sky", "athletic")  # news_articles.source CHECK (V1)
USER_AGENT = "EPL-PreMatch-student-project"  # 다른 수집 함수(common/fpl.py)와 같은 값
MAX_FEED_BYTES = 3_000_000  # 11-03 가장 큰 피드(Athletic 구단 200건)가 약 160KB
MAX_TITLE = 300
MAX_SUMMARY_SRC = 1000
MAX_REASON = 120  # FeedError 문장에 넣는 예외 문장 길이
MEDIA = "{http://search.yahoo.com/mrss/}"  # media:thumbnail·media:content 네임스페이스
# 썸네일 주소의 실제 상한 (V10 CHECK 2048자는 안전망). 피드 확인(check_news_feeds.py feeds --images) 뒤 여기와
# load_to_rds/news.MAX_THUMBNAIL_URL만 바꾼다(같아야 한다, 테스트)
MAX_THUMBNAIL_URL = 500
THUMBNAIL_WIDTH = 640
MAX_WIDTH_DIGITS = 5  # width 속성은 ASCII 숫자 5자리까지만 폭으로 읽는다(그 밖은 폭을 모르는 후보, 11-27 리뷰 N1)
IMAGE_KINDS = ("content", "enclosure", "thumbnail")  # 폭이 같을 때 이 순서
IMAGE_UNSAFE = re.compile(r"[\"'<>`\s\\]")  # 화면 img 속성을 깨는 문자 (news.URL_UNSAFE와 같다)
WINDOW = timedelta(hours=72)  # 발행 72시간 안 기사만 다룬다 (첫 실행에 Athletic 200건×20을 다 요약하지 않게)
FUTURE_TOLERANCE = timedelta(hours=1)
LEAGUE_WIDE_TEAMS = 5
SKY_NEWS_PATH = re.compile(r"^/football/news/\d+/(\d+)/(.*)$")  # 구역 번호가 있는 Sky 기사 경로
HOST = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")  # feeds.json paths.*.hosts
# 경로에서 그대로 두는 문자 (RFC 3986 pchar와 '/'·이미 인코딩된 '%'). 따옴표·<>·공백·백틱 등은 %XX로 바꾼다
PATH_SAFE = "/%:@!$&()*+,;=-._~"
# 별칭 바로 뒤에 오면 그 팀이 아니다 (여자 팀)
NOT_THE_CLUB_AFTER = r"(?!\s+(?:Women|WFC|Ladies)\b)"
# 별칭과 Women 사이에 올 수 있는 구단 이름 단어 (women_pattern)
CLUB_WORDS = r"(?:United|City|Hotspur|Town|Albion|Hove|&|A?FC)"


class FeedError(Exception):
    """피드 하나를 쓸 수 없다 (크기 초과·DOCTYPE·XML 아님·RSS 아님). 그 피드만 실패로 남긴다."""


@dataclass(frozen=True)
class Feed:
    id: str                # "bbc-pl", "sky-57"
    source: str            # bbc | sky | athletic
    url: str
    team_id: int | None    # 구단 피드면 그 팀, 공통 피드면 None


@dataclass(frozen=True)
class Team:
    team_id: int
    name: str
    name_ko: str
    aliases: tuple
    pattern: re.Pattern


@dataclass(frozen=True)
class FeedTable:
    feeds: tuple           # Feed, 공통 피드 먼저
    teams: tuple           # Team, feeds.json 순서
    paths: dict            # source → {"keep": [접두어], "skip": [접두어]}

    @property
    def common_ids(self):
        return frozenset(f.id for f in self.feeds if f.team_id is None)


@dataclass(frozen=True)
class Image:
    """RSS item의 사진 후보 하나 (검사 전)."""
    url: str
    kind: str                  # thumbnail | content | enclosure
    width: int | None


@dataclass(frozen=True)
class Item:
    """RSS item 하나에서 쓰는 것."""
    title: str
    link: str
    description: str           # HTML을 벗긴 요약문, 없으면 ""
    published: datetime | None
    images: tuple = ()         # Image, 문서 순서 (검사 전)


@dataclass(frozen=True)
class Parsed:
    title: str                 # 채널 제목
    description: str           # 채널 설명 (Sky 구단 번호 탐색에 쓴다: "Arsenal News" 등)
    items: tuple


@dataclass(frozen=True)
class Article:
    """정리한 기사 하나 (여러 피드에서 합친 것)."""
    article_id: str
    url: str
    source: str
    title: str
    summary_src: str           # "" = 요약문 없음
    published: datetime
    feed_team_ids: frozenset   # 이 기사가 나온 구단 피드의 팀
    alias_team_ids: frozenset  # 공통 피드에서 이름·별칭으로 찾은 팀
    feed_ids: frozenset        # 이 기사가 나온 피드
    thumbnail_url: str | None = None  # 검사를 통과한 사진 주소 하나 (select_thumbnail)

    @property
    def team_ids(self):
        return final_team_ids(self.feed_team_ids, self.alias_team_ids)


# 피드 표

def load_table(path=FEEDS_FILE):
    """feeds.json → FeedTable. 표가 잘못되면 ValueError (설정 오류라 수집 함수는 호출 전에 멈춘다)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    feeds, teams, seen_ids, seen_teams = [], [], set(), set()

    def add(feed_id, source, url, team_id):
        if source not in SOURCES:
            raise ValueError(f"feed {feed_id}: unknown source {source!r}")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError(f"feed {feed_id}: url must start with https://")
        if feed_id in seen_ids:
            raise ValueError(f"duplicate feed id {feed_id}")
        seen_ids.add(feed_id)
        feeds.append(Feed(feed_id, source, url, team_id))

    for entry in data["common"]:
        add(entry["id"], entry["source"], entry["url"], None)
    for entry in data["teams"]:
        team_id = entry["teamId"]
        if not isinstance(team_id, int) or team_id in seen_teams:
            raise ValueError(f"bad or duplicate teamId {team_id!r}")
        seen_teams.add(team_id)
        aliases = tuple(entry["aliases"])
        if not aliases or not all(isinstance(a, str) and a.strip() == a and a for a in aliases):
            raise ValueError(f"team {team_id}: aliases must be non-empty strings")
        teams.append(Team(team_id, entry["name"], entry["nameKo"], aliases, alias_pattern(aliases)))
        for source in SOURCES:
            url = entry["feeds"].get(source)
            if url is not None:  # null = 아직 주소를 모름 (확인 스크립트로 채운다)
                add(f"{source}-{team_id}", source, url, team_id)
    paths = {}
    for s in SOURCES:
        rule = data["paths"].get(s, {})
        hosts = rule.get("hosts")
        if (not isinstance(hosts, list) or not hosts
                or not all(isinstance(h, str) and HOST.match(h) for h in hosts)):
            raise ValueError(f"paths.{s}.hosts must be a non-empty list of lower-case host names")
        image_hosts = rule.get("imageHosts", [])
        if not isinstance(image_hosts, list) or not all(isinstance(h, str) and HOST.match(h) for h in image_hosts):
            raise ValueError(f"paths.{s}.imageHosts must be a list of lower-case host names")
        paths[s] = {"hosts": list(hosts), "keep": list(rule.get("keep", [])), "skip": list(rule.get("skip", [])),
                    "imageHosts": list(image_hosts)}
    return FeedTable(tuple(feeds), tuple(teams), paths)


@lru_cache(maxsize=8)
def women_pattern(teams):
    """여자 팀 구간: 어느 팀의 별칭 + 구단 이름 단어 0~3개(CLUB_WORDS) + Women·WFC·Ladies.
    'Newcastle United Women', 'Chelsea FC Women', 'Brighton & Hove Albion Women'. teams_in은 이 구간을 지운 글에서 찾는다."""
    aliases = sorted({a for t in teams for a in t.aliases}, key=len, reverse=True)
    alternatives = "|".join(re.escape(a) for a in aliases)
    return re.compile(rf"(?<![A-Za-z])(?:{alternatives})(?:\s+{CLUB_WORDS}){{0,3}}\s+(?:Women|WFC|Ladies)(?![A-Za-z])")


def alias_pattern(aliases):
    """별칭 중 하나가 단어로 나오면 맞는 정규식 (대소문자 구분, 긴 별칭 먼저)."""
    alternatives = "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z])(?:{alternatives})(?![A-Za-z]){NOT_THE_CLUB_AFTER}")


# RSS 파싱

class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean_text(value, limit):
    """HTML 태그를 벗기고 엔티티를 풀고 공백을 하나로 (Sky 요약문의 <em> 등)."""
    parser = _Text()
    parser.feed(value or "")
    parser.close()
    return " ".join("".join(parser.parts).split())[:limit]


def parse_date(value):
    """RFC 822 발행 시각 → UTC. 없거나 형식이 다르거나 UTC로 옮길 수 없으면(9999-12-31 -0100 같은 범위 밖) None."""
    if not value or not value.strip():
        return None
    try:
        at = parsedate_to_datetime(value.strip())
        if at is None:
            return None
        return (at if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def _reason(error):
    """FeedError 문장에 넣는 예외 설명 (종류 + 앞부분, 피드가 보낸 글자라 짧게)."""
    return f"{type(error).__name__}: {str(error)[:MAX_REASON]}"


def reject_declarations(body):
    """DOCTYPE·ENTITY 선언이 있으면 FeedError. expat가 선언을 읽는 순간 처리기가 멈추므로 엔티티를 펼치기 전이고,
    expat가 문서 인코딩(UTF-16 등)을 풀고 본 것이라 바이트 정규식과 달리 인코딩으로 우회되지 않는다(7-1 리뷰 M1).
    CDATA·주석 안의 '<!ENTITY' 글자는 선언이 아니라 걸리지 않는다."""
    parser = expat.ParserCreate()

    def reject(*_):
        raise FeedError("feed has a DOCTYPE or ENTITY declaration")

    parser.StartDoctypeDeclHandler = reject
    # 엔티티 선언은 DOCTYPE 안에만 올 수 있어 위 처리기가 먼저 멈춘다. 아래 둘은 그 가정이 깨질 때를 위한 덧막이다
    parser.EntityDeclHandler = reject
    parser.UnparsedEntityDeclHandler = reject
    parser.Parse(body, True)


def parse_feed(body):
    """RSS 2.0 바이트 → Parsed. 쓸 수 없는 피드는 FeedError (그 피드만 실패, 실행은 계속).
    먼저 expat로 한 번 읽어 DOCTYPE·ENTITY가 있으면 멈춘다(reject_declarations, 엔티티 확장 공격을 막는다).
    선언한 인코딩을 읽을 수 없거나(EUC-KR 같은 멀티바이트·모르는 이름) 항목을 읽다 어떤 예외가 나도 FeedError다."""
    if len(body) > MAX_FEED_BYTES:
        raise FeedError(f"feed too large: {len(body)} bytes (max {MAX_FEED_BYTES})")
    try:
        reject_declarations(body)
        root = ElementTree.fromstring(body)
    except (ElementTree.ParseError, expat.ExpatError) as e:
        raise FeedError(f"feed is not XML: {e}") from None
    except (ValueError, LookupError) as e:  # pyexpat: multi-byte encodings are not supported / unknown encoding
        raise FeedError(f"feed encoding is not readable: {_reason(e)}") from None
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise FeedError(f"not an RSS 2.0 feed (root {root.tag!r})")
    try:
        items = tuple(read_item(node) for node in channel.findall("item"))
        return Parsed(clean_text(channel.findtext("title"), MAX_TITLE),
                      clean_text(channel.findtext("description"), MAX_TITLE), items)
    except Exception as e:  # noqa: BLE001 - 피드 내용이 어떤 예외를 내도 그 피드만 실패로 남긴다 (피드는 서로 독립)
        raise FeedError(f"feed items are not readable: {_reason(e)}") from None


def read_item(node):
    """RSS <item> 하나 → Item (제목·요약문은 HTML을 벗기고 길이를 자른다)."""
    return Item(clean_text(node.findtext("title"), MAX_TITLE), (node.findtext("link") or "").strip(),
                clean_text(node.findtext("description"), MAX_SUMMARY_SRC), parse_date(node.findtext("pubDate")),
                image_candidates(node))


def image_candidates(node):
    """item 안의 사진 후보 (media:group 안 포함, 문서 순서). 모양만 보고 주소 검사는 select_thumbnail이 한다.
    후보 하나를 읽다 예외가 나면 그 후보만 버린다(사진 하나로 피드 전체를 실패로 만들지 않게)."""
    found = []
    for el in node.iter():
        try:
            image = image_of(el)
        except Exception:  # noqa: BLE001 - 이상한 후보 하나는 버리고 다음 후보를 본다
            continue
        if image is not None:
            found.append(image)
    return tuple(found)


def image_of(el):
    """item 안의 요소 하나 → Image, 사진 후보가 아니면 None. width는 ASCII 숫자 MAX_WIDTH_DIGITS자리까지만 읽는다:
    str.isdigit()은 '²' 같은 글자도 숫자로 보는데 int()는 그것을 못 읽고, 아주 긴 숫자는 int()가 거절한다."""
    image_type = (el.get("type") or "").strip().lower().startswith("image/")
    if el.tag == MEDIA + "thumbnail":
        kind = "thumbnail"
    elif el.tag == MEDIA + "content" and (el.get("medium") == "image" or image_type):
        kind = "content"
    elif el.tag == "enclosure" and image_type:
        kind = "enclosure"
    else:
        return None
    url = (el.get("url") or "").strip()
    if not url:
        return None
    width = (el.get("width") or "").strip()
    readable = width.isascii() and width.isdecimal() and len(width) <= MAX_WIDTH_DIGITS
    return Image(url, kind, int(width) if readable else None)


def thumbnail_allowed(source, url, paths):
    """썸네일 주소 검사 (모양은 이 모듈 맨 위 '썸네일')."""
    if len(url) > MAX_THUMBNAIL_URL or IMAGE_UNSAFE.search(url) or not url.startswith("https://"):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if parts.username is not None or parts.password is not None or port is not None or "@" in parts.netloc:
        return False
    return parts.hostname in (paths.get(source) or {}).get("imageHosts", ())


def select_thumbnail(source, images, paths):
    """검사를 통과한 후보 가운데 하나의 주소, 없으면 None (고르는 규칙은 이 모듈 맨 위)."""
    allowed = [(i, image) for i, image in enumerate(images) if thumbnail_allowed(source, image.url, paths)]
    if not allowed:
        return None

    def key(pair):
        i, image = pair
        far = abs(image.width - THUMBNAIL_WIDTH) if image.width is not None else 0
        return image.width is None, far, IMAGE_KINDS.index(image.kind), i

    return min(allowed, key=key)[1].url


# 주소

def normalize_url(link):
    """기사 주소를 정규화한다 (모양은 이 모듈 맨 위). http(s)가 아니거나 호스트가 없으면 None.
    경로의 따옴표·<>·공백 같은 문자는 %XX로 바꾼다(PATH_SAFE, 화면의 '원문 보기' 링크에 그대로 나가지 않게)."""
    try:
        parts = urlsplit((link or "").strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    path = quote(parts.path or "/", safe=PATH_SAFE)
    if host == "skysports.com" or host.endswith(".skysports.com"):
        match = SKY_NEWS_PATH.match(path)
        if match:
            path = f"/football/news/{match.group(1)}/{match.group(2)}"
    return urlunsplit(("https", host, path, "", ""))


def article_id(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def host_allowed(source, url, paths):
    """그 매체의 호스트인가 (feeds.json paths.*.hosts, 정확히 같은 이름만. 7-1 리뷰 M3).
    정규화한 주소의 호스트라 userinfo(user@)·포트·백슬래시로 다른 호스트를 가리키는 주소도 여기서 걸린다."""
    return urlsplit(url).hostname in (paths.get(source) or {}).get("hosts", ())


def path_allowed(source, url, paths):
    """매체별로 쓰는 경로인가 (Sky는 /football/news/만, Athletic은 /athletic/만, BBC·Athletic은 라이브·영상을 뺀다)."""
    path = urlsplit(url).path
    rule = paths.get(source) or {}
    if rule.get("keep") and not any(path.startswith(p) for p in rule["keep"]):
        return False
    return not any(path.startswith(p) for p in rule.get("skip") or [])


# 팀

def teams_in(text, teams):
    """제목·요약문에 이름·별칭이 나온 팀 ID (여자 팀 구간은 먼저 지운다, women_pattern)."""
    teams = tuple(teams)
    text = women_pattern(teams).sub(" ", text or "") if teams else ""
    return frozenset(t.team_id for t in teams if t.pattern.search(text))


def final_team_ids(feed_team_ids, alias_team_ids):
    """news_articles.team_ids: 합친 팀, LEAGUE_WIDE_TEAMS팀 이상이면 리그 전체 기사 []."""
    ids = set(feed_team_ids) | set(alias_team_ids)
    return [] if len(ids) >= LEAGUE_WIDE_TEAMS else sorted(ids)


# 기사

def articles_of(feed, parsed, table, now, window=WINDOW):
    """피드 하나의 기사 [Article]와 뺀 항목 수 {이유: 건수}.
    이유: noTitle·noLink·badUrl·badHost(그 매체 호스트가 아님)·skippedPath(라이브·영상 등)·noDate·future(1시간 넘게
    미래)·old(window 밖)."""
    articles, skipped = {}, {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    for item in parsed.items:
        if not item.title:
            skip("noTitle")
            continue
        if not item.link:
            skip("noLink")
            continue
        url = normalize_url(item.link)
        if url is None:
            skip("badUrl")
            continue
        if not host_allowed(feed.source, url, table.paths):
            skip("badHost")
            continue
        if not path_allowed(feed.source, url, table.paths):
            skip("skippedPath")
            continue
        if item.published is None:
            skip("noDate")
            continue
        if item.published > now + FUTURE_TOLERANCE:
            skip("future")
            continue
        if item.published < now - window:
            skip("old")
            continue
        alias_ids = frozenset() if feed.team_id is not None else teams_in(f"{item.title} {item.description}",
                                                                          table.teams)
        article = Article(article_id(url), url, feed.source, item.title, item.description, item.published,
                          frozenset() if feed.team_id is None else frozenset({feed.team_id}), alias_ids,
                          frozenset({feed.id}), select_thumbnail(feed.source, item.images, table.paths))
        articles[article.article_id] = merge(articles.get(article.article_id), article)
    return list(articles.values()), skipped


def merge(before, article):
    """같은 기사(같은 article_id)를 합친다: 팀·피드는 합집합, 요약문·사진은 있는 쪽(먼저 본 것), 제목·발행 시각은 먼저 본 것."""
    if before is None:
        return article
    return replace(before, summary_src=before.summary_src or article.summary_src,
                   thumbnail_url=before.thumbnail_url or article.thumbnail_url,
                   feed_team_ids=before.feed_team_ids | article.feed_team_ids,
                   alias_team_ids=before.alias_team_ids | article.alias_team_ids,
                   feed_ids=before.feed_ids | article.feed_ids)


def merge_all(groups):
    """여러 피드의 [Article] 목록들 → {article_id: Article} (피드 순서대로 합친다)."""
    merged = {}
    for articles in groups:
        for article in articles:
            merged[article.article_id] = merge(merged.get(article.article_id), article)
    return merged
