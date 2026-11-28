from zipfile import ZipFile,ZIP_DEFLATED
from pathlib import Path
from .workbook import NS,HEAD,Q,ET,as_xml,SHEET,TABLE
from .service import ROOT

def create(path):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists(): return
    sheet=ET.Element(Q('worksheet'),nsmap={'x':NS}); data=ET.SubElement(sheet,Q('sheetData'))
    def row(i,values):
        r=ET.SubElement(data,Q('row'),r=str(i))
        for c,v in zip('ABCDEFGHIJKLM',values):
            cell=ET.SubElement(r,Q('c'),r=f'{c}{i}',t='n' if isinstance(v,int) else 'inlineStr')
            if isinstance(v,int): ET.SubElement(cell,Q('v')).text=str(v)
            else: ET.SubElement(ET.SubElement(cell,Q('is')),Q('t')).text=v
    row(1,HEAD); row(2,[46348,'일','가슴 + 삼두','바벨 인클라인 벤치프레스\n중량 40\n3세트 · 10 / 9 / 8회']+['']*7+['직접 기록','샘플 데이터']); row(3,['종목별 마지막 기록','']); row(4,['가슴 + 삼두','2026-11-22 | 바벨 인클라인 벤치프레스: 40 × 10 / 9 / 8']); row(5,['등 + 이두','']); row(6,['어깨','']); row(7,['하체','']);
    table=ET.Element(Q('table'),name='WorkoutLogTable',ref='A1:M2'); ET.SubElement(table,Q('autoFilter'),ref='A1:M2'); wb=ET.Element(Q('workbook')); ET.SubElement(ET.SubElement(wb,Q('sheets')),Q('sheet'),name='운동기록')
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for n,e in [(SHEET,sheet),(TABLE,table),('xl/workbook.xml',wb)]: z.writestr(n,as_xml(e))
if __name__=='__main__': create(ROOT/'data/demo.xlsm')
