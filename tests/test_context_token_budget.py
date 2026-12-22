from test_brain_context_unit import ContextTests
from poda_app.brain import context

def test_utf8_evidence_budget():
    f=ContextTests(); f.setUp()
    try:
        f.msg("a","多字內容"*100)
        r=context.resolve_db(f.db,"內容","內容","s")
        result=r.prompt(6000,max_tokens=300)
        assert len(result.encode("utf-8"))<=300
    finally:
        f.tearDown()
