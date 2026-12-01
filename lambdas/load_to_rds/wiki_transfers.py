"""위키백과 이적 적재: wiki-transfers 묶음 → transfers (V15, 결정 ④⑤⑦, 계획 4절).

위키텍스트 읽기는 12-1 조사 스크립트(scripts/analyze_player_research.py)의 표 해석을 옮겼다:
ref·주석을 지우고, 틀({{ }}) 안 줄바꿈을 풀고, 표를 줄 단위로 읽어 rowspan·colspan을 펼친 뒤 칸마다 틀·링크를 글자로 바꾼다.
    {{flagg|..}}·{{ntsh|..}}(숨은 정렬 숫자) 등은 지우고, {{sortname|이름|성}}은 '이름 성', 날짜 틀은 YYYY-MM-DD다.

표는 머리글로 가린다(형식이 바뀌면 조용히 틀린 값을 넣지 않고 실패한다, intent 4절):
    이적 표  Date | Player | Moving from | Moving to | Fee
    임대 표  Start date | End date | Player | Moving from | Moving to
    'Player'·'Moving from'·'Moving to' 중 하나라도 있는데 위 둘이 아닌 표가 있거나(예: 임대 표 Player → Name),
    이적 표가 하나도 없으면 ParseError(파일 전체 실패). (리뷰 M1: 전에는 'Player'만 보아 이름이 바뀐 표를 조용히 건너뛰고
    그 창의 행을 사라진 것으로 찍었다)
모르는 틀: 이적·임대 표의 칸에서 모르는 틀({{fb|..}} 같은 새 틀)은 글자를 버리므로 warnings.unknownTemplate(틀 수,
    예상 밖 → partial)으로 드러내고, 창별 이름·수는 결과 windows.<창>.unknownTemplates에 남긴다.
행: 날짜를 못 읽거나 선수 이름이 없거나 colspan이 MAX_COLSPAN(20)을 넘는 칸이 있으면 그 행만 skippedBy.badRow
    (예상 밖 → partial). 보낸·받은 팀은 링크 문서 제목이나
    글자를 common/teams.WIKIPEDIA_TITLES와 맞춰 우리 팀을 찾고, 둘 다 우리 팀이 아니면 넣지 않는다(notOurTeams, 예상된 건너뛰기).
이적료: 각주를 뺀 원문과 종류 amount(£·€·$ 금액) · undisclosed · free(Free·Released·End of contract) · unknown(그 밖·빈칸,
    warnings unknownFee → partial). 임대 표는 이적료가 없어 NULL, 끝 날짜는 읽을 수 있을 때만.

선수 짝(결정 ⑦, load_to_rds/player_match.lookup):
    받은 팀이 우리 팀이면 그 팀 FPL 선수(상태 무관)에서 정확 → 악센트 → 성만(그 선수 FPL team_join_date = 이적 날짜일 때만).
    거기서 못 찾았고 보낸 팀이 우리 팀이면 그 팀 FPL 선수(상태 무관)에서 정확·악센트(리뷰 L9: 다른 팀 동명이인과 짓지 않게).
    그래도 못 찾으면 전체 FPL 선수에서 정확·악센트만. 받은 팀 단계에서 후보가 둘 이상이면 거기서 멈춘다(ambiguous).
    못 찾아도 행은 player_id NULL로 넣는다.

적재(창 단위, 묶음의 pages마다):
    저장된 그 창의 가장 새 fetched_at보다 오래된 원본이면 그 창은 건너뛴다(skippedBy.olderThanStored, 예상된 건너뛰기).
    (window_code, row_key)로 UPSERT하고(다시 나타나면 removed_at NULL), 이번 원본에 없는 그 창의 행은 removed_at = now()
    (epl_loader에 DELETE가 없다). row_key = 종류|날짜|정규화한 선수 이름|보낸 팀|받은 팀(우리 팀이면 team_id)[#순번].
    단 그 창 문서에서 우리 팀 행이 하나도 안 나왔는데 저장된(사라지지 않은) 행이 있으면, 팀 칸 형식이 바뀌었을 수 있으므로
    removed_at을 찍지 않고 warnings.emptyPage(→ partial)와 windows.<창>.keptBecauseEmpty(그대로 둔 행 수)를 남긴다(리뷰 M1).
"""

import html
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date

from common import wiki
from common.teams import WIKIPEDIA_TITLES
from load_to_rds.api_football import normalize
from load_to_rds.base import LoadResult, ParseError, Rows, SkipCounter, as_utc, counters_of
from load_to_rds.player_match import Named, lookup

COLLECTOR = "collect-player-info"
SOURCE = "wiki-transfers"
MAX_LIST = 200
TRANSFER_HEADER = ("date", "player", "moving from", "moving to", "fee")
# 이 중 하나라도 있는 표는 이적·임대 표여야 한다 (머리글이 바뀐 표를 조용히 건너뛰지 않게, 리뷰 M1)
TRANSFER_LIKE_COLUMNS = frozenset({"player", "moving from", "moving to"})
# 한 칸의 colspan 상한 (리뷰 L4): 누구나 고치는 문서라 큰 수 하나가 칸을 그만큼 만들어 메모리를 채울 수 있다.
# 실제 이적·임대 표에는 colspan이 없다(2026-06 원본). 넘으면 그 행만 badRow
MAX_COLSPAN = 20
LOAN_HEADER = ("start date", "end date", "player", "moving from", "moving to")

REF_SELF_RE = re.compile(r"<ref[^>]*?/>", re.I)
REF_RE = re.compile(r"<ref[^>]*>.*?</ref\s*>", re.I | re.S)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TPL_RE = re.compile(r"\{\{([^{}]*)\}\}")
LINK_RE = re.compile(r"\[\[([^\[\]|]*)(?:\|([^\[\]]*))?\]\]")
EXT_LINK_RE = re.compile(r"\[https?://[^\s\]]+\s*([^\]]*)\]")
ATTR_RE = re.compile(r"""^\s*([\w-]+\s*=\s*("[^"]*"|'[^']*'|[^\s"'|]+)\s*)+$""")
HEADING_RE = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$")
DROP_TPL = {"efn", "refn", "efn-ua", "efn-lr", "cn", "citation needed", "sfn", "note", "ref label", "hs", "hidden sort",
            "clear", "#tag:ref", "r", "anchor", "nbsp", "ntsh"}
JOIN_TPL = {"nowrap", "small", "nobold", "center", "ubl", "unbulleted list", "plainlist", "nobr", "big", "bold",
            "nowrap begin", "flatlist", "hlist"}
DATE_TPL = {"dts", "dtsort", "date", "start date", "date table sorting", "sort date"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


# 위키텍스트 → 표

def split_top(text, sep):
    """[[ ]]·{{ }} 밖에서만 sep으로 나눈다."""
    parts, buf, link, tpl, i = [], [], 0, 0, 0
    while i < len(text):
        two = text[i:i + 2]
        if two in ("[[", "{{", "]]", "}}"):
            if two == "[[":
                link += 1
            elif two == "{{":
                tpl += 1
            elif two == "]]" and link:
                link -= 1
            elif two == "}}" and tpl:
                tpl -= 1
            buf.append(two)
            i += 2
            continue
        if not link and not tpl and text.startswith(sep, i):
            parts.append("".join(buf))
            buf = []
            i += len(sep)
            continue
        buf.append(text[i])
        i += 1
    parts.append("".join(buf))
    return parts


def flatten_templates(text):
    """틀 안의 줄바꿈을 공백으로 (표의 줄 단위 해석이 틀 안의 '|'에 흔들리지 않게)."""
    out, depth, i = [], 0, 0
    while i < len(text):
        two = text[i:i + 2]
        if two == "{{":
            depth += 1
            out.append(two)
            i += 2
            continue
        if two == "}}" and depth:
            depth -= 1
            out.append(two)
            i += 2
            continue
        out.append(" " if text[i] == "\n" and depth else text[i])
        i += 1
    return "".join(out)


def _template(body, unknown):
    parts = split_top(body, "|")
    name = parts[0].strip().lower().replace("_", " ")
    pos = [p.strip() for p in parts[1:] if not re.match(r"^\s*[\w -]+\s*=", p)]
    if name == "flagathlete":
        return pos[0] if pos else ""
    if name.startswith("flag") or name in DROP_TPL:
        return ""
    if name in ("sortname", "sort name"):
        return " ".join(pos[:2])
    if name in DATE_TPL:
        if len(pos) >= 3 and all(x.isdigit() for x in pos[:3]):
            return f"{int(pos[0]):04d}-{int(pos[1]):02d}-{int(pos[2]):02d}"
        return " ".join(pos)
    if name in ("sort", "sortkey", "nts", "sort number"):
        return pos[-1] if pos else ""
    if name in ("abbr", "tooltip", "abbrlink", "abbr link"):
        return pos[1] if len(pos) > 1 else (pos[0] if pos else "")
    if name in JOIN_TPL:
        return " ".join(pos)
    unknown[name] += 1
    return ""


def clean_cell(text, unknown):
    t = text
    for _ in range(10):  # 안쪽 틀부터
        t, n = TPL_RE.subn(lambda m: _template(m.group(1), unknown), t)
        if not n:
            break
    t = LINK_RE.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), t)
    t = EXT_LINK_RE.sub(lambda m: m.group(1), t)
    t = re.sub(r"<br\s*/?>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t).replace("'''", "").replace("''", "").replace(" ", " ")
    return " ".join(t.split()).strip(" ,;")


def link_targets(text):
    return [m.group(1) for m in LINK_RE.finditer(text) if m.group(1)]


def _cell(raw):
    parts = split_top(raw, "|")
    if len(parts) > 1 and ATTR_RE.match(parts[0]):
        return parts[0], "|".join(parts[1:])
    return "", raw


def parse_tables(wikitext):
    """표마다 {section, header(raw), rows(raw 칸, rowspan·colspan을 펼침)}."""
    text = flatten_templates(COMMENT_RE.sub("", REF_RE.sub("", REF_SELF_RE.sub("", wikitext))))
    tables, section, depth, cur, row = [], "", 0, None, None

    def flush():
        if cur is not None and row:
            cur["raw"].append(row)

    for line in text.splitlines():
        s = line.strip()
        m = HEADING_RE.match(s)
        if m and depth == 0:
            section = m.group(2)
            continue
        if s.startswith("{|"):
            depth += 1
            if depth == 1:
                cur, row = {"section": section, "raw": []}, []
            continue
        if depth == 0:
            continue
        if s.startswith("|}"):
            depth -= 1
            if depth == 0:
                flush()
                tables.append(cur)
                cur, row = None, None
            continue
        if depth > 1 or s.startswith("|+"):
            continue
        if s.startswith("|-"):
            flush()
            row = []
            continue
        if s.startswith("!"):
            cells = [c for part in split_top(s[1:], "!!") for c in split_top(part, "||")]
            row.extend(("h", *_cell(c)) for c in cells)
        elif s.startswith("|"):
            row.extend(("d", *_cell(c)) for c in split_top(s[1:], "||"))
        elif row:
            kind, attrs, content = row[-1]
            row[-1] = (kind, attrs, content + "\n" + line)
    for t in tables:
        rows = [r for r in t.pop("raw") if r]
        header_rows = [r for r in rows if all(k == "h" for k, _, _ in r)]
        t["header"] = [c for _, _, c in header_rows[0]] if header_rows else []
        t["rows"] = _expand([r for r in rows if any(k == "d" for k, _, _ in r)])
    return tables


def _colspan(attrs):
    """칸의 colspan과 상한을 넘었는지. 넘으면 칸 배치는 1로 두고(아래 행이 밀리지 않게) 행을 버린다(리뷰 L4)."""
    m = re.search(r"colspan\s*=\s*\"?(\d+)", attrs)
    if m is None:
        return 1, False
    digits = m.group(1)
    if len(digits) > 3 or int(digits) > MAX_COLSPAN:  # 아주 긴 숫자는 int로 바꾸지 않는다
        return 1, True
    return int(digits), False


def _expand(rows):
    """rowspan·colspan을 펼친 행들. colspan이 MAX_COLSPAN을 넘는 칸이 있는 행은 None(badRow).
    rowspan은 상한이 없다: 그 표의 남은 행까지만 채우므로 메모리가 늘지 않는다(실제 2026-06 원본의 최대 138)."""
    pending, out = {}, []
    for row in rows:
        queue, result, col, bad = list(row), [], 0, False
        while queue or (pending and col <= max(pending)):
            if col in pending:
                left, content = pending[col]
                result.append(content)
                if left <= 1:
                    del pending[col]
                else:
                    pending[col] = (left - 1, content)
                col += 1
                continue
            if not queue:
                result.append("")
                col += 1
                continue
            _, attrs, content = queue.pop(0)
            rs = re.search(r"rowspan\s*=\s*\"?(\d+)", attrs)
            span, too_wide = _colspan(attrs)
            bad = bad or too_wide
            for _ in range(span):
                result.append(content)
                if rs and int(rs.group(1)) > 1:
                    pending[col] = (int(rs.group(1)) - 1, content)
                col += 1
        out.append(None if bad else result)
    return out


def parse_date(text):
    t = text.strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        y, mon, d = (int(x) for x in m.groups())
    else:
        m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", t) or re.search(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", t)
        if not m:
            return None
        a, b, year = m.groups()
        day, month = (a, b) if a.isdigit() else (b, a)
        mon = MONTHS.get(month.lower())
        if mon is None:
            return None
        y, d = int(year), int(day)
    try:
        return date(y, mon, d)
    except ValueError:
        return None


def fee_type(text):
    low = (text or "").lower().strip()
    if not low:
        return "unknown"
    if "undisclosed" in low:
        return "undisclosed"
    if re.search(r"\bfree\b|released|end of contract|out of contract", low):
        return "free"
    if re.search(r"[£€$]\s*\d", low):
        return "amount"
    return "unknown"


def club_key(text):
    t = re.sub(r"\(.*?\)", " ", text or "").replace(".", "").replace("&", " and ")
    t = re.sub(r"\b(fc|afc)\b", " ", normalize(t))
    return " ".join(t.split())


TEAM_BY_KEY = {club_key(title): team_id for team_id, title in WIKIPEDIA_TITLES.items()}


def find_team(raw, cleaned):
    """링크 문서 제목 → 글자 순으로 우리 팀을 찾는다 (없으면 None: 다른 리그·하부 리그·유스·'Unattached')."""
    for text in [*link_targets(raw), cleaned]:
        team = TEAM_BY_KEY.get(club_key(text))
        if team is not None:
            return team
    return None


# 묶음 → 행

@dataclass(frozen=True)
class TransferRow:
    window: str
    kind: str                  # transfer | loan
    day: date
    loan_end: date | None
    player_name: str
    from_team: int | None
    from_name: str
    to_team: int | None
    to_name: str
    fee_text: str | None
    fee_type: str | None
    row_key: str = ""


@dataclass(frozen=True)
class Page:
    window: str
    title: str
    source_url: str
    rows: tuple
    unknown_templates: dict = field(default_factory=dict)   # 이적·임대 표 칸의 모르는 틀 {이름: 수}


def _header(table):
    # 머리글의 모르는 틀은 세지 않는다: 머리글이 달라지면 아래 검사가 표 단위로 실패시킨다
    return tuple(clean_cell(h, Counter()).lower() for h in table["header"])


def parse_page(window, title, wikitext, skipped, unknown=None):
    """한 문서 → TransferRow (우리 팀이 낀 행만). 형식이 바뀌었으면 ParseError.
    unknown(Counter)을 주면 이적·임대 표 칸에서 만난 모르는 틀 이름을 센다."""
    unknown = Counter() if unknown is None else unknown
    rows, kinds = [], set()
    for table in parse_tables(wikitext):
        header = _header(table)
        if header == TRANSFER_HEADER:
            kind = "transfer"
        elif header == LOAN_HEADER:
            kind = "loan"
        elif TRANSFER_LIKE_COLUMNS & set(header):
            raise ParseError(f"{title}: unknown transfer table header {list(header)}")
        else:
            continue
        kinds.add(kind)
        cols = {name: i for i, name in enumerate(header)}
        for raw in table["rows"]:
            if raw is None:  # colspan 상한을 넘은 행 (_expand)
                skipped.add("badRow")
                continue

            def cell(name):
                i = cols[name]
                return raw[i] if i < len(raw) else ""

            name = clean_cell(cell("player"), unknown)
            day = parse_date(clean_cell(cell("date" if kind == "transfer" else "start date"), unknown))
            if not name or day is None:
                skipped.add("badRow")
                continue
            from_name, to_name = clean_cell(cell("moving from"), unknown), clean_cell(cell("moving to"), unknown)
            from_team, to_team = find_team(cell("moving from"), from_name), find_team(cell("moving to"), to_name)
            if from_team is None and to_team is None:
                skipped.add("notOurTeams")
                continue
            if kind == "transfer":
                fee = clean_cell(cell("fee"), unknown) or None
                loan_end, ftype = None, fee_type(fee)
            else:
                fee, ftype = None, None
                loan_end = parse_date(clean_cell(cell("end date"), unknown))
            rows.append(TransferRow(window, kind, day, loan_end, name[:100], from_team, from_name[:100] or "?",
                                    to_team, to_name[:100] or "?", fee[:100] if fee else None, ftype))
    if "transfer" not in kinds:
        raise ParseError(f"{title}: no transfer table with header {list(TRANSFER_HEADER)}")
    return _with_keys(rows)


def _side(team, name):
    return str(team) if team is not None else normalize(name)


def _with_keys(rows):
    seen = Counter()
    out = []
    for r in rows:
        base = "|".join((r.kind, r.day.isoformat(), normalize(r.player_name), _side(r.from_team, r.from_name),
                         _side(r.to_team, r.to_name)))
        seen[base] += 1
        out.append(replace(r, row_key=base if seen[base] == 1 else f"{base}#{seen[base]}"))
    return out


def parse(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
        raise ParseError("wiki-transfers bundle has no pages list")
    fetched_at = as_utc(payload.get("fetchedAt"), "fetchedAt")
    if fetched_at is None:
        raise ParseError("wiki-transfers bundle has no fetchedAt")
    skipped, warnings = SkipCounter(), SkipCounter()
    pages = []
    for i, page in enumerate(payload["pages"]):
        try:
            window, parse_body = page["window"], page["response"]["parse"]
            wikitext, title = parse_body["wikitext"], parse_body.get("title") or page["title"]
        except (KeyError, TypeError) as e:
            raise ParseError(f"pages[{i}]: missing field {e}") from e
        if not isinstance(wikitext, str):
            raise ParseError(f"pages[{i}]: wikitext is not text")
        unknown = Counter()
        rows = parse_page(window, title, wikitext, skipped, unknown)
        if unknown:
            warnings.add("unknownTemplate", sum(unknown.values()))
        pages.append(Page(window, title, wiki.page_url(title, parse_body.get("revid")), tuple(rows),
                          dict(unknown.most_common())))
    run = payload.get("run")
    result = Rows(pages, skipped.counts, warnings.counts, collector_run=run if isinstance(run, dict) else None)
    result.fetched_at = fetched_at
    return result


# 적재

UPSERT = """
INSERT INTO transfers (window_code, row_key, kind, transfer_date, loan_end_date, player_name, player_id, player_match,
                       from_team_id, from_name, to_team_id, to_name, fee_text, fee_type, source_url, fetched_at)
VALUES (:window, :row_key, :kind, :day, :loan_end, :player_name, :player_id, :player_match, :from_team, :from_name,
        :to_team, :to_name, :fee_text, :fee_type, :source_url, :fetched_at)
ON CONFLICT (window_code, row_key) DO UPDATE SET
    kind = EXCLUDED.kind, transfer_date = EXCLUDED.transfer_date, loan_end_date = EXCLUDED.loan_end_date,
    player_name = EXCLUDED.player_name, player_id = EXCLUDED.player_id, player_match = EXCLUDED.player_match,
    from_team_id = EXCLUDED.from_team_id, from_name = EXCLUDED.from_name, to_team_id = EXCLUDED.to_team_id,
    to_name = EXCLUDED.to_name, fee_text = EXCLUDED.fee_text, fee_type = EXCLUDED.fee_type,
    source_url = EXCLUDED.source_url, fetched_at = EXCLUDED.fetched_at, removed_at = NULL, updated_at = now()
"""
MARK_REMOVED = """
UPDATE transfers SET removed_at = now(), updated_at = now()
WHERE window_code = :window AND removed_at IS NULL AND NOT (row_key = ANY(CAST(:keys AS text[])))
RETURNING transfer_id
"""
ACTIVE_IN_WINDOW = "SELECT count(*) FROM transfers WHERE window_code = :w AND removed_at IS NULL"


def _players(con):
    rows = con.run("SELECT player_id, team_id, first_name, second_name, web_name, known_name, team_join_date "
                   "FROM players")
    return {r[0]: {"team_id": r[1], "first_name": r[2] or "", "second_name": r[3] or "", "web_name": r[4],
                   "known_name": r[5] or "", "team_join_date": r[6]} for r in rows}


def match_player(row, players, by_team):
    """(player_id, 단계) 또는 (None, 이유). 결정 ⑦."""
    item = Named(row.row_key, row.player_name)

    def joined(_, player):
        return player.get("team_join_date") == row.day

    if row.to_team is not None:
        pid, stage = lookup(item, by_team.get(row.to_team, ()), players, evidence=joined)
        if pid is not None:
            return pid, stage
        if stage == "ambiguous":
            return None, stage
    if row.from_team is not None:
        # 나간 이적 (리뷰 L9): 보낸 우리 팀 선수(떠난 선수도 FPL에 그 팀 status u로 남는다)에서 먼저. 성만은 근거가 없어 보지 않는다.
        # 여기서 둘 이상이면 아래 전체에서도 둘 이상이라(ambiguous) 따로 멈추지 않는다
        pid, stage = lookup(item, by_team.get(row.from_team, ()), players, stages=("exact", "accent"))
        if pid is not None:
            return pid, stage
    pid, stage = lookup(item, players, players, stages=("exact", "accent"))
    return (pid, stage) if pid is not None else (None, stage or "noMatch")


def upsert(con, pages):
    skipped, warnings = counters_of(pages)
    players = _players(con)
    by_team = defaultdict(list)
    for pid, p in players.items():
        by_team[p["team_id"]].append(pid)
    upserted, unmatched, windows = 0, [], {}
    stages = Counter()
    for page in pages:
        stored = con.run("SELECT max(fetched_at) FROM transfers WHERE window_code = :w", w=page.window)[0][0]
        if stored is not None and stored > pages.fetched_at:
            skipped.add("olderThanStored", len(page.rows))
            continue
        summary = {"rows": len(page.rows), "transfers": 0, "loans": 0, "matched": 0, "feeTypes": Counter()}
        if page.unknown_templates:
            summary["unknownTemplates"] = page.unknown_templates
        if not page.rows:
            # 우리 팀 행이 하나도 없다: 팀 칸 형식이 바뀌었을 수 있어 저장된 행을 사라진 것으로 찍지 않는다 (리뷰 M1)
            active = con.run(ACTIVE_IN_WINDOW, w=page.window)[0][0]
            if active:
                warnings.add("emptyPage")
                windows[page.window] = {**summary, "feeTypes": {}, "removed": 0, "keptBecauseEmpty": active}
                continue
        for r in page.rows:
            pid, stage = match_player(r, players, by_team)
            if pid is None:
                unmatched.append({"window": r.window, "name": r.player_name, "from": r.from_name, "to": r.to_name,
                                  "date": r.day.isoformat(), "reason": stage})
            else:
                summary["matched"] += 1
            stages[stage if pid is not None else "unmatched"] += 1
            summary["transfers" if r.kind == "transfer" else "loans"] += 1
            if r.kind == "transfer":
                summary["feeTypes"][r.fee_type] += 1
                if r.fee_type == "unknown":
                    warnings.add("unknownFee")
            con.run(UPSERT, window=r.window, row_key=r.row_key, kind=r.kind, day=r.day, loan_end=r.loan_end,
                    player_name=r.player_name, player_id=pid, player_match=stage if pid is not None else None,
                    from_team=r.from_team, from_name=r.from_name, to_team=r.to_team, to_name=r.to_name,
                    fee_text=r.fee_text, fee_type=r.fee_type, source_url=page.source_url, fetched_at=pages.fetched_at)
            upserted += 1
        removed = con.run(MARK_REMOVED, window=page.window, keys=[r.row_key for r in page.rows])
        summary["removed"] = len(removed)
        summary["feeTypes"] = dict(summary["feeTypes"])
        windows[page.window] = summary
    if unmatched:
        warnings.add("unmatchedPlayers", len(unmatched))
    return LoadResult(upserted, skipped.counts, warnings.counts, {
        "windows": windows, "matchStages": dict(stages), "unmatched": unmatched[:MAX_LIST]})
