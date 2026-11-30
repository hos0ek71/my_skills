import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import sys
from docx import Document

S = pathlib.Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(S))
from stage_gate import init, mark, load, sha256
from docx_guard import assemble, resume_keep_nodes, patch_resume, patch_cover, check_zip
from independent_t5 import parse_response, build_payload
from demo_fixture import make_docx, run


class TestJobPipeline(unittest.TestCase):
    def test_docx_guard_rejects_unsafe_package_before_loading(self):
        from zipfile import ZipFile

        docx = self.root / "untrusted.docx"
        with ZipFile(docx, "w") as package:
            package.writestr("[Content_Types].xml", "<Types/>")
            package.writestr("word/document.xml", "<document/>")
            package.writestr("word/embeddings/unsafe.bin", b"fixture")
        with self.assertRaises(ValueError):
            check_zip(docx)
        with self.assertRaises(ValueError):
            patch_resume(docx, "첫 문장입니다. 두 번째 문장입니다.", self.root / "unused.docx")

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.t.name)
    def tearDown(self): self.t.cleanup()

    def test_demo_stages_and_docx_integrity(self):
        data = run(self.root)
        self.assertTrue(data["test_only"])
        self.assertTrue(all(data["stages"][f"T{i}"] == "passed" for i in range(6)))
        self.assertEqual(data["stages"]["T6"], "pending")
        self.assertTrue(data["documents"]["original_files_unchanged"])
        resume = Document(data["documents"]["resume"])
        cover = Document(data["documents"]["cover"])
        self.assertIn("핵심역량", " ".join(p.text for p in resume.paragraphs))
        self.assertIn("가상 Python", " ".join(p.text for p in resume.paragraphs))
        self.assertNotIn("이력서", " ".join(p.text for p in cover.paragraphs))
        self.assertIn("지원 회사 : 카카오모빌리티_test", " ".join(p.text for p in cover.paragraphs))

    def test_stage_dependencies_hard_stop(self):
        a,b = make_docx(self.root)
        path = self.root / "run"
        init(path,"https://example.com/job",a,b)
        with self.assertRaisesRegex(ValueError,"Dependency blocked"):
            mark(path, "T1", {})
        mark(path,"T0",{})
        with self.assertRaisesRegex(ValueError,"artifact"):
            mark(path,"T1",{"company_facts":[]})
        self.assertEqual(load(path)["stages"]["T1"]["status"],"pending")

    def test_notion_mock_cannot_pass_real_run(self):
        a,b=make_docx(self.root)
        path=self.root/"run"; init(path,"https://example.com/job",a,b)
        mark(path,"T0",{})
        facts=[{"fact":"test A","url":"https://example.com/a","checked_date":"2026-11-21"},
               {"fact":"test B","url":"https://example.com/b","checked_date":"2026-11-21"}]
        (path/"01_회사조사.md").write_text("job")
        (path/".pipeline/keywords.txt").write_text("# 필수\nIT")
        mark(path,"T1",{"company_facts":facts})
        (path/"02_근거팩.md").write_text("simulated")
        with self.assertRaisesRegex(ValueError,"real Notion read"):
            mark(path,"T2",{"experience_read":1,"experience_total":1,"context_read":1,"context_total":1,"synthetic_data":True})

    def test_invalid_structures_rejected_without_source_edits(self):
        a,b=make_docx(self.root)
        original=sha256(a)
        d=Document(a)
        table=d.add_table(rows=1, cols=1); table.cell(0,0).text="test"
        d.save(a)
        changed=sha256(a)
        with self.assertRaises(ValueError):
            # Table after core and outside protected range is okay; now place motivation in table.
            doc=Document(a); body=doc.element.body
            m=[x for x in body if x.tag.endswith('}p') and ''.join(x.itertext()).strip()=="지원동기"]
            doc.paragraphs[1].text="다른 제목"; doc.add_table(rows=1,cols=1).cell(0,0).text="지원동기"; doc.save(a)
            patch_resume(a,"첫 문장입니다. 두 번째 문장입니다.",self.root/"out.docx")
        self.assertNotEqual(original, changed)
        self.assertFalse((self.root/"out.docx").exists())

    def test_t5_requires_consent_and_valid_output(self):
        payload={"status":"needs_revision","summary":"unsupported","issues":[{
            "sentence":"거짓 숫자","location":"지원동기","verdict":"missing", "evidence_pointer":"없음", "suggestion":"삭제"}]}
        wrapped={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(payload, ensure_ascii=False)}]}]}
        self.assertEqual(parse_response(wrapped),payload)
        with self.assertRaisesRegex(ValueError,"Contradictory"):
            parse_response({"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps({**payload,"status":"pass"})}]}]})
        api=build_payload({"draft":"synthetic","source_facts":[]},"gpt-6.2-astra")
        self.assertFalse(api["store"])
        self.assertEqual(api["text"]["format"]["type"],"json_schema")


if __name__ == "__main__": unittest.main()
