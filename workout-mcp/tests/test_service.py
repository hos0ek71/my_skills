import os, shutil
from pathlib import Path
import pytest
from backend.demo import create
from backend.service import Service,LocalRepo
from backend.workbook import Workbook,Blocked

@pytest.fixture
def svc(tmp_path):
    path=tmp_path/'test.xlsm'
    source=os.getenv('WORKOUT_TEST_SOURCE')
    if source: shutil.copyfile(source,path)
    else: create(path)
    return Service(LocalRepo(path),tmp_path/'db.sqlite3')

def payload(day='2026-11-26',weight='40',reps='11'):
    return {'date':day,'routine':'PUSH A','memo':'테스트 메모','records':[{'name':'바벨 인클라인 벤치프레스','sets':[{'weight':weight,'reps':reps},{'weight':weight,'reps':'10'},{'weight':weight,'reps':'9'}]}]}

def test_all_routines(svc):
    assert len(svc.open()['routines'])==6
    for r in ['PUSH A','PUSH B','PULL A','PULL B','LEG']:
        assert svc.routine(r)['source_verified']
    assert len(svc.routine('PUSH A')['exercises'])==5
    assert not svc.routine('REST')['exercises']

def test_draft_recovery_and_conflict(svc):
    assert svc.draft('d')['revision']==0
    assert svc.save_draft('d',0,{'weight':'50'})['revision']==1
    reopened=Service(svc.repo,svc.db)
    assert reopened.draft('d')['data']['weight']=='50'
    with pytest.raises(Blocked): reopened.save_draft('d',0,{'weight':'0'})

def test_save_readback_and_duplicate(svc):
    original,version=svc.repo.read(); p=payload(); preview=svc.prepare(p)
    assert svc.repo.read()[0]==original
    result=svc.commit(preview['token']); assert result['state']=='verified'
    raw,_=svc.repo.read(); old,new=Workbook(original),Workbook(raw)
    assert new.end==old.end+1
    assert any(e['date']==p['date'] and e['reps']==[11,10,9] for e in new.entries())
    assert svc.commit(preview['token'])==result
    assert svc.prepare(p)['state']=='duplicate'
    for n,v in old.parts.items():
        if n not in ('xl/worksheets/sheet1.xml','xl/tables/table1.xml'): assert new.parts[n]==v
    assert any('2026-11-26 | 바벨 인클라인 벤치프레스' in new.value(i,'B') for i in new.rows if i>new.end)

def test_same_day_conflict(svc):
    q=svc.prepare(payload()); svc.commit(q['token'])
    with pytest.raises(Blocked,match='충돌'): svc.prepare(payload(weight='55'))

def test_mixed_weight_blocked(svc):
    # The workbook row holds one weight per exercise, so Drive mode still refuses 40/45/40.
    p=payload();p['records'][0]['sets'][1]['weight']='45'
    with pytest.raises(Blocked,match='바벨 인클라인 벤치프레스: 세트마다 중량이 달라'):svc.prepare(p)

def test_bodyweight_follows_weight_not_editor_flag(svc):
    p={'date':'2026-11-26','routine':'PULL A','memo':'','records':[{'name':'풀업','sets':[
        {'weight':'0','reps':'10','bodyweight':False},{'weight':'0','reps':'9','bodyweight':True},{'weight':'','reps':'9'}]}]}
    [record]=svc.normalize(p)['records']
    assert (record['bodyweight'],record['weight'],record['reps'])==(True,'0',[10,9,9])
    assert record['text']=='풀업\n맨몸\n3세트 · 10 / 9 / 9회'

def test_errors_name_the_exercise_and_set(svc):
    p=payload();p['records'][0]['sets'][2]['reps']=''
    with pytest.raises(Blocked,match='바벨 인클라인 벤치프레스 3세트: 반복수'):svc.normalize(p)

def test_stale_preview(svc):
    a=svc.prepare(payload()); b=svc.prepare(payload(day='2026-11-27'))
    assert svc.commit(b['token'])['state']=='verified'
    with pytest.raises(Blocked,match='원본 변경'): svc.commit(a['token'])

def test_same_day_append_other_exercise(svc):
    a=svc.prepare(payload()); svc.commit(a['token']); p=payload();p['records'][0]['name']='체스트프레스'; a=svc.prepare(p); svc.commit(a['token']); w=Workbook(svc.repo.read()[0]); assert len([e for e in w.entries() if e['date']==p['date']])==2

def test_upload_uncertainty_no_blind_retry(svc,monkeypatch):
    q=svc.prepare(payload()); orig=svc.repo.update; calls=[]
    def interrupted(b,v):
        calls.append(1); orig(b,v); raise TimeoutError('simulated lost response')
    monkeypatch.setattr(svc.repo,'update',interrupted)
    assert svc.commit(q['token'])['state']=='verification_pending'
    assert svc.commit(q['token'])['state']=='verified'; assert len(calls)==1
