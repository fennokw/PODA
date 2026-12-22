from poda_app.runtime.speculation import recommend

def test_qualification_rejects_regression_and_noise():
    base=[{"correct":True,"seconds":2}]*3
    fast=[{"correct":True,"seconds":1}]*3
    assert recommend({"none":base,"ngram-cache":fast})=="ngram-cache"
    assert recommend({"none":base,"ngram-cache":fast[:2]})=="none"
    assert recommend({"none":base,"ngram-cache":[*fast[:2],{"correct":False,"seconds":1}]})=="none"
