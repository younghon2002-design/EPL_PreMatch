"""collect-news: BBC·Sky·Athletic RSS → 새 기사만 → Gemini 한국어 제목·요약 → S3 원본 news (VPC 밖, DB 접근 없음).

PLAN 7절·9절, docs/intent/stage-7-1-news.md. 피드 표는 feeds.json(rss.py), 요약은 summarize.py. DB에는 load-to-rds가 넣는다.

흐름:
  1. 이번 실행의 원본 자리를 잡는다(같은 분의 두 번째 실행은 외부 호출 전에 멈춘다)
  2. 상태: 최근 STATE_HOURS시간의 자기 원본(news)을 읽어 기사별로 접는다(본 적 있음, 요약 성공, 실패 횟수, 팀),
     최근 24시간에 보낸 Gemini 요청 수, 피드별 연속 실패 횟수. 원본을 읽다 저장소 오류가 나면 예외로 끝난다
     (빈 상태로 이미 요약한 기사를 다시 요약해 한도를 쓰지 않게). 깨진 원본·모양이 틀린 항목은 그것만 건너뛰고
     (run.stateSkipped, WARNING 한 줄), 요청 수를 읽을 수 없는 원본은 한 실행 상한만큼 보냈다고 센다(read_state)
  3. 피드를 차례로 받는다(호출 사이 FEED_INTERVAL_SECONDS, 본문 크기·읽기 시간 상한은 FEED_TOTAL_SECONDS 위 설명).
     피드 하나가 실패하면(HTTP 오류·연결·크기 초과·읽기 시간 초과·XML 아님·
     DOCTYPE·읽을 수 없는 인코딩·항목을 읽다 난 예외, rss.parse_feed가 모두 FeedError로) 그 피드만 run.failed에 남기고
     다음 피드로 간다
  4. 기사 정리(rss.py): 발행 72시간 안, 같은 기사(정규화 주소)는 합치고, 팀을 태깅한다. 구단 피드 팀·별칭 팀은
     이전 원본과 합친다(다른 구단 피드에 나중에 나와도)
  5. 요약 후보: 이번 피드에 있고, 요약에 성공한 적 없고, 실패가 ATTEMPT_LIMIT번 미만인 기사, 최신 발행 순.
     요청 1번에 기사 NEWS_AI_BATCH_SIZE건. 한 실행 요청 수 = min(NEWS_AI_MAX_REQUESTS, NEWS_AI_DAILY_REQUESTS - 최근 24시간
     요청 수), 요청 사이 NEWS_AI_INTERVAL_SECONDS. 하루 요청 수는 성공·실패와 관계없이 보낸 요청(다시 보낸 것 포함)이다
     (11-25 확인: 실패한 요청도 AI Studio 사용량으로 잡힌다). 하루 한도가 태평양 시간 자정에 초기화돼도 '최근 24시간'은
     그보다 넉넉하게 센다
  6. 원본에는 새 기사, 이번에 요약을 시도한 기사, 팀이 바뀐 기사, 사진 주소가 새로 생기거나 바뀐 기사(11-26)만 넣는다.
     같은 기사를 다시 받으면 넣지 않는다. 사진이 없어진 것(null)은 '바뀜'으로 치지 않는다(적재가 옛 주소를 지키고,
     RSS가 사진을 잠깐 빼먹을 때 깜빡이지 않게). 그래서 썸네일 배포 뒤 첫 실행은 72시간 안의 사진 있는 기사를 한 번씩
     다시 내보낸다(요약 후보 조건은 그대로라 Gemini 요청은 늘지 않는다)
     넣을 기사가 없어도 원본은 남긴다(실행 기록이 collection_runs에 생기게). Gemini에 요청을 보낸 뒤 예상 밖 예외가 나면
     보낸 요청 수만 담은 최소 원본(status failed, 기사 없음)을 남기고 예외를 다시 던진다(save_request_count, 7-1 리뷰 M9)

요약 다시 시도 (11-25 결정, 같은 날 7-1 리뷰 M7로 바꿈: 묶음 전체의 실패는 기사 탓으로 세지 않는다):
  미룸       우리 한 실행 상한(requestLimit), 하루 예산(dailyBudget), 429(rateLimited, 분당이고 retryDelay가 60초 안이면 한 번
             기다려 다시), 503 과부하(overloaded), 그 밖의 5xx·408·연결·시간 초과(serverError, 간격 뒤 한 번 다시 보낸 뒤),
             요약 끔(off): 시도로 세지 않고, 72시간 안이면 다음 실행에서 이어서
  하나씩     안전 필터에 막힌 묶음(blocked)·같은 기사 번호가 두 번 나온 묶음(repeatedId, 인젝션일 수 있다): 시도로 세지
             않고 원본에 deferred로 남겨 다음 실행에서 한 건씩 보낸다(죄 없는 기사가 벌받지 않게). 한 건만 보낸 요청이
             그렇게 끝나면 그 기사만 실패
  실패       응답 형식(후보 없음·JSON 아님·배열 아님·본문 상한 초과, 간격 뒤 한 번 다시 보낸 뒤), 기사별 출력 검사 실패:
             시도 +1. ATTEMPT_LIMIT번이면 포기(영어 제목만 보인다)
  멈춤       묶음 FAILED_BATCHES_STOP개가 잇따라 통째로 실패하거나 서버 오류로 미뤄지면 남은 요약을 멈춘다(callFailed)
  설정 오류  키 없음·공백 섞인 키(missingKey), 키 오류(auth: 401·403·400 API_KEY_INVALID), 모델 없음·종료(model: 404),
             그 밖의 400·4xx와 보내기 전에 거절된 요청(badRequest): 요약을 멈추고 남은 기사는 미룸, ERROR 한 줄(알람)

status (11-25 결정, 피드는 서로 독립):
  failed   성공한 피드 0개 / 공통 피드(BBC PL·Sky 11661)가 받은 것 모두 실패 / 시간 부족(피드·요약) → ERROR 한 줄
  partial  피드 일부 실패 / 429·503·서버 오류로 미룸·차단 묶음·AI 실패·설정 오류로 요약 못 한 기사 → WARNING 한 줄
           (설정 오류는 ERROR)
  success  그 밖. 우리 상한·하루 예산·요약 끔으로 미룬 것만 있어도 success(다음 실행이 이어서)
  run.problem: partial·failed의 한 줄. 실패한 피드와 연속 실패 횟수(예: sky-57 (6 runs), 11-25 결정: 피드 일부 실패는
  알람이 없으므로 오래 죽은 피드가 error에 드러나게), 요약을 멈춘 이유, 실패 건수.
  연속 실패: 최근 STATE_HOURS시간 원본에서 그 피드가 잇따라 실패한 실행 수 + 이번. 그 피드를 받은 실행에서 되면 0부터.
  그 피드를 부르지 않은 실행(event feeds)은 세지도 끊지도 않는다
  load-to-rds가 collection_runs.error에 쓴다(partial은 'collector run partial: …')

원본 묶음 news (raw/news/{날짜}/{HHmm}.json):
    {"fetchedAt": ISO, "windowHours": 72,
     "feeds": {"<피드 id>": {"status": 200, "items": n, "kept": n, "bytes": n, "sha256": "..."}
                          | {"status": 404 | "network" | 200, "error": "..."}},
     "itemsSkipped": {이유: 건수},                             72시간 밖·라이브·영상 등 (rss.articles_of)
     "articles": [{"articleId", "url", "source", "title", "summarySrc", "publishedAt", "feedIds", "feedTeamIds",
                   "aliasTeamIds", "teamIds", "thumbnailUrl" (사진 주소 또는 null, rss.select_thumbnail),
                   "ai": {"status": "ok", "titleKo", "summaryKo", "reason", "model"}
                       | {"status": "failed" | "deferred", "reason"} | null(이번에 시도하지 않음)}],
                  deferred의 reason이 blocked·repeatedId면 이미 본 기사여도 넣는다(다음 실행이 한 건씩 보내게)
     "run": {"collector": "collect-news", "status": "success" | "partial" | "failed", "calls": 피드 호출 수,
             "failed": [{"feed", "error", "at", "runs": 연속 실패 횟수}], "failedDates": [], "stoppedBy": null,
             "skipped": {"overTime": [피드 id]}, "problem": 한 줄 | 없음, "stateSkipped": {"raws", "items"} | 없음,
             "ai": {"model", "requests": 보낸 요청 수, "batchSize", "candidates", "summarized", "titleOnly", "failed",
                    "deferred", "serverDeferred", "isolated", "gaveUp", "stoppedBy", "error", "used24h", "dailyLimit",
                    "maxRequests"}}}
             serverDeferred·isolated: deferred 가운데 서버 오류로 미룬 기사·한 건씩 보내려고 미룬 기사

event:
    {}                          기본: feeds.json의 피드 전부, 요약 함
    {"summarize": false}        기사만 받고 요약하지 않는다 (미룸 'off', status에 영향 없음)
    {"feeds": ["bbc-pl"]}       그 피드만 (확인용)
    {"aiMaxRequests": 3}        이번 실행의 요청 상한 (0..NEWS_AI_MAX_REQUESTS)
"""

import hashlib
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from collect_news import rss, summarize
from common import config, http, storage
from common.config import ConfigError
from common.deadline import Deadline

COLLECTOR = "collect-news"
SOURCE = "news"
FEED_INTERVAL_SECONDS = 1.0
# 피드 1개: 소켓 연결·읽기 한 번 10초, 본문 읽기 전체 20초, 본문 rss.MAX_FEED_BYTES까지 (7-1 리뷰 M2, common/http 맨 위).
# 크게 보아 전체 20초 + 읽기 한 번 10초 = 30초 안이라 Deadline이 보는 호출 1회 최악(http.DEFAULT_TIMEOUT_SECONDS)과 같다
FEED_TIMEOUT_SECONDS = 10
FEED_TOTAL_SECONDS = 20
REQUEST_HEADERS = {"User-Agent": rss.USER_AGENT, "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}
STATE_HOURS = 73          # 72시간 창 + 1시간
DAY = timedelta(hours=24)
# 원본 키 시각(실행 시작, 분 단위로 내림) 뒤 요청을 보낼 수 있는 시간: Lambda 제한 420초(app.yaml CollectNews) + 내림 1분.
# 하루 예산은 키 시각이 '지금 - 24시간 - RUN_SPAN'보다 뒤인 원본의 요청을 센다(7-1 리뷰 L4: 정확히 24시간 전에 시작한
# 실행의 요청은 그 뒤 몇 분 동안 나갔는데 빠졌다)
RUN_SPAN = timedelta(minutes=8)
ATTEMPT_LIMIT = 3
FAILED_BATCHES_STOP = 3
MINUTE_RETRY_MAX_SECONDS = 60
MAX_PROBLEM_LENGTH = 300
MAX_ERROR_LENGTH = 200
# 요약 설정: 환경변수 이름 → (기본, 최소, 최대). 11-25 AI Studio의 gemini-3.5-flash-lite 무료 한도 RPM 15·RPD 500에서:
# 하루 400 = RPD의 80%, 간격 5초 = 60/RPM + 1, 실행당 12번 × 10건 = 첫 실행에 72시간치(11-25 확인 109건)를 한 번에.
# 범위도 무료 한도를 넘지 않게 둔다(7-1 리뷰 L6): 간격 5초 이상이면 분당 12번 이하, 하루 상한은 RPD 500까지.
# 분당 429 뒤 기다림·다시 보내기 전 기다림도 간격보다 짧지 않다(send)
AI_SETTINGS = {
    "NEWS_AI_BATCH_SIZE": (10, 1, 20),
    "NEWS_AI_MAX_REQUESTS": (12, 0, 60),
    "NEWS_AI_DAILY_REQUESTS": (400, 0, 500),
    "NEWS_AI_INTERVAL_SECONDS": (5, 5, 120),
}
# 요약 미룸 중 실행을 partial로 만드는 것 (우리가 정한 상한 requestLimit·dailyBudget·off는 success)
PARTIAL_STOPS = frozenset({"rateLimited", "overloaded", "auth", "model", "missingKey", "badRequest", "callFailed"})
SETUP_STOPS = frozenset({"auth", "model", "missingKey", "badRequest"})
# 이 이유로 미룬 기사는 다음 실행에서 한 건씩 보낸다 (Known.solo)
ISOLATE_REASONS = frozenset({"blocked", "repeatedId"})
# 요약 요청은 HTTP 대기가 기본(30초)보다 길다
AI_EXTRA_WAIT = summarize.TIMEOUT_SECONDS - http.DEFAULT_TIMEOUT_SECONDS

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Options:
    summarize: bool
    feed_ids: tuple | None
    ai_max_requests: int | None


@dataclass(frozen=True)
class AiSettings:
    model: str
    batch_size: int
    max_requests: int
    daily_requests: int
    interval: int


def parse_event(event, table):
    event = event or {}
    unknown = set(event) - {"summarize", "feeds", "aiMaxRequests"}
    if unknown:
        raise ValueError(f"unknown event keys {sorted(unknown)}")
    do_summarize = event.get("summarize", True)
    if not isinstance(do_summarize, bool):
        raise ValueError("summarize must be true or false")
    feed_ids = event.get("feeds")
    if feed_ids is not None:
        known = {f.id for f in table.feeds}
        if (not isinstance(feed_ids, list) or not feed_ids or len(set(feed_ids)) != len(feed_ids)
                or not all(isinstance(f, str) and f in known for f in feed_ids)):
            raise ValueError("feeds must be a list of feed ids from feeds.json")
        feed_ids = tuple(feed_ids)
    limit = event.get("aiMaxRequests")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)
                              or not 0 <= limit <= AI_SETTINGS["NEWS_AI_MAX_REQUESTS"][2]):
        raise ValueError(f"aiMaxRequests must be an integer 0..{AI_SETTINGS['NEWS_AI_MAX_REQUESTS'][2]}")
    return Options(do_summarize, feed_ids, limit)


def ai_settings():
    values = {name: config.bounded_int(name, *bounds) for name, bounds in AI_SETTINGS.items()}
    return AiSettings(config.get("GEMINI_MODEL") or summarize.DEFAULT_MODEL, values["NEWS_AI_BATCH_SIZE"],
                      values["NEWS_AI_MAX_REQUESTS"], values["NEWS_AI_DAILY_REQUESTS"],
                      values["NEWS_AI_INTERVAL_SECONDS"])


def handler(event, context, *, fetch=http.get_response, post=http.post_json, sleep=time.sleep, store=None, now=None,
            table=None):
    now = now or datetime.now(timezone.utc)
    table = table or rss.load_table()
    options = parse_event(event, table)
    settings = ai_settings()
    store = store or storage.from_env()
    deadline = Deadline(context)
    with storage.reserve(store, [storage.raw_key(SOURCE, now)]):
        state = read_state(store, now, settings.max_requests, deadline)
        return _Run(table, options, settings, state, store, now, fetch, post, sleep, deadline).collect()


# 상태 (자기 원본)

@dataclass
class Known:
    ok: bool = False
    attempts: int = 0
    feed_team_ids: frozenset = frozenset()
    alias_team_ids: frozenset = frozenset()
    team_ids: tuple = ()
    solo: bool = False     # 마지막으로 차단·번호 중복 묶음에 있었다 → 다음에는 한 건씩 보낸다
    thumbnail_url: str | None = None  # 원본에 thumbnailUrl 키가 있던 마지막 값 (썸네일 전 원본은 키가 없다)


@dataclass
class State:
    articles: dict        # article_id → Known
    used_24h: int         # 최근 24시간 보낸 요청 수
    streaks: dict = field(default_factory=dict)  # 피드 id → 지금까지 잇따라 실패한 실행 수
    skipped_raws: int = 0   # JSON이 아니거나 묶음 모양이 아니어서 건너뛴 원본
    skipped_items: int = 0  # 모양이 틀려 건너뛴 기사·피드·실행 항목 (그 원본의 나머지는 읽는다)

    @property
    def skipped(self):
        return {"raws": self.skipped_raws, "items": self.skipped_items}


def state_keys(store, now):
    since = now - timedelta(hours=STATE_HOURS)
    days = sorted({(since + timedelta(days=n)).date() for n in range((now - since).days + 2)} | {now.date()})
    return [k for k in storage.keys_of(store, SOURCE, days) if since <= storage.key_time(k) <= now]


class StateTooSlow(Exception):
    """원본을 다 읽기 전에 남은 시간이 모자란다 (외부 호출 전이라 잃은 것이 없다)."""


def read_state(store, now, max_requests, deadline=None):
    """최근 STATE_HOURS시간의 원본을 접는다 (모양은 이 모듈 맨 위). 저장소 오류는 그대로 올린다.
    깨진 원본·모양이 틀린 항목은 건너뛰고 State.skipped로 센다(7-1 리뷰 M8): 예외로 끝내면 그 원본이 창 안에 있는 73시간
    동안 모든 실행이 실패하고, 조용히 건너뛰면 그 원본의 요청 수를 빼고 세어 하루 예산을 넘는다. 그래서 요청 수를 읽을 수
    없는 원본은 최근 24시간 안이면 한 실행 상한(max_requests)만큼 보냈다고 본다.
    원본마다 남은 시간을 본다(7-1 리뷰 L5): S3 호출 1회 최악 + 피드 호출 1회 + 저장 여유가 남지 않으면 StateTooSlow로
    끝난다(상태를 반만 읽고 이어 가면 이미 요약한 기사를 다시 요약한다)."""
    state = State({}, 0)
    for key in state_keys(store, now):
        if deadline is not None and not deadline.allows(storage.s3_worst_call_seconds()):
            raise StateTooSlow(f"not enough time left to read the {STATE_HOURS}-hour state before any call")
        saved_at = storage.key_time(key)
        try:
            bundle = storage.load_raw(store, key)
        except ValueError:  # JSON이 아님 (저장소 오류가 아니라 깨진 원본)
            bundle = None
        if not isinstance(bundle, dict):
            state.skipped_raws += 1
            if in_budget_window(saved_at, now):
                state.used_24h += max_requests
            continue
        fold(state, bundle, saved_at, now, max_requests)
    return state


def in_budget_window(saved_at, now):
    """이 원본의 요청이 최근 24시간 안에 나갔을 수 있는가 (RUN_SPAN 위 설명)."""
    return saved_at >= now - DAY - RUN_SPAN


def _team_list(value):
    return isinstance(value, list) and all(isinstance(t, int) and not isinstance(t, bool) for t in value)


def _article_shape(article):
    """접을 수 있는 기사 항목인가 (이 수집 함수가 쓰는 모양)."""
    if not isinstance(article, dict) or not isinstance(article.get("articleId"), str):
        return False
    if not all(_team_list(article.get(name) or []) for name in ("feedTeamIds", "aliasTeamIds", "teamIds")):
        return False
    ai = article.get("ai")
    return ai is None or (isinstance(ai, dict) and isinstance(ai.get("status"), str))


def fold(state, bundle, saved_at, now, max_requests):
    run = bundle.get("run")
    if not isinstance(run, dict):
        state.skipped_items += 1
        run = {}
    ai = run.get("ai")
    requests = ai.get("requests") if isinstance(ai, dict) else None
    valid = (isinstance(requests, int) and not isinstance(requests, bool)
             and 0 <= requests <= AI_SETTINGS["NEWS_AI_MAX_REQUESTS"][2])
    if not valid:
        state.skipped_items += 1
    if in_budget_window(saved_at, now):
        state.used_24h += requests if valid else max_requests
    failed_list = run.get("failed") or []
    if not isinstance(failed_list, list):
        state.skipped_items += 1
        failed_list = []
    failed = {f.get("feed") for f in failed_list if isinstance(f, dict)}
    feeds = bundle.get("feeds") or {}
    if not isinstance(feeds, dict):
        state.skipped_items += 1
        feeds = {}
    for feed_id, meta in feeds.items():
        if feed_id in failed:
            state.streaks[feed_id] = state.streaks.get(feed_id, 0) + 1
        elif isinstance(meta, dict) and "error" not in meta:
            state.streaks.pop(feed_id, None)
    articles = bundle.get("articles") or []
    if not isinstance(articles, list):
        state.skipped_items += 1
        articles = []
    for article in articles:
        if not _article_shape(article):
            state.skipped_items += 1
            continue
        known = state.articles.setdefault(article["articleId"], Known())
        known.feed_team_ids |= frozenset(article.get("feedTeamIds") or [])
        known.alias_team_ids |= frozenset(article.get("aliasTeamIds") or [])
        known.team_ids = tuple(article.get("teamIds") or [])
        if "thumbnailUrl" in article:
            thumbnail = article["thumbnailUrl"]
            known.thumbnail_url = thumbnail if isinstance(thumbnail, str) else None
        ai = article.get("ai") or {}
        status = ai.get("status")
        if status == "ok":
            known.ok, known.solo = True, False
        elif status == "failed":  # 한 건으로 보내 차단된 기사는 계속 한 건씩 (새 기사와 묶어 또 막히지 않게)
            known.attempts, known.solo = known.attempts + 1, ai.get("reason") in ISOLATE_REASONS
        elif status == "deferred" and ai.get("reason") in ISOLATE_REASONS:
            known.solo = True


# 한 실행

@dataclass
class Record:
    article: rss.Article
    feed_team_ids: frozenset
    alias_team_ids: frozenset
    team_ids: list
    known: Known | None
    ai: dict | None = None

    @property
    def candidate(self):
        return self.known is None or (not self.known.ok and self.known.attempts < ATTEMPT_LIMIT)

    @property
    def solo(self):
        return self.known is not None and self.known.solo

    @property
    def emitted(self):
        tried = self.ai is not None and (self.ai["status"] != "deferred" or self.ai["reason"] in ISOLATE_REASONS)
        if self.known is None or tried or tuple(self.team_ids) != self.known.team_ids:
            return True
        # 사진이 새로 생기거나 바뀐 기사 (없어진 것은 아니다: 적재가 옛 주소를 지킨다)
        thumbnail = self.article.thumbnail_url
        return thumbnail is not None and thumbnail != self.known.thumbnail_url


class _Run:

    def __init__(self, table, options, settings, state, store, now, fetch, post, sleep, deadline):
        self.table, self.options, self.settings, self.state = table, options, settings, state
        self.store, self.now, self.fetch, self.post, self.sleep, self.deadline = store, now, fetch, post, sleep, deadline
        self.feeds = [f for f in table.feeds if options.feed_ids is None or f.id in options.feed_ids]
        self.feed_meta, self.failed, self.over_time, self.items_skipped = {}, [], [], {}
        self.calls = 0
        self.ai = {"model": settings.model, "requests": 0, "batchSize": settings.batch_size, "candidates": 0,
                   "summarized": 0, "titleOnly": 0, "failed": 0, "deferred": 0, "serverDeferred": 0, "isolated": 0,
                   "gaveUp": 0, "stoppedBy": None,
                   "error": None, "used24h": state.used_24h, "dailyLimit": settings.daily_requests,
                   "maxRequests": self.max_requests()}

    def max_requests(self):
        if self.options.ai_max_requests is None:
            return self.settings.max_requests
        return min(self.options.ai_max_requests, self.settings.max_requests)

    def collect(self):
        groups = self.fetch_feeds()
        records = self.records(rss.merge_all(groups))
        try:
            self.summarize_candidates(records)
            return self.finish(records)
        except Exception as e:
            if self.ai["requests"]:
                self.save_request_count(e)
            raise

    def save_request_count(self, error):
        """Gemini에 요청을 보낸 뒤 예외가 났다: 보낸 요청 수만 담은 최소 원본(status failed, 기사 없음)을 남긴다
        (7-1 리뷰 M9). 남기지 않으면 다음 실행이 이 요청을 하루 예산에서 빼고 세고 같은 기사를 다시 보낸다.
        예외는 그대로 다시 던진다(Lambda 오류로 보이게). 이 저장도 실패하면 로그만 남긴다."""
        problem = f"raised {type(error).__name__} after {self.ai['requests']} Gemini request(s)"
        run = {"collector": COLLECTOR, "status": "failed", "calls": self.calls, "failed": self.failed, "failedDates": [],
               "stoppedBy": None, "skipped": {}, "problem": problem, "ai": self.ai}
        payload = {"fetchedAt": self.now.isoformat(), "windowHours": int(rss.WINDOW.total_seconds() // 3600),
                   "feeds": self.feed_meta, "itemsSkipped": self.items_skipped, "articles": [], "run": run}
        try:
            key = storage.save_raw(self.store, SOURCE, payload, self.now)
        except Exception as save_error:  # noqa: BLE001 - 원래 예외를 가리지 않는다
            log.error("collect-news %s and the request count could not be saved (%s)", problem,
                      type(save_error).__name__)
            return
        log.error("collect-news %s; saved the request count to %s", problem, key)

    # 피드

    def fetch_feeds(self):
        groups = []
        for feed in self.feeds:
            if not self.deadline.allows(FEED_INTERVAL_SECONDS if self.calls else 0):
                self.over_time.append(feed.id)
                continue
            if self.calls:
                self.sleep(FEED_INTERVAL_SECONDS)
            self.calls += 1
            try:
                body, _ = self.fetch(feed.url, REQUEST_HEADERS, FEED_TIMEOUT_SECONDS, max_bytes=rss.MAX_FEED_BYTES,
                                     total_seconds=FEED_TOTAL_SECONDS)
                parsed = rss.parse_feed(body)
            except http.HttpError as e:
                self.fail(feed, e.status, http.failure_text(e))
                continue
            except http.TooLarge as e:  # 200이지만 상한보다 커서 다 받기 전에 멈췄다
                self.fail(feed, 200, http.failure_text(e))
                continue
            except http.FetchError as e:
                self.fail(feed, "network", http.failure_text(e))
                continue
            except rss.FeedError as e:
                self.fail(feed, 200, str(e))
                continue
            articles, skipped = rss.articles_of(feed, parsed, self.table, self.now)
            self.feed_meta[feed.id] = {"status": 200, "items": len(parsed.items), "kept": len(articles),
                                       "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
            for reason, n in skipped.items():
                self.items_skipped[reason] = self.items_skipped.get(reason, 0) + n
            groups.append(articles)
        return groups

    def fail(self, feed, status, error):
        error = error[:MAX_ERROR_LENGTH]
        self.feed_meta[feed.id] = {"status": status, "error": error}
        self.failed.append({"feed": feed.id, "error": error, "at": self.now.isoformat(),
                            "runs": self.state.streaks.get(feed.id, 0) + 1})

    # 기사

    def records(self, merged):
        records = []
        for article in merged.values():
            known = self.state.articles.get(article.article_id)
            feed_ids = article.feed_team_ids | (known.feed_team_ids if known else frozenset())
            alias_ids = article.alias_team_ids | (known.alias_team_ids if known else frozenset())
            records.append(Record(article, feed_ids, alias_ids, rss.final_team_ids(feed_ids, alias_ids), known))
        records.sort(key=lambda r: (-r.article.published.timestamp(), r.article.article_id))  # 최신 발행 순
        return records

    # 요약

    def summarize_candidates(self, records):
        self.ai["gaveUp"] = sum(1 for r in records if not r.candidate and not r.known.ok)
        candidates = [r for r in records if r.candidate]
        self.ai["candidates"] = len(candidates)
        if not candidates:
            return
        stop = None if self.options.summarize else "off"
        failed_in_row, key = 0, None
        for batch in self.batches(candidates):
            if stop is None:
                result, stop, key, whole_failed = self.send(batch, key)
            if stop is not None:  # 이 묶음은 보내지 못했다 (미룸·설정 오류·시간 부족)
                self.defer(batch, stop)
                continue
            if result is not None:
                self.apply(batch, result)
                failed_in_row = 0 if any(o.ok for o in result.outcomes.values()) else failed_in_row + 1
            elif whole_failed:  # 다시 보낸 뒤에도 통째로 실패했거나 서버 오류로 미뤘다 (차단 묶음은 세지 않는다)
                failed_in_row += 1
            if failed_in_row >= FAILED_BATCHES_STOP:
                stop = "callFailed"
        self.ai["stoppedBy"] = stop

    def batches(self, candidates):
        """최신 발행 순 묶음. 차단·번호 중복 묶음에 있던 기사(solo)는 한 건짜리 묶음으로 보낸다."""
        batches, current = [], []
        for record in candidates:
            if record.solo:
                batches.append([record])
                continue
            current.append(record)
            if len(current) == self.settings.batch_size:
                batches.append(current)
                current = []
        return batches + ([current] if current else [])

    def defer(self, batch, reason):
        for record in batch:
            record.ai = {"status": "deferred", "reason": reason}
        self.ai["deferred"] += len(batch)

    def allowed_requests(self):
        return max(0, min(self.max_requests(), self.settings.daily_requests - self.state.used_24h))

    def budget_stop(self):
        if self.state.used_24h + self.ai["requests"] >= self.settings.daily_requests:
            return "dailyBudget"
        return "requestLimit"

    def send(self, batch, key):
        """묶음 하나를 보낸다(필요하면 한 번 다시). (BatchResult 또는 None, 멈춤 이유 또는 None, 키,
        묶음이 통째로 실패했거나 서버 오류로 미뤘는가). 결과가 없으면 기사의 ai는 여기서 정한다(모양은 이 모듈 맨 위)."""
        inputs = [summarize.Input(str(n), r.article.title, r.article.summary_src) for n, r in enumerate(batch, 1)]
        wait = self.settings.interval if self.ai["requests"] else 0
        minute_waited = retried = False
        while True:
            if self.ai["requests"] >= self.allowed_requests():
                return None, self.budget_stop(), key, False
            # 키를 처음 읽는 요청은 Secrets Manager 호출 최악 시간도 남아야 한다 (7-1 리뷰 L5)
            secret_wait = config.secret_worst_seconds() if key is None else 0
            if not self.deadline.allows(wait + AI_EXTRA_WAIT + secret_wait):
                return None, "overTime", key, False
            if key is None:
                try:
                    key = config.secret("GEMINI_API_KEY")
                except ConfigError as e:  # 문장에는 설정 이름·비밀 이름만 (값 없음)
                    self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                    return None, "missingKey", key, False
            if wait:
                self.sleep(wait)
            self.ai["requests"] += 1  # 보낸 요청은 결과와 관계없이 센다 (하루 예산)
            try:
                return (summarize.summarize(self.post, key, self.settings.model, inputs, self.table.teams), None, key,
                        False)
            except summarize.RateLimited as e:
                retry_after = 60 if e.retry_after is None else e.retry_after
                if e.kind == "minute" and not minute_waited and retry_after <= MINUTE_RETRY_MAX_SECONDS:
                    minute_waited, wait = True, max(retry_after, self.settings.interval)
                    continue
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                return None, "rateLimited", key, False
            except summarize.Overloaded as e:
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                return None, "overloaded", key, False
            except summarize.SETUP_ERRORS as e:
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                return None, "auth" if isinstance(e, summarize.AuthFailed) else "model", key, False
            except summarize.BadRequest as e:  # 요청 모양·설정이 거절됐다: 다음 묶음도 같다
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                return None, "badRequest", key, False
            except (summarize.Blocked, summarize.RepeatedId) as e:
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                reason = "blocked" if isinstance(e, summarize.Blocked) else "repeatedId"
                if len(batch) > 1:  # 어느 기사 탓인지 모른다: 시도로 세지 않고 다음 실행에서 한 건씩
                    self.defer(batch, reason)
                    self.ai["isolated"] += len(batch)
                    return None, None, key, False
                self.fail_batch(batch, reason)  # 한 건만 보냈으니 그 기사 탓이다
                return None, None, key, True
            except summarize.CallFailed as e:  # Transient(서버 쪽) 또는 BadOutput(응답 형식)
                if not retried:  # 간격 뒤 한 번 다시
                    retried, wait = True, self.settings.interval
                    continue
                self.ai["error"] = str(e)[:MAX_ERROR_LENGTH]
                if isinstance(e, summarize.Transient):  # 서버 쪽 일시 오류일 수 있다: 기사 탓이 아니라 미룸
                    self.defer(batch, "serverError")
                    self.ai["serverDeferred"] += len(batch)
                else:  # 응답 형식 (후보 없음·JSON 아님·본문 상한 초과)
                    self.fail_batch(batch, self.ai["error"])
                return None, None, key, True

    def fail_batch(self, batch, reason):
        for record in batch:
            record.ai = {"status": "failed", "reason": reason}
        self.ai["failed"] += len(batch)

    def apply(self, batch, result):
        for n, record in enumerate(batch, 1):
            outcome = result.outcomes[str(n)]
            if outcome.ok:
                record.ai = {"status": "ok", "titleKo": outcome.title_ko, "summaryKo": outcome.summary_ko,
                             "reason": outcome.reason, "model": result.model_version or self.settings.model}
                self.ai["summarized"] += 1
                if outcome.summary_ko is None:
                    self.ai["titleOnly"] += 1
            else:
                record.ai = {"status": "failed", "reason": outcome.reason}
                self.ai["failed"] += 1

    # 끝

    def status(self):
        commons = [f.id for f in self.feeds if f.team_id is None]
        failed_ids = {f["feed"] for f in self.failed}
        ok = [f for f in self.feed_meta if f not in failed_ids]
        if (self.calls and not ok) or (commons and set(commons) <= failed_ids) or self.over_time \
                or self.ai["stoppedBy"] == "overTime":
            return "failed"
        if (self.failed or self.ai["stoppedBy"] in PARTIAL_STOPS or self.ai["failed"] or self.ai["serverDeferred"]
                or self.ai["isolated"]):
            return "partial"
        return "success"

    def problem(self):
        parts = []
        if self.failed:
            parts.append("failed feeds: " + ", ".join(
                f"{f['feed']} ({f['runs']} runs)" if f["runs"] > 1 else f["feed"] for f in self.failed))
        if self.over_time:
            parts.append(f"over time: {len(self.over_time)} feeds not fetched")
        stop, error = self.ai["stoppedBy"], self.ai["error"]
        stopped = stop == "overTime" or stop in PARTIAL_STOPS
        if stopped:
            parts.append(f"summaries stopped: {stop}" + (f" ({error})" if error else ""))
        if self.ai["serverDeferred"]:
            parts.append(f"summaries deferred after server errors: {self.ai['serverDeferred']}"
                         + (f" ({error})" if error and not stopped else ""))
        if self.ai["isolated"]:
            parts.append(f"blocked batches, one by one next run: {self.ai['isolated']}")
        if self.ai["failed"]:
            parts.append(f"summaries failed: {self.ai['failed']}")
        return "; ".join(parts)[:MAX_PROBLEM_LENGTH]

    def finish(self, records):
        status = self.status()
        emitted = [r for r in records if r.emitted]
        run = {"collector": COLLECTOR, "status": status, "calls": self.calls, "failed": self.failed,
               "failedDates": [], "stoppedBy": None,
               "skipped": {"overTime": self.over_time} if self.over_time else {}, "ai": self.ai}
        problem = self.problem() if status != "success" else ""
        if problem:
            run["problem"] = problem
        skipped_state = self.state.skipped
        if any(skipped_state.values()):
            run["stateSkipped"] = skipped_state
        payload = {"fetchedAt": self.now.isoformat(), "windowHours": int(rss.WINDOW.total_seconds() // 3600),
                   "feeds": self.feed_meta, "itemsSkipped": self.items_skipped,
                   "articles": [article_of(r) for r in emitted], "run": run}
        key = storage.save_raw(self.store, SOURCE, payload, self.now)
        result = {"collector": COLLECTOR, "status": status, "key": key, "feeds": len(self.feeds),
                  "feedsOk": len(self.feed_meta) - len(self.failed), "failed": self.failed,
                  "articles": len(emitted), "new": sum(1 for r in emitted if r.known is None), "ai": self.ai,
                  "itemsSkipped": self.items_skipped, "stateSkipped": skipped_state, "problem": problem or None}
        log.info("collect-news: %d feed(s), %d ok, %d article(s) saved (%d new), ai %s", len(self.feeds),
                 result["feedsOk"], len(emitted), result["new"],
                 {k: self.ai[k] for k in ("requests", "summarized", "failed", "deferred", "stoppedBy")})
        if any(skipped_state.values()):
            log.warning("collect-news state: skipped %d raw(s) and %d item(s) of the last %d hours that do not have "
                        "the expected shape; a raw whose request count could not be read counted as %d requests",
                        skipped_state["raws"], skipped_state["items"], STATE_HOURS, self.settings.max_requests)
        if status == "failed":
            log.error("collect-news failed: %s; saved to %s", problem, key)
        elif self.ai["stoppedBy"] in SETUP_STOPS:
            log.error("collect-news summaries stopped by a setup problem (%s): %s; articles saved to %s",
                      self.ai["stoppedBy"], self.ai["error"], key)
        elif status == "partial":
            log.warning("collect-news partial: %s; saved to %s", problem, key)
        return result


def article_of(record):
    a = record.article
    return {"articleId": a.article_id, "url": a.url, "source": a.source, "title": a.title,
            "summarySrc": a.summary_src, "publishedAt": a.published.isoformat(), "feedIds": sorted(a.feed_ids),
            "feedTeamIds": sorted(record.feed_team_ids), "aliasTeamIds": sorted(record.alias_team_ids),
            "teamIds": record.team_ids, "thumbnailUrl": a.thumbnail_url, "ai": record.ai}
