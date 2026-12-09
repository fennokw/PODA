import errno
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
        probe=("import socket,errno,subprocess,sys\n"
               "for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):\n"
               " try:socket.socket(family,socket.SOCK_STREAM)\n"
               " except OSError as e:assert e.errno==errno.EPERM\n"
               " else:raise AssertionError('network socket allowed')\n"
               "open(sys.argv[1],'w').write('local file works')\n"
               "subprocess.run([sys.executable,'-c','import socket; socket.socket()'],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
               "child=subprocess.run([sys.executable,'-c','import socket,errno,sys; exec(\\\"try: socket.socket()\\\\nexcept OSError as e: sys.exit(0 if e.errno==errno.EPERM else 1)\\\\nelse: sys.exit(1)\\\")'])\n"
               "assert child.returncode==0\n")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"result"
            subprocess.run(offline_worker.command([sys.executable,"-c",probe,str(path)]),check=True,timeout=15,close_fds=True)
            self.assertEqual(path.read_text(),"local file works")
