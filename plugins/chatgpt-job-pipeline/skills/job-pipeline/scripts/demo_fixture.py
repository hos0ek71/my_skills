#!/usr/bin/env python3
"""Generate a PII-free, synthetic T0–T5 fixture + T6 Word drafts for page review."""
import argparse
import json
from pathlib import Path
from docx import Document
from stage_gate import init, mark, load
from docx_guard import assemble

URL = "https://careers.kakao.com/jobs/S-4756"
COMPANY = "카카오모빌리티_test"
BASES = {
 "성장과정": "샘플 학생은 팀 프로젝트에서 문제를 문서로 정리한 경험이 있습니다. 이는 실존 지원자의 경험이 아닌 테스트 데이터입니다.",
 "성격사항": "샘플 학생은 작업을 꼼꼼하게 확인하고 서로의 의견을 기록했습니다. 이는 실존 지원자의 경험이 아닌 테스트 데이터입니다.",
 "교내외 활동": "가상 교육과정에서 진행한 프로젝트 샘플보드에서는 오류 재현 절차를 정리했습니다. 이는 실존 지원자의 경험이 아닌 테스트 데이터입니다.",
 "지원동기 및 입사 후 포부": "가상 기업의 사내 IT 지원 업무를 이해하기 위해 테스트 자료를 검토했습니다. 이는 실존 지원자의 경험이 아닌 테스트 데이터입니다."
}


def make_docx(out: Path):
    source = out / "source_resume.docx"
    cover = out / "source_cover.docx"
    d = Document(); d.add_heading("이력서", 0); d.add_paragraph("지원동기"); d.add_paragraph("기존 지원동기입니다.")
    d.add_paragraph("핵심역량"); d.add_paragraph("가상 Python · 가상 프로젝트 테스트 (수정 금지)")
    d.add_paragraph("학력"); d.add_paragraph("가상 대학교 · 가상 학과")
    d.save(source)
    c = Document(); c.add_heading("자기소개서", 0)
    for x in ("지원 회사", "지원 분야", "지원자"):
        c.add_paragraph(x + " : 미정")
    for name, text in BASES.items():
        c.add_paragraph(name)
        c.add_paragraph(text)
    c.save(cover)
    return source, cover


def run(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    resume, cover = make_docx(root)
    run_root = root / COMPANY
    init(run_root, URL, resume, cover, test_only=True)
    mark(run_root, "T0", {})
    facts = [
        {"fact": "공고의 사내 IT 운영 업무는 장비 및 소프트웨어 관리·장애 대응을 포함한다", "url": URL, "checked_date": "2026-11-21"},
        {"fact": "공고는 전산 관련 3년 이상 경력과 Mac·Windows 사용 경험을 요구한다", "url": URL, "checked_date": "2026-11-21"}
    ]
    (run_root / "01_회사조사.md").write_text("# [TEST ONLY] 카카오모빌리티 사내 IT 운영 공고\n\n"+"\n".join(f"- {x['fact']} (출처: {x['url']}, 확인: {x['checked_date']})" for x in facts)+"\n- 고용: 계약직, 경력 요구 3년 이상. 지원 적합성 추천이 아닌 공개공고 테스트\n",encoding="utf8")
    (run_root / ".pipeline/keywords.txt").write_text("# 필수\n전산 운영|IT 운영\n장애 대응\nMac|Windows\n# 우대\nApple 장비\n", encoding="utf8")
    mark(run_root, "T1", {"company_facts": facts})
    (run_root / "02_근거팩.md").write_text("# [TEST ONLY] synthetic Notion evidence\n경험 DB 읽음 4/4행 · 컨텍스트 DB 읽음 1/1행 · 읽지 못함 0\n가상 경험 4행, Notion에서 실제 조회하지 않음. 실 지원서에 사용 금지.\n",encoding="utf8")
    mark(run_root, "T2", {"experience_read":4,"experience_total":4,"context_read":1,"context_total":1,"actual_notion_read":False,"synthetic_data":True})
    (run_root / "03_소재배분.md").write_text("# [TEST ONLY] 경험 배분\n"+"\n".join(f"- {k}: synthetic-{i+1}, {v[:20]}" for i,(k,v) in enumerate(BASES.items()))+"\n", encoding="utf8")
    (run_root / "03_지원동기수정안.md").write_text("# [TEST ONLY] 지원동기 초안\n가상 경험과 공개 공고에 대한 시험용 문장.\n",encoding="utf8")
    mark(run_root, "T3", {"unique_primary_experiences":4,"claims_evidenced":True})
    draft = "\n\n".join(f"## {k} : 테스트 소재\n\n{v} 실제 사람의 경력으로 사용하지 않는 가상 검증 문장입니다." for k,v in BASES.items())+"\n"
    (run_root / "04_자기소개서.md").write_text(draft, encoding="utf8")
    (run_root / "04_이력서지원동기.md").write_text("샘플 지원자는 가상 실습으로 IT 지원 절차를 경험했습니다. 가상 프로젝트의 오류 점검 경험을 바탕으로 사내 IT 업무를 연습하고자 합니다. 기업과 업무에 대한 테스트 목적의 가상 문장입니다.\n",encoding="utf8")
    (run_root / "04_자소서리포트.md").write_text("# [TEST ONLY] original facts preserved verbatim, sections not shortened.\n",encoding="utf8")
    mark(run_root, "T4", {"original_facts_preserved":True,"no_shorten":True,"resume_motivation_2to3":True})
    (run_root / "05_팩트체크.md").write_text("# [TEST ONLY] Mock review — external API not called\n가상 입력 자료와 샘플 출력의 정합성을 확인하는 코드 테스트입니다. 실제 자료의 팩트체크 아님.\nblockers=0\n",encoding="utf8")
    mark(run_root, "T5", {"review_mode":"offline_fixture","claims_checked":True,"blockers":0})
    result = assemble(resume, cover, run_root / "04_이력서지원동기.md", run_root / "04_자기소개서.md", COMPANY, "사내 IT 운영 담당자", "가상 지원자", run_root)
    (run_root / "06_서류점검.md").write_text("# [TEST ONLY]\n문단형 DOCX OOXML 구조 검사 통과. 전체 페이지 렌더 및 사람의 시각 검토는 아직 진행하지 않음.\n",encoding="utf8")
    (run_root / "면접예상질문-카카오모빌리티_test.md").write_text("# [TEST ONLY] 실제 지원자가 사용하면 안 되는 가상 면접 대비자료\n",encoding="utf8")
    (run_root / ".last-review.md").write_text("TEST ONLY — pending page visual verification\n",encoding="utf8")
    (run_root / "00_파이프라인_요약.md").write_text("# [TEST ONLY] Synthetic T0–T5 passed. T6 DOCX files created; T6 gate pending all-page visual inspection. Notion/AI API not called.\n",encoding="utf8")
    return {"test_only":True,"stages":{k:v["status"] for k,v in load(run_root)["stages"].items()},"documents":result,"run_dir":str(run_root)}


if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("--out",required=True); a=p.parse_args()
    print(json.dumps(run(Path(a.out)),ensure_ascii=False,indent=2))
