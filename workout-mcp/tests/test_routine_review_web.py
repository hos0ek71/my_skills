"""Routine review in the actual browser editor with synthetic Clerk and disposable PostgreSQL."""
import re

import pytest
from playwright.sync_api import expect

from test_agent_web import browser_page, chromium, hosted, open_pull_b, screenshot, tls, wait_saved


@pytest.mark.parametrize('width', [393, 1280])
def test_review_entry_only_for_selected_routine(hosted, browser_page, width):
    with hosted(enabled=False, review_enabled=True) as server:
        page = browser_page(server, width)
        button = page.get_by_role('button', name='이 루틴 점검하기')
        expect(button).to_be_hidden()
        open_pull_b(page)
        expect(button).to_be_visible(timeout=1200)
        button.click()
        expect(page.get_by_role('heading', name='PULL B 루틴 점검')).to_be_visible()
        expect(page.get_by_role('button', name='AI 채팅')).to_be_hidden()


@pytest.fixture
def report_web(hosted, monkeypatch):
    def analysis(snapshot, profile):
        assert snapshot['routine'] == 'PULL B'
        assert profile['goal'] == 'strength'
        axes = [{'axis': axis, 'title': title, 'status': 'ok', 'summary': '확정 기록을 비교했습니다.',
                 'evidence_ids': [axis], 'evidence': [{'id': axis, 'text': '합성 근거입니다.'}]}
                for axis, title in [('composition', '종목 구성'), ('volume', '운동 볼륨'),
                                    ('frequency', '운동 빈도'), ('progression', '점진적 과부하'),
                                    ('targets', '운동 목표'), ('balance', '루틴 균형')]]
        return {'source': 'local', 'axes': axes, 'keep': ['목표 유지'], 'uncertain': ['실제 순서 미기록'],
                'candidates': [
                    {'id': 'move-pulldown', 'exercise': '랫풀다운', 'kind': 'position', 'before': 1, 'after': 2,
                     'reason': '배치 점검', 'evidence_ids': ['composition']},
                    {'id': 'rest-row', 'exercise': '하이로우', 'kind': 'rest_seconds', 'before': 150, 'after': 180,
                     'reason': '휴식 목표 점검', 'evidence_ids': ['targets']},
                ]}
    monkeypatch.setattr('backend.routine_review_analysis.analyze', analysis)
    with hosted(enabled=False, review_enabled=True) as server:
        yield server


def open_report(page):
    open_pull_b(page)
    page.get_by_role('button', name='이 루틴 점검하기').click()
    review = page.get_by_role('region', name='PULL B 루틴 점검')
    review.get_by_label('운동 목표', exact=True).select_option('strength')
    review.get_by_role('button', name='분석하기').click()
    expect(review.get_by_text('목표 유지', exact=True)).to_be_visible()
    expect(review.get_by_text('실제 순서 미기록', exact=True)).to_be_visible()
    expect(review.locator('input[type=checkbox]')).to_have_count(2)
    return review


def test_select_preview_confirm_and_keep_draft(report_web, browser_page):
    page = browser_page(report_web)
    review = open_report(page)
    preview = review.get_by_role('button', name='선택한 변경 미리보기')
    expect(preview).to_be_disabled()
    assert not report_web.rows()['proposals']
    review.get_by_role('checkbox', name=re.compile('랫풀다운')).check()
    preview.click()
    expect(review.get_by_role('button', name='이 변경 적용')).to_be_visible()
    page.locator('#memo').fill('보존할 합성 운동 메모')
    wait_saved(page)

    sent = []
    def lose_first_confirm(route):
        sent.append(route.request.post_data_json['proposal_token'])
        response = route.fetch()
        assert response.ok
        if len(sent) == 1:
            route.abort()
        else:
            assert response.json()['already_applied']
            route.fulfill(response=response)

    page.route('**/api/agent/confirm', lose_first_confirm)
    approve = review.get_by_role('button', name='이 변경 적용')
    approve.click()
    expect(review).to_contain_text('다시')
    approve.click()
    expect(review).to_contain_text('적용했습니다')
    assert len(sent) == 2 and sent[0] == sent[1]
    assert report_web.rows()['proposals'] == [(1, 2)]
    with report_web.account() as service:
        pull = next(r for r in service.list_routines()['routines'] if r['id'] == 'PULL B')
        assert pull['exercises'][1]['name'] == '랫풀다운'
        assert next(e for e in pull['exercises'] if e['name'] == '하이로우')['rest_seconds'] == 150
    expect(page.locator('#memo')).to_have_value('보존할 합성 운동 메모')


def test_cancel_revision_and_failed_flush_do_not_confirm(report_web, browser_page):
    page = browser_page(report_web, 1280)
    review = open_report(page)
    review.get_by_role('checkbox', name=re.compile('랫풀다운')).check()
    review.get_by_role('button', name='선택한 변경 미리보기').click()
    review.get_by_role('button', name='선택 다시 하기').click()
    expect(review.get_by_role('button', name='이 변경 적용')).to_be_hidden()
    assert not report_web.rows()['proposals']
    panel = review.get_by_role('checkbox', name=re.compile('하이로우'))
    review.get_by_role('checkbox', name=re.compile('랫풀다운')).uncheck()
    panel.check()
    review.get_by_role('button', name='선택한 변경 미리보기').click()
    def fail_save(route):
        if route.request.post_data_json['name'] == 'save_draft':
            route.abort()
        else:
            route.continue_()
    page.route('**/api/tool', fail_save)
    calls = []
    page.on('request', lambda r: calls.append(r.url) if r.url.endswith('/confirm') else None)
    page.locator('#memo').fill('저장 실패 합성 메모')
    review.get_by_role('button', name='이 변경 적용').click()
    expect(review).to_contain_text('임시 기록을 저장하지 못했습니다')
    assert calls == []
    assert report_web.rows()['proposals'] == [(1, None)]
    expect(page.locator('#memo')).to_have_value('저장 실패 합성 메모')


@pytest.mark.parametrize('change', ['account', 'date'])
def test_late_analysis_cannot_replace_new_context(report_web, browser_page, change):
    page = browser_page(report_web)
    open_pull_b(page)
    page.get_by_role('button', name='이 루틴 점검하기').click()
    review = page.get_by_role('region', name='PULL B 루틴 점검')
    review.get_by_label('운동 목표', exact=True).select_option('strength')
    def change_before_read(route):
        response = route.fetch()
        assert response.ok
        if change == 'account':
            page.evaluate('window.switchAccount(null)')
        else:
            page.locator('#date').fill('2026-12-03')
        route.fulfill(response=response)
    page.route('**/api/routine-review/analyze', change_before_read)
    review.get_by_role('button', name='분석하기').click()
    expect(review).to_be_hidden()
    expect(page.get_by_text('목표 유지', exact=True)).to_have_count(0)
    assert not report_web.rows()['proposals']


def test_personal_review_six_axes_apply_without_model(hosted, browser_page):
    with hosted(enabled=False, review_enabled=True) as server:
        page = browser_page(server)
        open_pull_b(page)
        page.get_by_role('button', name='이 루틴 점검하기').click()
        review = page.get_by_role('region', name='PULL B 루틴 점검')
        review.get_by_label('운동 목표', exact=True).select_option('hypertrophy')
        review.get_by_label('우선 부위', exact=True).select_option('arms')
        review.get_by_text('주간 루틴 계획 (선택)').click()
        review.get_by_role('combobox', name=re.compile('PULL B 주간')).select_option('2')
        review.get_by_role('button', name='분석하기').click()
        for title in ('종목 구성', '운동 볼륨', '운동 빈도', '점진적 과부하', '운동 목표', '루틴 균형'):
            expect(review.locator('summary', has_text=title)).to_be_visible()
        check = review.get_by_role('checkbox', name=re.compile('시티드 컬.*종목 순서'))
        expect(check).not_to_be_checked()
        screenshot(page, 'routine-review-report-393')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        check.check()
        review.get_by_role('button', name='선택한 변경 미리보기').click()
        changes = review.get_by_role('region', name='선택한 변경 확인')
        expect(changes).to_contain_text('시티드 컬')
        screenshot(page, 'routine-review-preview-393')
        warnings = changes.locator('details')
        expect(warnings.locator('summary')).to_be_visible()
        expect(warnings.locator('li').first).to_be_hidden()
        assert server.rows()['proposals'] == [(1, None)]
        changes.get_by_role('button', name='이 변경 적용').click()
        expect(review).to_contain_text('적용했습니다')
        assert server.rows()['proposals'] == [(1, 2)]
        with server.account() as service:
            pull = next(r for r in service.list_routines()['routines'] if r['id'] == 'PULL B')
            assert pull['exercises'][0]['name'] == '시티드 컬 (머신)'
        assert not server.provider.sent


def test_mobile_review_explains_missing_exercise_data(hosted, browser_page):
    with hosted(enabled=False, review_enabled=True) as server:
        page = browser_page(server, 393)
        open_pull_b(page)
        page.get_by_role('button', name='이 루틴 점검하기').click()
        panel = page.get_by_role('region', name='PULL B 루틴 점검')
        panel.get_by_label('운동 목표', exact=True).select_option('strength')
        panel.get_by_role('button', name='분석하기').click()
        expect(panel.locator('#reviewFindings > ul li').filter(
            has_text=re.compile('시티드 컬.*기록 없음')).first).to_be_visible(timeout=3000)
