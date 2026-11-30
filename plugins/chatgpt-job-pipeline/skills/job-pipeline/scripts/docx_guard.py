#!/usr/bin/env python3
"""Conservative top-level paragraph-only DOCX assembly and structural verification."""
from __future__ import annotations
import argparse
from copy import deepcopy
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
from zipfile import BadZipFile, ZipFile
from lxml import etree
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

SECTIONS = ("성장과정", "성격사항", "교내외 활동", "지원동기 및 입사 후 포부")
MAX_COMPRESSED_DOCX = 20 * 1024 * 1024
MAX_EXPANDED_DOCX = 64 * 1024 * 1024


def normal(text: str) -> str:
    return "".join(text.split())


def body_nodes(doc):
    return list(doc.element.body)


def node_text(node):
    return "".join(n.text or "" for n in node.iter(qn("w:t")))


def heading_indexes(doc, title):
    return [i for i, node in enumerate(body_nodes(doc))
            if node.tag == qn("w:p") and (normal(node_text(node)) == normal(title) or normal(node_text(node)).startswith(normal(title) + ":"))]


def one(doc, title):
    arr = heading_indexes(doc, title)
    if len(arr) != 1:
        raise ValueError(f"Unsupported or ambiguous top-level heading {title}: found {len(arr)}. Table/textbox/duplicated headings require manual review.")
    return arr[0]


def set_text(node, value):
    if node.tag != qn("w:p"):
        raise ValueError("Cannot edit a non-paragraph node")
    p = Paragraph(node, node.getparent())
    if p.runs:
        p.runs[0].text = value
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(value)


def paragraph(doc, text):
    el = OxmlElement("w:p")
    p = Paragraph(el, doc.element.body)
    p.add_run(text)
    return el


def sentence_count(text):
    return len([x for x in re.split(r"(?<=[.!?。])\s+", text.strip()) if x.strip()])


def resume_keep_nodes(doc):
    nodes = body_nodes(doc)
    m = one(doc, "지원동기")
    try:
        core = one(doc, "핵심역량")
    except ValueError as e:
        raise ValueError("Resume must contain an unambiguous top-level 핵심역량 heading for safe boundary verification") from e
    if core <= m:
        raise ValueError("Unexpected section ordering in source resume")
    cover_heads = heading_indexes(doc, "자기소개서") + heading_indexes(doc, "자 기 소 개 서")
    if len(cover_heads) > 1:
        raise ValueError("Multiple embedded cover letter headings")
    cover_start = cover_heads[0] if cover_heads else len(nodes)
    if cover_start <= core:
        raise ValueError("Unexpected embedded cover position")
    for node in nodes[m+1:core]:
        if node.tag != qn("w:p"):
            raise ValueError("Motivation crosses a table/content object; refusing to mutate")
    for node in nodes[cover_start:]:
        if node.tag not in (qn("w:p"), qn("w:sectPr")):
            raise ValueError("Embedded cover contains a table/object: manual extraction needed")
    return m, core, cover_start


def semantic_node(node):
    """Content and OOXML attributes, excluding inherited namespace declarations."""
    return (node.tag, tuple(sorted(node.attrib.items())), node.text, node.tail,
            tuple(semantic_node(child) for child in node))


def patch_resume(original: Path, motivation: str, out: Path) -> dict:
    if not 2 <= sentence_count(motivation) <= 3:
        raise ValueError("Resume motivation must be 2 or 3 sentences separated by punctuation + spaces")
    doc = Document(io.BytesIO(check_zip(original)))
    m, core, cover_start = resume_keep_nodes(doc)
    nodes = body_nodes(doc)
    keep_source = [deepcopy(n) for i, n in enumerate(nodes) if (i <= m or core <= i < cover_start or n.tag == qn("w:sectPr")) and i != m]
    old_motivation = [node_text(n) for n in nodes[m+1:core] if node_text(n).strip()]
    first = nodes[m+1] if core > m+1 else None
    if first is None:
        first = paragraph(doc, motivation)
        nodes[m].addnext(first)
    else:
        set_text(first, motivation)
    for other in nodes[m+1:core]:
        if other is not first:
            other.getparent().remove(other)
    # Delete the embedded cover heading and text while retaining final sectPr.
    for n in nodes[cover_start:]:
        if n.tag != qn("w:sectPr") and n.getparent() is not None:
            n.getparent().remove(n)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)
    # Strict verification: all unaffected block XML must match the input exactly.
    written = Document(out)
    wm, wc, wcover = resume_keep_nodes(written)
    current = body_nodes(written)
    keep_new = [n for i, n in enumerate(current) if (i <= wm or wc <= i < wcover or n.tag == qn("w:sectPr")) and i != wm]
    old_xml = [semantic_node(x) for x in keep_source]
    new_xml = [semantic_node(x) for x in keep_new]
    if old_xml != new_xml:
        raise ValueError("Non-motivation resume XML changed. Output rejected")
    if node_text(body_nodes(written)[wm+1]).strip() != motivation.strip():
        raise ValueError("Written motivation mismatch")
    return {"source_old_motivation_paragraphs": len(old_motivation), "non_motivation_xml_identical": True,
            "embedded_cover_removed": cover_start != len(nodes)}


def parse_draft(path: Path):
    sections = {}
    heading = None
    for raw in path.read_text(encoding="utf8").splitlines():
        match = re.match(r"^##\s*(성장과정|성격사항|교내외\s*활동|지원동기\s*및\s*입사\s*후\s*포부)(?:\s*[:：]\s*.*)?$", raw.strip())
        if match:
            heading = normal(match.group(1))
            if heading in sections:
                raise ValueError("Repeated heading in draft")
            sections[heading] = []
        elif heading is not None:
            sections[heading].append(raw)
    if set(sections) != set(map(normal, SECTIONS)):
        raise ValueError("Draft must contain all four named headings")
    result = {}
    for key, lines in sections.items():
        text = "\n".join(lines).strip()
        parts = [p.strip().replace("\n", " ") for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not parts:
            raise ValueError(f"Missing content: {key}")
        result[key] = parts
    return result


def patch_cover(source: Path, draft: Path, company: str, position: str, applicant: str, out: Path) -> dict:
    doc = Document(io.BytesIO(check_zip(source)))
    if any(n.tag == qn("w:tbl") for n in body_nodes(doc)):
        raise ValueError("Cover source has table layout; requires manual OOXML adaptation")
    titles = [one(doc, x) for x in SECTIONS]
    if titles != sorted(titles):
        raise ValueError("Unexpected order of cover-letter sections")
    full = parse_draft(draft)
    old_counts = {}
    # Backwards: paragraph and heading indices remain stable before each edited section.
    for j in range(len(SECTIONS)-1, -1, -1):
        nodes = body_nodes(doc)
        a = one(doc, SECTIONS[j]); b = one(doc, SECTIONS[j+1]) if j < len(SECTIONS)-1 else len(nodes)-1
        old = [n for n in nodes[a+1:b] if n.tag == qn("w:p") and node_text(n).strip()]
        if any(n.tag != qn("w:p") for n in nodes[a+1:b]):
            raise ValueError("Unsupported cover section objects")
        key = normal(SECTIONS[j]); new = full[key]
        old_chars = sum(len(node_text(n).strip()) for n in old)
        new_chars = sum(len(x.strip()) for x in new)
        if new_chars < old_chars or len(new) < len(old):
            raise ValueError(f"Original content or paragraph length shrank in {SECTIONS[j]}")
        if not old:
            raise ValueError("Missing original section content: cannot preserve original facts")
        for idx, txt in enumerate(new):
            if idx < len(old):
                set_text(old[idx], txt)
            else:
                clone = deepcopy(old[-1]); set_text(clone, txt)
                old[-1].addnext(clone)
                old.append(clone)
        for n in old[len(new):]:
            n.getparent().remove(n)
        old_counts[key] = {"before": old_chars, "after": new_chars}
    # Company metadata must already be represented by editable placeholders in the source.
    for label, value in (("지원 회사", company), ("지원 분야", position), ("지원자", applicant)):
        nodes = [x for x in body_nodes(doc) if x.tag == qn("w:p") and node_text(x).strip().startswith(label + " :")]
        if len(nodes) != 1:
            raise ValueError(f"Missing/ambiguous editable source metadata placeholder: {label} :")
        set_text(nodes[0], f"{label} : {value}")
    doc.save(out)
    written = Document(out)
    for key in SECTIONS:
        j = one(written, key)
        k = one(written, SECTIONS[SECTIONS.index(key)+1]) if SECTIONS.index(key) < 3 else len(body_nodes(written))-1
        text = [node_text(n).strip() for n in body_nodes(written)[j+1:k] if node_text(n).strip()]
        if text != full[normal(key)]:
            raise ValueError(f"Cover draft mismatch at {key}")
    return {"section_lengths": old_counts, "four_sections": True, "layout_mode": "paragraph-only"}


def check_zip(path: Path):
    if path.suffix.lower() != ".docx" or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular DOCX file")
    root = os.getenv("JOB_APPLICATION_DOCUMENT_ROOT")
    if root and not path.resolve().is_relative_to(Path(root).expanduser().resolve()):
        raise ValueError("DOCX is outside the configured document directory")
    with path.open("rb") as stream:
        data = stream.read(MAX_COMPRESSED_DOCX + 1)
    if len(data) > MAX_COMPRESSED_DOCX:
        raise ValueError("DOCX exceeds compressed-size limit")
    try:
        with ZipFile(io.BytesIO(data)) as z:
            members = z.infolist()
            names = set(z.namelist())
            if (len(members) > 1000 or len(names) != len(members)
                    or sum(member.file_size for member in members) > MAX_EXPANDED_DOCX
                    or not {"[Content_Types].xml", "word/document.xml"}.issubset(names)):
                raise ValueError("Invalid or oversized DOCX package")
            for member in members:
                name = member.filename
                if (name.startswith("/") or "\\" in name or ".." in name.split("/")
                        or member.flag_bits & 1 or name.lower().startswith(("word/embeddings/", "word/activex/"))
                        or "vbaproject" in name.lower()):
                    raise ValueError("Unsupported active content or unsafe DOCX member")
            if z.testzip():
                raise ValueError("Invalid DOCX ZIP")
    except (BadZipFile, NotImplementedError, RuntimeError):
        raise ValueError("Invalid DOCX ZIP") from None
    return data


def assemble(resume: Path, cover: Path, motivation: Path, draft: Path, company: str,
             position: str, applicant: str, output: Path) -> dict:
    for p in (resume, cover, motivation, draft):
        if not p.is_file():
            raise FileNotFoundError(p)
    if not company or "/" in company or "\\" in company:
        raise ValueError("Unsafe company filename")
    original_hashes = {str(x): hashlib.sha256(x.read_bytes()).hexdigest() for x in (resume, cover)}
    output.mkdir(parents=True, exist_ok=True)
    outresume = output / f"이력서({company}).docx"
    outcover = output / f"자기소개서({company}).docx"
    if any(p.exists() for p in (outresume, outcover)):
        raise FileExistsError("Refusing to overwrite existing output files")
    try:
        r = patch_resume(resume, motivation.read_text(encoding="utf8").strip(), outresume)
        c = patch_cover(cover, draft, company, position, applicant, outcover)
        check_zip(outresume); check_zip(outcover)
        if any(hashlib.sha256(Path(p).read_bytes()).hexdigest() != digest for p,digest in original_hashes.items()):
            raise ValueError("Source DOCX modified")
    except Exception:
        outresume.unlink(missing_ok=True)
        outcover.unlink(missing_ok=True)
        raise
    return {"resume": str(outresume), "cover": str(outcover),
            "resume_assertions": r, "cover_assertions": c, "original_files_unchanged": True,
            "visual_review_complete": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("resume", "cover", "motivation", "draft", "company", "position", "applicant", "out-dir"):
        p.add_argument("--" + name, required=True)
    args = p.parse_args()
    result = assemble(Path(args.resume), Path(args.cover), Path(args.motivation), Path(args.draft),
                      args.company, args.position, args.applicant, Path(args.out_dir))
    import json
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
