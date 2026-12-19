from test_brain_context_unit import ContextTests
from poda_app.brain import context

def test_focus_subject_and_historical_value():
    f=ContextTests()
    f.setUp()
    try:
        f.msg("old","The fictional Argent clinic uses the booking code MAPLE.")
        f.msg("other","The fictional Delta clinic uses the booking code PINE.",session="other")
        f.msg("correct","Correction for the Argent clinic. Replace the booking code with ELM.")
        f.msg("echo","PINE",role="assistant")
        def get(query, session="s"):
            r=context.resolve_db(f.db,query,query,session)
            r.classifier_candidates=[dict(x) for x in f.db.execute("SELECT * FROM brain_experience_view WHERE role='user'")]
            return r
        assert [r["id"] for r in get("Return only the current Argent clinic booking code.").focused_answer_evidence()]==["correct"]
        assert [r["id"] for r in get("Which code did that replace? Answer with the old code only.").focused_answer_evidence()]==["old"]
        assert [r["id"] for r in get("What booking code did we assign to the Delta clinic? Return only the code.","new").focused_answer_evidence()]==["other"]
        assert not get("How many sides does a hexagon have? Reply with one digit.","new").focused_answer_evidence()
        assert not get("Return the current clinic booking code only.","new").focused_answer_evidence()
    finally:
        f.tearDown()


def test_exact_assignment_requires_matching_field_and_explicit_format():
    f=ContextTests(); f.setUp()
    try:
        f.msg("one","Correction for Vela. Replace the booking code with QUARTZ.")
        r=context.resolve_db(f.db,"Return only the current Vela booking code.","Return only the current Vela booking code.","s")
        assert r.exact_focused_value(r.focused_answer_evidence())=="QUARTZ"
        r.query="Return only the current Vela telephone number."
        assert r.exact_focused_value(r.evidence) is None
        r.query="Explain the booking code."
        assert r.exact_focused_value(r.evidence) is None
    finally:
        f.tearDown()


def test_output_format_words_do_not_retrieve_unrelated_learned_fact():
    f=ContextTests(); f.setUp()
    try:
        f.msg("lesson","Remember that the fictional Orchid Station access label is COBALT. Reply only with its label when asked for the label.")
        from poda_app.brain import graph
        for question in ("A shelf holds three rows of four books. Give the total number as a digit string.",
                         "Copy the following word without a greeting or punctuation: meadow",
                         "Which Python literal denotes a missing value? Return only the literal, preserving its case.",
                         "What is its mass if the object has a density of 2 kg per liter?"):
            assert not graph.lexical(f.db,question,"fresh",global_history=True)
        assert [r["id"] for r in graph.lexical(f.db,"Which access label belongs to Orchid Station?","fresh",global_history=True)]==["lesson"]
    finally:
        f.tearDown()

def test_as_of_literal_uses_only_bounded_evidence_and_event_time():
    f=ContextTests();f.setUp()
    try:
        f.msg("july","Correction for the Aspen observatory. Replace the old calibration label with INDIGO.",
              at="2026-07-03T12:00:00+00:00")
        # An older imported turn arrives later in the stream.
        f.msg("june","The fictional Aspen observatory uses the calibration label JADE.",
              at="2026-06-03T12:00:00+00:00")
        f.msg("future","Correction for the Aspen observatory. Replace the calibration label with GOLD.",
              at="2026-08-03T12:00:00+00:00")
        f.msg("other","The fictional Birch workshop uses the calibration label AMBER.",session="other",
              at="2026-06-04T12:00:00+00:00")
        for subject,month,expected,source in (("Aspen observatory","June","JADE","june"),
                ("Aspen observatory","July","INDIGO","july"),("Birch workshop","June","AMBER","other")):
            q=f"What was the {subject} calibration label as of {month} 2026? Return only the label."
            r=context.resolve_db(f.db,q,q,"fresh")
            r.classifier_candidates=[dict(x) for x in f.db.execute("SELECT * FROM brain_experience_view WHERE id='future'")]
            focus=r.focused_answer_evidence()
            assert [row["id"] for row in focus]==[source]
            assert r.exact_focused_value(focus)==expected
        q="What was the calibration label as of June 2026? Return only the label."
        assert not context.resolve_db(f.db,q,q,"fresh").focused_answer_evidence()
        f.msg("same-stream-other","The fictional Cedar workshop uses the calibration label VIOLET.",
              at="2026-06-05T12:00:00+00:00")
        q="What was the calibration label as of June 2026? Return only the label."
        r=context.resolve_db(f.db,q,q,"fresh")
        r.evidence=[row for row in r.evidence if row["stream_id"]=="session:s"]
        assert not r.focused_answer_evidence()
    finally:
        f.tearDown()
