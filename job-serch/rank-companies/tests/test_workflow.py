import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
URL = "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx="


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.input = self.folder / "공고.csv"
        self.input.write_text(
            "번호,기업명,공고URL,공고명,근무지역,메모,구간\n"
            f"7,예시,{URL}101,백엔드 개발,서울 구로구,=1+1,원본\n"
            f"7,예시,{URL}102,현장 보조,서울 전체,,\n"
            f"8,다른 곳,{URL}103,시스템 운영,경기 광명시,,\n"
            f"9,미확인,{URL}104,기술지원,서울 전체,,\n"
            f"10,다른 곳,{URL}105,백엔드,서울 금천구,,\n",
            encoding="utf-8-sig",
        )
        self.original = self.input.read_bytes()
        self.scratch = self.folder / "scratch"
        self.scratch.mkdir()
        self.posts = [
            self.post(1, "ok", "백엔드 API 개발\n신입 지원 가능\n고객사 상주"),
            self.post(2, "ok", "장비 설치와 납품"),
            self.post(3, "image"),
            self.post(4, "blocked"),
            self.post(5, "ok", "백엔드 유지보수\n자격증 필수"),
        ]
        self.write_posts()
        self.assessments = self.folder / "assessments.json"

    def post(self, row_id, status, body=""):
        return {
            "key": f"{hashlib.sha256(self.original).hexdigest()}:{row_id}",
            "schema": 2,
            "row_id": row_id,
            "posting_id": str(100 + row_id),
            "source_url": f"{URL}{100 + row_id}",
            "fetched": "2026-11-07",
            "status": status,
            "text": body,
        }

    def write_posts(self):
        (self.scratch / "postings.jsonl").write_text(
            "".join(json.dumps(post, ensure_ascii=False) + "\n" for post in self.posts),
            encoding="utf-8",
        )

    def run_script(self, name, *args, check=True):
        return subprocess.run(
            [sys.executable, "-I", SCRIPTS / name, self.input, self.scratch, *args],
            check=check, text=True, capture_output=True,
        )

    def evidence(self, value, row_id, **extra):
        return {"value": value, "source": f"{URL}{100 + row_id}", **extra}

    def records(self):
        return [
            {"row_id": 1, "decision": "pass", "evidence": {
                "job": self.evidence("백엔드 API 개발", 1, score=5),
                "fit": self.evidence("신입 지원 가능", 1, score=4),
                "penalty": self.evidence("고객사 상주", 1),
            }},
            {"row_id": 2, "decision": "far", "evidence": {
                "decision": self.evidence("장비 설치와 납품", 2),
            }},
            {"row_id": 5, "decision": "exclude", "evidence": {
                "decision": self.evidence("자격증 필수, 사용자 제공 증빙 대조", 5),
            }},
        ]

    def export(self, records, *, check=True, options=("--guro-estimate",),
               scope="취업 기준 15/15 · 프로젝트 4/4"):
        self.assessments.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        return self.run_script(
            "build_outputs.py", self.assessments, "--date", "2026-11-07",
            "--notion-scope", scope, *options,
            check=check,
        )

    def read_csv(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))

    def test_batches_keep_distinct_row_ids_and_separate_statuses(self):
        self.run_script("pack_batches.py", "--size", "1")
        self.assertIn("#2", (self.scratch / "nonit_titles.md").read_text())
        self.assertIn("신입 지원 가능", (self.scratch / "batches/batch_01.md").read_text())
        statuses = (self.scratch / "unavailable.md").read_text()
        self.assertIn("image", statuses)
        self.assertIn("blocked", statuses)
        self.run_script("pack_batches.py", "--include", "2")
        self.assertIn("장비 설치와 납품", (self.scratch / "batches/batch_01.md").read_text())
        self.assertFalse((self.scratch / "batches/batch_02.md").exists())

    def test_export_preserves_rows_and_matches_score_evidence(self):
        result = json.loads(self.export(self.records()).stdout)
        ranked = self.read_csv(Path(result["ranking"]))
        evidence = self.read_csv(Path(result["evidence"]))
        self.assertEqual([row["row_id"] for row in ranked], ["1", "3", "4", "2", "5"])
        first = ranked[0]
        self.assertEqual((first["총점"], first["확인률"], first["순위"]), ("83.3", "60", "1"))
        self.assertEqual(first["원본:구간"], "원본")
        self.assertEqual(first["메모"], "'=1+1")
        self.assertEqual(first["같은 회사 다른 공고"], "")
        self.assertEqual(first["후기(직접 입력)"], "")
        self.assertEqual(first["Notion 조회"], "취업 기준 15/15 · 프로젝트 4/4")
        self.assertTrue(all(row["Notion 조회"] == first["Notion 조회"] for row in evidence))
        for removed in ("워라벨(후기)", "성장(후기)", "평점(후기)"):
            self.assertNotIn(removed, first)
        self.assertEqual(ranked[1]["수집상태"], "image")
        self.assertEqual(ranked[2]["수집상태"], "blocked")
        self.assertEqual(ranked[-1]["총점"], "")
        indexed = {(row["row_id"], row["항목"]): row for row in evidence}
        self.assertEqual(indexed["1", "통근"]["정보상태"], "합리적 추론")
        self.assertEqual(indexed["1", "감점"]["점수"], "-10")
        self.assertEqual(indexed["5", "하드필터"]["출처"], URL + "105")
        self.assertEqual(self.input.read_bytes(), self.original)
        self.assertNotEqual(json.loads(self.export(self.records()).stdout)["ranking"], result["ranking"])

    def test_missing_scoring_evidence_and_review_scores_fail_before_output(self):
        records = self.records()
        records[0]["evidence"]["job"].pop("source")
        self.assertNotEqual(self.export(records, check=False).returncode, 0)
        records = self.records()
        records[0]["evidence"]["review_work"] = self.evidence("개인 후기", 1, score=5)
        self.assertNotEqual(self.export(records, check=False).returncode, 0)
        self.assertFalse(list(self.folder.glob("순위_*.csv")))

    def test_rejects_malformed_notion_scope(self):
        for scope in ("취업 기준 전체", "취업 기준 16/15", "프로젝트 4/4 ·"):
            self.assertNotEqual(self.export(self.records(), check=False, scope=scope).returncode, 0)
        self.assertFalse(list(self.folder.glob("순위_*.csv")))

    def test_rejects_stale_collection_and_duplicate_judgments(self):
        records = self.records()
        self.assertNotEqual(self.export([*records, records[0]], check=False).returncode, 0)
        self.input.write_bytes(self.original + b"\n")
        self.assertNotEqual(self.run_script("pack_batches.py", check=False).returncode, 0)

    def test_rejects_posting_scores_for_unreviewed_images(self):
        records = self.records() + [{"row_id": 3, "decision": "pass", "evidence": {
            "job": self.evidence("시스템 운영", 3, score=4),
        }}]
        self.assertNotEqual(self.export(records, check=False).returncode, 0)
        records[-1]["image_reviewed"] = True
        self.assertEqual(self.export(records).returncode, 0)

    def test_multi_site_workplace_does_not_use_single_csv_region(self):
        records = self.records()
        records[0]["evidence"]["workplace"] = self.evidence("서울 구로구 또는 경기 광명시", 1)
        output = json.loads(self.export(records).stdout)
        first = self.read_csv(Path(output["ranking"]))[0]
        self.assertEqual(first["통근"], "")
        self.assertEqual(first["확인률"], "50")

    def test_custom_weights_keep_calculation_and_coverage_in_sync(self):
        weights = self.folder / "weights.json"
        weights.write_text(json.dumps({
            "job": 25, "fit": 25, "work": 14, "growth": 7, "commute": 10, "benefits": 7,
            "review_work": 6, "review_growth": 3, "review_rating": 3,
        }))
        output = json.loads(self.export(self.records(), options=("--weights", weights)).stdout)
        first = self.read_csv(Path(output["ranking"]))[0]
        self.assertEqual(first["확인률"], "50")
        self.assertEqual(first["총점"], "80.0")


if __name__ == "__main__":
    unittest.main()
