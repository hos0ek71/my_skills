from support import api
from test_review_gate import B, FIND, H, S, decide, observation


def test_self_review_finding_survives_an_independent_approval():
    m = api("review_gate", 9)
    own = observation("COMMENTED", author="implementer", findings=[FIND])
    result = decide(m, [own, observation()])
    assert result["status"] == "CHANGES_REQUESTED"
    assert result["findings"][0]["first_head"] == H


def test_open_p1_survives_repinning_spec():
    m = api("review_gate", 9)
    old = dict(observation("COMMENTED", B, findings=[FIND]), spec="e" * 40)
    assert decide(m, [old, dict(observation(), spec=S)])["status"] == "CHANGES_REQUESTED"
