"""Conservative OOXML adapter for the observed workout workbook. No Excel re-export.
Unknown structure, formula/references or ambiguous data fail closed.
"""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
import re, zipfile
from lxml import etree as ET
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
Q=lambda n:f'{{{NS}}}{n}'
SHEET='xl/worksheets/sheet1.xml'; TABLE='xl/tables/table1.xml'
HEAD=['날짜','요일','부위',*[f'운동 {i}' for i in range(1,9)],'기록 구분','비고']
BASE=date(1899,12,30)
class Blocked(ValueError): pass

def parse_xml(b): return ET.fromstring(b,parser=ET.XMLParser(resolve_entities=False,no_network=True))
def as_xml(x): return ET.tostring(x,encoding='UTF-8',xml_declaration=True)
def num(v):
    try: d=Decimal(str(v))
    except (InvalidOperation, ValueError): raise Blocked('중량 형식 오류')
    if not d.is_finite() or d<0 or d>100000: raise Blocked('중량 범위 오류')
    return format(d.normalize(),'f')

class Workbook:
    def __init__(self, raw):
        self.raw=raw
        with zipfile.ZipFile(BytesIO(raw)) as z:
            if len(set(z.namelist()))!=len(z.namelist()): raise Blocked('중복 ZIP 항목')
            self.parts={n:z.read(n) for n in z.namelist()}
        self.sheet=parse_xml(self.parts[SHEET]); self.table=parse_xml(self.parts[TABLE]); self.data=self.sheet.find(Q('sheetData'))
        wb=parse_xml(self.parts['xl/workbook.xml']); sheets=wb.find(Q('sheets'))
        if len(sheets)!=1 or sheets[0].get('name')!='운동기록': raise Blocked('시트 구조 변경')
        self.shared=[]
        if 'xl/sharedStrings.xml' in self.parts:
            self.shared=[''.join(t.text or '' for t in si.iter(Q('t'))) for si in parse_xml(self.parts['xl/sharedStrings.xml'])]
        m=re.fullmatch(r'A1:M(\d+)',self.table.get('ref',''))
        if not m or self.table.get('name')!='WorkoutLogTable': raise Blocked('테이블 구조 변경')
        self.end=int(m[1]); self.rows={int(r.get('r')):r for r in self.data}
        if [self.value(1,c) for c in 'ABCDEFGHIJKLM']!=HEAD: raise Blocked('헤더 변경')
        if self.end<2 or any(i not in self.rows for i in range(1,self.end+1)): raise Blocked('기록 행 구조 변경')
    def cell(self,row,col): return next((c for c in self.rows[row] if c.get('r')==f'{col}{row}'),None)
    def value(self,row,col):
        c=self.cell(row,col)
        if c is None: return ''
        if c.get('t')=='inlineStr': return ''.join(t.text or '' for t in c.iter(Q('t')))
        v=c.findtext(Q('v')) or ''
        return self.shared[int(v)] if c.get('t')=='s' else v
    def entries(self):
        out=[]
        for i in range(2,self.end+1):
            try: day=(BASE+timedelta(days=int(self.value(i,'A')))).isoformat()
            except Exception as e: raise Blocked(f'날짜 셀 A{i} 해석 실패') from e
            for col in 'DEFGHIJK':
                v=self.value(i,col)
                if not v: continue
                lines=v.splitlines()
                if len(lines)<3: continue
                m=re.fullmatch(r'(\d+)세트\s*·\s*([\d /]+)회',lines[2]); reps=[]
                if m:
                    reps=[int(x.strip()) for x in m[2].split('/')]
                    if len(reps)!=int(m[1]): reps=[]
                w=re.fullmatch(r'중량\s+(\d+(?:\.\d+)?)(?:\s+(kg|lb))?',lines[1]); body=lines[1]=='맨몸'
                out.append(dict(date=day,name=lines[0],weight=w[1] if w else ('0' if body else None),unit=w[2] if w else None,bodyweight=body,reps=reps,raw=v,cell=f'{col}{i}',row=i))
        return out
    def latest(self,name):
        matches=[e for e in self.entries() if e['name']==name]
        if not matches: return None
        day=max(e['date'] for e in matches); found=[e for e in matches if e['date']==day]
        if len(found)!=1: raise Blocked(f'{name}: 같은 날짜 복수 기록')
        return found[0]
    def put(self,row,col,value,numeric=False):
        c=self.cell(row,col)
        if c is None:
            c=ET.Element(Q('c'),r=f'{col}{row}'); rr=self.rows[row]; order='ABCDEFGHIJKLM'; pos=next((j for j,x in enumerate(rr) if order.index(x.get('r')[0])>order.index(col)),len(rr)); rr.insert(pos,c)
        for child in list(c): c.remove(child)
        if numeric: c.set('t','n'); ET.SubElement(c,Q('v')).text=str(value)
        else:
            c.set('t','inlineStr'); t=ET.SubElement(ET.SubElement(c,Q('is')),Q('t')); t.set('{http://www.w3.org/XML/1998/namespace}space','preserve'); t.text=value
    def add(self,day,body,records,memo):
        # Exact observed schema only. No shifting formulas, drawings, defined names or unknown worksheet children.
        allowed={'sheetViews','sheetFormatPr','cols','sheetData','mergeCells','pageMargins','tableParts'}
        if any(ET.QName(c).localname not in allowed for c in self.sheet) or list(self.sheet.iter(Q('f'))) or 'xl/calcChain.xml' in self.parts or parse_xml(self.parts['xl/workbook.xml']).find(Q('definedNames')) is not None or any(n.startswith(('xl/drawings/','xl/charts/','xl/pivot')) for n in self.parts): raise Blocked('지원하지 않는 Excel 구조: 쓰기 차단')
        serial=(date.fromisoformat(day)-BASE).days
        existing=[i for i in range(2,self.end+1) if self.value(i,'A')==str(serial)]
        if len(existing)>1: raise Blocked('동일 날짜 행 충돌')
        if existing:
            row=existing[0]
        else:
            row=self.end+1; template=deepcopy(self.rows[self.end]); old_end=self.end
            for r in sorted(self.rows,reverse=True):
                if r>=row:
                    elem=self.rows.pop(r); self.shift_row(elem,r+1); self.rows[r+1]=elem
            for merge in self.sheet.iter(Q('mergeCell')):
                ref=merge.get('ref'); nums=[int(v) for v in re.findall(r'\d+',ref)]
                if min(nums)<row<=max(nums): raise Blocked('병합 범위 충돌')
                if min(nums)>=row: merge.set('ref',re.sub(r'\d+',lambda m:str(int(m[0])+1),ref))
            self.shift_row(template,row); self.data.insert(old_end,template); self.rows[row]=template; self.end=row
            for col in 'ABCDEFGHIJKLM': self.put(row,col,'')
            self.put(row,'A',serial,True); self.put(row,'B','월화수목금토일'[date.fromisoformat(day).weekday()]); self.put(row,'C',body); self.put(row,'L','직접 기록')
            self.table.set('ref',f'A1:M{row}'); filt=self.table.find(Q('autoFilter'))
            if filt is None: raise Blocked('테이블 필터 없음')
            filt.set('ref',f'A1:M{row}')
        slots=[c for c in 'DEFGHIJK' if not self.value(row,c)]; added=0
        for rec in records:
            previous=[e for e in self.entries() if e['date']==day and e['name']==rec['name']]
            if previous:
                if len(previous)==1 and previous[0]['raw']==rec['text']: continue
                raise Blocked(f"{rec['name']}: 동일 날짜 기록과 충돌. 추가/수정 의도 확인 필요")
            if not slots: raise Blocked('하루 최대 8종목 초과')
            self.put(row,slots.pop(0),rec['text']); added+=1
        if not added:
            if memo and memo not in self.value(row,'M'): raise Blocked('동일 기록의 메모 변경은 별도 수정 필요')
            return self.raw,0
        if existing and body not in self.value(row,'C').splitlines(): self.put(row,'C','\n'.join(filter(None,[self.value(row,'C'),body])))
        if memo: self.put(row,'M','\n'.join(filter(None,[self.value(row,'M'),memo])))
        # Update only the affected summary entry, preserving other lines and older entries.
        categories={'풀업':'등 + 이두','티바로우':'등 + 이두','케이블 로우':'등 + 이두','하이로우':'등 + 이두','랫풀다운':'등 + 이두','시티드 컬 (머신)':'등 + 이두','OHP':'어깨','아이소 레터럴 숄더프레스':'어깨','케이블 사레레':'어깨','벤트오버 레이즈':'어깨','스쿼트':'하체','벤치프레스':'가슴 + 삼두','바벨 인클라인 벤치프레스':'가슴 + 삼두','체스트프레스':'가슴 + 삼두','딥스':'가슴 + 삼두','케이블 푸시다운':'가슴 + 삼두'}
        for rec in records:
            latest=self.latest(rec['name'])
            if not latest or latest['date']!=day: continue
            group=categories.get(rec['name'],body)
            target=[i for i in self.rows if i>self.end and self.value(i,'A')==group]
            if len(target)!=1: raise Blocked('최근 요약 영역 구조 변경')
            i=target[0]; lines=self.value(i,'B').splitlines()
            w='맨몸' if rec.get('bodyweight') else rec['weight']+(' '+rec['unit'] if rec.get('unit') else '')
            line=day+' | '+rec['name']+': '+w+' × '+' / '.join(map(str,rec['reps']))
            if line not in lines: self.put(i,'B','\n'.join([line,*lines]))
        # Guard each original exercise and all unchanged ZIP members via roundtrip.
        result=self.pack(); after=Workbook(result)
        before=Workbook(self.raw)
        for e in before.entries():
            if not any(x['date']==e['date'] and x['raw']==e['raw'] for x in after.entries()): raise Blocked('기존 운동 손실')
        for n,b in before.parts.items():
            if n not in (SHEET,TABLE) and after.parts.get(n)!=b: raise Blocked('원본 구성 요소 변경')
        for rec in records:
            if not any(e['date']==day and e['raw']==rec['text'] for e in after.entries()): raise Blocked('추가 기록 검증 실패')
        return result,added
    @staticmethod
    def shift_row(r,new):
        r.set('r',str(new))
        for c in r: c.set('r',re.sub(r'\d+$',str(new),c.get('r')))
    def pack(self):
        out=BytesIO()
        with zipfile.ZipFile(BytesIO(self.raw)) as original, zipfile.ZipFile(out,'w') as z:
            for info in original.infolist():
                z.writestr(info,as_xml(self.sheet) if info.filename==SHEET else as_xml(self.table) if info.filename==TABLE else self.parts[info.filename])
        return out.getvalue()
