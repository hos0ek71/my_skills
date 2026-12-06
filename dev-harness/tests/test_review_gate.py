from support import api

H, S, B, F = (c*40 for c in "abcd")
NODE = "dev-harness/tests/test_sample.py::test_case"
FIND = dict(id="DH-P1-1", severity="P1", ac="AC-4", location="dev-harness/review_gate.py:1",
            condition="pending check", impact="incorrect pass", evidence="fixture", node=NODE)
CHECK = {"security.yml": ["Security checks"]}


def observation(state="APPROVED", head=H, author="reviewer", findings=(), resolved=()):
    return dict(author=author, authorized=True, state=state, head=head, spec=S,
                findings=list(findings), resolved=list(resolved), id=31)


def decide(mod, events, **update):
    facts = dict(pr=23, head=H, base=B, spec=S, author="implementer", checks_ok=True,
                 reviews=events, fixes={F}, passing={NODE})
    return mod.decide(**dict(facts, **update))


def test_authority():
    m = api("review_gate", 9)
    for event in [observation(head=B), observation(author="implementer"),
                  dict(observation(), authorized=False), dict(observation(),spec=B)]:
        assert decide(m,[event])["status"] == "NEEDS_VERIFICATION"
    assert decide(m,[observation()], checks_ok=False)["status"] != "PASS"
    assert decide(m,[observation(findings=[FIND])])["status"] == "CHANGES_REQUESTED"
    run = dict(path=".github/workflows/security.yml", event="pull_request", head_sha=H,
               id=12, status="completed", conclusion="success", repo_ok=True, pr_ok=True,
               jobs=[dict(id=32,name="Security checks",status="completed",conclusion="success")])
    assert m.check_runs(CHECK,[run],{H})
    for change in [dict(jobs=[]),dict(head_sha=B),dict(status="in_progress"),
                   dict(conclusion="failure"),dict(path="untrusted.yml"),dict(pr_ok=False)]:
        assert not m.check_runs(CHECK,[dict(run,**change)],{H})


def test_ledger():
    m = api("review_gate", 10)
    obs = [observation("CHANGES_REQUESTED", B, findings=[FIND]),
           observation(findings=[dict(FIND,condition="missing check")]),
           observation(resolved=[dict(id=FIND["id"],fix=F,nodes=[NODE])])]
    for change in [dict(passing=set()),dict(fixes=set())]:
        r = decide(m,obs,**change)
        assert r["status"] == "CHANGES_REQUESTED"
        assert len(r["findings"][0]["observations"]) == 2


def test_resolved():
    m = api("review_gate", 11)
    obs = [observation("CHANGES_REQUESTED", B,findings=[FIND]),
           observation(findings=[dict(FIND,id="DH-P2-1",severity="P2")],
                       resolved=[dict(id=FIND["id"],fix=F,nodes=[NODE])])]
    assert decide(m,obs)["status"] == "PASS"
