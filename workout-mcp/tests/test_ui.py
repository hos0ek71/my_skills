"""Browser regression; run with pytest and playwright installed, Chromium available."""
import os
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture
def preview(tmp_path):
    from backend.demo import create
    from backend.service import Service,LocalRepo
    path=tmp_path/'demo.xlsm';create(path)
    svc=Service(LocalRepo(path),tmp_path/'draft.sqlite3')
    return svc

def test_mobile_view_and_recovery(preview):
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':393,'height':852},is_mobile=True,has_touch=True)
        def bridge(source,req):
            try:
                fn={'open_workout':preview.open,'get_routine':preview.routine,'get_draft':preview.draft,'save_draft':preview.save_draft,'prepare_save':preview.prepare,'commit_save':preview.commit}[req['name']]
                return {'structuredContent':fn(**req.get('arguments',{}))}
            except Exception as e: return {'isError':True,'content':[{'text':str(e)}]}
        page.expose_binding('testTool',bridge)
        html=(ROOT/'frontend/widget.html').read_text().replace(
            '<script type="module">',
            '<script>window.fetch=async (url,options)=>({ok:true,status:200,'
            'json:async()=>await window.testTool(JSON.parse(options.body))});</script><script type="module">',
        )
        page.set_content(html);page.get_by_role('button',name='가슴 · PUSH A').click()
        page.wait_for_selector('#exercises input')
        assert page.locator('#exercises input:not([type=checkbox])').count()==28
        a=page.get_by_label('바벨 인클라인 벤치프레스 1세트 중량',exact=True); ar=page.get_by_label('바벨 인클라인 벤치프레스 1세트 반복수',exact=True); b=page.get_by_label('체스트프레스 1세트 중량',exact=True)
        a.fill('52.5');ar.fill('11');b.fill('47');assert a.input_value()=='52.5' and ar.input_value()=='11'
        card=page.locator('section.card').filter(has=page.get_by_role('heading',name='바벨 인클라인 벤치프레스',exact=True));card.get_by_role('button',name='＋ 세트 추가').click();page.get_by_label('바벨 인클라인 벤치프레스 4세트 중량',exact=True).fill('55');card.get_by_role('button',name='4세트 삭제').click();card.get_by_role('button',name='＋ 세트 추가').click();assert page.get_by_label('바벨 인클라인 벤치프레스 4세트 중량',exact=True).input_value()=='55';card.get_by_role('button',name='4세트 삭제').click();assert a.input_value()=='52.5' and b.input_value()=='47'
        page.locator('#memo').fill('입력 유지 테스트');page.wait_for_function("document.getElementById('draftStatus').textContent.includes('임시 기록 저장됨')")
        page.goto("about:blank");page.set_content(html);page.get_by_role('button',name='가슴 · PUSH A').click();page.wait_for_selector('#exercises input');assert a.input_value()=='52.5' and b.input_value()=='47' and page.locator('#memo').input_value()=='입력 유지 테스트'
        for i in [2,3]:page.get_by_label(f'바벨 인클라인 벤치프레스 {i}세트 중량',exact=True).fill('52.5')
        card.get_by_role('checkbox').check();page.locator('#prepare').click();page.locator('#commit').wait_for(state='visible');page.locator('#commit').click();page.wait_for_function("document.getElementById('saveStatus').textContent.includes('테스트 사본 저장 및 재검증 완료')")
        assert a.input_value()=='52.5'
        browser.close()
