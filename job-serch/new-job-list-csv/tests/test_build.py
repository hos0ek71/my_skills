import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build.py"
SKILLS = Path(os.environ.get("JOB_SKILLS_DIR", Path.home() / ".codex" / "skills"))
EXTRACT = SKILLS / "html-job-list-to-csv" / "scripts" / "extract.py"


class NewJobListTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        # html-job-list-to-csv only, so the old comparator is never needed.
        self.skills = self.folder / "skills"
        self.skills.mkdir()
        (self.skills / "html-job-list-to-csv").symlink_to(EXTRACT.parents[1])

    def make_html(self, name, *postings):
        file = self.folder / name
        data = [
            {
                "@type": "JobPosting",
                "hiringOrganization": {"name": company},
                "title": title,
                "identifier": {"value": str(job_id)},
                "url": f"https://example.org/jobs/{job_id}",
            }
            for company, title, job_id in postings
        ]
        file.write_text(
            '<script type="application/ld+json">' + json.dumps(data) + "</script>",
            encoding="utf-8",
        )
        return file

    def applied(self, names, name="지원목록.json"):
        file = self.folder / name
        file.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
        return file

    def run_build(self, latest, output, applied=None):
        applied = applied or self.applied([])
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--skills-dir", str(self.skills),
             "--latest", *map(str, latest), "--applied", str(applied),
             "--output", str(output)],
            capture_output=True, text=True,
        )

    def read_csv(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    def report(self, result):
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_extracts_all_rows_when_applied_list_is_empty(self):
        first = self.make_html("1.html", ("가 회사", "백엔드", 11))
        second = self.make_html("2.htm", ("가 회사", "백엔드", 12), ("나 회사", "데이터", 13))
        output = self.folder / "채용공고.csv"

        result = self.run_build([first, second], output)

        self.assertEqual(result.returncode, 0, result.stderr)
        rows = self.read_csv(output)
        self.assertEqual([(row["번호"], row["공고ID"]) for row in rows],
                         [("1", "11"), ("2", "12"), ("3", "13")])
        self.assertEqual(self.report(result)["removed"], [])
        self.assertTrue(output.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_drops_applied_companies_with_legal_form_variants(self):
        latest = self.make_html(
            "최신.html",
            ("(주)카카오", "백엔드", 11), ("㈜ 나 회사", "프론트엔드", 12),
            ("다 회사", "데이터", 13), ("카카오뱅크", "서버", 14),
        )
        applied = self.applied(["주식회사 카카오", "나회사"])
        output = self.folder / "채용공고.csv"

        result = self.run_build([latest], output, applied)

        self.assertEqual(result.returncode, 0, result.stderr)
        rows = self.read_csv(output)
        self.assertEqual([(row["번호"], row["기업명"]) for row in rows],
                         [("1", "다 회사"), ("2", "카카오뱅크")])
        report = self.report(result)
        self.assertEqual([item["기업명"] for item in report["removed"]], ["(주)카카오", "㈜ 나 회사"])
        # A similar but different company stays and is flagged for a human check.
        self.assertEqual(report["similar_kept"][0]["기업명"], "카카오뱅크")

    def test_writes_header_when_every_posting_was_applied(self):
        latest = self.make_html("최신.html", ("가 회사", "백엔드", 11))
        output = self.folder / "채용공고.csv"

        result = self.run_build([latest], output, self.applied({"names": ["가 회사"]}))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_csv(output), [])
        self.assertEqual(len(output.read_text(encoding="utf-8-sig").strip().split(",")), 12)

    def test_writes_header_for_verified_empty_snapshot(self):
        empty = self.folder / "빈 목록.json"
        empty.write_text("[]", encoding="utf-8")
        output = self.folder / "채용공고.csv"

        result = self.run_build([empty], output)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_csv(output), [])

    def test_rejects_csv_as_latest_list(self):
        latest = self.folder / "목록.csv"
        latest.write_text("기존 목록", encoding="utf-8")
        output = self.folder / "채용공고.csv"

        result = self.run_build([latest], output)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HTML", result.stderr)
        self.assertFalse(output.exists())

    def test_rejects_malformed_applied_list(self):
        latest = self.make_html("최신.html", ("가 회사", "백엔드", 11))
        output = self.folder / "채용공고.csv"

        result = self.run_build([latest], output, self.applied({"회사": "가 회사"}))

        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())

    def test_extract_failure_does_not_create_a_result(self):
        good = self.make_html("최신.html", ("나 회사", "프론트엔드", 12))
        bad = self.make_html("비어 있는 HTML.html")
        output = self.folder / "채용공고.csv"

        result = self.run_build([good, bad], output)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn(bad.name, result.stderr)
        self.assertFalse(output.exists())

    def test_accepts_manual_json_in_the_original_page_order(self):
        manual = self.folder / "수동 추출.json"
        manual.write_text(json.dumps([{"기업명": "나 회사", "공고명": "프론트엔드"}]), encoding="utf-8")
        latest = self.make_html("최신.html", ("다 회사", "데이터", 15))
        output = self.folder / "채용공고.csv"

        result = self.run_build([manual, latest], output)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row["기업명"] for row in self.read_csv(output)], ["나 회사", "다 회사"])

    def test_keeps_existing_output(self):
        latest = self.make_html("최신.html", ("나 회사", "프론트엔드", 12))
        output = self.folder / "채용공고.csv"
        output.write_bytes(b"existing")

        result = self.run_build([latest], output)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn(output.name, result.stderr)
        self.assertEqual(output.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
