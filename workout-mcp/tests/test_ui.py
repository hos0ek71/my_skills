"""Browser regression; run with pytest and playwright installed, Chromium available."""
import json
import os
import re
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import pytest
from playwright.sync_api import expect, sync_playwright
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
        page.set_content(html)
        expect(page.get_by_role('button', name='가슴 · PUSH A')).to_be_visible()
        expect(page.get_by_role('button', name='📈 진행 상황 보기')).to_be_hidden()
        page.get_by_role('button',name='가슴 · PUSH A').click()
        page.wait_for_selector('#exercises input')
        assert page.locator('#exercises input:not([type=checkbox])').count()==28
        a=page.get_by_label('바벨 인클라인 벤치프레스 1세트 중량',exact=True); ar=page.get_by_label('바벨 인클라인 벤치프레스 1세트 반복수',exact=True); b=page.get_by_label('체스트프레스 1세트 중량',exact=True)
        a.fill('52.5');ar.fill('11');b.fill('47');assert a.input_value()=='52.5' and ar.input_value()=='11'
        card=page.locator('section.card').filter(has=page.get_by_role('heading',name='바벨 인클라인 벤치프레스',exact=True));card.get_by_role('button',name='＋ 세트 추가').click();page.get_by_label('바벨 인클라인 벤치프레스 4세트 중량',exact=True).fill('55');card.get_by_role('button',name='4세트 삭제').click();card.get_by_role('button',name='＋ 세트 추가').click();assert page.get_by_label('바벨 인클라인 벤치프레스 4세트 중량',exact=True).input_value()=='55';card.get_by_role('button',name='4세트 삭제').click();assert a.input_value()=='52.5' and b.input_value()=='47'
        page.locator('#memo').fill('입력 유지 테스트');page.wait_for_function("document.getElementById('draftStatus').textContent.includes('임시 기록 저장됨')")
        page.goto("about:blank");page.set_content(html);page.get_by_role('button',name='가슴 · PUSH A').click();page.wait_for_selector('#exercises input');assert a.input_value()=='52.5' and b.input_value()=='47' and page.locator('#memo').input_value()=='입력 유지 테스트'
        for i in [2,3]:page.get_by_label(f'바벨 인클라인 벤치프레스 {i}세트 중량',exact=True).fill('52.5')
        card.get_by_role('checkbox').check()
        page.locator('#prepare').click()
        page.locator('#commit').click()
        page.get_by_role('heading', name='저장 완료').wait_for()
        page.get_by_text('테스트 사본 저장 및 재검증 완료', exact=False).wait_for()
        assert a.input_value()=='52.5'
        browser.close()


DAY = '2026-11-30'
NEXT_DAY = '2026-12-01'
PULL_KEY = f'v1:PULL A:{DAY}'
PULL_ORDER = ['풀업', '티바로우', '케이블 로우', '벤트오버 레이즈']
REPLACED_ORDER = ['풀업', '티바로우', '로우머신', '벤트오버 레이즈']


@pytest.fixture
def workout_browser():
    html = (ROOT / 'frontend/widget.html').read_text().replace(
        '<script type="module">',
        '<script>window.fetch=async (_url,options)=>({ok:true,status:200,'
        'json:async()=>window.testTool(JSON.parse(options.body))});</script><script type="module">',
    )
    calls = []
    faults = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get('CHROMIUM_PATH') or
            ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None), args=['--no-sandbox'],
        )

        def new_page(service, width=393, **options):
            def bridge(_source, request):
                name = request['name']
                arguments = request.get('arguments', {})
                calls.append(deepcopy(request))
                try:
                    if name in faults:
                        return {'structuredContent': faults.pop(name)(arguments)}
                    if name == 'open_workout':
                        return {'structuredContent': {**service.open(arguments.get('routine')), 'date': DAY}}
                    method = {'get_routine': 'routine', 'get_draft': 'draft', 'save_draft': 'save_draft',
                              'prepare_save': 'prepare', 'commit_save': 'commit',
                              'get_progress': 'progress'}[name]
                    return {'structuredContent': getattr(service, method)(**arguments)}
                except Exception as error:
                    return {'isError': True, 'content': [{'text': str(error)}]}

            page = browser.new_page(viewport={'width': width, 'height': 852},
                                    is_mobile=width == 393, has_touch=width == 393, **options)
            page.expose_binding('testTool', bridge)
            return page

        yield new_page, html, calls, faults
        browser.close()


@pytest.fixture
def routine_editor(preview, monkeypatch, workout_browser):
    from backend.routines import default_internal
    from backend.service import goal

    routines = default_internal()
    routines['PULL A']['exercises'] = routines['PULL A']['exercises'][:4]
    monkeypatch.setattr(preview, 'routines', lambda: routines)
    read_plan = preview.routine
    recent = {'date': '2026-11-22', 'weight': '44', 'reps': [8, 8], 'unit': 'lb', 'bodyweight': False}

    def routine_with_history(routine):
        plan = read_plan(routine)
        for exercise in plan['exercises']:
            if exercise['name'] == '로우머신':
                exercise.update(history=recent, history_status='verified',
                                goal=goal(recent, exercise['count'], exercise['low'], exercise['high']))
        return plan

    monkeypatch.setattr(preview, 'routine', routine_with_history)
    new_page, html, calls, faults = workout_browser
    return preview, routines, lambda width=393: new_page(preview, width), html, calls, faults


@pytest.fixture
def hosted_routine(monkeypatch):
    from backend.neon_service import NeonWorkoutService
    from backend.postgres_store import PostgresWorkoutStore

    dsn = os.environ.get('WORKOUT_TEST_POSTGRES_DSN')
    if not dsn:
        pytest.skip('requires isolated test Postgres')
    owner = uuid4().hex
    monkeypatch.setattr('backend.postgres_store.owner_key', lambda: owner)
    monkeypatch.setattr('backend.neon_service.today', lambda: DAY)
    store = PostgresWorkoutStore(dsn)
    store.initialize()
    service = NeonWorkoutService(store)
    routines = service.list_routines()['routines']
    pull = next(routine for routine in routines if routine['id'] == 'PULL A')
    pull['exercises'] = pull['exercises'][:4]
    service.apply_routines(service.propose_routines(routines)['token'])
    return service


def open_pull(page, html):
    page.goto('about:blank')
    page.set_content(html)
    page.get_by_role('button', name='등 A · PULL A').click()
    expect(page.locator('#session')).to_be_visible()


def card_for(page, name):
    return page.locator('#exercises .card').filter(has=page.get_by_role('heading', name=name, exact=True))


def change_date(page, date):
    page.locator('#date').fill(date)
    expect(page.locator('#status')).to_have_text('루틴 조회 완료')
    expect(page.locator('#date')).to_have_value(date)
    expect(page.locator('#date')).to_be_enabled()


def saved(page):
    expect(page.locator('#draftStatus')).to_have_text('임시 기록 저장됨')


def record_by_name(draft, name):
    return next(record for record in draft['data']['records'] if record['name'] == name)


def replace_cable(routines):
    routines['PULL A']['exercises'][2] = ['로우머신', 2, 8, 12, 90]


def enter_pull_draft(page, html):
    open_pull(page, html)
    for i in range(1, 4):
        page.get_by_label(f'풀업 {i}세트 중량', exact=True).fill('0')
        page.get_by_label(f'풀업 {i}세트 반복수', exact=True).fill(str(12-i))
        page.get_by_label(f'티바로우 {i}세트 중량', exact=True).fill('33')
        page.get_by_label(f'티바로우 {i}세트 반복수', exact=True).fill('9')
    tbar = card_for(page, '티바로우')
    tbar.get_by_label('티바로우 중량 단위').select_option('kg')
    tbar.get_by_role('button', name='＋ 세트 추가').click()
    page.get_by_label('티바로우 4세트 반복수', exact=True).fill('7')
    tbar.get_by_role('button', name='3세트 삭제').click()
    card_for(page, '풀업').get_by_role('checkbox').check()
    tbar.get_by_role('checkbox').check()
    page.get_by_label('케이블 로우 1세트 중량', exact=True).fill('17')
    page.get_by_label('케이블 로우 3세트 중량', exact=True).fill('19')
    cable = card_for(page, '케이블 로우')
    cable.get_by_role('button', name='3세트 삭제').click()
    cable.get_by_role('checkbox').check()
    page.locator('#memo').fill('합성 초안 메모')
    saved(page)


@pytest.mark.parametrize('width', [393, 1280])
def test_routine_replacement_syncs_existing_draft(routine_editor, width):
    service, routines, new_page, html, calls, _ = routine_editor
    page = new_page(width)
    enter_pull_draft(page, html)
    edit_inactive_tbar_set(page, '57', '13')
    saved(page)
    original = service.draft(PULL_KEY)

    replace_cable(routines)
    open_pull(page, html)
    expect(page.locator('#exercises h2')).to_have_text(REPLACED_ORDER)
    expect(page.get_by_label('로우머신 1세트 중량 lb')).to_have_value('44')
    expect(page.get_by_label('로우머신 1세트 반복수')).to_have_value('9')
    expect(card_for(page, '로우머신').locator('.set input')).to_have_count(4)
    expect(card_for(page, '로우머신').get_by_role('checkbox')).not_to_be_checked()
    expect(page.get_by_label('풀업 1세트 반복수')).to_have_value('11')
    expect(card_for(page, '풀업').get_by_role('checkbox')).to_be_checked()
    expect(page.get_by_label('티바로우 1세트 중량 kg')).to_have_value('33')
    expect(card_for(page, '티바로우').get_by_role('checkbox')).to_be_checked()
    expect(page.locator('#progress')).to_have_text('2/4 완료')
    expect(page.locator('#preview')).not_to_contain_text('케이블 로우')
    expect(page.locator('#preview')).not_to_contain_text('57 kg × 13')
    expect(page.locator('#memo')).to_have_value('합성 초안 메모')
    expect(page.locator('#date')).to_have_value(DAY)
    saved(page)
    merged = service.draft(PULL_KEY)
    assert merged['revision'] == original['revision'] + 1
    for name in PULL_ORDER:
        assert record_by_name(merged, name) == record_by_name(original, name)
    assert merged['data']['date'] == DAY and merged['data']['routine'] == 'PULL A'
    assert {s['id'] for s in record_by_name(merged, '로우머신')['sets']}.isdisjoint(
        s['id'] for r in original['data']['records'] for s in r['sets'])

    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})")
    page.locator('#copy').click()
    expect(page.locator('#backup')).to_have_value(re.compile('보존 종목.*케이블 로우.*17.*19.*비활성', re.S))
    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    expect(page.locator('#confirmedSummary')).not_to_contain_text('57')
    [prepared] = [call['arguments']['payload'] for call in calls if call['name'] == 'prepare_save']
    assert [r['name'] for r in prepared['records']] == ['풀업', '티바로우']
    assert [(row['weight'], row['reps']) for row in prepared['records'][1]['sets']] == [
        ('33', '9'), ('33', '9'), ('33', '7'),
    ]
    page.locator('#commit').click()
    expect(page.get_by_role('heading', name='저장 완료')).to_be_visible()
    from backend.workbook import Workbook
    confirmed = {r['name']: r for r in Workbook(service.repo.read()[0]).entries() if r['date'] == DAY}
    assert set(confirmed) == {'풀업', '티바로우'}
    assert confirmed['티바로우']['reps'] == [9, 9, 7]


def test_routine_draft_recovers_through_reordering_removal_and_date_changes(routine_editor):
    service, routines, new_page, html, _, _ = routine_editor
    page = new_page()
    enter_pull_draft(page, html)
    original = service.draft(PULL_KEY)
    exercises = routines['PULL A']['exercises']
    exercises[1] = ['티바로우', 1, 5, 7, 60]
    open_pull(page, html)
    expect(card_for(page, '티바로우')).to_contain_text('목표 1세트 × 5~7회 · 휴식 1분')
    expect(card_for(page, '티바로우').locator('.set input')).to_have_count(6)
    assert service.draft(PULL_KEY) == original

    exercises.reverse()
    open_pull(page, html)
    expect(page.locator('#exercises h2')).to_have_text(PULL_ORDER[::-1])
    saved(page)
    reordered = service.draft(PULL_KEY)
    assert reordered['revision'] == original['revision'] + 1
    assert reordered['data']['records'] == original['data']['records'][::-1]

    exercises.append(['로우머신', 2, 8, 12, 90])
    open_pull(page, html)
    saved(page)
    assert page.locator('#exercises h2').all_text_contents() == [*PULL_ORDER[::-1], '로우머신']
    with_machine = service.draft(PULL_KEY)
    cable = exercises.pop(1)
    open_pull(page, html)
    saved(page)
    expect(page.locator('#exercises h2')).to_have_text(['벤트오버 레이즈', '티바로우', '풀업', '로우머신'])
    removed = service.draft(PULL_KEY)
    change_date(page, NEXT_DAY)
    assert service.draft(f'v1:PULL A:{NEXT_DAY}')['revision'] == 0
    expect(page.locator('#memo')).to_have_value('')
    expect(page.locator('#progress')).to_have_text('0/4 완료')
    change_date(page, DAY)
    expect(page.locator('#memo')).to_have_value('합성 초안 메모')
    page.locator('#back').click()
    page.get_by_role('button', name=re.compile('LEG')).click()
    expect(page.locator('#exercises h2')).to_have_text(['스쿼트'])
    expect(page.locator('#memo')).to_have_value('')
    assert service.draft(PULL_KEY) == removed

    exercises.insert(1, cable)
    open_pull(page, html)
    saved(page)
    restored = service.draft(PULL_KEY)
    assert restored['data'] == with_machine['data']
    expect(card_for(page, '케이블 로우').get_by_role('checkbox')).to_be_checked()
    expect(page.get_by_label('케이블 로우 1세트 중량')).to_have_value('17')
    open_pull(page, html)
    expect(page.locator('#draftStatus')).to_have_text('기존 임시 기록 복원됨')
    assert service.draft(PULL_KEY) == restored


@pytest.mark.parametrize('persist_first', [False, True])
def test_routine_draft_retries_same_snapshot_after_save_error(routine_editor, persist_first):
    service, routines, new_page, html, calls, faults = routine_editor
    page = new_page()
    enter_pull_draft(page, html)
    original = service.draft(PULL_KEY)
    replace_cable(routines)

    def fail_write(args):
        if persist_first:
            service.save_draft(**args)
        raise RuntimeError('합성 저장 오류')

    faults['save_draft'] = fail_write
    open_pull(page, html)
    expect(page.locator('#draftStatus')).to_contain_text('합성 저장 오류')
    expect(page.locator('#memo')).to_have_value('합성 초안 메모')
    page.locator('#retryDraft').click()
    saved(page)
    writes = [call['arguments'] for call in calls if call['name'] == 'save_draft']
    assert writes[-2] == writes[-1]
    assert service.draft(PULL_KEY)['revision'] == original['revision'] + 1


def edit_inactive_tbar_set(page, weight, reps):
    tbar = card_for(page, '티바로우')
    tbar.get_by_role('button', name='＋ 세트 추가').click()
    page.get_by_label('티바로우 3세트 중량 kg', exact=True).fill(weight)
    page.get_by_label('티바로우 3세트 반복수', exact=True).fill(reps)
    tbar.get_by_role('button', name='3세트 삭제').click()


@pytest.mark.parametrize('clipboard_fails', [False, True], ids=['clipboard', 'fallback'])
def test_routine_draft_conflict_keeps_local_inputs_for_backup(routine_editor, clipboard_fails):
    service, routines, new_page, html, _, faults = routine_editor
    other = new_page()
    enter_pull_draft(other, html)
    page = new_page()
    replace_cable(routines)
    original = service.draft(PULL_KEY)

    def concurrent_write(args):
        service.save_draft(PULL_KEY, args['revision'], {**original['data'], 'memo': '다른 화면 메모'})
        return service.save_draft(**args)

    faults['save_draft'] = concurrent_write
    open_pull(page, html)
    expect(page.locator('#draftStatus')).to_contain_text('덮어쓰기 차단')
    expect(page.locator('#draftStatus')).to_contain_text('복사')
    expect(page.locator('#memo')).to_have_value('합성 초안 메모')
    expect(page.locator('#exercises h2')).to_have_text(REPLACED_ORDER)
    edit_inactive_tbar_set(page, '61', '13')
    expect(page.locator('#draftStatus')).to_contain_text('덮어쓰기 차단')

    page.evaluate('''reject => {
      Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
        writeText: async (text) => {
          if (reject) throw new Error('합성 클립보드 쓰기 실패');
          window.copiedDraft = text;
        },
      }});
    }''', clipboard_fails)
    page.locator('#copy').click()
    if clipboard_fails:
        expect(page.locator('#status')).to_contain_text('직접 복사')
        expect(page.locator('#backup')).to_be_visible()
        copied = page.locator('#backup').input_value()
        assert page.locator('#backup').evaluate('area => area.value.slice(area.selectionStart, area.selectionEnd)') == copied
    else:
        expect(page.locator('#status')).to_have_text('임시 기록 복사됨')
        expect(page.locator('#backup')).to_be_hidden()
        copied = page.evaluate('window.copiedDraft')

    [tbar] = [line for line in copied.splitlines() if line.startswith('티바로우:')]
    assert tbar == '티바로우: 33 kg × 9 / 33 kg × 9 / 61 kg × 13 (비활성) / 33 kg × 7'
    assert '메모: 합성 초안 메모' in copied
    expect(page.locator('#preview')).not_to_contain_text('61 kg × 13')
    current = service.draft(PULL_KEY)
    assert current['revision'] == original['revision'] + 1
    assert current['data']['memo'] == '다른 화면 메모'
    assert record_by_name(current, '티바로우') == record_by_name(original, '티바로우')


@pytest.mark.parametrize('width', [393, 1280])
def test_progress_view_preserves_draft_and_shows_confirmed_history(hosted_routine, workout_browser, width):
    service = hosted_routine
    payload = {'routine': 'PULL A', 'date': '2026-11-23', 'records': [
        {'name': '티바로우', 'sets': [{'weight': '30', 'reps': '10', 'unit': 'kg'}] * 3},
    ]}
    assert service.commit(service.prepare(payload)['token'])['state'] == 'verified'
    new_page, html, calls, _ = workout_browser
    page = new_page(service, width)
    open_pull(page, html)
    expect(card_for(page, '티바로우').get_by_text('총 30회', exact=False)).to_be_visible()

    page.get_by_label('티바로우 1세트 반복수', exact=True).fill('12')
    page.locator('#memo').fill('진행 조회 전 초안')
    page.locator('#back').click()
    page.get_by_role('button', name='📈 진행 상황 보기').click()
    before = service.draft(PULL_KEY)
    expect(page.locator('#progressList')).to_be_visible()
    page.locator('#progressList').get_by_role('button', name=re.compile(r'티바로우')).click()
    expect(page.get_by_role('img', name='티바로우 날짜별 목표 세트 총 반복수')).to_be_visible()
    expect(page.locator('#progressDetail').get_by_role('table')).to_contain_text('26-11-23')
    assert service.draft(PULL_KEY) == before
    assert before['data']['memo'] == '진행 조회 전 초안'
    queries = [item.get('arguments', {}) for item in calls if item['name'] == 'get_progress']
    assert queries == [{}, {'exercise': '티바로우'}]

    page.get_by_role('button', name='← 종목 목록').click()
    expect(page.locator('#progressList')).to_be_visible()
    page.locator('#progressBack').click()
    page.get_by_role('button', name='등 A · PULL A').click()
    expect(page.get_by_label('티바로우 1세트 반복수', exact=True)).to_have_value('12')
    expect(page.locator('#memo')).to_have_value('진행 조회 전 초안')
    assert service.draft(PULL_KEY) == before


def test_progress_navigation_waits_for_draft_conflict_recovery(hosted_routine, workout_browser):
    service = hosted_routine
    new_page, html, calls, _ = workout_browser
    page = new_page(service)
    open_pull(page, html)
    page.get_by_label('티바로우 1세트 반복수', exact=True).fill('12')
    saved(page)
    before = service.draft(PULL_KEY)
    service.save_draft(PULL_KEY, before['revision'], {**before['data'], 'memo': '다른 화면'})
    page.locator('#memo').fill('복사할 로컬 메모')
    page.locator('#back').click()
    expect(page.locator('#draftStatus')).to_contain_text('덮어쓰기 차단')
    expect(page.locator('#session')).to_be_visible()
    expect(page.get_by_role('button', name='📈 진행 상황 보기')).to_be_hidden()
    page.evaluate('''() => Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
        writeText: async () => { throw Error('합성 클립보드 실패'); },
    }})''')
    page.locator('#copy').click()
    expect(page.locator('#backup')).to_have_value(re.compile('복사할 로컬 메모'))
    assert not any(item['name'] == 'get_progress' for item in calls)
    assert [item['name'] for item in calls].count('open_workout') == 1
    assert service.draft(PULL_KEY)['data']['memo'] == '다른 화면'


@pytest.fixture
def web_account_page(hosted_routine, workout_browser):
    new_page, html, _, _ = workout_browser
    page = new_page(hosted_routine)
    shell = (ROOT / 'frontend/web-auth.js').read_text()
    mock_clerk = '''
        window.switchWorkoutAccount = (id) => {
          window.Clerk.user = id ? {id, primaryEmailAddress: {emailAddress: id + '@example.test'}} : null;
          window.Clerk.session = id ? {getToken: async () => 'session-' + id} : null;
          window.updateClerkSession?.({session: window.Clerk.session});
        };
        window.Clerk = {
          loaded: true, isSignedIn: true,
          load: async () => {}, mountSignIn() {}, unmountSignIn() {},
          addListener(listener) { window.updateClerkSession = listener; },
          async signOut() { window.switchWorkoutAccount(null); },
        };
        window.switchWorkoutAccount('synthetic-a');
    '''
    html = html.replace('<script type="module">', f'<script>{mock_clerk}{shell}</script><script type="module">')
    require_auth = '''
        window.fetch=async (_url,options)=>{
          const token=options.headers.Authorization;
          if(token!=='Bearer session-synthetic-a') return {ok:false,status:401};
          return {ok:true,status:200,json:async()=>window.testTool(JSON.parse(options.body))};
        };
    '''
    start = html.index('window.fetch=')
    end = html.index('</script>', start)
    html = html[:start] + require_auth + html[end:]
    page.route('https://workout.test/app', lambda route: route.fulfill(content_type='text/html', body=html))
    page.goto('https://workout.test/app')
    return page, hosted_routine


def test_progress_is_hidden_when_web_account_changes(web_account_page):
    page, _ = web_account_page
    page.locator('#openProgress').click()
    expect(page.locator('#progressList').get_by_role('button', name=re.compile(r'티바로우'))).to_be_visible()

    page.evaluate("window.switchWorkoutAccount(null)")
    expect(page.locator('#progressView')).to_be_hidden()
    expect(page.locator('#webSignIn')).to_be_attached()
    with page.expect_navigation(wait_until='load'):
        page.evaluate("window.switchWorkoutAccount('synthetic-b')")
    expect(page.locator('#selector')).to_be_visible()
    expect(page.locator('#progressView')).to_be_hidden()
    expect(page.locator('#progressList')).to_be_empty()


@pytest.mark.parametrize('conflict', [False, True], ids=['pending', 'revision-conflict'])
def test_web_account_change_preserves_unsaved_draft(web_account_page, conflict):
    page, service = web_account_page
    page.get_by_role('button', name='등 A · PULL A').click()
    expect(page.locator('#session')).to_be_visible()
    expect(page.locator('#webUser')).to_have_text('synthetic-a@example.test')
    page.locator('#memo').fill('저장된 메모')
    saved(page)
    before = service.draft(PULL_KEY)

    if conflict:
        service.save_draft(PULL_KEY, before['revision'], {**before['data'], 'memo': '다른 화면 메모'})
        page.locator('#memo').fill('아직 복사하지 않은 충돌 메모')
        expect(page.locator('#draftStatus')).to_contain_text('덮어쓰기 차단')
        page.evaluate("window.switchWorkoutAccount('synthetic-b')")
    else:
        page.evaluate("""() => {
          const memo = document.getElementById('memo');
          memo.value = '아직 자동 저장되지 않은 메모';
          memo.dispatchEvent(new Event('input', {bubbles: true}));
          window.switchWorkoutAccount('synthetic-b');
        }""")

    expect(page.locator('#session')).to_be_hidden()
    expect(page.locator('#webAuthStatus')).to_contain_text('기존 계정으로 다시 로그인')
    expect(page.locator('#webUser')).to_have_text('다른 계정으로 로그인됨')
    assert service.draft(PULL_KEY)['data']['memo'] == ('다른 화면 메모' if conflict else '저장된 메모')
    page.locator('#webSignOut').click()
    page.evaluate("window.switchWorkoutAccount('synthetic-a')")
    expect(page.locator('#session')).to_be_visible()

    if conflict:
        page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
          writeText: async () => { throw Error('합성 클립보드 실패'); },
        }})""")
        page.locator('#copy').click()
        expect(page.locator('#backup')).to_have_value(re.compile('아직 복사하지 않은 충돌 메모'))
        assert service.draft(PULL_KEY)['data']['memo'] == '다른 화면 메모'
    else:
        expect(page.locator('#memo')).to_have_value('아직 자동 저장되지 않은 메모')
        expect(page.locator('#draftStatus')).to_contain_text(re.compile('임시 기록 저장됨|임시 저장 실패'))
        if page.locator('#retryDraft').is_visible():
            page.locator('#retryDraft').click()
        saved(page)
        assert service.draft(PULL_KEY)['data']['memo'] == '아직 자동 저장되지 않은 메모'


def seed_last_workout(service, day):
    payload = {'routine': 'PULL A', 'date': day, 'records': [
        {'name': '티바로우', 'sets': [{'weight': '30', 'reps': '10', 'unit': 'kg'}]},
    ]}
    assert service.commit(service.prepare(payload)['token'])['state'] == 'verified'


def mount_mcp_widget(page, requested=None):
    host = '''<style>body{margin:0}iframe{width:100%;height:820px;border:0}</style>
    <iframe title="운동"></iframe><script>
    const frame=document.querySelector('iframe');
    addEventListener('message',async event=>{
      const widget=frame.contentWindow;
      if(event.source!==widget || event.origin!=='https://widget.test') return;
      const send=payload=>widget.postMessage({jsonrpc:'2.0',...payload},event.origin);
      const {id,method,params}=event.data;
      const notify=params=>send({method:'ui/notifications/tool-result',params});
      if(method==='ui/initialize') send({id,result:{protocolVersion:'2026-01-26',hostInfo:{name:'test-host',version:'1'}}});
      if(method==='ui/notifications/initialized') {
        const result=await testTool({name:'open_workout',arguments:{routine:INITIAL_ROUTINE}});
        notify(result);
        notify(result);
      }
      if(method==='tools/call') {
        const result=await testTool(params);
        send({id,result});
        if(params.name==='open_workout') notify(result);
      }
    });
    frame.src='https://widget.test/';</script>'''
    page.route('https://host.test/', lambda route: route.fulfill(content_type='text/html', body=host.replace(
        'INITIAL_ROUTINE', json.dumps(requested))))
    page.route('https://widget.test/', lambda route: route.fulfill(
        content_type='text/html', body=(ROOT / 'frontend/widget.html').read_text()))
    page.goto('https://host.test/')
    return page.frame_locator('iframe')


@pytest.mark.parametrize('width', [393, 1280])
@pytest.mark.parametrize('color', ['light', 'dark'])
@pytest.mark.parametrize('hosted_widget', [False, True], ids=['web', 'mcp'])
def test_last_workout_choices_refresh_after_progress_and_confirmed_save(
        hosted_routine, workout_browser, width, color, hosted_widget):
    service = hosted_routine
    seed_last_workout(service, '2026-11-27')
    new_page, html, calls, _ = workout_browser
    page = new_page(service, width, color_scheme=color, timezone_id='America/Los_Angeles')
    if hosted_widget:
        ui = mount_mcp_widget(page)
    else:
        page.set_content(html)
        ui = page

    pull = ui.get_by_role('button', name='등 A · PULL A')
    expect(pull).to_contain_text('3일 전')
    expect(pull).to_contain_text('마지막 운동: 2026-11-27')
    expect(ui.get_by_role('button', name='등 B · PULL B')).to_contain_text('기록 없음')
    expect(ui.get_by_role('button', name='휴식 · REST')).to_have_text('휴식 · REST')
    choices = ui.locator('#choices > button')
    labels = ['가슴 · PUSH A', '어깨 · PUSH B', '등 A · PULL A', '등 B · PULL B', '하체 · LEG', '휴식 · REST']
    expect(choices).to_have_text([re.compile('^' + re.escape(label)) for label in labels])
    first, second, third = [choices.nth(i).bounding_box() for i in range(3)]
    assert first['y'] == second['y'] and third['y'] > first['y']
    assert pull.evaluate('b => b.scrollWidth <= b.clientWidth')

    ui.locator('#openProgress').click()
    expect(ui.locator('#progressList')).to_contain_text('티바로우')
    seed_last_workout(service, '2026-11-29')
    ui.locator('#progressBack').click()
    expect(pull).to_contain_text('어제')
    expect(pull).to_contain_text('마지막 운동: 2026-11-29')

    for day, expected in [('2026-11-28', '2026-11-29'), (DAY, DAY)]:
        pull.click()
        expect(ui.locator('#session')).to_be_visible()
        if day != DAY:
            ui.locator('#date').fill(day)
            expect(ui.locator('#date')).to_be_enabled()
        card = ui.locator('#exercises .card').filter(has=ui.get_by_role('heading', name='티바로우', exact=True))
        card.get_by_role('checkbox').check()
        ui.locator('#prepare').click()
        ui.locator('#commit').click()
        expect(ui.get_by_role('heading', name='저장 완료')).to_be_visible()
        ui.get_by_role('button', name='다른 루틴 기록하기').click()
        expect(pull).to_contain_text(f'마지막 운동: {expected}')
    expect(pull).to_contain_text('오늘')
    assert len([request for request in calls if request['name'] == 'open_workout']) == 4


def test_last_workout_refresh_does_not_repeat_requested_selection(hosted_routine, workout_browser):
    new_page, _, calls, faults = workout_browser
    ui = mount_mcp_widget(new_page(hosted_routine), requested='PULL A')
    expect(ui.locator('#session')).to_be_visible()
    ui.locator('#memo').fill('유지할 초안')
    faults['open_workout'] = lambda _: hosted_routine.open('PULL A')
    ui.locator('#back').click()
    expect(ui.get_by_role('button', name='등 A · PULL A')).to_contain_text('기록 없음')
    assert [request['name'] for request in calls].count('get_routine') == 1
    assert hosted_routine.draft(PULL_KEY)['data']['memo'] == '유지할 초안'


def test_last_workout_refresh_failure_preserves_choices_and_recovers(hosted_routine, workout_browser):
    seed_last_workout(hosted_routine, '2026-11-27')
    new_page, html, _, faults = workout_browser
    page = new_page(hosted_routine)
    page.set_content(html)
    pull = page.get_by_role('button', name='등 A · PULL A')
    expect(pull).to_contain_text('마지막 운동: 2026-11-27')
    pull.click()
    expect(page.locator('#session')).to_be_visible()
    faults['open_workout'] = lambda _: {'state': 'error', 'error': '합성 조회 실패'}
    page.locator('#back').click()
    expect(pull).to_contain_text('조회 실패')
    expect(pull).not_to_contain_text('2026-11-27')
    expect(page.get_by_role('button', name='휴식 · REST')).to_have_text('휴식 · REST')
    pull.click()
    expect(page.locator('#session')).to_be_visible()
    page.locator('#back').click()
    expect(pull).to_contain_text('마지막 운동: 2026-11-27')


@pytest.mark.parametrize('old_status', [200, 401])
def test_last_workout_ignores_response_from_previous_web_session(web_account_page, old_status):
    page, service = web_account_page
    seed_last_workout(service, '2026-11-27')
    page.locator('#openProgress').click()
    expect(page.locator('#progressList')).to_contain_text('티바로우')
    page.evaluate('''status => {
      const fetch = window.fetch;
      window.holdWorkoutLookup = () => new Promise(resolve => {
        window.finishOldWorkoutLookup = () => resolve({ok: status===200, status, json: async () => ({
          structuredContent:{mode:'neon-demo',date:'2026-11-30',routines:[{
            id:'PULL A',label:'이전 세션 루틴',last_workout_status:'recorded',
            last_workout_date:'2026-11-20',days_since_last_workout:10,
          }]},
        })});
      });
      window.fetch = (url, options) => {
        if(JSON.parse(options.body).name==='open_workout' && window.holdWorkoutLookup) {
          const hold = window.holdWorkoutLookup;
          window.holdWorkoutLookup = null;
          return hold();
        }
        return fetch(url, options);
      };
    }''', old_status)
    page.locator('#progressBack').click()
    page.wait_for_function('typeof window.finishOldWorkoutLookup === "function"')
    page.evaluate('window.switchWorkoutAccount(null)')
    expect(page.locator('#selector')).to_be_hidden()
    page.evaluate("window.switchWorkoutAccount('synthetic-a')")
    pull = page.get_by_role('button', name='등 A · PULL A')
    expect(pull).to_contain_text('마지막 운동: 2026-11-27')
    page.evaluate('''async () => {
      window.finishOldWorkoutLookup();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }''')
    expect(page.locator('#selector')).to_be_visible()
    expect(pull).to_contain_text('마지막 운동: 2026-11-27')
    expect(page.locator('#choices')).not_to_contain_text('이전 세션 루틴')


def test_routine_change_while_editor_open_requires_new_preview(routine_editor):
    service, routines, new_page, html, calls, faults = routine_editor
    page = new_page()
    enter_pull_draft(page, html)
    card_for(page, '케이블 로우').get_by_role('checkbox').uncheck()
    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()

    replace_cable(routines)

    def stale_commit(_args):
        raise RuntimeError('저장 확인 요청을 찾을 수 없습니다.')

    faults['commit_save'] = stale_commit
    page.locator('#commit').click()
    expect(page.locator('#confirmation')).to_be_hidden()
    page.get_by_role('button', name='미리보기 다시 만들기').click()
    expect(page.locator('#exercises h2')).to_have_text(REPLACED_ORDER)
    expect(page.locator('#confirmation')).to_be_hidden()
    assert sum(call['name'] == 'prepare_save' for call in calls) == 1
    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    assert sum(call['name'] == 'prepare_save' for call in calls) == 2
    page.locator('#memo').fill('변경된 메모')
    expect(page.locator('#confirmation')).to_be_hidden()

    def lose_confirmation_response(args):
        service.commit(**args)
        raise RuntimeError('합성 확정 응답 유실')

    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    faults['commit_save'] = lose_confirmation_response
    page.locator('#commit').click()
    page.get_by_role('button', name='저장 다시 시도').click()
    expect(page.get_by_role('heading', name='저장 완료')).to_be_visible()
    commits = [call['arguments'] for call in calls if call['name'] == 'commit_save']
    assert commits[-2] == commits[-1] and commits[0] != commits[-1]


def test_routine_draft_with_different_date_is_not_merged(routine_editor):
    service, _, new_page, html, _, _ = routine_editor
    original = {'routine': 'PULL A', 'date': NEXT_DAY, 'memo': '다른 날짜 메모', 'records': []}
    service.save_draft(PULL_KEY, 0, original)
    page = new_page()
    page.set_content(html)
    page.get_by_role('button', name='등 A · PULL A').click()
    expect(page.locator('#status')).to_contain_text('날짜')
    expect(page.locator('#session')).to_be_hidden()
    assert service.draft(PULL_KEY)['data'] == original


@pytest.mark.parametrize('width', [393, 1280])
@pytest.mark.parametrize('change', ['add', 'remove', 'replace', 'reorder'])
def test_routine_changes_between_read_and_prepare_require_retry(hosted_routine, workout_browser, width, change):
    from backend.workbook import Blocked

    service = hosted_routine
    new_page, html, calls, faults = workout_browser
    page = new_page(service, width)
    enter_pull_draft(page, html)
    cable = card_for(page, '케이블 로우')
    if change == 'remove':
        for index in (1, 2):
            page.get_by_label(f'케이블 로우 {index}세트 중량', exact=True).fill('17')
            page.get_by_label(f'케이블 로우 {index}세트 반복수', exact=True).fill('12')
    else:
        cable.get_by_role('checkbox').uncheck()
    saved(page)
    original = service.draft(PULL_KEY)
    routines = service.list_routines()['routines']
    exercises = next(routine['exercises'] for routine in routines if routine['id'] == 'PULL A')
    machine = {**exercises[2], 'name': '로우머신', 'sets': 2}
    if change == 'add':
        exercises.append(machine)
    elif change == 'remove':
        exercises.pop(2)
    elif change == 'replace':
        exercises[2] = machine
    else:
        exercises.reverse()
    proposed = service.propose_routines(routines)
    expected_order = [exercise['name'] for exercise in exercises]
    attempt_start = len(calls)
    issued, errors = [], []

    def apply_before_token(args):
        assert calls[-2]['name'] == 'get_routine'
        assert service.apply_routines(proposed['token'])['state'] == 'applied'
        try:
            response = service.prepare(**args)
        except Blocked as error:
            errors.append(str(error))
            raise
        issued.append(response['token'])
        return response

    faults['prepare_save'] = apply_before_token
    page.locator('#prepare').click()
    expect(page.locator('#prepare')).to_be_enabled()
    expect(page.locator('#confirmation')).to_be_hidden()
    expect(page.locator('#exercises h2')).to_have_text(expected_order)
    expect(page.locator('#saveStatus')).to_contain_text('다시 미리보기')
    assert [call['name'] for call in calls[attempt_start:attempt_start + 3]] == [
        'get_routine', 'prepare_save', 'get_routine',
    ]
    if change == 'remove':
        assert errors and '케이블 로우' in errors[0]
    else:
        assert issued and not errors
    page.locator('#commit').evaluate('button => button.click()')
    saved(page)
    merged = service.draft(PULL_KEY)
    assert merged['revision'] == original['revision'] + 1
    assert merged['data']['memo'] == original['data']['memo']
    assert all(record_by_name(merged, name) == record_by_name(original, name) for name in PULL_ORDER)

    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    page.locator('#commit').click()
    expect(page.get_by_role('heading', name='저장 완료')).to_be_visible()
    [commit] = [call for call in calls if call['name'] == 'commit_save']
    assert commit['arguments']['token'] not in issued
    assert set(service.store.latest(PULL_ORDER)) == {'풀업', '티바로우'}


def test_preview_stays_hidden_when_post_prepare_routine_read_fails(hosted_routine, workout_browser):
    service = hosted_routine
    new_page, html, calls, faults = workout_browser
    page = new_page(service)
    enter_pull_draft(page, html)
    card_for(page, '케이블 로우').get_by_role('checkbox').uncheck()
    saved(page)

    def fail_routine_read(_args):
        raise RuntimeError('합성 루틴 재조회 실패')

    def fail_read_after_prepare(args):
        response = service.prepare(**args)
        faults['get_routine'] = fail_routine_read
        return response

    faults['prepare_save'] = fail_read_after_prepare
    page.locator('#prepare').click()
    expect(page.locator('#resultDetail')).to_contain_text('합성 루틴 재조회 실패')
    expect(page.locator('#confirmation')).to_be_hidden()
    page.locator('#commit').evaluate('button => button.click()')
    expect(page.locator('#memo')).to_have_value('합성 초안 메모')
    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    assert not any(call['name'] == 'commit_save' for call in calls)


@pytest.mark.parametrize('width', [393, 1280])
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_equipment_drafts_switch_and_restore(hosted_routine, workout_browser, width, theme):
    from test_equipment import apply_options, LIFE, NAUTILUS

    service = hosted_routine
    apply_options(service)
    new_page, html, calls, faults = workout_browser
    page = new_page(service, width)
    page.emulate_media(color_scheme=theme)
    page.set_content(html)
    page.get_by_role('button', name='등 B · PULL B').click()
    card = card_for(page, '하이로우')
    equipment = card.get_by_label('하이로우 기구', exact=True)
    weight = card.get_by_label('하이로우 1세트 중량', exact=True)
    expect(equipment).to_have_value(LIFE, timeout=3000)
    expect(card.get_by_text('최근 기록 없음')).to_be_visible()
    weight.fill('35')
    original_id = weight.get_attribute('id')
    card.get_by_label('하이로우 1세트 반복수', exact=True).fill('9')
    card.get_by_role('button', name='3세트 삭제').click()
    card.get_by_role('button', name='2세트 삭제').click()
    card.get_by_role('checkbox').check()
    page.locator('#prepare').click()
    expect(page.locator('#confirmation')).to_be_visible()
    equipment.select_option(NAUTILUS)
    expect(page.locator('#confirmation')).to_be_hidden()
    expect(weight).to_have_value('')
    weight.fill('22')

    def lose_applied_response(arguments):
        service.save_draft(**arguments)
        raise RuntimeError('합성 응답 유실')

    faults['save_draft'] = lose_applied_response
    equipment.select_option(LIFE)
    expect(weight).to_have_value('35')

    expect(weight).to_have_attribute('id', original_id)
    expect(card.get_by_role('checkbox')).to_be_checked()
    expect(page.locator('#retryDraft')).to_be_visible()
    page.locator('#retryDraft').click()
    saved(page)
    writes = [call['arguments'] for call in calls if call['name']=='save_draft']
    assert writes[-1] == writes[-2]
    page.set_content(html)
    page.get_by_role('button', name='등 B · PULL B').click()
    expect(equipment).to_have_value(LIFE)
    expect(weight).to_have_attribute('id', original_id)
    draft = service.draft(f'v1:PULL B:{DAY}')['data']
    record = next(r for r in draft['records'] if r['name'] == '하이로우')
    assert record['equipment_drafts'][NAUTILUS]['sets'][0]['weight'] == '22'
    assert not record['equipment_drafts'][LIFE]['sets'][1]['active']
    change_date(page, '2026-10-02')
    expect(weight).to_have_value('')
    change_date(page, DAY)
    expect(weight).to_have_attribute('id', original_id)
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:{writeText:async()=>{throw Error('no clipboard')}}})")
    page.locator('#copy').click()
    expect(page.locator('#backup')).to_be_visible()
    backup = page.locator('#backup').input_value()
    assert '너틸러스 (Nautilus) (비선택, 미완료): 22' in backup and '(비활성)' in backup
    page.locator('#prepare').click()
    expect(page.locator('#confirmedSummary')).to_contain_text('라이프 피트니스')
    page.locator('#commit').click()
    expect(page.locator('#resultList')).to_contain_text('라이프 피트니스')
    card.get_by_role('button', name='기구 진행 상세').click()
    expect(page.locator('#progressDetail')).to_contain_text('라이프 피트니스')
    page.get_by_role('button',name='← 운동 기록').click()
    expect(weight).to_have_value('35')


@pytest.mark.parametrize('width', [393, 1280])
def test_grouped_legacy_name_uses_display_label_and_preserves_draft(hosted_routine, workout_browser, width):
    from test_equipment_grouping import LIFE_ROW, plan, set_legacy_rows

    service = hosted_routine
    key = f'v1:PULL B:{DAY}'
    set_legacy_rows(service, LIFE_ROW)
    service.save_draft(key, 0, {'routine': 'PULL B', 'date': DAY, 'memo': '', 'records': [{
        'name': LIFE_ROW, 'done': True, 'sets': [
            {'id': 'legacy-set', 'weight': '77', 'reps': '9', 'unit': 'kg', 'active': True},
        ],
    }]})
    routines, rows = plan(service)
    original = next(row for row in rows if row['name'] == LIFE_ROW)
    rows.append({**original, 'name': 'Nautilus High Row'})
    proposal = service.propose_routines(routines)
    assert proposal['state'] == 'proposed'
    service.apply_routines(proposal['token'])
    new_page, html, calls, _ = workout_browser
    page = new_page(service, width)
    page.set_content(html)
    page.get_by_role('button', name='등 B · PULL B').click()
    card = card_for(page, '하이로우')
    expect(card).to_have_count(1)
    expect(page.get_by_role('heading', name=LIFE_ROW, exact=True)).to_have_count(0)
    expect(card.get_by_label('하이로우 기구', exact=True).locator('option')).to_have_count(2)
    saved(page)
    draft = service.draft(key)['data']
    archived = next(row for row in draft['records'] if row['name'] == LIFE_ROW)
    assert archived['unassigned']['sets'][0]['id'] == 'legacy-set'
    weight = card.get_by_label('하이로우 1세트 중량', exact=True)
    expect(weight).to_have_value('')
    expect(card.get_by_role('checkbox')).not_to_be_checked()
    card.get_by_label('하이로우 기구', exact=True).select_option('nautilus')
    weight.fill('25')
    card.get_by_label('하이로우 1세트 반복수', exact=True).fill('10')
    card.get_by_role('button', name='3세트 삭제').click()
    card.get_by_role('button', name='2세트 삭제').click()
    card.get_by_role('checkbox').check()
    page.locator('#prepare').click()
    expect(page.locator('#confirmedSummary')).to_contain_text('하이로우 · 너틸러스')
    expect(page.locator('#confirmedSummary')).not_to_contain_text(LIFE_ROW)
    sent = next(call for call in reversed(calls) if call['name'] == 'prepare_save')
    assert sent['arguments']['payload']['records'][0]['name'] == LIFE_ROW
    page.locator('#commit').click()
    expect(page.locator('#resultList')).to_contain_text('하이로우 · 너틸러스')
