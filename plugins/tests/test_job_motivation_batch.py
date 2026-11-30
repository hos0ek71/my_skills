import json
import subprocess
import sys
import unittest
from pathlib import Path


CHECK = (Path(__file__).resolve().parents[1] /
         "chatgpt-job-motivation/skills/job-motivation/scripts/check_batch.py")


def check(batch):
    return subprocess.run([sys.executable, str(CHECK)], input=json.dumps(batch),
                          capture_output=True, text=True)


def sample():
    urls = ["https://jobs.example/17", "https://jobs.example/18", "https://jobs.example/s/17"]
    targets = [
        {"input": 1, "posting": "jobs.example:17", "role": "개발"},
        {"input": 2, "posting": "jobs.example:18", "role": "개발"},
        {"input": 3, "posting": "jobs.example:17", "role": "개발",
         "same_posting_source": "공유 링크의 최종 상세 URL https://jobs.example/17, 개발 행"},
    ]
    record = {"source": "경험 DB / 행 8", "kind": "row", "action": "재전송 오류 재현",
              "limits": "운영 배포는 팀원이 담당"}
    results = []
    for target in targets[:2]:
        url = urls[target["input"] - 1]
        results.append({
            "posting": target["posting"], "role": target["role"], "company": "예시물류",
            "job": {"state": "verified", "basis": "image", "image": "read",
                    "source": url + " 포스터 개발 행", "fact": "주문 중복 예방"},
            "business": {"state": "verified", "source": "공식 사업소개 2쪽", "fact": "출고 연동 운영"},
            "experience": {"state": "verified", "source": record["source"],
                           "fact": "공고의 중복 예방 업무에 주문 재전송 오류 재현 경험을 적용"},
            "status": "complete", "cover": "주문 재전송 오류를 재현한 경험을 출고 연동에 적용하고 싶습니다.",
            "resume": ["주문 재전송 오류를 재현했습니다.", "출고 지시의 중복을 예방하고 싶습니다."],
        })
    return {"urls": urls, "targets": targets, "experiences": [record], "results": results}


class BatchContractTests(unittest.TestCase):
    def test_separate_ids_and_roles_share_only_verified_company_facts_and_experience_cache(self):
        batch = sample()
        # One URL also contains a separate role. A duplicate URL repeats the original role.
        batch["targets"].append({"input": 1, "posting": "jobs.example:17", "role": "QA"})
        batch["results"].append({
            **batch["results"][0], "role": "QA", "status": "held", "cover": "", "resume": [],
            "experience": {"state": "partial"}, "reason": "개인 담당 범위 확인 필요",
        })
        batch["urls"].append("https://jobs.example/gone")
        batch["targets"].append({"input": 4, "posting": batch["urls"][-1], "role": "미확인"})
        batch["results"].append({
            "posting": batch["urls"][-1], "role": "미확인", "status": "failed",
            "job": {"state": "missing", "basis": "text", "image": "none"},
            "business": {"state": "missing"}, "experience": {"state": "missing"},
            "reason": "삭제된 공고이며 동일 원문을 찾지 못함",
        })
        batch["experiences"].append({"kind": "page", "source": "경력 요약", "action": "", "limits": "팀 성과만 기록"})
        result = check(batch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "inputs": 4, "expanded": 1, "duplicates": 1, "complete": 2, "held": 1, "failed": 1,
            "notion_rows_read": 1, "notion_pages_read": 1, "provided_sources": 0,
        })

    def assert_rejected(self, batch, message):
        result = check(batch)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse(result.stdout)

    def test_original_inputs_and_all_unique_targets_must_be_accounted_for(self):
        for mutation, message in [
            (lambda b: b["targets"].pop(), "input"),
            (lambda b: b["results"].pop(), "target"),
            (lambda b: b["results"].append(b["results"][0]), "duplicate"),
            (lambda b: b["results"][1].update(role="다른 직무"), "target"),
        ]:
            with self.subTest(message=message):
                batch = sample()
                mutation(batch)
                self.assert_rejected(batch, message)

    def test_different_url_requires_identity_evidence_for_deduplication(self):
        batch = sample()
        del batch["targets"][2]["same_posting_source"]
        self.assert_rejected(batch, "same_posting_source")
        batch["urls"][2] = batch["urls"][0]
        self.assertEqual(check(batch).returncode, 0)

    def test_supplied_excerpt_does_not_count_as_a_live_notion_read(self):
        batch = sample()
        batch["experiences"][0]["kind"] = "provided"
        result = check(batch)
        self.assertEqual(result.returncode, 0, result.stderr)
        counts = json.loads(result.stdout)
        self.assertEqual(counts["notion_rows_read"], 0)
        self.assertEqual(counts["notion_pages_read"], 0)
        self.assertEqual(counts["provided_sources"], 1)

    def test_all_three_verified_claims_require_an_actual_source_and_fact(self):
        for gate in ["job", "business", "experience"]:
            for field, value in [("state", "conflict"), ("source", " "), ("fact", "")]:
                with self.subTest(gate=gate, field=field):
                    batch = sample()
                    batch["results"][0][gate][field] = value
                    self.assert_rejected(batch, gate)

    def test_image_link_or_view_alone_cannot_verify_image_based_claim(self):
        for state in ["none", "linked", "viewed"]:
            with self.subTest(state=state):
                batch = sample()
                batch["results"][0]["job"]["image"] = state
                self.assert_rejected(batch, "image")
                batch["results"][0]["job"]["basis"] = "text"  # Same posting verified in full text.
                self.assertEqual(check(batch).returncode, 0)

    def test_experiences_require_a_real_cache_entry_and_individual_action(self):
        for mutation, message in [
            (lambda b: b["results"][0]["experience"].update(source="누락된 행"), "experience"),
            (lambda b: b["experiences"][0].update(action=""), "action"),
            (lambda b: b["experiences"][0].update(limits=""), "limits"),
            (lambda b: b["experiences"].append(b["experiences"][0]), "duplicate"),
        ]:
            with self.subTest(message=message):
                batch = sample()
                mutation(batch)
                self.assert_rejected(batch, message)

    def test_completed_and_unfinished_outputs_have_distinct_requirements(self):
        for changes, message in [
            ({"resume": ["하나"]}, "resume"), ({"cover": " "}, "cover"),
            ({"status": "held", "cover": "", "resume": []}, "reason"),
            ({"status": "failed", "reason": "원문 삭제"}, "draft"),
        ]:
            with self.subTest(changes=changes):
                batch = sample()
                batch["results"][0].update(changes)
                self.assert_rejected(batch, message)


if __name__ == "__main__":
    unittest.main()
