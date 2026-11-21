import json
import test_jobkorea
import unittest


class AdditionalSitesTests(unittest.TestCase):
    setUp = test_jobkorea.JobKoreaTests.setUp
    write = test_jobkorea.JobKoreaTests.write
    read = test_jobkorea.JobKoreaTests.read
    run_pages = test_jobkorea.JobKoreaTests.run_pages

    def test_collects_four_sites_and_ignores_other_activity(self):
        apollo = {'Activity:123': {'detailText': {'__ref': 'ActivityText:7'}},
                  'ActivityText:7': {'text': '<p>담당업무</p><p>Java API 개발</p>'},
                  'ActivityText:8': {'text': '다른 공고'}}
        next_data = json.dumps({'props': {'pageProps': {'__APOLLO_STATE__': apollo}}}, ensure_ascii=False)
        structured = json.dumps({'@type': 'JobPosting', 'description': '담당업무: Java API 개발'}, ensure_ascii=False)
        pages = {
            'https://jumpit.saramin.co.kr/position/123': '<div class="position_info"><dl><dt>주요업무</dt><dd>Java API 개발</dd></dl></div>',
            'https://linkareer.com/activity/123': f'<script id="__NEXT_DATA__">{next_data}</script>',
            'https://www.wanted.co.kr/wd/123': '<section class="JobContent_descriptionWrapper__abc"><h3>주요업무</h3>Java API 개발</section>',
            'https://www.catch.co.kr/NCS/RecruitInfoDetails/123': f'<script type="application/ld+json">{structured}</script>',
        }
        rows, _ = self.run_pages(
            [self.job_row(index, url) for index, url in enumerate(pages, 1)],
            lambda url, _: test_jobkorea.response(url, pages[url]),
        )
        self.assertEqual([row['platform'] for row in rows], ['jumpit', 'linkareer', 'wanted', 'catch'])
        for row in rows:
            self.assertEqual(row['status'], 'ok')
            self.assertIn('Java API 개발', row['text'])
            self.assertNotIn('다른 공고', row['text'])

    job_row = test_jobkorea.JobKoreaTests.job_row

    def test_rejects_redirect_to_another_posting(self):
        url = 'https://www.wanted.co.kr/wd/123'
        rows, _ = self.run_pages([self.job_row(1, url)], lambda actual, _: test_jobkorea.response(
            actual, '', final='https://www.wanted.co.kr/wd/999'))
        self.assertEqual(rows[0]['status'], 'fetch_failed')
        self.assertEqual(rows[0]['text'], '')

    def test_catch_summary_without_actual_responsibilities_is_empty(self):
        url = 'https://www.catch.co.kr/NCS/RecruitInfoDetails/123'
        body = '<script type="application/ld+json">{"@type":"JobPosting","description":"모집직무: 웹 개발\n학력무관"}</script>'
        rows, _ = self.run_pages([self.job_row(1, url)], lambda actual, _: test_jobkorea.response(actual, body))
        self.assertEqual(rows[0]['status'], 'empty')
