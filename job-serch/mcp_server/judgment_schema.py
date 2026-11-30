"""The v11 judgment wire contract. The harness still validates the full result."""
from pathlib import Path
import math
import sys

from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rank-companies/scripts"))
from build_outputs import DETAIL_COLUMNS, SCORE_COLUMNS, STATES

DECISIONS = ["pass", "check", "insufficient", "far", "exclude"]
TEXT = {"type": "string", "minLength": 1, "maxLength": 2000, "pattern": r"\S"}
STATES_SCORED = ["확인된 사실", "합리적 추론"]


def evidence_entry(key):
    states = (["회사 제공 응답"] if key == "reply" else ["확인된 사실"] if key == "penalty" else sorted(STATES))
    score = {"type": ["number", "null"], "minimum": 0, "maximum": 5} if key in SCORE_COLUMNS else {"type": "null"}
    result = {
        "type": "object",
        "properties": {"value": TEXT, "source": TEXT, "status": {"enum": states}, "score": score,
                       **{name: {"type": "string", "maxLength": 2000} for name in ("checked", "as_of", "note")}},
        "required": ["value", "source", "status"] if key == "reply" else ["value", "source"],
        "additionalProperties": False,
    }
    if key in SCORE_COLUMNS:
        result.update(if_score())
    return result


def if_score():
    return {"if": {"required": ["score"], "properties": {"score": {"type": "number"}}},
            "then": {"properties": {"status": {"enum": STATES_SCORED}}}}


EVIDENCE = {key: evidence_entry(key) for key in (*SCORE_COLUMNS, *DETAIL_COLUMNS)}
JUDGMENT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["row_id", "decision"],
    "properties": {"row_id": {"type": "integer", "minimum": 1}, "decision": {"enum": DECISIONS},
                   "summary": TEXT, "warnings": {"type": "array", "maxItems": 20, "items": TEXT},
                   "image_reviewed": {"type": "boolean"},
                   "evidence": {"type": "object", "minProperties": 1, "properties": EVIDENCE, "additionalProperties": False}},
    "anyOf": [{"required": ["summary"]}, {"required": ["evidence"]}],
    "allOf": [
        {"if": {"properties": {"decision": {"enum": ["check", "far", "exclude"]}}},
         "then": {"required": ["evidence"], "properties": {"evidence": {"required": ["decision"]}}}},
        {"if": {"properties": {"decision": {"const": "exclude"}}},
         "then": {"properties": {"evidence": {"properties": {
             "decision": {"properties": {"status": {"const": "확인된 사실"}}}}}}}},
        {"if": {"properties": {"decision": {"enum": ["far", "exclude"]}}},
         "then": {"properties": {"evidence": {"not": {"required": ["penalty"]}, "properties": {
             key: {"properties": {"score": {"type": "null"}}} for key in SCORE_COLUMNS}}}}},
    ],
}
VALIDATOR = Draft202012Validator(JUDGMENT_SCHEMA)
VERSION = "judgment-v11.1"


def judgment_errors(item):
    problems = []
    for error in VALIDATOR.iter_errors(item):
        path = ".".join(map(str, error.path))
        field = path or "judgment"
        if error.validator == "required" and isinstance(error.instance, dict):
            field = ".".join(filter(None, (path, next(key for key in error.validator_value if key not in error.instance))))
        rule = error.validator
        problems.append({"field": field, "code": "SCHEMA_" + rule.upper(),
                         "message": f"Correct {field} according to {VERSION} ({rule}).",
                         **({"allowed": error.validator_value} if rule in {"enum", "minimum", "maximum", "const", "type"} else {})})
    if isinstance(item, dict) and isinstance(item.get("evidence"), dict):
        for key, entry in item["evidence"].items():
            if isinstance(entry, dict) and type(entry.get("score")) is float and not math.isfinite(entry["score"]):
                problems.append({"field":f"evidence.{key}.score", "code":"SCHEMA_NONFINITE",
                                 "message":"Use a finite score.", "allowed":[0,5]})
    # jsonschema regards mathematical floats such as 1.0 as integers.
    if isinstance(item, dict) and "row_id" in item and type(item["row_id"]) is not int:
        problems.append({"field": "row_id", "code": "SCHEMA_TYPE", "message": "Use an integer row_id.", "allowed": "integer"})
    return problems


def contract():
    return {"version": VERSION, "schema": JUDGMENT_SCHEMA, "score_range": [0, 5],
            "rules": ["Use actual posting and approved criteria evidence. Source every evidence value.",
                      "Use image_reviewed=true only when you actually inspected the image. Cite the source.",
                      "Unreadable postings allow check or insufficient and no scores."],
            "examples": [{"row_id": 1, "decision": "check", "summary": "교대근무 여부 확인 필요",
                         "evidence": {"decision": {"value": "근무 시간 미기재", "source": "공고 본문", "status": "미확인"}}},
                         {"row_id": 2, "decision": "insufficient", "summary": "이미지를 열 수 없어 요건 미확인",
                          "image_reviewed": False}]}
