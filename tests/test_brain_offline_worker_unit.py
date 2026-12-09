from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from poda_app.brain import offline_worker

class OfflineWorkerTests(unittest.TestCase):
    def test_no_unsandboxed_fallback(self):
        with patch.object(offline_worker,"available",return_value=False):
            with self.assertRaises(ValueError):offline_worker.command([sys.executable,"-c","pass"])
        with patch.object(offline_worker.sys,"platform","win32"):
            with self.assertRaises(ValueError):offline_worker.prefix()

    @unittest.skipUnless(sys.platform.startswith("linux"),"Linux seccomp test")
    def test_linux_network_filter_inherited_after_exec(self):
        if not offline_worker.available():self.skipTest("Host does not support the verified seccomp filter")
        child_probe="""import socket,errno
for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
    try:socket.socket(family,socket.SOCK_STREAM)
    except OSError as e:assert e.errno==errno.EPERM
    else:raise AssertionError("network socket allowed")
"""
        probe=child_probe+"""
import subprocess,sys
open(sys.argv[1],"w").write("local file works")
subprocess.run([sys.executable,"-c","""+repr(child_probe)+"""],check=True)
"""
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"result"
            subprocess.run(offline_worker.command([sys.executable,"-c",probe,str(path)]),check=True,timeout=15,close_fds=True)
            self.assertEqual(path.read_text(),"local file works")
