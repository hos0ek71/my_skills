"""Minimal anonymized reproductions of saved result lists."""
import csv
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
EXTRACT = ROOT / "html-job-list-to-csv/scripts/extract.py"
BUILD = ROOT / "new-job-list-csv/scripts/build.py"
extract = runpy.run_path(str(EXTRACT))


def saramin(page, cards):
    url = f"https://www.saramin.co.kr/zf_user/jobs/list/job-category?page={page}&cat_mcls=2"
    return f"""<!-- saved from url=(0100){url} -->
    <div id="default_list_wrap"><section class="list_recruiting">
    <div class="list_body">{cards}</div></section></div>
    <aside>{card(999)}</aside>"""


def card(number, company="회사"):
    return f"""<div class="list_item" id="rec-{number}"><div class="box_item">
    <div class="company_nm"><span class="str_tit">{company}</span><span>부가정보</span></div>
    <div class="notification_info"><div class="job_tit">
    <a class="str_tit" href="/zf_user/jobs/relay/view?rec_idx={number}&amp;tracking=private">개발</a>
    </div><span class="job_sector">백엔드</span></div>
    <div class="recruit_info"><p class="work_place">서울</p><p class="career">신입</p>
    <p class="education">학력무관</p></div><div class="support_info"><span class="date">D-3</span></div>
    </div><div class="similar_recruit"><a href="/zf_user/jobs/relay/view?rec_idx=777">추천</a></div></div>"""


class SavedListings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def write(self, name, html):
        p = self.folder / name
        p.write_text(html, encoding="utf-8")
        return p

    def test_new_saramin_scoped_fields_and_identity(self):
        path = self.write("10.html", saramin(6, card(123)))
        rows = extract["read_rows"](path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["페이지"], "6")
        self.assertEqual(rows[0]["기업명"], "회사")
        self.assertEqual(rows[0]["경력"], "신입")
        self.assertFalse(rows[0].get("고용형태"))
        self.assertEqual(rows[0]["공고URL"], "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=123")

    def test_jobkorea_ext_not_ad(self):
        def row(number, suffix=""):
            return f"""<tr class="devloopArea"><td class="tplCo"><a class="link">회사</a></td>
              <td class="tplTit"><strong><a href="/Recruit/GI_Read/{number}{suffix}?tracking=x">
              개발</a></strong></td></tr>"""
        path = self.write("j.html", f"""<div id="dvGIPaging"><span class="now" data-page="4">4</span></div>
            <table class="tplJobList">{row(12)}{row(13, "/Ext")}</table>
            <table class="tplJobList AgiList">{row(99)}</table>""")
        rows = extract["read_rows"](path)
        self.assertEqual([(r["공고ID"], r["페이지"]) for r in rows], [("12", "4"), ("13", "4")])
        self.assertTrue(rows[-1]["공고URL"].endswith("/13/Ext"))

    def test_partial_build_audit_dedup_and_page_gap(self):
        sources = [
            self.write("2.html", saramin(1, card(123))),
            self.write("4.html", saramin(3, card(123) + card(124, ""))),
            self.write("10.html", "<html><body>Unknown archive</body></html>"),
            self.write("11.html", "invalid payload"),
            self.write("12.html", saramin(4, '<p class="no_result">검색 결과가 없습니다.</p>')),
            self.write("13.html", saramin(5, '<script src="/bundle.js"></script>')),
        ]
        applied = self.write("applied.json", "[]")
        report = self.folder / "report.json"
        output = self.folder / "out.csv"
        subprocess.run([sys.executable, str(BUILD), "--latest", *map(str, sources),
                        "--applied", str(applied), "--output", str(output),
                        "--skills-dir", str(ROOT), "--report", str(report)], check=True, capture_output=True)
        data = json.loads(report.read_text())
        self.assertEqual([f["status"] for f in data["files"]],
                         ["ok", "missing_fields", "unsupported_structure", "invalid_format", "empty", "dynamic_content"])
        self.assertEqual(data["duplicates"], 1)
        self.assertEqual(data["page_gaps"][0]["missing"], [2])
        with output.open(encoding="utf-8-sig") as f:
            self.assertEqual([r["공고ID"] for r in csv.DictReader(f)], ["123"])


if __name__ == "__main__":
    unittest.main()
