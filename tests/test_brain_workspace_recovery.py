import os
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.mark.skipif(os.name != "posix", reason="Local trainer requires POSIX isolation")
def test_recovery_excludes_live_worker_and_preserves_other_files(tmp_path):
    import sqlite3
    from poda_app.brain import training
    from poda_app.runtime import config
    with patch.object(config,"DATA_DIR",tmp_path):
        with training.training_workspace() as (root, fd):
            orphan=root/"job-previous"
            orphan.mkdir()
            (orphan/"job.json").write_text("synthetic reviewed examples")
            unrelated=root/"readme"
            unrelated.write_text("keep")
            with training.training_workspace() as busy:
                assert busy is None and orphan.exists()
        with training.training_workspace() as (root, fd), sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE brain_training_jobs(state,error,updated_at)")
            db.execute("INSERT INTO brain_training_jobs(state) VALUES('running')")
            training.recover_workspace(db,root)
            assert db.execute("SELECT state FROM brain_training_jobs").fetchone()[0]=="interrupted"
            assert not orphan.exists() and unrelated.is_file()


@pytest.mark.skipif(os.name != "posix", reason="Local trainer requires POSIX isolation")
def test_child_keeps_lease_after_parent_crash(tmp_path):
    import subprocess
    from poda_app.brain import training
    from poda_app.runtime import config
    import sys
    script = """
from poda_app.brain.training import training_workspace
import os, subprocess, sys
with training_workspace() as (root,fd):
    (root/"job-synthetic").mkdir()
    subprocess.Popen([sys.executable,"-c","import sys;sys.stdin.buffer.read(1)"],
                     pass_fds=(fd,),stdin=sys.stdin,stdout=subprocess.DEVNULL)
    os._exit(19)
"""
    with patch.object(config,"DATA_DIR",tmp_path):
        proc = subprocess.Popen([sys.executable,"-c",script],stdin=subprocess.PIPE,
                                env={**os.environ,"PODA_DATA_DIR":str(tmp_path)})
        try:
            assert proc.wait(timeout=10)==19
            with training.training_workspace() as busy:
                assert busy is None
        finally:
            proc.stdin.close()
        import time
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            with training.training_workspace() as workspace:
                if workspace:
                    return
            time.sleep(.05)
        pytest.fail("Orphaned worker lease persisted after child exit")
