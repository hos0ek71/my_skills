"""Convert locally saved recruitment listings to the reference CSV layout."""

import argparse
import csv
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urljoin, urlsplit


COLUMNS = (
    "번호", "페이지", "기업명", "공고명", "근무지역", "경력", "학력",
    "고용형태", "직무태그", "마감표시", "공고ID", "공고URL",
)
VOID_TAGS = set("area base br col embed hr img input link meta param source track wbr".split())
SARAMIN = "https://www.saramin.co.kr"
SARAMIN_JOB = "/zf_user/jobs/relay/view"
JOBKOREA = "https://www.jobkorea.co.kr"
LINKAREER = "https://linkareer.com"
WANTED = "https://www.wanted.co.kr"


def clean(text):
    return " ".join(text.split())


class Element:
    def __init__(self, tag, attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.classes = (self.attrs.get("class") or "").split()
        self.parts = []

    def find_all(self, tag=None, css=None):
        for child in self.parts:
            if isinstance(child, Element):
                if (tag is None or tag == child.tag) and (css is None or css in child.classes):
                    yield child
                yield from child.find_all(tag, css)

    def find(self, tag=None, css=None):
        return next(self.find_all(tag, css), Element(""))

    def find_id(self, id_value):
        return next((node for node in self.find_all() if node.attrs.get("id") == id_value), Element(""))

    def find_prefix(self, *prefixes):
        return next((node for node in self.find_all() if has_prefix(node, *prefixes)), Element(""))

    def text_parts(self):
        for part in self.parts:
            if isinstance(part, str):
                yield part
            elif part.tag not in {"script", "style", "template"}:
                yield from part.text_parts()

    def text(self):
        return " ".join(filter(None, map(clean, self.text_parts())))


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Element("")
        self.stack = [self.root]
        self.saved_url = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        element = Element(tag, attrs)
        self.stack[-1].parts.append(element)
        if tag not in VOID_TAGS:
            self.stack.append(element)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].parts.append(Element(tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, text):
        self.stack[-1].parts.append(text)

    def handle_comment(self, text):
        match = re.fullmatch(r"\s*saved from url=\(\d+\)(https?://\S+)\s*", text)
        if match and not self.saved_url:
            self.saved_url = match[1]

    def source_url(self):
        canonical = next(
            (link.attrs.get("href") for link in self.root.find_all("link")
             if link.attrs.get("rel") == "canonical"), "",
        )
        og_url = next(
            (meta.attrs.get("content") for meta in self.root.find_all("meta")
             if meta.attrs.get("property") == "og:url"), "",
        )
        return safe_url(self.saved_url) or safe_url(canonical) or safe_url(og_url)


def safe_url(value, base=""):
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        url = urljoin(base, value.strip())
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname and parsed.username is None:
            return url
    except ValueError:
        pass
    return ""


def query_value(url, key):
    values = parse_qs(urlsplit(url).query).get(key, [])
    return values[0] if values else ""


def numeric_id(value):
    return value if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) else ""


def has_prefix(node, *prefixes):
    return any(name.startswith(prefixes) for name in node.classes)


def detail_id(url, domain, path_pattern):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if host == domain or host.endswith("." + domain):
        match = re.fullmatch(path_pattern, parsed.path, re.IGNORECASE)
        if match:
            return match[1]
    return ""


def saramin_page(document, source):
    page = numeric_id(query_value(source, "recruitPage") or query_value(source, "page"))
    page = page or numeric_id(document.root.find(css="pagination").find("span", "page").text())
    if not page and urlsplit(source).path == "/zf_user/jobs/list/job-category":
        return "1"  # The initial saved search URL has no page parameter.
    return page


def saramin_renewed_scope(document):
    return document.root.find_id("default_list_wrap").find("section", "list_recruiting")


def saramin_renewed_rows(document, source):
    body = saramin_renewed_scope(document).find(css="list_body")
    page = saramin_page(document, source)
    rows = []
    for card in body.parts:
        if not isinstance(card, Element) or "list_item" not in card.classes:
            continue
        box = card.find(css="box_item")
        if not box.tag:  # In-list promotional tiles have no job box.
            continue
        link = box.find(css="job_tit").find("a", "str_tit")
        parsed = urlsplit(safe_url(link.attrs.get("href"), SARAMIN))
        job_id = ""
        if parsed.hostname in {"saramin.co.kr", "www.saramin.co.kr"} and parsed.path == SARAMIN_JOB:
            job_id = numeric_id(query_value(parsed.geturl(), "rec_idx"))
            card_id = card.attrs.get("id") or ""
            if card_id.startswith("rec-") and card_id != f"rec-{job_id}":
                job_id = ""
        info = box.find(css="recruit_info")
        rows.append({
            "페이지": page,
            "기업명": box.find(css="company_nm").find(css="str_tit").text(),
            "공고명": clean(link.attrs.get("title") or link.text()),
            "근무지역": info.find(css="work_place").text(),
            "경력": info.find(css="career").text(),
            "학력": info.find(css="education").text(),
            "직무태그": box.find(css="job_sector").text(),
            "마감표시": box.find(css="support_info").find(css="date").text(),
            "공고ID": job_id,
            "공고URL": f"{SARAMIN}{SARAMIN_JOB}?rec_idx={job_id}" if job_id else "",
        })
    return rows


def saramin_rows(document, source):
    main = document.root.find_id("recruit_info_list")
    scope = main if main.tag else document.root
    page = saramin_page(document, source)
    rows = []
    for card in scope.find_all("div", "item_recruit"):
        title_node = card.find(css="job_tit")
        link = title_node.find("a")
        url = safe_url(link.attrs.get("href"), SARAMIN)
        parsed = urlsplit(url)
        known_link = (
            parsed.hostname in {"www.saramin.co.kr", "saramin.co.kr"}
            and parsed.path == SARAMIN_JOB
        )
        if not (main.tag or known_link):
            continue
        title = (link.attrs.get("title") or "").strip() or "".join(link.text_parts()).strip()
        title = title or title_node.text()
        job_id = numeric_id(query_value(url, "rec_idx")) if known_link else ""
        fallback_id = numeric_id(card.attrs.get("value"))
        if known_link and fallback_id and job_id and fallback_id != job_id:
            job_id = ""
        elif known_link:
            job_id = job_id or fallback_id
        condition = card.find(css="job_condition")
        cells = [part.text() for part in condition.parts
                 if isinstance(part, Element) and part.tag == "span"]
        row = {
            "페이지": page,
            "기업명": card.find(css="corp_name").text(),
            "공고명": title,
            "직무태그": card.find(css="job_sector").text(),
            "마감표시": card.find(css="job_date").find(css="date").text(),
            "공고ID": job_id,
            "공고URL": f"{SARAMIN}{SARAMIN_JOB}?rec_idx={job_id}" if job_id else "",
        }
        if len(cells) >= 4:
            row.update(zip(("근무지역", "경력", "학력", "고용형태"), cells[:4]))
        rows.append(row)
    return rows


def jobkorea_page(document, source):
    current = document.root.find_id("dvGIPaging").find(css="now")
    page = numeric_id(current.attrs.get("data-page") or current.text())
    return page or numeric_id(query_value(source, "Page") or query_value(source, "page"))


def jobkorea_rows(document, source):
    page = jobkorea_page(document, source)
    rows = []
    for listing in document.root.find_all(css="tplJobList"):
        if "AgiList" in listing.classes:
            continue
        for card in listing.find_all("tr", "devloopArea"):
            body = card.find(css="tplTit")
            link = body.find("strong").find("a")
            url = safe_url(link.attrs.get("href"), JOBKOREA)
            parsed = urlsplit(url)
            job_id = detail_id(url, "jobkorea.co.kr", r"/recruit/gi_read/([0-9]+)(?:/ext)?/?")
            suffix = "/Ext" if parsed.path.lower().rstrip("/").endswith("/ext") else ""
            if not body.tag:  # Layout/separator row.
                continue
            row = {
                "페이지": page,
                "기업명": card.find(css="tplCo").find("a", "link").text(),
                "공고명": link.text(),
                "직무태그": " ".join(filter(None, (body.find(css="dsc").text(), card.find(css="time").text()))),
                "마감표시": card.find(css="date").text(),
                "공고ID": job_id,
                "공고URL": f"{JOBKOREA}/Recruit/GI_Read/{job_id}{suffix}" if job_id else "",
            }
            conditions = [node.text() for node in body.find(css="etc").find_all(css="cell")]
            if len(conditions) >= 4:
                row.update(zip(("경력", "학력", "근무지역", "고용형태"), conditions[:4]))
            rows.append(row)
    return rows


def linkareer_rows(document, source):
    page = numeric_id(query_value(source, "page"))
    experience_types = {"신입", "경력", "경력직", "신입·경력", "경력무관"}
    employment_types = {
        "인턴", "정규직", "계약직", "아르바이트", "파견직", "프리랜서", "채용전환형 인턴", "체험형 인턴",
    }
    rows = []
    for card in document.root.find("table", "recruit-list-table").find_all("tr"):
        link = card.find("a", "recruit-link")
        url = safe_url(link.attrs.get("href"), LINKAREER)
        job_id = detail_id(url, "linkareer.com", r"/activity/([0-9]+)/?")
        title = link.find(css="recruit-name").text()
        if not job_id or not title:
            continue
        types = [value.strip() for value in card.find(css="item-recruit-type").text().split(",")]
        rows.append({
            "페이지": page,
            "기업명": card.find(css="company-name").text(),
            "공고명": title,
            "근무지역": card.find(css="item-location").text(),
            "경력": ", ".join(value for value in types if value in experience_types),
            "고용형태": ", ".join(value for value in types if value in employment_types),
            "직무태그": link.find(css="recruit-category").text(),
            "마감표시": card.find(css="item-recruit-close").text(),
            "공고ID": job_id,
            "공고URL": f"{LINKAREER}/activity/{job_id}",
        })
    return rows


def jumpit_rows(document, source):
    rows = []
    for link in document.root.find_all("a"):
        title = link.find("h2", "position_card_info_title")
        if not title.tag:
            continue
        url = safe_url(link.attrs.get("href"), source)
        host = urlsplit(url).hostname
        job_id = detail_id(url, host, r"/position/([0-9]+)/?") if host in {
            "jumpit.saramin.co.kr", "jumpit.co.kr", "www.jumpit.co.kr"
        } else ""
        if not job_id:
            continue
        card = next((node for node in link.find_all("div") if title in node.parts), Element(""))
        company = card.find("div").text()
        lists = [node for node in card.parts if isinstance(node, Element) and node.tag == "ul"]
        conditions = [node.text() for node in lists[-1].find_all("li")] if len(lists) >= 2 else []
        deadline = next((span.text() for span in link.find_all("span")
                         if re.fullmatch(r"D-\d+|오늘마감|채용시\s*마감|상시채용", span.text())), "")
        rows.append({
            "기업명": company, "공고명": title.text(), "공고ID": job_id, "공고URL": url,
            "근무지역": conditions[0] if conditions else "",
            "경력": conditions[1] if len(conditions) >= 2 else "",
            "직무태그": lists[0].text() if len(lists) >= 2 else "", "마감표시": deadline,
        })
    return rows


def wanted_id(url):
    return detail_id(url, "wanted.co.kr", r"/wd/([0-9]+)/?")


def wanted_rows(document, source):
    rows = []
    for card in document.root.find_all("a"):
        url = safe_url(card.attrs.get("href"), WANTED)
        job_id = wanted_id(url)
        if not job_id:
            continue
        title = card.find_prefix("JobCard_title__", "job-card-position").text()
        title = title or clean(card.attrs.get("data-position-name") or "")
        if not title:
            continue
        company = card.find_prefix("JobCard_companyName__", "job-card-company-name").text()
        rows.append({
            "페이지": numeric_id(query_value(source, "page")),
            "기업명": company or clean(card.attrs.get("data-company-name") or ""),
            "공고명": title,
            "근무지역": card.find_prefix("JobCard_location__", "job-card-company-location").text(),
            "경력": card.find_prefix("JobCard_career__", "job-card-career").text(),
            "공고ID": job_id,
            "공고URL": f"{WANTED}/wd/{job_id}",
        })
    return rows


def as_list(value):
    return value if isinstance(value, list) else [value]


def string_value(value):
    if isinstance(value, str):
        return clean(value)
    if type(value) is int:
        return str(value)
    return ""


def field_values(value, field=None, separator=" · "):
    return separator.join(filter(None, (
        string_value(item.get(field)) if field and isinstance(item, dict) else string_value(item)
        for item in as_list(value)
    )))


def location_text(location):
    if not isinstance(location, dict):
        return string_value(location)
    address = location.get("address")
    if not isinstance(address, dict):
        return string_value(address) or string_value(location.get("name"))
    return " ".join(filter(None, (
        string_value(address.get("addressRegion")), string_value(address.get("addressLocality")),
    ))) or field_values(address.get("addressCountry"), "name")


def job_postings(value, item_url=""):
    if isinstance(value, list):
        for item in value:
            yield from job_postings(item, item_url)
    elif isinstance(value, dict):
        types = {string_value(item).rsplit("/", 1)[-1] for item in as_list(value.get("@type"))}
        if "JobPosting" in types:
            yield value, item_url
        else:
            for key in ("@graph", "mainEntity", "itemListElement"):
                yield from job_postings(value.get(key))
            yield from job_postings(value.get("item"), value.get("url", item_url))


def structured_rows(document, source):
    base = safe_url(document.root.find("base").attrs.get("href"), source) or source
    catch_id = detail_id(source, "catch.co.kr", r"/NCS/Recruit(?:InfoDetails|ZoomView)/([0-9]+)/?")
    rows = []
    for script in document.root.find_all("script"):
        if (script.attrs.get("type") or "").lower() != "application/ld+json":
            continue
        try:
            data = json.loads("".join(script.text_parts()))
        except json.JSONDecodeError:
            continue
        for job, item_url in job_postings(data):
            title = string_value(job.get("title")) or string_value(job.get("name"))
            if not title:
                continue
            experience = job.get("experienceRequirements")
            if isinstance(experience, dict):
                months = string_value(experience.get("monthsOfExperience"))
                experience = f"{months}개월" if months else experience.get("description")
            tags = field_values(job.get("occupationalCategory"), "name")
            date = string_value(job.get("datePosted"))
            rows.append({
                "기업명": field_values(job.get("hiringOrganization"), "name"),
                "공고명": title,
                "근무지역": " / ".join(filter(None, map(location_text, as_list(job.get("jobLocation"))))),
                "경력": field_values(experience),
                "학력": field_values(job.get("educationRequirements"), "credentialCategory"),
                "고용형태": field_values(job.get("employmentType")),
                "직무태그": " ".join(filter(None, (tags, f"등록일 {date}" if date else ""))),
                "마감표시": string_value(job.get("validThrough")),
                "공고ID": field_values(job.get("identifier"), "value") or catch_id,
                "공고URL": safe_url(job.get("url"), base) or safe_url(item_url, base) or (
                    source if catch_id else ""
                ),
            })
    return rows


def wanted_detail_rows(document, source):
    job_id = wanted_id(source)
    if not job_id:
        return []
    rows = [row for row in structured_rows(document, source) if wanted_id(row["공고URL"]) == job_id]
    header = [
        node.text() for node in document.root.find_prefix("JobHeader_JobHeader__").find_all("span")
        if has_prefix(node, "JobHeader_JobHeader__Tools__Company__Info__")
    ]
    due_time = document.root.find_prefix("JobDueTime_JobDueTime__").text()
    closed = document.root.find_prefix("JobContent_closedMessageWrapper__").text()
    for row in rows:
        row.update({"공고ID": job_id, "공고URL": f"{WANTED}/wd/{job_id}"})
        if len(header) == 2:
            row.update({"근무지역": header[0], "경력": header[1]})
        if "마감된 공고" in closed:
            row["마감표시"] = "마감"
        elif due_time.startswith("마감일 "):
            row["마감표시"] = due_time.removeprefix("마감일 ")
    return rows


def read_rows(path):
    if path.suffix.lower() == ".json":
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError("JSON은 공고 객체의 배열이어야 합니다")
        for row in rows:
            if (not isinstance(row, dict) or set(row) - set(COLUMNS[1:])
                    or any(not isinstance(value, str) for value in row.values())
                    or not clean(row.get("공고명", ""))):
                raise ValueError("JSON의 각 공고에는 공고명과 문자열 형식의 CSV 열만 사용하세요")
            if row.get("공고URL") and not safe_url(row["공고URL"]):
                raise ValueError("공고URL은 HTTP(S) 절대 주소여야 합니다")
        return rows
    rows, report = inspect_file(path, allow_unidentified=True)
    if report["status"] not in {"ok", "empty", "missing_fields"} or (not rows and report["status"] != "empty"):
        raise ValueError(f'자동 추출할 공고가 없습니다 ({report["status"]}). 저장된 공고 카드나 표를 확인하세요')
    return rows


def inspect_file(path, allow_unidentified=False):
    report = dict(name=path.name, status="invalid_format", site=None, structure=None,
                  source=None, page=None, cards=0, extracted=0, failed=0, missing_fields={},
                  duplicates=0)
    if path.suffix.lower() not in {".html", ".htm"}:
        return [], report
    try:
        data = path.read_bytes()
        report["sha256"] = hashlib.sha256(data).hexdigest()
        return inspect_html(data, report, allow_unidentified)
    except UnicodeError:
        return [], report
    except (OSError, ValueError, RecursionError) as exc:
        report.update(status="parse_error", error=type(exc).__name__)
        return [], report


def inspect_html(data, report, allow_unidentified):
    try:
        html = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        html = data.decode("cp949")
    if not re.search(r"(?i)<(?:!doctype\s+html|!--|[a-z][\w:-]*(?=[\s/>]))", html):
        return [], report
    document = Document(html)
    source = document.source_url()
    parsed = urlsplit(source)
    host = parsed.hostname or ""
    # Search queries can contain private values.
    listing_path = parsed.path if parsed.path in {
        "/zf_user/jobs/list/job-category", "/zf_user/search/recruit", "/recruit/joblist"
    } else ""
    report["source"] = f"{parsed.scheme}://{host}{listing_path}" if host else None
    if host in {"saramin.co.kr", "www.saramin.co.kr", "m.saramin.co.kr"}:
        report["site"] = "saramin"
    elif host in {"jobkorea.co.kr", "www.jobkorea.co.kr", "m.jobkorea.co.kr"}:
        report["site"] = "jobkorea"

    scope = document.root
    renewed = saramin_renewed_scope(document)
    classic = scope.find_id("recruit_info_list")
    if renewed.tag:
        scope = renewed
        adapters = (("saramin", "renewed", saramin_renewed_rows),)
    elif classic.tag or (report["site"] == "saramin" or not host) and scope.find(css="item_recruit").tag:
        scope = classic if classic.tag else scope
        adapters = (("saramin", "classic", saramin_rows),)
    elif scope.find(css="tplJobList").tag:
        adapters = (("jobkorea", "tplJobList", jobkorea_rows),)
    elif report["site"] in {"saramin", "jobkorea"} and (
            parsed.path.startswith("/zf_user/jobs/list/") or parsed.path.lower() == "/recruit/joblist"):
        adapters = ()
    else:
        adapters = (
            ("linkareer", "recruit-list-table", linkareer_rows),
            ("jumpit", "position-card", jumpit_rows),
            ("wanted", "detail", wanted_detail_rows),
            ("wanted", "job-card", wanted_rows),
            (None, "json-ld", structured_rows),
        )

    candidates = []
    for site, structure, adapter in adapters:
        candidates = adapter(document, source)
        if candidates or site in {"saramin", "jobkorea"}:
            report.update(site=site or report["site"], structure=structure)
            break
    if report["site"] == "saramin":
        report["page"] = saramin_page(document, source) or None
    elif report["site"] == "jobkorea":
        report["page"] = jobkorea_page(document, source) or None
    if report["page"] and report["site"] in {"saramin", "jobkorea"} and host and listing_path:
        query = parse_qs(parsed.query, keep_blank_values=True)
        if report["site"] == "saramin":
            # Normalize first-page defaults and discard observed pagination UI metadata.
            ui = {"page", "recruitPage", "panel_type", "isAjaxRequest", "type", "is_param",
                  "isSearchResultEmpty", "isSectionHome", "searchParamCount", "tab"}
            query.setdefault("page_count", ["50"])
            query.setdefault("sort", ["RL"])
        else:
            ui = {"page", "Page"}
        params = sorted((k, v) for k, v in query.items() if k not in ui)
        report["search"] = hashlib.sha256(repr((host, parsed.path, params)).encode()).hexdigest()[:16]

    rows = []
    required = ("기업명", "공고명", "공고ID", "공고URL")
    if allow_unidentified and report["structure"] == "json-ld":
        required = ("공고명",)  # Preserve the standalone JSON-LD export behavior.
    for row in candidates:
        missing = [key for key in required if not row.get(key)]
        if missing:
            for key in missing:
                report["missing_fields"][key] = report["missing_fields"].get(key, 0) + 1
        else:
            rows.append(row)
    status = "unsupported_structure"
    if candidates:
        status = "ok" if len(rows) == len(candidates) else "missing_fields"
    elif report["site"] in {"saramin", "jobkorea"}:
        marker_scopes = [scope] if report["structure"] else []
        if report["structure"] == "tplJobList":
            marker_scopes = [node for node in scope.find_all(css="tplJobList") if "AgiList" not in node.classes]
        empty_markers = ("no_result", "no_search", "no_search_result", "noList", "noData")
        if any(re.search(r"(?:검색 결과|채용정보|공고).{0,15}없", marker.text())
               for box in marker_scopes for css in empty_markers for marker in box.find_all(css=css)):
            status = "empty"
        elif report["structure"] and any(x.attrs.get("src") for x in scope.find_all("script")):
            status = "dynamic_content"
    report.update(status=status, cards=len(candidates), extracted=len(rows), failed=len(candidates) - len(rows))
    return rows, report


def page_anomalies(files):
    groups = {}
    for report in files:
        if report["status"] in {"ok", "empty", "missing_fields"} and report.get("search"):
            groups.setdefault(report["search"], set()).add(int(report["page"]))
    gaps = []
    for search, pages in groups.items():
        ordered = sorted(pages)
        intervals = [[left + 1, right - 1] for left, right in zip(ordered, ordered[1:]) if right > left + 1]
        if intervals:
            missing = [page for left, right in intervals for page in range(left, min(right + 1, left + 100))]
            gaps.append({"search": search, "missing": missing, "intervals": intervals})
    return gaps


def posting_key(row):
    parsed = urlsplit(row.get("공고URL", ""))
    if not parsed.hostname or not row.get("공고ID"):
        return None
    host = parsed.hostname.removeprefix("www.").removeprefix("m.")
    if host == "jumpit.saramin.co.kr":
        host = "jumpit.co.kr"
    return host, row["공고ID"]

def csv_value(text):
    text = text.strip()
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", type=Path, help="Save per-file extraction results and preserve valid rows.")
    args = parser.parse_args()

    rows, reports, seen = [], [], set()
    for path in args.sources:
        if args.report and path.suffix.lower() != ".json":
            extracted, report = inspect_file(path)
        else:
            try:
                extracted = read_rows(path)
                report = {"name": path.name, "status": "ok" if extracted else "empty",
                          "cards": len(extracted), "extracted": len(extracted), "failed": 0,
                          "duplicates": 0}
            except (OSError, ValueError, RecursionError) as error:
                if not args.report:
                    parser.exit(1, f"{path}: {error}\n")
                extracted = []
                report = {"name": path.name, "status": "parse_error", "error": type(error).__name__,
                          "cards": 0, "extracted": 0, "failed": 0, "duplicates": 0}
        for row in extracted:
            key = posting_key(row) if args.report else None
            if key and key in seen:
                report["duplicates"] += 1
                continue
            if key:
                seen.add(key)
            rows.append(row)
        reports.append(report)
        print(f'{path.name}: {len(extracted)}건 ({report["status"]})')
    if not rows and not args.report:
        parser.exit(1, "저장할 공고가 없습니다.\n")
    if args.report:
        with args.report.open("x", encoding="utf-8") as file:
            json.dump({"version": 1, "files": reports, "duplicates": sum(f["duplicates"] for f in reports),
                       "page_gaps": page_anomalies(reports), "unique_rows": len(rows)}, file, ensure_ascii=False)

    try:
        with args.output.open("x", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(COLUMNS)
            for number, row in enumerate(rows, 1):
                writer.writerow([number, *(csv_value(row.get(key, "")) for key in COLUMNS[1:])])
    except OSError as error:
        parser.exit(1, f"{args.output}: {error}\n")
    print(f"총 {len(rows)}건 → {args.output}")


if __name__ == "__main__":
    main()
