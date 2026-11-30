import argparse
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("job_search_harness", Path(__file__).parents[1] / "run.py")
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)

EMPTY = """<!-- saved from url=(0080)https://www.saramin.co.kr/zf_user/jobs/list/job-category -->
<div id="default_list_wrap"><section class="list_recruiting">
<div class="list_body"><p class="no_result">검색 결과가 없습니다.</p></div>
</section></div>"""


class FileIsolationTest(unittest.TestCase):
    def run_empty(self, extra=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        html = root / "empty.html"
        html.write_text(EMPTY, encoding="utf-8")
        files = [html]
        if extra:
            bad = root / "bad.html"
            bad.write_text(extra, encoding="utf-8")
            files.append(bad)
        applied = root / "applied.json"
        harness.save_json(applied, [])
        work = root / "work"
        harness.start(argparse.Namespace(out=work, resume=False, html=files, applied=applied, sleep=2,
                      notion_scope="지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"))
        judgments = root / "judgments.json"
        harness.save_json(judgments, [])
        finalize = argparse.Namespace(out=work, judgments=judgments, date=harness.date.today(),
                                      guro_estimate=False, weights=None)
        harness.finalize(finalize)
        return harness.read_json(work / "manifest.json")

    def test_verified_empty_results_through_all_scripts(self):
        state = self.run_empty()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["result"]["total"], 0)
        self.assertEqual(set(state["steps"]), {"build", "collect", "pack", "outputs"})
        self.assertTrue(all(step["status"] == "verified" for step in state["steps"].values()))

    def test_empty_page_with_unrecognized_peer_is_partial(self):
        state = self.run_empty("<html>unrecognized structure</html>")
        self.assertEqual(state["status"], "partial")
        self.assertEqual(state["extraction"]["files"][1]["status"], "unsupported_structure")
