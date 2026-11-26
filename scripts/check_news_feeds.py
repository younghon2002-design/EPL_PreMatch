"""7-1 뉴스: 피드 표와 Gemini를 영훈 PC에서 한 번 확인한다 (Claude Code는 외부 사이트·Gemini를 부르지 않는다).

리포 루트에서 lambdas 가상환경 파이썬으로 실행한다:

    lambdas\\.venv\\Scripts\\python.exe scripts\\check_news_feeds.py feeds
    lambdas\\.venv\\Scripts\\python.exe scripts\\check_news_feeds.py feeds --images
    lambdas\\.venv\\Scripts\\python.exe scripts\\check_news_feeds.py probe-sky --from 11660 --to 11780
    lambdas\\.venv\\Scripts\\python.exe scripts\\check_news_feeds.py gemini [--model 이름 --model 이름2]

feeds      lambdas/collect_news/feeds.json의 피드마다 HTTP 코드·바이트·항목 수·description 있는 비율·72시간 안 항목 수·
           뺀 항목(라이브·영상 등)·발행 시각 범위. 구단 피드가 안 되면 대안 slug(ALTERNATIVES)를 차례로 시도한다.
           피드 사이 같은 기사 수, Sky 정규화 주소(구역 번호를 뺀 주소)가 열리는지(기사 3건)도 본다
           --images (11-26 썸네일): 피드·매체마다 72시간 안 항목의 사진 후보가 있는 비율, 고른 사진(허용 목록 통과)의
           비율, 후보 호스트별 개수와 허용 목록(feeds.json paths.*.imageHosts) 밖 호스트, 형식(thumbnail·content·
           enclosure)·폭 분포, 가장 긴 주소 길이(rss.MAX_THUMBNAIL_URL과 비교). 사진 파일은 받지 않는다(RSS만 읽는다)
probe-sky  Sky RSS 번호 범위를 돌며 채널 설명("Arsenal News" 등)으로 구단 번호를 찾는다. 채널 이름에 팀이 없으면
           (그냥 "SkySports") 항목 제목에 나온 팀 이름·별칭 횟수로 후보 팀을 보이고, 72시간 안 항목 수·가장 새 항목의
           나이로 방치된 채널인지 본다
gemini     .env의 GEMINI_API_KEY로 모델 목록(flash)과, 실제 프롬프트로 기사 3건 묶음 요청 1번(모델마다)

수집 함수의 파서·주소 정규화·프롬프트(lambdas/collect_news)를 그대로 쓴다. 호출 사이 1초, User-Agent는 다른 수집 함수와 같고,
리디렉션은 따라가지 않는다(Location만 출력). 키는 헤더로만 보내고 화면·파일 어디에도 쓰지 않는다.
결과는 화면 끝의 '붙여 줄 부분'과 data/news-check/<UTC 시각>-<명령>.json(커밋 안 함).
"""

import argparse
import json
from collections import Counter
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
LAMBDAS = ROOT / "lambdas"
sys.path.insert(0, str(LAMBDAS))

from collect_news import rss, summarize  # noqa: E402
from common import http  # noqa: E402
from run_local import load_dotenv  # noqa: E402

OUT = ROOT / "data" / "news-check"
INTERVAL_SECONDS = 1.0
TIMEOUT_SECONDS = 20
HEADERS = {"User-Agent": rss.USER_AGENT, "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}
ATHLETIC = "https://www.nytimes.com/athletic/rss/football/{}/"
BBC = "https://feeds.bbci.co.uk/sport/football/teams/{}/rss.xml"
SKY = "https://www.skysports.com/rss/{}"
# 구단 피드가 안 될 때 차례로 시도하는 slug (feeds.json 주소 다음. 11-25 Athletic 코번트리·입스위치는 대안이 통과해 바꿨다)
ALTERNATIVES = {
    ("athletic", 1044): ["afc-bournemouth"], ("athletic", 397): ["brighton-hove-albion", "brighton"],
    ("athletic", 1076): ["coventry-city"], ("athletic", 322): ["hull"], ("athletic", 349): ["ipswich-town"],
    ("athletic", 341): ["leeds"], ("athletic", 65): ["man-city"], ("athletic", 66): ["man-united"],
    ("athletic", 67): ["newcastle"], ("athletic", 351): ["nottm-forest"], ("athletic", 73): ["tottenham", "spurs"],
    ("bbc", 1044): ["bournemouth"], ("bbc", 397): ["brighton"], ("bbc", 1076): ["coventry"], ("bbc", 322): ["hull"],
    ("bbc", 349): ["ipswich"], ("bbc", 341): ["leeds"], ("bbc", 67): ["newcastle"], ("bbc", 73): ["tottenham"],
}
TEMPLATES = {"athletic": ATHLETIC, "bbc": BBC}

_last_call = [0.0]


def utc_now():
    return datetime.now(timezone.utc)


def get(url, headers=None):
    """(HTTP 코드 또는 오류 이름, 본문 바이트 또는 None, 응답 헤더, 리디렉션 Location)."""
    wait = INTERVAL_SECONDS - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    try:
        body, response_headers = http.get_response(url, {**HEADERS, **(headers or {})}, TIMEOUT_SECONDS)
        return 200, body, response_headers, None
    except http.HttpError as e:
        location = str(e).split("redirect to ", 1)[1].split(" (not followed)")[0] if "redirect to" in str(e) else None
        return e.status, None, {}, location
    except http.NetworkError as e:
        return f"network: {str(e)[-80:]}", None, {}, None
    finally:
        _last_call[0] = time.monotonic()


def save(command, data):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{command}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


def hours_ago(at, now):
    return None if at is None else round((now - at).total_seconds() / 3600, 1)


# feeds

def image_stats(source, items, table, now):
    """72시간 안 RSS 항목의 사진 후보 통계 (--images). 네트워크 없음."""
    recent = [i for i in items if i.published is not None
              and now - rss.WINDOW <= i.published <= now + rss.FUTURE_TOLERANCE]
    allowed = set(table.paths[source]["imageHosts"])
    hosts, outside, kinds, widths = Counter(), Counter(), Counter(), Counter()
    with_candidates = chosen = longest = 0
    for item in recent:
        with_candidates += bool(item.images)
        for image in item.images:
            try:
                host = urlsplit(image.url).hostname or "?"
            except ValueError:
                host = "?"
            hosts[host] += 1
            if host not in allowed:
                outside[host] += 1
            kinds[image.kind] += 1
            widths["?" if image.width is None else str(image.width)] += 1
            longest = max(longest, len(image.url))
        chosen += rss.select_thumbnail(source, item.images, table.paths) is not None
    return {"items72h": len(recent), "withCandidates": with_candidates, "chosen": chosen,
            "hosts": dict(hosts.most_common()), "outsideAllowList": dict(outside.most_common()),
            "kinds": dict(kinds.most_common()), "widths": dict(widths.most_common()), "longestUrl": longest}


def add_image_stats(total, stats):
    for name in ("items72h", "withCandidates", "chosen"):
        total[name] = total.get(name, 0) + stats[name]
    for name in ("hosts", "outsideAllowList", "kinds", "widths"):
        merged = Counter(total.get(name, {}))
        merged.update(stats[name])
        total[name] = dict(merged.most_common())
    total["longestUrl"] = max(total.get("longestUrl", 0), stats["longestUrl"])
    return total


def percent(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "-"


def image_line(name, s):
    return (f"{name:<14} 사진 72h={s['items72h']} 후보 {s['withCandidates']}({percent(s['withCandidates'], s['items72h'])}) "
            f"고름 {s['chosen']}({percent(s['chosen'], s['items72h'])}) 호스트 {s['hosts']} 허용 밖 {s['outsideAllowList']} "
            f"형식 {s['kinds']} 폭 {s['widths']} 최대 길이 {s['longestUrl']}")


def check_feed(feed, table, now):
    status, body, _, location = get(feed.url)
    row = {"id": feed.id, "url": feed.url, "status": status, "location": location}
    if body is None:
        return row, None
    row["bytes"] = len(body)
    try:
        parsed = rss.parse_feed(body)
    except rss.FeedError as e:
        row["error"] = str(e)
        return row, None
    articles, skipped = rss.articles_of(feed, parsed, table, now)
    dates = [i.published for i in parsed.items if i.published is not None]
    row.update(channel=parsed.description or parsed.title, items=len(parsed.items),
               described=sum(1 for i in parsed.items if i.description), kept72h=len(articles), skipped=skipped,
               newestHoursAgo=hours_ago(max(dates), now) if dates else None,
               oldestHoursAgo=hours_ago(min(dates), now) if dates else None,
               keptDescribed=sum(1 for a in articles if a.summary_src))
    return row, (parsed, articles)


def try_alternatives(feed, table, now):
    """구단 피드가 안 되면 대안 slug. (통과한 행, 결과) 또는 (None, None)."""
    for slug in ALTERNATIVES.get((feed.source, feed.team_id), []):
        alternative = rss.Feed(feed.id, feed.source, TEMPLATES[feed.source].format(slug), feed.team_id)
        row, result = check_feed(alternative, table, now)
        if result is not None:
            row["alternativeFor"] = feed.url
            return row, result
    return None, None


def command_feeds(args):
    table = rss.load_table()
    now = utc_now()
    rows, groups, sky_items = [], [], []
    images = getattr(args, "images", False)
    image_totals = {s: {} for s in rss.SOURCES}
    feeds = [f for f in table.feeds if not args.only or f.id in args.only]
    print(f"피드 {len(feeds)}개 확인 (호출 사이 {INTERVAL_SECONDS}초)")
    for feed in feeds:
        row, result = check_feed(feed, table, now)
        if result is None and feed.team_id is not None:
            alt_row, alt_result = try_alternatives(feed, table, now)
            if alt_row is not None:
                row["alternative"] = alt_row
                result = alt_result
        rows.append(row)
        print(line_of(row))
        if result is not None:
            parsed, articles = result
            groups.append(articles)
            if images:
                row["images"] = image_stats(feed.source, parsed.items, table, now)
                add_image_stats(image_totals[feed.source], row["images"])
                print("  " + image_line(feed.id, row["images"]))
            if feed.source == "sky":
                sky_items += [i.link for i in parsed.items if rss.SKY_NEWS_PATH.match(urlsplit(i.link).path)]
    merged = rss.merge_all(groups)
    shared = sum(1 for a in merged.values() if len(a.feed_ids) > 1)
    league_wide = sum(1 for a in merged.values() if not a.team_ids)
    sky_checks = []
    for link in sky_items[:3]:
        url = rss.normalize_url(link)
        status, _, _, location = get(url, {"Accept": "text/html"})
        sky_checks.append({"from": link, "normalized": url, "status": status, "location": location})
    teams_without = {source: [t.team_id for t in table.teams if f"{source}-{t.team_id}" not in
                              {r["id"] for r in rows if r.get("items") is not None or "alternative" in r}]
                     for source in rss.SOURCES}
    summary = {"checkedAt": now.isoformat(), "feeds": len(rows),
               "ok": sum(1 for r in rows if r.get("items") is not None or "alternative" in r),
               "articles72h": len(merged), "inSeveralFeeds": shared, "leagueWide": league_wide,
               "skyNormalized": sky_checks, "teamsWithoutFeed": teams_without}
    if images:
        summary["images"] = {"bySource": image_totals, "allowList": {s: table.paths[s]["imageHosts"] for s in rss.SOURCES},
                             "maxThumbnailUrl": rss.MAX_THUMBNAIL_URL}
    path = save("feeds", {"summary": summary, "rows": rows})
    print("\n===== 붙여 줄 부분 (feeds) =====")
    for row in rows:
        print(line_of(row))
    print(f"정상 {summary['ok']}/{summary['feeds']}, 72시간 안 기사 {len(merged)}건(여러 피드 {shared}, 리그 전체 {league_wide})")
    for check in sky_checks:
        print(f"Sky 정규화 {check['status']} {urlsplit(check['normalized']).path[:70]}"
              + (f" → {check['location']}" if check["location"] else ""))
    print(f"피드 없는 팀(team_id): {teams_without}")
    if images:
        print(f"사진 (허용 목록 {summary['images']['allowList']}, 주소 상한 {rss.MAX_THUMBNAIL_URL}자):")
        for source in rss.SOURCES:
            if image_totals[source]:
                print("  " + image_line(source, image_totals[source]))
    print(f"===== 끝 (자세한 결과: {path.relative_to(ROOT)}) =====")


def line_of(row):
    alt = row.get("alternative")
    if alt is not None:
        return f"{row['id']:<14} {row['status']} → 대안 {alt['url']} : {line_of(alt).split(' ', 1)[1].strip()}"
    if row.get("items") is None:
        extra = row.get("error") or (f"→ {row['location']}" if row.get("location") else "")
        return f"{row['id']:<14} {row['status']} {extra}  ({row['url']})"
    return (f"{row['id']:<14} {row['status']} {row['bytes']}B items={row['items']} desc={row['described']}/{row['items']} "
            f"72h={row['kept72h']}(desc {row['keptDescribed']}) skip={row['skipped']} "
            f"new={row['newestHoursAgo']}h old={row['oldestHoursAgo']}h [{row['channel'][:40]}]")


# probe-sky

def command_probe_sky(args):
    table = rss.load_table()
    now = utc_now()
    found, rows = {}, []
    print(f"Sky RSS {args.start}~{args.end} ({args.end - args.start + 1}번 호출, 1초 간격)")
    for number in range(args.start, args.end + 1):
        status, body, _, location = get(SKY.format(number))
        row = {"number": number, "status": status, "location": location}
        if body is not None:
            try:
                row.update(probe_row(rss.parse_feed(body), table, now))
                for team_id in row["teams"]:
                    found.setdefault(team_id, []).append(number)
            except rss.FeedError as e:
                row["error"] = str(e)
        rows.append(row)
        if row.get("channel") is not None or status != 404:
            print(probe_line(row) if row.get("channel") is not None else f"{number} {status} {row.get('error', '')}")
    missing = [t.team_id for t in table.teams if t.team_id not in found]
    # 못 찾은 팀이 채널 이름 없는 번호의 제목 후보 1위인 곳: (번호, 제목에 나온 횟수, 72시간 안 항목 수)
    by_title = {t: [(r["number"], r["titleTeams"][0][1], r["recent72h"]) for r in rows
                    if r.get("titleTeams") and r["titleTeams"][0][0] == t] for t in missing}
    path = save("probe-sky", {"rows": rows, "found": found, "missing": missing, "missingByTitle": by_title})
    print("\n===== 붙여 줄 부분 (probe-sky) =====")
    for row in rows:
        if row.get("channel") is not None:
            print(probe_line(row))
    print(f"팀 → 번호: {found}")
    print(f"못 찾은 팀(team_id): {missing}")
    print(f"못 찾은 팀의 제목 후보 (번호, 제목 횟수, 72시간 안 항목): {by_title}")
    print(f"404가 아닌 오류: {[(r['number'], r['status']) for r in rows if r['status'] not in (200, 404)]}")
    print(f"===== 끝 (자세한 결과: {path.relative_to(ROOT)}) =====")


def probe_row(parsed, table, now):
    """Sky 채널 하나: 채널 이름의 팀, 이름에 팀이 없으면 항목 제목에 나온 팀 횟수(많은 순 3팀), 72시간 안 항목 수."""
    channel = parsed.description or parsed.title
    teams = sorted(rss.teams_in(channel, table.teams))
    dates = [i.published for i in parsed.items if i.published is not None]
    row = {"channel": channel, "items": len(parsed.items), "teams": teams,
           "recent72h": sum(1 for d in dates if d >= now - rss.WINDOW),
           "newestHoursAgo": hours_ago(max(dates), now) if dates else None}
    if not teams:
        counts = Counter(t for i in parsed.items for t in rss.teams_in(i.title, table.teams))
        row["titleTeams"] = [[t, n] for t, n in counts.most_common(3)]
    return row


def probe_line(row):
    line = (f"{row['number']} items={row['items']} 72h={row['recent72h']} new={row['newestHoursAgo']}h "
            f"[{row['channel'][:50]}] teams={row['teams']}")
    return line + (f" 제목 후보={row['titleTeams']}" if "titleTeams" in row else "")


# gemini

def sample_inputs(table, now):
    """BBC PL 기사 2건(요약문 있음) + Sky PL 기사 1건(요약문 없는 것이 있으면 그것)."""
    picks = []
    for feed_id, want in (("bbc-pl", 2), ("sky-pl", 1)):
        feed = next(f for f in table.feeds if f.id == feed_id)
        _, body, _, _ = get(feed.url)
        if body is None:
            continue
        try:
            articles, _ = rss.articles_of(feed, rss.parse_feed(body), table, now)
        except rss.FeedError:
            continue
        articles.sort(key=lambda a: (feed_id == "sky-pl" and bool(a.summary_src), -a.published.timestamp()))
        picks += articles[:want]
    return [summarize.Input(str(n), a.title, a.summary_src) for n, a in enumerate(picks, 1)]


def command_gemini(args):
    load_dotenv(ROOT / ".env")
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY가 없다: 리포 루트 .env에 GEMINI_API_KEY=... 를 넣고 다시 실행한다")
    table = rss.load_table()
    now = utc_now()
    report = {"checkedAt": now.isoformat(), "models": [], "runs": []}
    status, body, _, _ = get(f"{summarize.BASE_URL}/models?pageSize=200", {summarize.KEY_HEADER: key})
    if body is not None:
        for m in json.loads(body).get("models", []):
            if "flash" in m.get("name", "") and "generateContent" in m.get("supportedGenerationMethods", []):
                report["models"].append({k: m.get(k) for k in ("name", "displayName", "inputTokenLimit",
                                                               "outputTokenLimit")})
    else:
        report["modelsError"] = status
    print(f"모델 목록: HTTP {status}, flash 모델 {len(report['models'])}개")
    for m in report["models"]:
        print(f"  {m['name']}  {m['displayName']}  in={m['inputTokenLimit']} out={m['outputTokenLimit']}")
    inputs = sample_inputs(table, now)
    models = args.model or [os.environ.get("GEMINI_MODEL") or summarize.DEFAULT_MODEL]
    for model in models:
        report["runs"].append(run_gemini(key, model, inputs, table))
        time.sleep(5)
    path = save("gemini", report)
    print("\n===== 붙여 줄 부분 (gemini) =====")
    print("flash 모델: " + ", ".join(m["name"] for m in report["models"]) if report["models"]
          else f"모델 목록 실패: {report.get('modelsError')}")
    for run in report["runs"]:
        print(f"[{run['model']}] HTTP {run['status']} {run.get('seconds')}초 usage={run.get('usage')} "
              f"version={run.get('modelVersion')} headers={run.get('rateHeaders')}")
        if run.get("error"):
            print(f"  오류: {run['error']}")
            print(f"  오류 본문: {run.get('errorBody')}")
        for out in run.get("outputs", []):
            print(f"  - EN: {out['title']}")
            print(f"    요약문: {out['description'][:160] or '(없음)'}")
            print(f"    KO: {out['titleKo']} / {out['summaryKo']} ({out['ok']}, {out['reason']})")
    print(f"===== 끝 (자세한 결과: {path.relative_to(ROOT)}) =====")


def run_gemini(key, model, inputs, table):
    run = {"model": model, "inputs": len(inputs)}
    if not inputs:
        run.update(status="noInputs", error="BBC·Sky 피드에서 72시간 안 기사를 못 가져왔다")
        return run
    started = time.monotonic()
    try:
        response, headers = http.post_json(summarize.endpoint(model), summarize.request_body(inputs, table.teams),
                                           {summarize.KEY_HEADER: key}, summarize.TIMEOUT_SECONDS)
    except http.HttpError as e:
        classified = summarize.classify(e)
        run.update(status=e.status, seconds=round(time.monotonic() - started, 1),
                   error=f"{type(classified).__name__}: {classified}"
                         + (f" kind={classified.kind} retryAfter={classified.retry_after}"
                            if isinstance(classified, summarize.RateLimited) else ""),
                   errorBody=e.body[:1500])  # 429 본문 모양 확인용 (본문에 키는 없다)
        return run
    except http.FetchError as e:
        run.update(status="network", error=http.failure_text(e))
        return run
    run.update(status=200, seconds=round(time.monotonic() - started, 1),
               rateHeaders={k: v for k, v in headers.items() if any(w in k for w in ("ratelimit", "quota", "retry"))})
    try:
        result = summarize.parse_response(response, inputs)
    except summarize.CallFailed as e:
        run.update(error=f"CallFailed: {e}", errorBody=json.dumps(response, ensure_ascii=False)[:1500])
        return run
    run.update(usage=result.usage, modelVersion=result.model_version, outputs=[
        {"title": i.title, "description": i.description, "ok": result.outcomes[i.key].ok,
         "titleKo": result.outcomes[i.key].title_ko, "summaryKo": result.outcomes[i.key].summary_ko,
         "reason": result.outcomes[i.key].reason} for i in inputs])
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    feeds = sub.add_parser("feeds", help="feeds.json 피드 확인")
    feeds.add_argument("--only", nargs="*", help="이 피드 id만 (예: bbc-pl sky-66)")
    feeds.add_argument("--images", action="store_true", help="사진 후보 통계 (썸네일 허용 호스트·상한 확인)")
    probe = sub.add_parser("probe-sky", help="Sky 구단 RSS 번호 찾기")
    probe.add_argument("--from", dest="start", type=int, default=11660)
    probe.add_argument("--to", dest="end", type=int, default=11780)
    gemini = sub.add_parser("gemini", help="Gemini 모델 목록과 요약 1건(모델마다)")
    gemini.add_argument("--model", action="append", help="모델 이름 (여러 번 쓰면 같은 기사로 모델마다 1번씩)")
    args = parser.parse_args()
    if args.command == "probe-sky" and not 0 < args.end - args.start + 1 <= 400:
        raise SystemExit("--from..--to는 400개 이하로")
    {"feeds": command_feeds, "probe-sky": command_probe_sky, "gemini": command_gemini}[args.command](args)


if __name__ == "__main__":
    main()
