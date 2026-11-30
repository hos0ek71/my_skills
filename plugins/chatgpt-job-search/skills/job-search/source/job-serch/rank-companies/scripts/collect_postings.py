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
from collections import Counter
import argparse, csv, html, io, json, os, re, sys, time
import hashlib
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse, urljoin

# The harness runs with python -I, which removes the script's directory from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_http import open_pinned, parse_https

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

_last = {}


def polite(host, sleep):
    t = _last.get(host, 0)
    wait = sleep - (time.time() - t)
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.time()


def fetch(url, sleep, timeout=20, limit=1_500_000):
    final = url
    headers = {"User-Agent": UA, "Accept-Language": "ko,en;q=0.8"}

    def failed(code, reason):
        return {"ok": False, "code": code, "error": reason, "text": "", "final": url}

    try:
        origin = parse_https(url).hostname
        for hop in range(4):
            polite(origin, sleep)
            with open_pinned(final, headers, timeout) as response:
                code = response.status
                if code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if hop == 3 or not location:
                        return failed(0, "redirect_blocked")
                    target = urljoin(final, location)
                    if parse_https(target).hostname != origin:
                        return failed(0, "redirect_blocked")
                    final = target
                    continue
                if code != 200:
                    return failed(code, f"HTTP {code}")
                raw = response.read(limit + 1)
                if len(raw) > limit:
                    return failed(code, "response_too_large")
                if response.length not in (None, 0):
                    return failed(0, "incomplete_response")
                ctype = response.headers.get_content_charset()
                break
    except Exception as error:  # Keep URLs and credential-bearing error text out of diagnostics.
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
            f.write(json.dumps(row, ensure_ascii=False)+'\n')
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def load_cache(path):
    if not path.exists(): return {}
    # Atomic snapshots: corruption must be reported, never silently discarded.
    return {r['key']:r for r in map(json.loads,path.read_text(encoding='utf-8').splitlines()) if r.get('schema')==SCHEMA}


def load_run(csv_path, folder):
    rows, name_col, url_col, id_col = read_input(csv_path)
    digest = hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    path = Path(folder) / 'postings.jsonl'
    posts = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        post = json.loads(line)
        row_id = post['row_id']
        if (post.get('schema') != SCHEMA or post.get('key') != f'{digest}:{row_id}'
                or not 1 <= row_id <= len(rows) or row_id in posts):
            raise ValueError('수집 결과가 입력 CSV와 일치하지 않습니다. 새 폴더에서 수집하세요.')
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


def collect(csv_path, out, sleep=2.0, limit=0, rows_filter='', skip_homepage=False):
    rows,name_c,url_c,id_c=read_input(csv_path)
    digest=hashlib.sha256(Path(csv_path).read_bytes()).hexdigest()
    selected=[(n,r) for n,r in enumerate(rows,1) if not rows_filter or r.get('번호','') in rows_filter.split(',')]
    if limit: selected=selected[:limit]
    folder=Path(out); folder.mkdir(parents=True,exist_ok=True)
    pp,cp=folder/'postings.jsonl',folder/'companies.jsonl'
    old_posts,old_companies=load_cache(pp),load_cache(cp)
    posts={}; companies={}; failures={}
    counts = Counter()
    started, last_log = time.time(), 0
    progress_path = folder / "collect-progress.json"
    log_path = folder / "collect-diagnostics.log"

    def save_progress(log=False):
        nonlocal last_log
        now = time.time()
        payload = dict(total=len(selected), started=started, updated=now, statuses=dict(counts))
        tmp = progress_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(progress_path)
        if log and (now - last_log >= 30 or sum(counts.values()) == len(selected)):
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, separators=(",", ":")) + "\n")
            last_log = now

    save_progress(log=True)
    blockfile=folder/'blocked_hosts.json'
    blocked_hosts=set(json.loads(blockfile.read_text(encoding='utf-8'))) if blockfile.exists() else set()
    for cached in [*old_posts.values(),*old_companies.values()]:
        if cached.get('status')=='blocked':
            for field in ('source_url','final_url','homepage'):
                host=urlparse(cached.get(field,'')).hostname
                if host: blocked_hosts.add(host)
    def get(url):
        host=urlparse(url).hostname
        if host in blocked_hosts or failures.get(host,0)>=3:
            return dict(ok=False,code=0,error='site_stopped',text='',final=url)
        result=fetch(url,max(2.0,sleep))
        state=response_status(result)
        if state=='blocked':
            blocked_hosts.add(host)
            tmp=folder/'blocked_hosts.json.tmp'
            tmp.write_text(json.dumps(sorted(blocked_hosts)),encoding='utf-8')
            os.replace(tmp,blockfile)
        elif not result['ok']: failures[host]=failures.get(host,0)+1
        return result
    for n,r in selected:
        key=f'{digest}:{n}'
        platform, pid, posting_url = posting_ref(r, url_c, id_c)
        name=(r.get(name_c) or '').strip()
        rec=old_posts.get(key)
        if not rec or rec.get('status') not in TERMINAL or rec.get('platform', 'saramin') != platform:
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
                text=strip_personal(to_text(body))
                imgs=bool(re.search(r'(?i)<img\b',body))
                if status=='ok':
                    status=('image' if len(text)<120 else 'mixed') if imgs else ('empty' if not text else 'ok')
                rec.update(status=status,error=strip_personal(result['error']),detail_ok=status in ('ok','mixed','image','empty'),
                           text=text if status in ('ok','mixed','image') else '',has_images=imgs,image_posting=status=='image',
                           text_len=len(text),flags=find_flags(text) if status in ('ok','mixed') else {},final_url=result['final'])
        posts[key]=rec
        atomic_jsonl(pp,posts.values())
        counts[rec["status"]] += 1
        save_progress(log=True)
        if platform != 'saramin' or not name or rec['status']=='blocked': continue
        # Until legal identity is verified, keep company data scoped to the posting.
        ck=f'saramin:{pid}'
        c=old_companies.get(ck)
        if c and c.get('status') in ('ok','blocked','no_homepage') and c.get('회사명')==name and not (c.get('skipped_homepage') and not skip_homepage):
            companies[ck]=c
            atomic_jsonl(cp,companies.values()); continue
        c=dict(schema=SCHEMA,key=ck,회사명=name,identity_status='동일 법인 미확인',homepage='',title='',description='',body_head='',error='',status='fetch_failed',fetched=time.strftime('%Y-%m-%d'),skipped_homepage=skip_homepage)
        main=get(posting_url); state=response_status(main)
        if state=='ok':
            c['homepage']=homepage_from_main(main['text'])
            c['status']='no_homepage' if not c['homepage'] else 'ok'
            if c['homepage'] and not skip_homepage:
                hp=get(c['homepage']); hs=response_status(hp)
                c['status']=hs; c['error']=strip_personal(hp['error']); c['final_url']=hp['final']
                if hs=='ok': c.update(homepage_snippet(hp['text']))
        else: c.update(status=state,error=strip_personal(main['error']))
        companies[ck]=c; atomic_jsonl(cp,companies.values())
    atomic_jsonl(pp,posts.values()); atomic_jsonl(cp,companies.values())
    summary=dict(input_rows=len(rows),selected_rows=len(selected),postings=len(posts),companies=len(companies),
                 statuses={s:sum(p['status']==s for p in posts.values()) for s in sorted({p['status'] for p in posts.values()})},
                 rows=[dict(row_id=p['row_id'],posting_id=p['posting_id'],platform=p.get('platform', 'saramin'),status=p['status']) for p in posts.values()])
    tmp=folder/'summary.json.tmp'; tmp.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8'); os.replace(tmp,folder/'summary.json')
    print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False))
    return summary


def main():
    parser=argparse.ArgumentParser(description='지원 사이트 공고 수집 (표준 라이브러리)')
    parser.add_argument('csv'); parser.add_argument('--out',required=True)
    parser.add_argument('--sleep',type=float,default=2.0)
    parser.add_argument('--limit',type=int,default=0)
    parser.add_argument('--rows',default=''); parser.add_argument('--skip-homepage',action='store_true')
    a=parser.parse_args()
    collect(a.csv,a.out,a.sleep,a.limit,a.rows,a.skip_homepage)

if __name__=='__main__': main()
