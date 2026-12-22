from types import SimpleNamespace
from poda_app.brain import classifier

def test_one_request_and_canonical_reference():
    r=SimpleNamespace(original="continue that",session_id="s",evidence=[{"id":"a","role":"user","occurred_at":"now","content":"edit the report","stream_id":"session:s"}],classifier_candidates=[])
    calls=[]
    def infer(messages,schema):
        calls.append(schema)
        return '{"reference":"1","intent":"resume","operation":"mutate"}'
    result=classifier.classify(r,infer=infer)
    assert len(calls)==1 and result["referents"]==["a"]
    result=classifier.classify(r,infer=lambda *_:'{"reference":"ambiguous","intent":"resume","operation":"mutate"}')
    assert result["unresolved"] and result["referents"]==[]
