from poda_app.brain.training import check_replay_group

def test_composite_groups_cannot_cross_splits():
    groups={}
    check_replay_group(groups,"same-source","train")
    check_replay_group(groups,"same-source","train")
    try:
        check_replay_group(groups,"same-source","control")
    except ValueError:
        pass
    else:
        raise AssertionError("Replay allowed training/control leakage")
