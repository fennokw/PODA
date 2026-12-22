from types import SimpleNamespace
from poda_app.brain.handoff import TaskHandoff

def test_handoff_is_immutable_and_refresh_is_explicit():
    r=SimpleNamespace(request_id="r",objective_id="o",objective_revision=2,resolved_intent="resume",operation_mode="read",constraints=["one"],referents=[],target_label="target",unresolved_references=[],required_state_refresh=True,evidence=[{"id":"e"}],objectives=[{"receipts":[{"id":"receipt","outcome":"failed"}]}],observations=[])
    state=TaskHandoff.capture(r)
    r.constraints.append("two")
    assert state.as_dict()["constraints"]==["one"]
    assert state.as_dict()["receipts"][0]["outcome"]=="failed"
    assert state.as_dict()["refresh_required"]
