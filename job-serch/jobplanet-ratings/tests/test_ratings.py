import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ratings.py"
HEADER = ("row_id", "공고ID", "구간", "순위", "회사명", "공고 URL", "근무지")
ROWS = (
    ("2", "b", "순위권", "1", "(주)카카오", "https://example.org/2", "경기 성남시"),
    ("5", "e", "순위권", "2", "다 회사", "https://example.org/5", "서울 구로구"),
    ("1", "a", "순위권", "3", "주식회사 카카오", "https://example.org/1", "경기 성남시"),
    ("3", "c", "확인 필요", "", "나 회사", "https://example.org/3", "서울"),
    ("4", "d", "제외", "", "라 회사", "https://example.org/4", "서울"),
)


class RatingsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.ranking = self.folder / "순위_채용공고_2026-11-15.csv"
        with self.ranking.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(HEADER)
            writer.writerows(ROWS)

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)],
                              capture_output=True, text=True)

    def research(self, records):
        path = self.folder / "조사.json"
        path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        return path

    def records(self):
        return [
            {"회사명": "(주)카카오", "status": "확인", "jobplanet_name": "(주)카카오", "rating": 3.8,
             "industry_region": "IT/웹/통신∙제주", "employees": "3052명", "founded": "1995",
             "url": "https://www.jobplanet.co.kr/companies/12345"},
            {"회사명": "다 회사", "status": "후보 확인 필요", "note": "다회사(주) 서울, 다회사 부산"},
        ]

    def test_targets_only_ranked_companies_merged_by_name(self):
        out = self.folder / "대상.json"
        result = self.run_script("targets", self.ranking, "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        targets = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([(t["회사명"], t["row_ids"]) for t in targets],
                         [("(주)카카오", [2, 1]), ("다 회사", [5])])

    def test_writes_separate_csv_in_rank_order(self):
        result = self.run_script("write", self.ranking, self.research(self.records()),
                                 "--date", "2026-11-15")
        self.assertEqual(result.returncode, 0, result.stderr)
        output = Path(json.loads(result.stdout)["output"])
        self.assertEqual(output.name, "잡플래닛_채용공고_2026-11-15.csv")
        with output.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual([(r["순위"], r["평점"], r["상태"]) for r in rows],
                         [("1", "3.8", "확인"), ("2", "", "후보 확인 필요")])
        self.assertEqual(rows[0]["row_id"], "2, 1")
        self.assertEqual(rows[0]["확인일"], "2026-11-15")

    def test_rejects_missing_company_or_unsupported_rating(self):
        records = self.records()[:1]
        self.assertNotEqual(self.run_script("write", self.ranking, self.research(records),
                                            "--date", "2026-11-15").returncode, 0)
        records = self.records()
        records[0]["url"] = "https://example.org/kakao"
        self.assertNotEqual(self.run_script("write", self.ranking, self.research(records),
                                            "--date", "2026-11-15").returncode, 0)
        records = self.records()
        records[1]["rating"] = 4.0
        self.assertNotEqual(self.run_script("write", self.ranking, self.research(records),
                                            "--date", "2026-11-15").returncode, 0)
        self.assertFalse(list(self.folder.glob("잡플래닛_*.csv")))


if __name__ == "__main__":
    unittest.main()
