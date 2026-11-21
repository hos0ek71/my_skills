import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_collector

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
JOB = "https://www.jobkorea.co.kr/Recruit/GI_Read/123"
DETAIL = "https://www.jobkorea.co.kr/Recruit/GI_Read_Comt_Ifrm?Gno=123&hideMapView=false"


def response(url, body, *, final=None, code=200):
    return dict(ok=code == 200, code=code, error="" if code == 200 else f"HTTP {code}",
                text=body, final=final or url)


def job_page(description, extra="", job_id="123"):
    metadata = {"@type": "JobPosting", "identifier": {"value": job_id},
                "url": JOB.replace("123", job_id), "description": description}
    return ('<script type="application/ld+json">' + json.dumps(metadata, ensure_ascii=False)
            + '</script><nav>다른 공고 제목</nav>' + extra)


class JobKoreaTests(unittest.TestCase):
    setUp = test_collector.CollectorTests.setUp
    write = test_collector.CollectorTests.write
    read = test_collector.CollectorTests.read
    row = test_collector.CollectorTests.row

    def run_pages(self, rows, pages):
        self.write(rows)
        with patch.object(self.m, "fetch", side_effect=pages) as fetch:
            self.m.collect(self.input, self.out)
        return self.read("postings.jsonl"), [call.args[0] for call in fetch.call_args_list]

    def job_row(self, n=1, url=JOB):
        return {"번호": str(n), "회사명": "잡코리아 예시", "공고URL": url}

    def test_mixed_platforms_and_rank_export(self):
        saramin = self.row(1)
        main = job_page("요약", r'<script>self.__next_f.push([1,"{\"src\":\"/Recruit/GI_Read_Comt_Ifrm?Gno=123\u0026hideMapView=false\"}"])</script>')
        detail = '<nav>다른 공고</nav><div id="detail-content"><p>Python API 개발 및 단위 테스트</p><p>신입 가능</p><p>담당자: 홍길동</p></div>'

        def pages(url, _):
            if url == JOB:
                return response(url, main)
            if url == DETAIL:
                return response(url, detail)
            return response(url, '<p>Java 웹 개발</p>')

        rows, calls = self.run_pages([saramin, self.job_row(2)], pages)
        self.assertEqual([r['status'] for r in rows], ['ok', 'ok'])
        self.assertEqual(rows[1]['platform'], 'jobkorea')
        self.assertIn('Python API 개발', rows[1]['text'])
        self.assertNotIn('다른 공고', rows[1]['text'])
        self.assertNotIn('홍길동', rows[1]['text'])
        self.assertIn(DETAIL, calls)
        self.assertEqual(rows[1]['source_url'], DETAIL)

        judgments = self.base / 'judgments.json'
        judgments.write_text(json.dumps([
            {"row_id": 1, "decision": "insufficient"},
            {"row_id": 2, "decision": "pass", "evidence": {
                "job": {"value": "Python API 개발", "score": 5, "source": DETAIL},
                "fit": {"value": "신입 가능", "score": 4, "source": DETAIL + " | https://www.notion.so/example"},
            }},
        ], ensure_ascii=False), encoding='utf-8')
        subprocess.run([sys.executable, '-I', SCRIPTS / 'pack_batches.py', self.input, self.out], check=True, capture_output=True)
        result = subprocess.run([sys.executable, '-I', SCRIPTS / 'build_outputs.py', self.input, self.out,
                                 judgments, '--date', '2026-11-15',
                                 '--notion-scope', '취업 기준 15/15 · 프로젝트 4/4'], check=True, capture_output=True, text=True)
        paths = json.loads(result.stdout)
        with open(paths['ranking'], encoding='utf-8-sig', newline='') as f:
            first = next(csv.DictReader(f))
        self.assertEqual((first['공고 URL'], first['공고ID'], first['순위']), (JOB, '123', '1'))
        self.assertIn('https://www.notion.so/example', Path(paths['evidence']).read_text())

    def test_skips_mismatched_frame_and_rejects_wrong_posting(self):
        rows, calls = self.run_pages([self.job_row()], lambda url, _: response(
            url, job_page('요약', '<iframe src="/Recruit/GI_Read_Comt_Ifrm?Gno=999"></iframe>', job_id='999')))
        self.assertEqual(calls, [JOB])
        self.assertEqual(rows[0]['status'], 'fetch_failed')
        self.assertEqual(rows[0]['text'], '')

    def test_image_only_body_and_linked_external_path(self):
        external = JOB + '/Ext?siteCode=WN&sc='

        def pages(url, _):
            body = ('<iframe src="/Recruit/GI_Read_Comt_Ifrm?Gno=123&amp;hideMapView=false"></iframe>'
                    if url == external else '<div id="detail-content"><img src="job.jpg"></div>')
            return response(url, body)

        rows, calls = self.run_pages([self.job_row(url=external)], pages)
        self.assertEqual(calls, [external, DETAIL])
        self.assertEqual(rows[0]['status'], 'image')
        self.assertEqual(rows[0]['posting_id'], '123')

    def test_rejects_main_page_redirect_to_another_platform(self):
        saramin = self.row(1)['공고URL']
        rows, calls = self.run_pages([self.job_row()], lambda url, _: response(
            url, '<div id="detail-content">완전히 다른 공고</div>', final=saramin))
        self.assertEqual(calls, [JOB])
        self.assertEqual((rows[0]['status'], rows[0]['text']), ('fetch_failed', ''))

    def test_ignores_foreign_frame_and_generic_summary(self):
        main = job_page(
            "예시 회사에서 신입을 채용합니다. 자세한 조건은 공고를 확인하세요.",
            '<iframe src="https://other.example/Recruit/GI_Read_Comt_Ifrm?Gno=123"></iframe>',
        )
        rows, calls = self.run_pages([self.job_row()], lambda url, _: response(url, main))
        self.assertEqual(calls, [JOB])
        self.assertEqual((rows[0]['status'], rows[0]['text']), ('empty', ''))

    def test_frame_redirect_must_keep_the_job_id(self):
        def pages(url, _):
            if url == JOB:
                return response(url, job_page('요약', f'<iframe src="{DETAIL}"></iframe>'))
            return response(url, '<div id="detail-content">다른 공고</div>',
                            final=DETAIL.replace('Gno=123', 'Gno=999'))

        rows, calls = self.run_pages([self.job_row()], pages)
        self.assertEqual(calls, [JOB, DETAIL])
        self.assertEqual((rows[0]['status'], rows[0]['text']), ('fetch_failed', ''))

    def test_unsupported_url_with_numeric_id_does_not_fetch_saramin(self):
        self.input.write_text('번호,기업명,공고ID,공고URL\n1,다른 회사,123,https://example.com/jobs/123\n', encoding='utf-8')
        with patch.object(self.m, 'fetch') as fetch:
            self.m.collect(self.input, self.out)
        fetch.assert_not_called()
        self.assertEqual(self.read('postings.jsonl')[0]['status'], 'invalid_input')
