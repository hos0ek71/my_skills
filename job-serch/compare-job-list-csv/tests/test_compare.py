import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare.py"
COLUMNS = (
    "번호", "페이지", "기업명", "공고명", "근무지역", "경력", "학력",
    "고용형태", "직무태그", "마감표시", "공고ID", "공고URL",
)


def posting(company, title, job_id="", url="", **fields):
    return {"기업명": company, "공고명": title, "공고ID": job_id, "공고URL": url, **fields}


class CompareJobListsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        self.previous = folder / "이전.csv"
        self.latest = folder / "최신.csv"
        self.output = folder / "신규.csv"

    def write_csv(self, path, rows, columns=COLUMNS, encoding="utf-8-sig"):
        with path.open("w", encoding=encoding, newline="") as file:
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            for number, row in enumerate(rows, 1):
                writer.writerow({"번호": number, **row})

    def run_compare(self, output=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.previous), str(self.latest),
             "--output", str(output or self.output)],
            capture_output=True, text=True,
        )

    def read_result(self):
        with self.output.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            self.assertEqual(tuple(reader.fieldnames), COLUMNS)
            return list(reader)

    def test_keeps_only_new_rows_in_latest_order_with_new_numbers(self):
        self.write_csv(self.previous, [
            posting("가 회사", "백엔드 개발자", "12", "https://www.saramin.co.kr/jobs?rec_idx=12"),
            posting("나 회사", "이전 공고명", "51", "https://www.jobkorea.co.kr/Recruit/GI_Read/51"),
            posting("이전 목록에만 있는 회사", "개발자"),
        ])
        self.write_csv(self.latest, [
            posting("새 회사", "데이터, 플랫폼 개발자", "51", "https://www.wanted.co.kr/wd/51", 페이지="3"),
            posting("가  회사", "백엔드 개발자", "13", "https://linkareer.com/activity/13"),
            posting("나 회사", "바뀐 공고명", "51", "https://jobkorea.co.kr/Recruit/GI_Read/51"),
            posting("새 회사", "데이터, 플랫폼 개발자", "52", "https://www.wanted.co.kr/wd/52"),
            posting("다 회사", "프론트엔드 개발자", 페이지="5", 마감표시="D-3"),
        ], columns=tuple(reversed(COLUMNS)), encoding="utf-8")
        original_inputs = (self.previous.read_bytes(), self.latest.read_bytes())

        result = self.run_compare()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("이전과 중복 2건", result.stdout)
        self.assertIn("최신 내 중복 1건", result.stdout)
        rows = self.read_result()
        self.assertEqual([row["공고명"] for row in rows], ["데이터, 플랫폼 개발자", "프론트엔드 개발자"])
        self.assertEqual([row["번호"] for row in rows], ["1", "2"])
        self.assertEqual([row["페이지"] for row in rows], ["3", "5"])
        self.assertEqual(rows[0]["공고URL"], "https://www.wanted.co.kr/wd/51")
        self.assertEqual(original_inputs, (self.previous.read_bytes(), self.latest.read_bytes()))
        self.assertTrue(self.output.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_matches_same_url_without_id_and_preserves_distinct_queries(self):
        self.write_csv(self.previous, [
            posting("가 회사", "원래 공고명", url="https://example.org/view?id=42"),
        ])
        self.write_csv(self.latest, [
            posting("가 회사", "새 공고명", url="https://example.org/view?id=42&utm_source=feed"),
            posting("나 회사", "독립 공고", url="https://example.org/view?id=43"),
        ])

        result = self.run_compare()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row["기업명"] for row in self.read_result()], ["나 회사"])

    def test_preserves_rows_with_no_comparable_fields(self):
        self.write_csv(self.previous, [posting("", "개발자", "17")])
        self.write_csv(self.latest, [posting("", "개발자", "17"), posting("", "개발자")])

        result = self.run_compare()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("식별 정보 부족 3건 (이전 1건, 최신 2건)", result.stdout)
        self.assertEqual(len(self.read_result()), 2)

    def test_writes_header_when_no_new_rows(self):
        self.write_csv(self.previous, [posting("가 회사", "개발자")])
        self.write_csv(self.latest, [posting("가 회사", "개발자")])

        result = self.run_compare()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_result(), [])
        self.assertIn("신규 0건", result.stdout)

    def test_rejects_incomplete_header_and_incomplete_rows(self):
        self.write_csv(self.previous, [])
        for content in ("번호,공고명\n", ",".join(COLUMNS) + "\n1,2,3\n"):
            with self.subTest(content=content):
                self.latest.write_text(content, encoding="utf-8")
                result = self.run_compare()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(self.latest.name, result.stderr)
                self.assertFalse(self.output.exists())

    def test_preserves_existing_output_including_an_input_path(self):
        self.write_csv(self.previous, [])
        self.write_csv(self.latest, [posting("가 회사", "개발자")])
        self.output.write_bytes(b"existing result")
        for path in (self.previous, self.latest, self.output):
            with self.subTest(path=path):
                original = path.read_bytes()
                result = self.run_compare(path)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
