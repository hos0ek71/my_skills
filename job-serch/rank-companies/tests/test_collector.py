import importlib.util
import csv
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

PATH = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'collect_postings.py'

def load():
    spec = importlib.util.spec_from_file_location('collector', PATH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name)
        self.input = self.base / 'in.csv'
        self.out = self.base / 'out'

    def write(self, rows):
        with self.input.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['번호', '회사명', '공고URL'])
            w.writeheader(); w.writerows(rows)

    def run_collect(self, rows, response=None, **options):
        self.write(rows)
        self.calls = []
        def fake(url, *a, **kw):
            self.calls.append(url)
            if isinstance(response, dict):
                return {**response, "final": url}
            text = response if response is not None and 'view-detail?' in url else ('<p>' + '백엔드 개발 '*50 + '</p>' if 'view-detail?' in url else '<a href="https://example.invalid">홈페이지</a>')
            return dict(ok=True,code=200,error='',text=text,final=url)
        with patch.object(self.m, 'fetch', side_effect=fake):
            self.m.collect(str(self.input), str(self.out), **options)
        return self.read('postings.jsonl')

    def read(self, name):
        p = self.out / name
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def row(self, n, pid='123', name='회사'):
        return {'번호':str(n), '회사명':name,'공고URL':f'https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={pid}' if pid else 'bad-url'}

    def test_default_does_not_request_company_main_or_homepage(self):
        rows = self.run_collect([self.row(1)])
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("view-detail?", self.calls[0])
        self.assertEqual(self.read("companies.jsonl"), [])

    def test_full_shares_homepage_response_without_merging_companies(self):
        self.run_collect([self.row(1,"123","회사A"), self.row(2,"124","회사B")], company_mode="full")
        self.assertEqual(self.calls.count("https://example.invalid"), 1)
        self.assertEqual({c["회사명"] for c in self.read("companies.jsonl")}, {"회사A", "회사B"})

    def test_missing_and_duplicate_rows_preserved(self):
        rows = self.run_collect([self.row(1),self.row(2),self.row(3,'')])
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[2]['status'],'invalid_input')
        self.assertEqual(len({r['key'] for r in rows}),3)

    def test_same_name_is_not_identity(self):
        self.run_collect([self.row(1,'123'),self.row(2,'124')], company_mode='full')
        self.assertEqual(len(self.read('companies.jsonl')),2)
        self.assertTrue(all(c['identity_status']=='동일 법인 미확인' for c in self.read('companies.jsonl')))

    def test_resume_repairs_company_gap(self):
        self.run_collect([self.row(1)], company_mode='full')
        (self.out/'companies.jsonl').unlink()
        self.run_collect([self.row(1)], company_mode='full')
        self.assertEqual(len(self.read('companies.jsonl')),1)
        self.assertFalse(any('view-detail?' in x for x in self.calls))

    def test_failed_gets_retried_blocked_does_not(self):
        rows = self.run_collect([self.row(1)], dict(ok=False,code=0,error="timeout",text=""))
        self.assertEqual(rows[0]["status"], "fetch_failed")
        self.run_collect([self.row(1)])
        self.assertTrue(any('view-detail?' in x for x in self.calls))
        self.run_collect([self.row(2,'124')],'<h1>CAPTCHA 인증이 필요합니다</h1>')
        self.assertEqual(self.read('postings.jsonl')[0]['status'],'blocked')
        self.run_collect([self.row(2,'124')])
        self.assertEqual(self.calls,[])

    def test_optional_login_does_not_block_public_posting(self):
        response=dict(ok=True,code=200,text='<title>[회사] 신입 채용 - 사람인</title><div id="dynamic-root"></div><p>지원자 통계는 로그인이 필요합니다</p>')
        self.assertEqual(self.m.response_status(response),'ok')

    def test_blocked_host_survives_resume(self):
        self.run_collect([self.row(1,'123'),self.row(2,'124')],'<h1>CAPTCHA 인증이 필요합니다</h1>')
        self.run_collect([self.row(1,'123'),self.row(2,'124')])
        self.assertEqual(self.calls,[])

    def test_complete_body_and_mixed_image(self):
        text = '업무 설명 '*1500 + '필수 자격증 소지자'
        rows = self.run_collect([self.row(1)],'<p>'+text+'</p><img src="job.png">')
        self.assertIn('필수 자격증',rows[0]['text'])
        self.assertTrue(rows[0]['has_images'])

    def test_redaction_everywhere(self):
        text='담당자: 홍길동\n전화 010-1234-5678 이메일 person@example.invalid'
        redacted=self.m.strip_personal(text)
        self.assertNotIn('홍길동',redacted)
        snippet=self.m.homepage_snippet('<title>회사</title><body>'+text+'</body>')
        self.assertNotIn('010-1234-5678',json.dumps(snippet,ensure_ascii=False))
        self.assertNotIn('person@',json.dumps(snippet))

    def test_homepage_anchor(self):
        self.assertEqual(self.m.homepage_from_main('<dt>홈페이지</dt><dd><a href="https://example.invalid">바로가기</a></dd>'),'https://example.invalid')

    def test_input_change_does_not_reuse_other_row(self):
        self.run_collect([self.row(1,'123')])
        rows=self.run_collect([self.row(1,'124')])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['posting_id'],'124')
        self.assertTrue(any('rec_idx=124' in u for u in self.calls))

if __name__=='__main__': unittest.main()
