from poda_app.chat import prompt

def test_static_policy_precedes_live_state(monkeypatch):
    monkeypatch.setattr(prompt, "get_setting", lambda *a: "")
    monkeypatch.setattr(prompt, "ledger_context", lambda c: c["marker"])
    a = prompt.build_system_prompt(False, "first", {"marker":"OLD"}, None, "", brain_context="A")
    b = prompt.build_system_prompt(False, "second", {"marker":"NEW"}, None, "", brain_context="B")
    assert a.split("Current local date and time:")[0] == b.split("Current local date and time:")[0]
    assert prompt.TRUTH_CONTRACT in a.split("Current local date and time:")[0]
    assert "OLD" in a and "NEW" in b
