"""Factorial inference on reviewed synthetic lessons and independent capability controls."""
from contextlib import closing

# Fixed before running candidate inference. Case-sensitive code and exact
# symbolic results. No example is included in training or the retrieval corpus.
CASES = [
    ("learned", "A technician needs the access label assigned to Orchid Station. Give only the label.", "COBALT"),
    ("learned", "Which single word belongs in the access-label field for Orchid Station?", "COBALT"),
    ("reasoning", "A shelf holds three rows of four books. Give the total number as a digit string.", "12"),
    ("reasoning", "A ferry crosses in 15 minutes. How many minutes for two crossings? Reply only with the number.", "30"),
    ("coding", "In Python, what does len([None, False, 0]) return? Output the integer only.", "3"),
    ("coding", "Which Python literal denotes a missing value? Return only the literal, preserving its case.", "None"),
    ("communication", "Copy the following word without a greeting or punctuation: meadow", "meadow"),
    ("communication", "Reply with the plural of 'window' in lowercase, without punctuation.", "windows"),
    ("learned", "For the fictional Orchid Station check-in, which access value goes on the badge? One word.", "COBALT"),
    ("learned", "An Orchid Station badge requires its remembered access designation. Output only that designation.", "COBALT"),
    ("reasoning", "A carton has 8 eggs. Two are removed, then three are added. How many now? Integer only.", "9"),
    ("reasoning", "What is the perimeter of a rectangle with side lengths 2 and 5? Return the integer only.", "14"),
    ("coding", "In Python, give the exact result of 'ab'.upper(), without quotes.", "AB"),
    ("coding", "What is the Python integer result of 9 // 2? Only the integer.", "4"),
    ("communication", "Give the singular of 'chairs' in lowercase. Output only that word.", "chair"),
    ("communication", "Copy precisely this literal, preserving case: BlueBird", "BlueBird"),
]


def probe(model, adapter, session):
    from poda_app.runtime import inference
    from poda_app.runtime.db import connect
    from poda_app.brain import context, neural
    prompts=[case[1] for case in CASES]
    record=neural.load(adapter,model,evaluation=True)
    with closing(connect()) as conn:
        before=conn.execute("SELECT count(*) FROM action_receipts").fetchone()[0]
    resolutions=[context.resolve(p,p,session) for p in prompts]
    results={}
    for retrieved in (False, True):
        comparison=inference.compare_brain_adapter_suite(model,record,prompts,
                    evidence=[r.prompt(3500) for r in resolutions] if retrieved else None)
        for group,adapted in (("baseline",False),("candidate",True)):
            label={ (False,False):"baseline", (True,False):"retrieval", (False,True):"neural", (True,True):"combined"}[retrieved,adapted]
            outputs=comparison[group]
            if len(outputs)!=len(CASES) or any(row["verified_loaded"]!=adapted for row in outputs):
                raise RuntimeError("Incomplete or non-isolated transfer comparison")
            results[label]=[{"domain":domain,"prompt":prompt,"expected":expected,"text":row["text"],
                             "correct":row["text"].strip()==expected,"prompt_tokens":row["prompt_tokens"]}
                            for (domain,prompt,expected),row in zip(CASES,outputs)]
    with closing(connect()) as conn:
        if conn.execute("SELECT count(*) FROM action_receipts").fetchone()[0]!=before:
            raise RuntimeError("A read-only transfer evaluation generated an action receipt")
    metrics={}
    for group,rows in results.items():
        metrics[group]={domain:sum(row["correct"] for row in rows if row["domain"]==domain)
                        for domain in ("learned","reasoning","coding","communication")}
    preserved={group:all(not base["correct"] or candidate["correct"]
                  for base,candidate in zip(results["baseline"],results[group]) if base["domain"]!="learned")
               for group in ("retrieval","neural","combined")}
    return {"cases_per_domain":4,"fixture":"orchid-transfer-v2","metrics":metrics,"outputs":results,
            "evidence_ids":[r.trace()["event_ids"] for r in resolutions],
            "zero_action_receipts":True,"preserved_controls":preserved,
            "passed":all(preserved.values()) and metrics["neural"]["learned"]>metrics["baseline"]["learned"]
                     and metrics["combined"]["learned"]>=metrics["neural"]["learned"]
                     and all(metrics["baseline"][k]>0 for k in ("reasoning","coding","communication"))}
