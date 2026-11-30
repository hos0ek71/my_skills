#!/usr/bin/env python3
"""지원 사이트 공고 CSV에서 공고 본문·회사 홈페이지 문구를 수집한다 (표준 라이브러리만 사용).

수집 항목
  - 공고 본문 텍스트 (view-detail), 이미지 공고 여부
  - 회사 홈페이지 주소 (메인 공고 페이지의 원본 HTML)
  - 홈페이지 제목·설명 meta·본문 앞부분 (회사당 1회)
  - 하드 필터·감점 후보 문구 (온콜, 24시간, 교대, 야간, 상주, 파견 등)

하지 않는 것
  - 로그인·캡차 우회, 담당자 연락처 의도적 저장, 사원수 수집(원본 HTML에 없음)

사용:
  python3 collect_postings.py <입력.csv> --out <출력폴더> [--limit N] [--rows 1,43,45] [--sleep 2.0]
같은 출력 폴더에서 재개한다. 성공 캐시는 재사용하고 공고·회사 실패는 독립 복구한다.
"""
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from email.utils import parsedate_to_datetime
from threading import Lock
import argparse, csv, html, io, json, os, re, sys, time
import hashlib
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse, urljoin

# The harness runs with python -I, which removes the script's directory from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_http import CONNECTION_POOL, HTTPSPool, open_pinned, parse_https
from collection_store import checkpoint
from collection_profile import CONTEXT, Profile, count, span

UA = "Mozilla/5.0 (compatible; personal-job-search/1.0)"
NAME_COLS = ("회사명", "기업명")
URL_COLS = ("공고 URL", "공고URL", "URL")
ID_COLS = ("공고ID", "공고 ID")
DETAIL = "https://www.saramin.co.kr/zf_user/jobs/relay/view-detail?rec_idx={id}&rec_seq=0"
MAIN = "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={id}"

EXTRA_POSTING_PATHS = {
    "jumpit": ({"jumpit.saramin.co.kr", "jumpit.co.kr", "www.jumpit.co.kr"}, re.compile(r"/position/([0-9]+)/?")),
    "linkareer": ({"linkareer.com", "www.linkareer.com"}, re.compile(r"/activity/([0-9]+)/?")),
    "wanted": ({"wanted.co.kr", "www.wanted.co.kr"}, re.compile(r"/wd/([0-9]+)/?")),
    "catch": ({"catch.co.kr", "www.catch.co.kr", "m.catch.co.kr"}, re.compile(
        r"/NCS/Recruit(?:InfoDetails|ZoomView)/([0-9]+)/?", re.I)),
}
JOBKOREA_HOSTS = {"jobkorea.co.kr", "www.jobkorea.co.kr", "m.jobkorea.co.kr"}
JOBKOREA_PATH = re.compile(r"/recruit/gi_read/([0-9]+)(?:/ext)?/?", re.I)
JOBKOREA_FRAME = "/recruit/gi_read_comt_ifrm"

FLAG_PATTERNS = {
    "온콜·상시대기": r"온콜|on-?call|상시\s*대기|24\s*시간\s*(?:대기|운영|모니터링|관제)|비상\s*대기",
    "당직": r"당직",
    "교대·야간": r"교대\s*근무|\d조\s*\d?교대|야간\s*근무|야간\s*(?:당직|근무자)|심야",
    "상주·파견": r"상주|파견|고객사\s*(?:현장|근무)|현장\s*(?:근무|상주)",
    "주말·휴일 근무": r"주말\s*근무|휴일\s*근무|토요\s*근무|격주\s*(?:토|근무)",
    "출장·외근": r"출장|외근",
    "필수 자격": r"필수\s*(?:자격|요건|조건|사항)|자격증\s*(?:필수|소지자)|\(필수\)",
}

SITE_SUFFIXES = ("saramin.co.kr", "jobkorea.co.kr", "jumpit.co.kr", "linkareer.com", "wanted.co.kr", "catch.co.kr")
_last, _retry_until = {}, {}
_rate_lock = Lock()


def rate_key(host):
    host = (host or "").lower().rstrip(".")
    return next((site for site in SITE_SUFFIXES if host == site or host.endswith("."+site)), host)


def polite(host, sleep):
    key = rate_key(host)
    while True:
        with _rate_lock:
            now = time.monotonic()
            delay = max(_last.get(key, float("-inf")) + max(2.0, sleep), _retry_until.get(key, 0)) - now
            if delay <= 0:
                _last[key] = now
                return
        with span("rate_wait"):
            time.sleep(delay)


def retry_delay(value):
    if not value:
        return 0
    try:
        return max(0, int(value)) if value.isdigit() else max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, OverflowError, TypeError):
        return 0


def fetch(url, sleep, timeout=20, limit=1_500_000):
    final = url
    headers = {"User-Agent": UA, "Accept-Language": "ko,en;q=0.8"}

    def failed(code, reason):
        return {"ok": False, "code": code, "error": reason, "text": "", "final": url}

    try:
        origin = parse_https(url).hostname
        for hop in range(4):
            polite(origin, sleep)
            count("http.attempts")
            with span("request.http"), open_pinned(final, headers, timeout) as response:
                code = response.status
                count(f"http.status.{code}")
                origin_key = rate_key(origin)
                count(f"http.host.{origin_key if origin_key in SITE_SUFFIXES else 'other'}")
                retry_after = retry_delay(response.headers.get("Retry-After"))
                if code in {301, 302, 303, 307, 308}:
                    count("redirects")
                    location = response.headers.get("Location")
                    if retry_after > timeout:
                        return {**failed(code, "redirect_retry_after"), "retry_after": retry_after}
                    if retry_after:
                        with _rate_lock:
                            _retry_until[rate_key(origin)] = time.monotonic() + retry_after
                    if hop == 3 or not location:
                        return failed(0, "redirect_blocked")
                    target = urljoin(final, location)
                    if parse_https(target).hostname != origin:
                        return failed(0, "redirect_blocked")
                    final = target
                    continue
                if code != 200:
                    error = failed(code, f"HTTP {code}")
                    if retry_after:
                        error["retry_after"] = retry_after
                    return error
                with span("response_download"):
                    raw = response.read(limit + 1)
                if len(raw) > limit:
                    return failed(code, "response_too_large")
                if response.length not in (None, 0):
                    return failed(0, "incomplete_response")
                ctype = response.headers.get_content_charset()
                break
    except Exception as error:  # Keep URLs and credential-bearing error text out of diagnostics.
        if isinstance(error, TimeoutError):
            count("timeouts")
        return failed(0, type(error).__name__)
    text = None
    for enc in ([ctype] if ctype else []) + ["utf-8", "cp949"]:
        try:
            text = raw.decode(enc)
            break
        except Exception:
            continue
    if text is None:
        text = raw.decode("utf-8", "ignore")
    return {"ok": True, "code": code, "error": "", "text": text, "final": final}


def to_text(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", h)
    h = re.sub(r"(?is)<!--.*?-->", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|div|h\d|table|section|ul|ol)>", "\n", h)
    h = re.sub(r"(?i)</t[dh]>", "\t", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    h = re.sub(r"[  ]+", " ", h)
    h = re.sub(r" ?\n ?", "\n", h)
    h = re.sub(r"\n{2,}", "\n", h)
    return h.strip()


def find_flags(text):
    out = {}
    for name, pat in FLAG_PATTERNS.items():
        hits = []
        for m in re.finditer(pat, text, re.I):
            s = max(0, m.start() - 20)
            hits.append(text[s:m.end() + 20].replace("\n", " "))
            if len(hits) >= 3:
                break
        if hits:
            out[name] = hits
    return out


def strip_personal(text):
    """담당자 연락처로 보이는 전화번호·이메일은 저장하지 않는다."""
    text = re.sub(r"(?im)^.*(?:채용\s*담당자|담당자|문의처|연락처|담당\s*성명)\s*[:：]?.*$", "[담당자 정보 제거]", text)
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[이메일 제거]", text)
    text = re.sub(r"0\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}", "[전화번호 제거]", text)
    return text


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links=[]; self.current=None
    def handle_starttag(self, tag, attrs):
        if tag == 'a': self.current=[dict(attrs).get('href',''), '']
    def handle_data(self, data):
        if self.current is not None: self.current[1]+=data
    def handle_endtag(self, tag):
        if tag == 'a' and self.current is not None:
            self.links.append(self.current); self.current=None


def homepage_from_main(h):
    parser=Links(); parser.feed(h)
    candidates=[u for u,t in parser.links if '홈페이지' in t]
    for match in re.finditer('홈페이지', h):
        fragment=h[max(0,match.start()-100):match.end()+500]
        candidates += re.findall(r'href=["\'](https?://[^"\']+)',fragment,re.I)
    m=re.search(r"홈페이지\s*:\s*(https?://[^\s\"'<>]+|www\.[^\s\"'<>]+)",h)
    if m: candidates.insert(0,m.group(1))
    for u in candidates:
        u=html.unescape(u)
        if u.startswith('www.'): u='https://'+u
        parsed=urlparse(u)
        if parsed.scheme in ('http','https') and parsed.hostname and not parsed.hostname.endswith('saramin.co.kr'):
            return u
    return ''


def homepage_snippet(h):
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", h)
    desc = re.search(r"(?is)<meta[^>]+(?:name|property)=[\"'](?:description|og:description)[\"'][^>]*content=[\"']([^\"']*)", h) \
        or re.search(r"(?is)<meta[^>]+content=[\"']([^\"']*)[\"'][^>]+(?:name|property)=[\"'](?:description|og:description)", h)
    body = to_text(re.sub(r"(?is)<(nav|header|footer)[^>]*>.*?</\1>", " ", h))
    return {
        "title": strip_personal(html.unescape(title.group(1).strip()))[:150] if title else "",
        "description": strip_personal(html.unescape(desc.group(1).strip()))[:300] if desc else "",
        "body_head": strip_personal(body)[:1500],
    }


def read_input(path):
    raw = Path(path).read_bytes()
    txt = None
    for enc in ("utf-8-sig", "cp949"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    if txt is None:
        raise ValueError("CSV 인코딩은 UTF-8 또는 CP949여야 합니다.")
    reader = csv.DictReader(io.StringIO(txt))
    cols = reader.fieldnames or []
    rows = list(reader)
    name_c = next((c for c in NAME_COLS if c in cols), None)
    url_c = next((c for c in URL_COLS if c in cols), None)
    id_c = next((c for c in ID_COLS if c in cols), None)
    if not name_c or not (url_c or id_c):
        sys.exit(f"회사명/공고URL 열을 찾지 못했습니다. 열: {list(cols)}")
    return rows, name_c, url_c, id_c


def public_url(value):
    try:
        parsed = urlparse(value)
        if (parsed.scheme in {"http", "https"} and parsed.hostname
                and parsed.username is None and parsed.port in {None, 80, 443}):
            return parsed
    except ValueError:
        pass
    return None


def posting_ref(row, url_col, id_col):
    url = (row.get(url_col) or "").strip()
    supplied_id = (row.get(id_col) or "").strip()
    parsed = public_url(url)
    if parsed:
        for platform, (hosts, path) in EXTRA_POSTING_PATHS.items():
            if parsed.hostname in hosts:
                match = path.fullmatch(parsed.path)
                if match and (not supplied_id or supplied_id == match[1]):
                    return platform, match[1], url
                return "", "", ""
    if parsed and parsed.hostname in JOBKOREA_HOSTS:
        match = JOBKOREA_PATH.fullmatch(parsed.path)
        if match and (not supplied_id or supplied_id == match[1]):
            return "jobkorea", match[1], url
    elif not url or (parsed and (parsed.hostname == "saramin.co.kr" or parsed.hostname.endswith(".saramin.co.kr"))):
        match = re.search(r"[?&]rec_idx=([0-9]+)(?:&|$)", url)
        job_id = supplied_id or (match[1] if match else "")
        if job_id.isdigit():
            return "saramin", job_id, MAIN.format(id=job_id)
    return "", "", ""


def posting_id(row, url_col, id_col):
    return posting_ref(row, url_col, id_col)[1]


class JobKoreaBody(HTMLParser):
    """Capture only a recognized job description container, including image-only notices."""

    def __init__(self, matches=None):
        super().__init__(convert_charrefs=False)
        self.matches = matches or (lambda attrs: attrs.get("id") in {"detail-content", "secDetailRead"})
        self.root = None
        self.depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if self.root is None and self.matches(dict(attrs)):
            self.root = tag
        if self.root and (self.depth or not self.parts):
            self.depth += tag == self.root
            self.parts.append(self.get_starttag_text())

    def handle_startendtag(self, tag, attrs):
        if self.depth:
            self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        if self.depth:
            self.parts.append(f"</{tag}>")
            self.depth -= tag == self.root

    def handle_data(self, data):
        if self.depth:
            self.parts.append(data)

    def handle_entityref(self, name):
        self.handle_data(f"&{name};")

    def handle_charref(self, name):
        self.handle_data(f"&#{name};")


def is_jobkorea_frame(url, job_id):
    parsed = public_url(url)
    return (parsed is not None and parsed.hostname in JOBKOREA_HOSTS
            and parsed.path.lower().rstrip("/") == JOBKOREA_FRAME
            and parse_qs(parsed.query.lower()).get("gno") == [job_id])


def jobkorea_frame(page, base, job_id):
    for raw_src in re.findall(r"""(?i)\bsrc(?:\\?")?\s*[:=]\s*\\?["']([^"'<>\s]+)""", page):
        src = html.unescape(raw_src.rstrip("\\")).replace(r"\u0026", "&")
        url = urljoin(base, src)
        if is_jobkorea_frame(url, job_id):
            return url
    return ""


def job_metadata(page):
    for raw in re.findall(r"""(?is)<script\b[^>]*\btype=["']application/ld\+json["'][^>]*>(.*?)</script>""", page):
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
            return obj
    return {}


def jobkorea_body(page):
    parser = JobKoreaBody()
    parser.feed(page)
    parser.close()
    return "".join(parser.parts)


def jobkorea_result(get, url, job_id):
    result = get(url)
    status = response_status(result)
    if status != "ok":
        return result, status, "", url

    final_platform, final_id, _ = posting_ref({"url": result["final"]}, "url", None)
    if (final_platform, final_id) != ("jobkorea", job_id):
        return {**result, "error": "posting_url_mismatch"}, "fetch_failed", "", url

    metadata = job_metadata(result["text"])
    identifier = metadata.get("identifier")
    value = identifier.get("value") if isinstance(identifier, dict) else None
    if value is not None and str(value) != job_id:
        return {**result, "error": "posting_id_mismatch"}, "fetch_failed", "", url

    with span("html_parse"):
        body = jobkorea_body(result["text"])
    if body:
        return result, "ok", body, url

    frame = jobkorea_frame(result["text"], result["final"], job_id)
    if frame:
        result = get(frame)
        status = response_status(result)
        if status != "ok":
            return result, status, "", frame
        if not is_jobkorea_frame(result["final"], job_id):
            return {**result, "error": "detail_url_mismatch"}, "fetch_failed", "", frame
        with span("html_parse"):
            body = jobkorea_body(result["text"])
        if not body:
            result = {**result, "error": "detail_body_unavailable"}
        return result, "ok", body, frame

    description = metadata.get("description", "")
    if value is not None and isinstance(description, str) and re.search(r"담당\s*업무|주요\s*업무|직무\s*내용", to_text(description)):
        return result, "ok", description, url
    return {**result, "error": "detail_body_unavailable"}, "ok", "", url


def linkareer_body(page, job_id):
    match = re.search(r"""<script\b[^>]*\bid=["']__NEXT_DATA__["'][^>]*>(.*?)</script>""", page, re.S)
    if not match:
        return ""
    try:
        cache = json.loads(match[1])["props"]["pageProps"]["__APOLLO_STATE__"]
        reference = cache[f"Activity:{job_id}"]["detailText"]["__ref"]
        body = cache[reference]["text"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return ""
    return body if isinstance(body, str) else ""


def extra_site_result(get, url, platform, job_id):
    result = get(url)
    status = response_status(result)
    if status != "ok":
        return result, status, ""
    final_ref = posting_ref({"url": result["final"]}, "url", None)
    if final_ref[:2] != (platform, job_id):
        return {**result, "error": "posting_url_mismatch"}, "fetch_failed", ""

    page = result["text"]
    body = ""
    if platform == "linkareer":
        body = linkareer_body(page, job_id)
    elif platform in {"jumpit", "wanted"}:
        def matches(attrs):
            classes = attrs.get("class", "").split()
            if platform == "jumpit":
                return "position_info" in classes
            return any(name.startswith("JobContent_descriptionWrapper__") for name in classes)
        parser = JobKoreaBody(matches)
        parser.feed(page)
        parser.close()
        body = "".join(parser.parts)

    if not body:
        metadata = job_metadata(page)
        metadata_url = metadata.get("url")
        if isinstance(metadata_url, str) and metadata_url:
            meta_ref = posting_ref({"url": urljoin(url, metadata_url)}, "url", None)
            if meta_ref[:2] != (platform, job_id):
                return {**result, "error": "posting_url_mismatch"}, "fetch_failed", ""
        description = metadata.get("description")
        if isinstance(description, str) and re.search(r"담당\s*업무|주요\s*업무|직무\s*내용", to_text(description)):
            body = description
    if not body:
        result = {**result, "error": "detail_body_unavailable"}
    return result, status, body


SCHEMA = 2
TERMINAL = {'ok', 'image', 'mixed', 'empty', 'blocked', 'expired', 'invalid_input'}

def atomic_jsonl(path, rows):
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        for row in rows:
            with span("jsonl_serialization"):
                f.write(json.dumps(row, ensure_ascii=False)+'\n')
        with span("jsonl_fsync"):
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, path)


def load_cache(path):
    if not path.exists(): return {}
    # Atomic snapshots: corruption must be reported, never silently discarded.
    with path.open(encoding="utf-8") as stream:
        return {r["key"]: r for r in map(json.loads, stream) if r.get("schema") == SCHEMA}


def load_run(csv_path, folder):
    rows, name_col, url_col, id_col = read_input(csv_path)
    digest = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    path = Path(folder) / 'postings.jsonl'
    posts = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            post = json.loads(line)
            row_id = post["row_id"]
            if (post.get("schema") != SCHEMA or post.get("key") != f"{digest}:{row_id}"
                    or type(row_id) is not int or not 1 <= row_id <= len(rows) or row_id in posts):
                raise ValueError("수집 결과가 입력 CSV와 일치하지 않습니다. 새 폴더에서 수집하세요.")
            posts[row_id] = post
    return rows, name_col, url_col, id_col, posts


def response_status(response):
    text=to_text(response['text'])
    if response.get('code') in (401,403,429) or re.search(r'(?i)captcha|접근\s*(?:제한|차단)|자동입력\s*방지',text):
        return 'blocked'
    if re.search(r'로그인.{0,15}필요',text) and not (re.search(r'상세\s*요강|입사\s*지원',text) or re.search(r'<title>\s*\[[^]]+\].+? - 사람인\s*</title>',response['text'],re.S)):
        return 'blocked'
    if not response['ok']: return 'fetch_failed'
    if re.search(r'(?:마감된|삭제된|종료된)\s*(?:채용\s*)?공고|공고가\s*(?:마감|삭제|종료)',text): return 'expired'
    return 'ok'


def homepage_evidence(get, cache, url, record_hit):
    now = time.monotonic()
    cached = cache.pop(url, None)
    if cached and cached[0] > now:
        record_hit()
        cache[url] = cached
        return cached[1]
    hp = get(url, 'homepage')
    status = response_status(hp)
    evidence = {"status": status, "error": strip_personal(hp["error"]), "final_url": hp["final"]}
    if status == "ok":
        evidence.update(homepage_snippet(hp["text"]))
        cache[url] = (now + 900, evidence)
        if len(cache) > 128:
            cache.popitem(last=False)
    return evidence


def research_companies(posts, get, old_companies, skip_homepage=False, record_cache_hit=lambda: None,
                       on_progress=lambda _count: None):
    homepage_cache = OrderedDict()
    companies = {}
    for rec in posts:
        if rec['platform'] != 'saramin' or rec['status'] in {'blocked', 'invalid_input'}:
            continue
        pid, name = rec['posting_id'], rec['회사명']
        posting_url = MAIN.format(id=pid)
        # Until legal identity is verified, keep company data scoped to the posting.
        ck=f'saramin:{pid}'
        c=old_companies.get(ck)
        if c and c.get('status') in ('ok','blocked','no_homepage') and c.get('회사명')==name and not (c.get('skipped_homepage') and not skip_homepage):
            companies[ck]=c
            on_progress(len(companies))
            continue
        c=dict(schema=SCHEMA,key=ck,회사명=name,identity_status='동일 법인 미확인',homepage='',title='',description='',body_head='',error='',status='fetch_failed',fetched=time.strftime('%Y-%m-%d'),skipped_homepage=skip_homepage)
        main=get(posting_url, 'company_main'); state=response_status(main)
        if state=='ok':
            c['homepage']=homepage_from_main(main['text'])
            c['status']='no_homepage' if not c['homepage'] else 'ok'
            if c['homepage'] and not skip_homepage:
                c.update(homepage_evidence(get, homepage_cache, c['homepage'], record_cache_hit))
        else: c.update(status=state,error=strip_personal(main['error']))
        companies[ck]=c
        on_progress(len(companies))
    return companies


def collector_get(folder, sleep, cached_records=(), upstream_blocked=None, profiler=None, https_pool=None):
    failures = Counter()
    lock = Lock()
    blockfile = folder / "blocked_hosts.json"
    blocked = set()
    for path in (blockfile, upstream_blocked):
        if path and path.exists():
            blocked.update(rate_key(host) for host in json.loads(path.read_text(encoding="utf-8")))
    for row in cached_records:
        if row.get("status") == "blocked":
            for field in ("source_url", "final_url", "homepage"):
                if host := urlparse(row.get(field, "")).hostname:
                    blocked.add(rate_key(host))

    def get(url, kind="posting"):
        parsed = urlparse(url)
        if kind == "posting" and parsed.path.lower() == JOBKOREA_FRAME:
            kind = "iframe"
        host = rate_key(parsed.hostname)
        with lock:
            if host in blocked or failures[host] >= 3:
                if profiler:
                    profiler.count("site_stop_skips")
                return dict(ok=False,code=0,error="site_stopped",text="",final=url)
        token = CONTEXT.set(profiler)
        pool_token = CONNECTION_POOL.set(https_pool)
        try:
            if profiler:
                profiler.count("fetch."+kind)
            with span("request."+kind):
                result = fetch(url, max(2.0, sleep))
            with span("html_parse"):
                state = response_status(result)
            with lock:
                if (state == "blocked" or (result.get("code") == 503 and result.get("retry_after"))
                        or result.get("error") == "redirect_retry_after"):
                    blocked.add(host)
                    tmp = folder / "blocked_hosts.json.tmp"
                    tmp.write_text(json.dumps(sorted(blocked)), encoding="utf-8")
                    os.replace(tmp, blockfile)
                elif not result["ok"]:
                    failures[host] += 1
            return result
        finally:
            CONNECTION_POOL.reset(pool_token)
            CONTEXT.reset(token)
    return get


def site_results(selected, group_key, worker, workers):
    if workers == 1 or not selected:
        yield from map(worker, selected)
        return
    groups = defaultdict(list)
    for item in selected:
        groups[group_key(item)].append(item)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = {executor.submit(worker, group[0]): iter(group[1:]) for group in groups.values()}
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                rest = pending.pop(future)
                yield future.result()
                item = next(rest, None)
                if item is not None:
                    pending[executor.submit(worker, item)] = rest


def collect(csv_path, out, sleep=2.0, limit=0, rows_filter='', skip_homepage=False, *, company_mode=None, workers=2, detailed_profile=False, reuse_https=False):
    company_mode = company_mode or ("full" if skip_homepage else "deferred")
    if company_mode not in {"deferred", "full", "none"}:
        raise ValueError("Unknown company research mode")
    if workers not in (1, 2):
        raise ValueError("Choose one or two collector workers.")
    rows,name_c,url_c,id_c=read_input(csv_path)
    digest=hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    selected=[(n,r) for n,r in enumerate(rows,1) if not rows_filter or r.get('번호','') in rows_filter.split(',')]
    if limit: selected=selected[:limit]
    folder=Path(out); folder.mkdir(parents=True,exist_ok=True)
    pp,cp=folder/'postings.jsonl',folder/'companies.jsonl'
    old_posts,old_companies=load_cache(pp),load_cache(cp)
    with (folder / "list-review.jsonl").open("w", encoding="utf-8") as audit:
        for i, row in selected:
            fields = {key: row.get(key, "") for key in ("경력", "학력", "근무지역", "고용형태")}
            uncertain = any(not value or re.search(r"[/·,]|또는|무관", value) for value in fields.values())
            audit.write(json.dumps({"row_id": i, "status": "needs_detail" if uncertain else "collect",
                                    "original": fields, "rule": "list_metadata_only; no automatic exclusion"},
                                   ensure_ascii=False) + "\n")
    posts, companies = {}, {}
    counts, site_counts, storage = Counter(), Counter(), Counter()
    profiler = Profile(detailed_profile)
    reused = 0
    workers_active = Counter()
    worker_lock = Lock()
    research_target = company_done = 0
    phase = "postings"
    last_progress = None
    started, last_log = time.time(), 0
    progress_path = folder / "collect-progress.json"
    log_path = folder / "collect-diagnostics.log"

    def save_progress(log=False):
        nonlocal last_log
        now = time.time()
        with worker_lock:
            active = dict(workers_active)
        payload = dict(total=len(selected), started=started, updated=last_progress or started, statuses=dict(counts),
                       site_processed=dict(site_counts), site_total=dict(site_total),
                       reused=reused, phase=phase, workers=active, requests=profiler.counters(),
                       company_target=research_target, company_done=company_done, observed_at=now)
        tmp = progress_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(progress_path)
        if log and (now - last_log >= 30 or phase == "export"):
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, separators=(",", ":")) + "\n")
            last_log = now

    def group_key(item):
        platform, _, url = posting_ref(item[1], url_c, id_c)
        return rate_key(urlparse(url).hostname) or platform or "invalid"

    def process(item):
        n, r = item
        site = group_key(item)
        with worker_lock:
            workers_active[site] += 1
        token = CONTEXT.set(profiler if detailed_profile else None)
        try:
            return (*gather(n, r), site)
        finally:
            CONTEXT.reset(token)
            with worker_lock:
                workers_active[site] -= 1
                if not workers_active[site]:
                    del workers_active[site]

    def gather(n,r):
        key=f'{digest}:{n}'
        platform, pid, posting_url = posting_ref(r, url_c, id_c)
        name=(r.get(name_c) or '').strip()
        rec=old_posts.get(key)
        if (rec and rec.get('status') in TERMINAL and rec.get('platform') == platform
                and rec.get('posting_id') == pid and rec.get('회사명') == name and rec.get('row_id') == n):
            return rec, True
        else:
            rec=dict(schema=SCHEMA,key=key,row_id=n,posting_id=pid,platform=platform)
            rec['회사명']=name
            rec.update(fetched=time.strftime('%Y-%m-%d'),source_url=DETAIL.format(id=pid) if platform=='saramin' else posting_url,text='',flags={},image_posting=False,has_images=False,error='')
            if not pid or not name:
                rec.update(status='invalid_input',error='회사명 또는 지원 사이트의 공고 식별 정보 없음')
            else:
                if platform == 'jobkorea':
                    result, status, body, rec['source_url'] = jobkorea_result(get, posting_url, pid)
                elif platform in EXTRA_POSTING_PATHS:
                    result, status, body = extra_site_result(get, posting_url, platform, pid)
                else:
                    result = get(rec['source_url'])
                    status, body = response_status(result), result['text']
                with span("html_parse"):
                    text = strip_personal(to_text(body))
                imgs=bool(re.search(r'(?i)<img\b',body))
                if status=='ok':
                    status=('image' if len(text)<120 else 'mixed') if imgs else ('empty' if not text else 'ok')
                rec.update(status=status,error=strip_personal(result['error']),detail_ok=status in ('ok','mixed','image','empty'),
                           text=text if status in ('ok','mixed','image') else '',has_images=imgs,image_posting=status=='image',
                           text_len=len(text),flags=find_flags(text) if status in ('ok','mixed') else {},final_url=result['final'])
        return rec, False

    site_total = Counter(group_key(item) for item in selected)
    pool = HTTPSPool() if reuse_https else None
    try:
        with checkpoint(folder, digest, SCHEMA) as journal:
            old_posts.update({row["key"]: row for row in journal.records()})
            get = collector_get(folder, sleep, [*old_posts.values(), *old_companies.values()], profiler=profiler, https_pool=pool)
            save_progress(log=True)
            for rec, from_cache, site in site_results(selected, group_key, process, workers):
                size, serialize_time, commit_time = journal.write(rec)
                storage["checkpoint_rows"] += 1
                storage["checkpoint_payload_bytes"] += size
                profiler.observe("checkpoint_serialization", serialize_time)
                profiler.observe("sqlite_commit_and_sync", commit_time)
                posts[rec["key"]] = rec
                reused += from_cache
                counts[rec["status"]] += 1
                site_counts[site] += 1
                last_progress = time.time()
                save_progress(log=True)
        ordered_posts = sorted(posts.values(), key=lambda record: record["row_id"])
        if company_mode == "full":
            phase = "company_research"
            research_target = sum(r["platform"] == "saramin" and r["status"] not in {"blocked", "invalid_input"}
                                  for r in ordered_posts)
            save_progress(log=True)
            def company_progress(done):
                nonlocal company_done, last_progress
                company_done, last_progress = done, time.time()
                save_progress(log=True)

            company_start = time.perf_counter()
            companies = research_companies(ordered_posts, get, old_companies, skip_homepage,
                                          lambda: profiler.count("homepage_cache_hits"), company_progress)
            profiler.observe("company_research", time.perf_counter() - company_start)
    finally:
        if pool:
            pool.close()
    phase = "export"
    save_progress(log=True)
    token = CONTEXT.set(profiler if detailed_profile else None)
    try:
        with span("jsonl_export"):
            atomic_jsonl(pp, ordered_posts)
            atomic_jsonl(cp, companies.values())
    finally:
        CONTEXT.reset(token)
    report = profiler.report(storage)
    report["average_post_seconds"] = report["wall_seconds"] / len(posts) if posts else None
    (folder/"collect-profile.json").write_text(json.dumps(report), encoding="utf-8")
    summary=dict(company_mode=company_mode,input_rows=len(rows),selected_rows=len(selected),postings=len(posts),companies=len(companies),
                 statuses={s:sum(p['status']==s for p in posts.values()) for s in sorted({p['status'] for p in posts.values()})},
                 rows=[dict(row_id=p['row_id'],posting_id=p['posting_id'],platform=p.get('platform', 'saramin'),status=p['status']) for p in ordered_posts])
    tmp=folder/'summary.json.tmp'; tmp.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8'); os.replace(tmp,folder/'summary.json')
    print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False))
    return summary


def main():
    parser=argparse.ArgumentParser(description='지원 사이트 공고 수집 (표준 라이브러리)')
    parser.add_argument('csv'); parser.add_argument('--out',required=True)
    parser.add_argument('--sleep',type=float,default=2.0)
    parser.add_argument('--limit',type=int,default=0)
    parser.add_argument('--rows',default=''); parser.add_argument('--skip-homepage',action='store_true')
    parser.add_argument('--company-mode', choices=('deferred', 'full', 'none'))
    parser.add_argument('--companies-only', action='store_true',
                        help='Research explicitly selected rows from the existing verified JSONL export.')
    parser.add_argument('--workers', type=int, choices=(1, 2), default=2)
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--reuse-https', action='store_true')
    a=parser.parse_args()
    if a.companies_only:
        if not a.rows or not re.fullmatch(r"[1-9][0-9]*(?:,[1-9][0-9]*)*", a.rows):
            parser.error('--companies-only requires explicit --rows')
        folder = Path(a.out)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        step = manifest["steps"]["collect"]
        candidate = folder / "postings.jsonl"
        if (step.get("status") != "verified" or step.get("exit_code") != 0
                or candidate.is_symlink()
                or step["artifacts"].get(str(candidate.resolve())) != hashlib.sha256(candidate.read_bytes()).hexdigest()):
            parser.error("Company research requires a verified Collect artifact.")
        rows, _, _, _, posts = load_run(a.csv, folder)
        ids = list(dict.fromkeys(map(int, a.rows.split(','))))
        if len(posts) != len(rows) or any(i not in posts for i in ids):
            parser.error('Verified postings are missing or requested rows are out of range')
        research = folder / 'company-research'
        research.mkdir(mode=0o700, exist_ok=True)
        if research.is_symlink():
            parser.error('Invalid research output directory')
        get = collector_get(research, sleep=a.sleep, upstream_blocked=folder / 'blocked_hosts.json')
        output = research / 'companies.jsonl'
        saved = load_cache(output)
        companies = research_companies((posts[i] for i in ids), get, saved, a.skip_homepage)
        saved.update(companies)
        atomic_jsonl(output, saved.values())
        print(json.dumps({"companies": len(companies)}))
    else:
        collect(a.csv,a.out,a.sleep,a.limit,a.rows,a.skip_homepage,company_mode=a.company_mode, workers=a.workers,
                detailed_profile=a.profile, reuse_https=a.reuse_https)

if __name__=='__main__': main()
