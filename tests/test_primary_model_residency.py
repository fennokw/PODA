from poda_app.runtime import models

def test_default_general_profiles_share_primary(monkeypatch):
    a,b,c="small","primary","specialist"
    monkeypatch.setattr(models.config,"FAST_MODEL",a)
    monkeypatch.setattr(models.config,"ADVANCED_MODEL",b)
    monkeypatch.setattr(models.config,"OPTIONAL_DEEP_MODEL",c)
    monkeypatch.setattr(models.model_catalog,"inventory",lambda:[{"id":x,"role":"chat","size":i,"tools":True,"thinking":True} for i,x in enumerate((a,b,c))])
    monkeypatch.setattr(models.inference,"settings",lambda:{"context_limit":32768})
    assignments={role:"" for role in models.PROFILE_NAMES}
    monkeypatch.setattr(models,"selected_profiles",lambda:assignments)
    registry=models.registry([a,b,c],32)
    assert registry["primary_model"]==b
    assert {registry["profiles"][r]["model"] for r in ("fast","balanced","deep")}=={b}
    assert registry["profiles"]["fast"]["num_predict"]<registry["profiles"]["deep"]["num_predict"]
    assignments["deep"]=c
    assert models.registry([a,b,c],32)["profiles"]["deep"]["model"]==c
