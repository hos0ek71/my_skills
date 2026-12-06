import copy
import json
import pytest
from support import api, Project, commit, put, DOC


def test_valid(tmp_path):
    mod = api("spec_validator", 2)
    p = Project(tmp_path)
    assert mod.validate(**p.args()).manifest == p.data


def test_invalid(tmp_path):
    m = api("spec_validator", 3)
    p = Project(tmp_path)
    for change in [
        lambda d: d.pop("task_id"), lambda d: d.update(extra=1),
        lambda d: d.update(schema_version=True), lambda d: d.update(regression_suites=["echo input"]),
        lambda d: d["test_cases"][0].update(required=1),
        lambda d: d["requirements"].append(d["requirements"][0]),
        lambda d: d["test_cases"].append(d["test_cases"][0]),
        lambda d: d["test_cases"][0].update(requirements=["AC-99"]),
        lambda d: d["test_cases"][0].update(required=False),
        lambda d: d["categories"].pop("boundary"),
        lambda d: d["categories"]["boundary"].update(reason="  "),
        lambda d: d["categories"]["boundary"].update(applicability="applicable"),
    ]:
        mutated = copy.deepcopy(p.data)
        change(mutated)
        with pytest.raises(ValueError):
            m.check_manifest(mutated)
    with pytest.raises(ValueError):
        m.decode(b'{"schema_version":1,"schema_version":1}')


def test_pinned(tmp_path):
    m = api("spec_validator", 4)
    p = Project(tmp_path)
    for suffix in [".md", ".tests.json", ".bindings.json"]:
        file = p.repo / (DOC + suffix)
        original = file.read_bytes()
        file.write_bytes(original + b" ")
        sha = commit(p.repo, "different contract bytes")
        with pytest.raises(ValueError):
            m.validate(**dict(p.args(), head=sha))
        file.write_bytes(original)
        commit(p.repo, "restore fixture")
    for kw in [dict(spec="0"*40), dict(task="../outside"), dict(base="main")]:
        with pytest.raises(ValueError):
            m.validate(**dict(p.args(), **kw))
    with pytest.raises(ValueError):
        m.check_manifest(dict(p.data, task_id="EXAMPLE-01"))
