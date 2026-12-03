from pathlib import Path
from datetime import datetime,date
from zoneinfo import ZoneInfo
from threading import RLock
from hashlib import sha256
import json, os, sqlite3, uuid, time
from .workbook import Workbook,Blocked,num
ROOT=Path(__file__).resolve().parents[1]
ROUTINES=json.loads((ROOT/'config/routines.json').read_text())
MIME='application/vnd.ms-excel.sheet.macroenabled.12'
def today(): return datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
def digest(b): return sha256(b).hexdigest()
def canonical(v): return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
class LocalRepo:
    mode='demo'; source_id='demo-copy'
    def __init__(self,path): self.path=Path(path)
    def read(self):
        b=self.path.read_bytes(); return b,digest(b)
    def update(self,b,version):
        if self.read()[1]!=version: raise Blocked('원본 변경: 다시 조회 필요')
        temp=self.path.with_suffix('.tmp'); temp.write_bytes(b); os.replace(temp,self.path)
class DriveRepo:
    mode='drive'
    def __init__(self):
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        self.source_id=os.environ['WORKOUT_SOURCE_ID']; self.session=AuthorizedSession(google.auth.default(scopes=['https://www.googleapis.com/auth/drive'])[0]); self.url='https://www.googleapis.com/drive/v3/files/'+self.source_id
    def metadata(self):
        r=self.session.get(self.url,params={'fields':'id,name,mimeType,version,trashed,capabilities(canEdit)'},timeout=20); r.raise_for_status(); m=r.json()
        if m['id']!=self.source_id or m['mimeType']!=MIME or m.get('trashed'): raise Blocked('Drive 원본 식별 실패')
        return m
    def read(self):
        m=self.metadata(); r=self.session.get(self.url,params={'alt':'media'},timeout=30); r.raise_for_status(); latest=self.metadata()
        if latest['version']!=m['version']: raise Blocked('다운로드 중 원본 변경')
        return r.content,m['version']+':'+digest(r.content)
    def update(self,b,version):
        # Drive has no documented CAS on files.update; keep live writes disabled by default.
        if os.getenv('WORKOUT_ENABLE_DRIVE_WRITE')!='yes': raise Blocked('실제 Drive 쓰기 비활성화')
        if self.read()[1]!=version or not self.metadata().get('capabilities',{}).get('canEdit'): raise Blocked('원본 변경 또는 쓰기 권한 없음')
        r=self.session.patch('https://www.googleapis.com/upload/drive/v3/files/'+self.source_id,params={'uploadType':'media'},data=b,headers={'Content-Type':MIME},timeout=45); r.raise_for_status()

BODYWEIGHT_EXERCISES=('풀업','딥스')

def set_weights(e):
    """Per-set weights of a record; older records hold one weight for every set."""
    return e.get('weights') or [e['weight']]*len(e['reps'])

def goal(e,n,lo,hi):
    if not e or not e['reps'] or all(w is None for w in set_weights(e)): return [{'weight':'','reps':'','unit':None} for _ in range(n)]
    weights=set_weights(e)
    reps=[min(hi,max(lo,x)) for x in e['reps'][:n]]
    while len(reps)<n: reps.append(lo)
    # increase total 1-2 reps at same weight where possible; don't assume available increments or RIR.
    budget=2
    for i in range(n):
        if reps[i]<hi and budget: reps[i]+=1; budget-=1
    return [{'weight':weights[min(i,len(weights)-1)] or '','reps':str(x),'unit':e['unit'],'bodyweight':e['bodyweight']} for i,x in enumerate(reps)]

class Service:
    def __init__(self,repo,db,*,draft_store=None):
        self.repo=repo; self.db=str(db); self.lock=RLock()
        self.draft_store = draft_store
        if db is None:
            return
        with self.conn() as c: c.executescript('CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, data TEXT NOT NULL, updated REAL NOT NULL); CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,data TEXT NOT NULL,state TEXT NOT NULL,result TEXT,created REAL NOT NULL);')
    def conn(self): return sqlite3.connect(self.db,timeout=15)
    @property
    def mode(self):
        return self.repo.mode

    def routines(self):
        """Routine definitions in internal form; the file defaults outside the hosted app."""
        return ROUTINES
    def routine_config(self,routine):
        config=self.routines().get(routine)
        if config is None: raise Blocked(f'루틴을 찾을 수 없습니다: {routine}')
        return config
    def open(self,routine=None):
        return dict(mode=self.mode,date=today(),routines=[{'id':k,'label':v['label']} for k,v in self.routines().items()],requested=routine)
    def routine(self,routine):
        cfg=self.routine_config(routine); result=dict(routine=routine,label=cfg['label'],date=today(),note=cfg.get('note',''),source_verified=False,exercises=[])
        try:
            if cfg['exercises']:
                raw,version=self.repo.read(); w=Workbook(raw); w.entries(); result.update(source_verified=True,version=version)
            else: w=None
        except Exception as e: w=None; result['error']=str(e)
        for name,n,lo,hi,rest in cfg['exercises']:
            try: e=w.latest(name) if w else None; status='verified' if e else ('no_history' if w else 'unverified')
            except Blocked as ex: e=None; status='ambiguous'; result.update(source_verified=False,error=str(ex))
            result['exercises'].append(dict(name=name,count=n,low=lo,high=hi,rest=rest,history=e,history_status=status,goal=goal(e,n,lo,hi)))
        return result
    def draft(self,id):
        if self.draft_store is not None:
            return self.draft_store.read(id)
        with self.conn() as c: r=c.execute('SELECT revision,data FROM drafts WHERE id=?',(id,)).fetchone()
        return {'id':id,'revision':r[0],'data':json.loads(r[1])} if r else {'id':id,'revision':0,'data':None}
    def save_draft(self,id,revision,data):
        encoded = canonical(data)
        if len(id) > 100 or len(encoded) > 100000:
            raise Blocked('임시 기록 크기 초과')
        if self.draft_store is not None:
            return self.draft_store.save(id, revision, encoded)
        with self.lock, self.conn() as connection:
            connection.execute('BEGIN IMMEDIATE')
            stored = connection.execute('SELECT revision, data FROM drafts WHERE id=?', (id,)).fetchone()
            current_revision = stored[0] if stored else 0
            if current_revision == revision + 1 and stored and stored[1] == encoded:
                return {'id': id, 'revision': current_revision}
            if current_revision != revision:
                raise Blocked('다른 화면에서 임시 기록 수정됨. 덮어쓰기 차단')
            next_revision = current_revision + 1
            connection.execute(
                'INSERT INTO drafts VALUES (?,?,?,?) '
                'ON CONFLICT(id) DO UPDATE SET revision=excluded.revision, '
                'data=excluded.data, updated=excluded.updated',
                (id, next_revision, encoded, time.time()),
            )
        return {'id': id, 'revision': next_revision}
    # The Drive workbook stores one weight per exercise; the Neon store keeps every set's weight.
    mixed_weights=False

    def normalize(self,p):
        return self._normalize(p, self.routine_config(p['routine']))

    def _normalize(self,p,cfg):
        d=date.fromisoformat(p['date']).isoformat(); names={a[0] for a in cfg['exercises']}; seen=set(); records=[]
        for rec in p['records']:
            name=rec['name']
            if name not in names: raise Blocked(f'{name}: 이 루틴에 없는 종목입니다.')
            if name in seen: raise Blocked(f'{name}: 같은 종목이 두 번 들어 있습니다.')
            seen.add(name); sets=rec['sets']; weights=[]; reps=[]; units=set()
            if not 1<=len(sets)<=20: raise Blocked(f'{name}: 세트는 1~20개여야 합니다.')
            for i,s in enumerate(sets,1):
                raw=str(s.get('weight') or '').strip()
                # Bodyweight is decided here from the numbers, not from the editor's per-set flag.
                if raw=='' and name in BODYWEIGHT_EXERCISES: raw='0'
                try: weights.append(num(raw))
                except Blocked: raise Blocked(f'{name} {i}세트: 중량을 0 이상의 숫자로 입력하세요.') from None
                r=str(s.get('reps') or '').strip()
                if not r.isdigit() or not 1<=int(r)<=500: raise Blocked(f'{name} {i}세트: 반복수를 1~500 사이 숫자로 입력하세요.')
                reps.append(int(r)); units.add(s.get('unit') or '')
            if len(units)!=1: raise Blocked(f'{name}: 세트마다 중량 단위가 다릅니다.')
            unit=units.pop()
            if unit not in ('','kg','lb'): raise Blocked(f'{name}: 중량 단위는 kg 또는 lb만 쓸 수 있습니다.')
            uniform=len(set(weights))==1
            if not uniform and not self.mixed_weights: raise Blocked(f'{name}: 세트마다 중량이 달라 원본 엑셀 형식에 저장할 수 없습니다.')
            body=name in BODYWEIGHT_EXERCISES and all(w=='0' for w in weights)
            suffix=' '+unit if unit else ''
            w='맨몸' if body else '중량 '+(weights[0] if uniform else ' / '.join(weights))+suffix
            text=name+'\n'+w+'\n'+str(len(reps))+'세트 · '+' / '.join(map(str,reps))+'회'
            record=dict(name=name,text=text,weight=weights[0] if uniform else None,reps=reps,unit=unit,bodyweight=body)
            if self.mixed_weights: record['weights']=weights
            records.append(record)
        if not records: raise Blocked('완료로 체크한 종목이 없습니다.')
        memo=str(p.get('memo','')).strip()
        if len(memo)>2000: raise Blocked('메모는 2,000자까지 쓸 수 있습니다.')
        return dict(date=d,routine=p['routine'],body=cfg['body'],records=records,memo=memo)
    def prepare(self,payload):
        p=self.normalize(payload); raw,version=self.repo.read(); candidate,n=Workbook(raw).add(p['date'],p['body'],p['records'],p['memo']); token=uuid.uuid4().hex
        if not n: return {'state':'duplicate','message':'동일 기록이 원본에 이미 존재함','preview':p}
        packet={'preview':p,'version':version,'candidate_hash':digest(candidate)}
        with self.conn() as c: c.execute('INSERT INTO confirmations VALUES(?,?,?,?,?)',(token,canonical(packet),'prepared',None,time.time()))
        return {'state':'prepared','token':token,'preview':p,'mode':self.repo.mode}
    def commit(self,token):
        with self.lock:
            with self.conn() as c:
                row=c.execute('SELECT data,state,result,created FROM confirmations WHERE id=?',(token,)).fetchone()
            if not row: raise Blocked('확인 토큰 없음')
            packet,state,result,created=row; pkt=json.loads(packet); p=pkt['preview']
            if state=='verified': return json.loads(result)
            if state in ('uploading','verification_pending'):
                raw,_=self.repo.read()
                if digest(raw)!=pkt['candidate_hash']: raise Blocked('이전 저장 검증 미완료. 자동 재업로드 금지')
                return self.finish(token,p)
            if state!='prepared' or time.time()-created>900: raise Blocked('확인 토큰 만료: 다시 미리보기')
            raw,v=self.repo.read()
            if v!=pkt['version']: raise Blocked('미리보기 이후 원본 변경: 다시 미리보기')
            candidate,n=Workbook(raw).add(p['date'],p['body'],p['records'],p['memo'])
            if not n or digest(candidate)!=pkt['candidate_hash']: raise Blocked('저장 후보 불일치')
            if self.repo.mode=='drive' and os.getenv('WORKOUT_ENABLE_DRIVE_WRITE')!='yes': raise Blocked('실제 Drive 쓰기 비활성화')
            with self.conn() as c: c.execute('UPDATE confirmations SET state=? WHERE id=?',('uploading',token))
            try:
                self.repo.update(candidate,v); actual,_=self.repo.read()
                if digest(actual)!=digest(candidate): raise Blocked('재다운로드 파일 불일치')
                Workbook(actual).entries()
            except Exception as e:
                with self.conn() as c: c.execute('UPDATE confirmations SET state=? WHERE id=?',('verification_pending',token))
                return {'state':'verification_pending','message':'업로드 결과 검증 미완료. 원본 확인 필요. '+str(e)}
            return self.finish(token,p)
    def finish(self,token,p):
        result={'state':'verified','mode':self.repo.mode,'preview':p,'message':'Google Drive 원본 저장 및 재검증 완료' if self.repo.mode=='drive' else '테스트 사본 저장 및 재검증 완료'}
        with self.conn() as c: c.execute('UPDATE confirmations SET state=?,result=? WHERE id=?',('verified',canonical(result),token))
        return result
