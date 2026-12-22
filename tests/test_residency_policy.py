from poda_app.runtime.residency import can_park,GIB

def test_residency_requires_measured_headroom(tmp_path):
    model=tmp_path/"model.gguf";model.write_bytes(b"weights")
    item={"path":model}
    assert not can_park(item,8192,{"backend":"cpu"},free=0)
    assert not can_park(item,8192,{"backend":"vulkan"},free=64*GIB)
    assert can_park(item,8192,{"backend":"cpu"},free=16*GIB)
    assert not can_park({**item,"vision":True},8192,{"backend":"cpu"},free=64*GIB)
