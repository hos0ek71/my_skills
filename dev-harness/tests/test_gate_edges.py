from support import Project, NODE, stage, put, commit


def test_every_parameter_is_bound(tmp_path):
    source = "import pytest\n@pytest.mark.parametrize('v',[1,2])\ndef test_value(v): assert v\n"
    p = Project(tmp_path, source, nodes=[NODE+"[1]"])
    assert stage(p, "verify-green")["status"] != "GREEN"


def test_timeout_kills_real_process(tmp_path):
    import sys
    from test_gate import invoke
    code, timeout = invoke([sys.executable, "-I", "-c", "import time; time.sleep(3)"],
                           tmp_path, {}, 0.1)
    assert timeout and code != 0


def test_omitted_module_suite(tmp_path):
    p = Project(tmp_path)
    put(p.repo, "workout-mcp/backend/logic.py", "def value(): return 2\n")
    p.head = commit(tmp_path, "also change workout")
    assert stage(p,"verify-green")["status"] != "GREEN"
